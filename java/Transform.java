import com.solace.connector.core.transform.platform.handler.TransformMessageHandler;
import com.solace.connector.core.transform.platform.properties.TransformProperties;
import static com.solace.connector.core.transform.platform.customizer.PayloadDataType.*;
import org.springframework.context.annotation.AnnotationConfigApplicationContext;
import org.springframework.expression.spel.standard.SpelExpressionParser;
import org.springframework.core.convert.TypeDescriptor;
import org.springframework.messaging.MessageHeaders;
import org.springframework.util.MimeTypeUtils;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.core.type.TypeReference;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import static java.nio.charset.StandardCharsets.UTF_8;

/** Test adapter, calling the unmodified Solace 3.3.0 transform platform by default.
 * -Ddirect=true selects a separate Jackson-only Java control (no SpEL).
 */
public final class Transform implements AutoCloseable {
    enum Op { copy, trim, count, pluck, sum, topic }
    record Rule(String source, String target, Op op, String arg) {}

    static final class PathRef {
        final String[] parts;
        PathRef(String field) {
            if (!field.matches("(headers|payload)(\\.(?:[A-Za-z_][A-Za-z_0-9]*|[0-9]+))+"))
                throw new IllegalArgumentException("Invalid field: "+field);
            parts=field.split("\\.");
        }
        String spel(String root) {
            var out=new StringBuilder(root);
            for(String part:parts) {
                if(Character.isDigit(part.charAt(0))) out.append("[").append(part).append("]");
                else out.append("['").append(part).append("']");
            }
            return out.toString();
        }
        Object get(Map<String,Object> input) {
            Object value=input;
            for(String part:parts)
                value=value instanceof List<?> list ? list.get(Integer.parseInt(part)) : ((Map<?,?>)value).get(part);
            return Objects.requireNonNull(value);
        }
        @SuppressWarnings("unchecked")
        void set(Map<String,Object> output, Object value) {
            for(int i=0;i<parts.length-1;i++)
                output=(Map<String,Object>)output.computeIfAbsent(parts[i], k->new LinkedHashMap<>());
            output.put(parts[parts.length-1],value);
        }
    }

    // Only the small rule vocabulary can generate SpEL. Message data is never parsed as code.
    static final class Step {
        final Op op;
        final PathRef source, target;
        final String arg;
        final List<Object> segments=new ArrayList<>();
        Step(Rule rule) {
            op=rule.op;
            arg=rule.arg;
            if(!arg.matches("[A-Za-z0-9_]*")) throw new IllegalArgumentException("Bad member name");
            if(op==Op.topic) {
                source=target=null;
                for(String part:rule.source.split("/",-1)) {
                    if(part.startsWith("@")) segments.add(new PathRef(part.substring(1)));
                    else if(part.matches("[A-Za-z_0-9-]+")) segments.add(part);
                    else throw new IllegalArgumentException("Invalid literal topic segment");
                }
            } else {
                source=new PathRef(rule.source);
                target=new PathRef(rule.target);
            }
        }
        String expression() {
            if(op==Op.topic) {
                var concat=new StringJoiner(",'/',");
                for(Object seg:segments)
                    concat.add(seg instanceof PathRef path ? path.spel("source") : "'"+seg+"'");
                return "target['headers']['scst_targetDestination'] = #concatString("+concat+")";
            }
            String src=source.spel("source");
            String projected=src+".![#this['"+arg+"']]";
            String rhs=switch(op) {
                case trim -> "#trimString("+src+")";
                case count -> "#getSizeOfArray("+src+")";
                case pluck -> projected;
                case sum -> "#roundNumberToLong(#calculateSumFromNumberArray("+projected+"))";
                case copy -> src;
                default -> throw new AssertionError();
            };
            return target.spel("target")+" = "+rhs;
        }
        void map(Map<String,Object> input, Map<String,Object> output) {
            if(op==Op.topic) {
                var topic=new StringJoiner("/");
                for(Object seg:segments) topic.add(seg instanceof PathRef path ? (String)path.get(input) : (String)seg);
                output.put("topic",topic.toString());
                return;
            }
            var value=source.get(input);
            target.set(output,switch(op) {
                case trim -> ((String)value).trim();
                case copy -> value;
                case count -> ((List<?>)value).size();
                case pluck -> {
                    var projection=new ArrayList<>();
                    for(Object v:(List<?>)value) projection.add(((Map<?,?>)v).get(arg));
                    yield projection;
                }
                case sum -> {
                    long total=0;
                    for(Object v:(List<?>)value) total+=((Number)((Map<?,?>)v).get(arg)).longValue();
                    yield total;
                }
                default -> throw new AssertionError();
            });
        }
    }
    private final JsonMapper json=JsonMapper.builder().build();
    private final Step[] rules;
    private static final TypeReference<LinkedHashMap<String,Object>> EVENT=new TypeReference<>() {};
    private final AnnotationConfigApplicationContext context;
    private final TransformMessageHandler handler;
    private final List<String> outbound=new ArrayList<>();

    Transform(Path plan, boolean direct) throws Exception {
        rules=Arrays.stream(json.readValue(Files.readString(plan),Rule[].class)).map(Step::new).toArray(Step[]::new);
        for(Step step:rules) if(step.op!=Op.topic && step.target.parts[0].equals("headers"))
            outbound.add(step.target.parts[1]);
        if (direct) { context=null; handler=null; return; }
        context=new AnnotationConfigApplicationContext();
        for (String name : List.of("functions.config.TransformFunctionAutoConfiguration",
                "platform.serialization.TransformSerializationAutoConfiguration",
                "platform.expression.spel.TransformSpelAutoConfiguration",
                "platform.handler.TransformHandlerAutoConfiguration"))
            context.register(Class.forName("com.solace.connector.core.transform." + name));
        context.refresh();
        var factory=context.getBean(TransformMessageHandler.Factory.class);
        var spec=new TransformProperties();
        var src=new TransformProperties.SourcePayloadProperties();
        src.setContentType(MimeTypeUtils.APPLICATION_JSON);
        var dst=new TransformProperties.TargetPayloadProperties();
        dst.setContentType(MimeTypeUtils.APPLICATION_JSON);
        spec.setSourcePayload(src);
        spec.setTargetPayload(dst);
        var parser=new SpelExpressionParser();
        var exprs=new ArrayList<TransformProperties.ExpressionProperties>();
        for (Step rule : rules) {
            var expr = new TransformProperties.ExpressionProperties();
            expr.setTransform(parser.parseExpression(rule.expression()));
            exprs.add(expr);
        }
        spec.setExpressions(exprs);
        var types=Map.of(STRING, TypeDescriptor.valueOf(String.class), BINARY, TypeDescriptor.valueOf(byte[].class), OBJECT, TypeDescriptor.valueOf(Map.class));
        handler=factory.create(spec, Map.of(STRING,STRING,BINARY,BINARY,OBJECT,STRING),types,types);
    }
    public void close() { if(context!=null) context.close(); }
    @SuppressWarnings("unchecked")
    String apply(String line) {
        var input=json.readValue(line,EVENT);
        if(handler==null) {
            var output=new LinkedHashMap<String,Object>();
            for(Step rule: rules) rule.map(input,output);
            return json.writeValueAsString(output);
        }
        var headers=new MessageHeaders((Map<String,Object>)input.get("headers"));
        var result=handler.transform(headers,input.get("payload"));
        var mapped=new LinkedHashMap<String,Object>();
        for(String key:outbound) mapped.put(key,Objects.requireNonNull(result.getHeaders().get(key)));
        var topic=Objects.requireNonNull(result.getHeaders().get("scst_targetDestination"));
        var body=result.getPayload();
        return "{\"topic\":"+json.writeValueAsString(topic)+",\"headers\":"+json.writeValueAsString(mapped)
             +",\"payload\":"+(body instanceof String s ? s : json.writeValueAsString(body))+"}";
    }
    record Window(long count,long elapsed,long check) {}
    static volatile long sink;
    Window window(String[] data,long duration) {
        long n=0, check=0, start=System.nanoTime(), elapsed;
        do {
            for (int i=0;i<64;i++) {
                String s=apply(data[(int)(n++%data.length)]);
                check+=s.length()+s.charAt(s.length()/2);
            }
            elapsed=System.nanoTime()-start;
        } while (elapsed<duration);
        sink=check;
        return new Window(n,elapsed,check);
    }
    void bench(String[] rows,long warmMs,long measureMs,int samples) {
        var warm=window(rows,warmMs*1_000_000L);
        var measured=window(rows,measureMs*1_000_000L);
        long[] times=new long[samples];
        long check=0;
        for (int i=0;i<samples;i++) {
            var row=rows[i%rows.length];
            long start=System.nanoTime();
            String s=apply(row);
            times[i]=System.nanoTime()-start;
            check+=s.length()+s.charAt(s.length()/2);
        }
        sink=check;
        System.out.printf(Locale.ROOT,"{\"n\":%d,\"ns\":%d,\"check\":%d,\"warm\":%d,\"times\":%s}%n",
                measured.count,measured.elapsed,measured.check,warm.count,Arrays.toString(times));
    }
    public static void main(String[] args) throws Exception {
        try(var engine=new Transform(Path.of(args[0]), Boolean.getBoolean("direct"))) {
            if (args.length==1) {
                var in = new BufferedReader(new InputStreamReader(System.in,UTF_8));
                var out = new PrintWriter(new OutputStreamWriter(System.out,UTF_8),true);
                for(String s;(s=in.readLine())!=null;) out.println(engine.apply(s));
            } else {
                engine.bench(Files.readAllLines(Path.of(args[1])).toArray(String[]::new),
                    Long.parseLong(args[2]),Long.parseLong(args[3]),Integer.parseInt(args[4]));
            }
        }
    }
}
