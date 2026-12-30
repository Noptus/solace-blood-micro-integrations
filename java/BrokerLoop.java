import com.solacesystems.jcsmp.*;
import java.io.*;
import java.nio.file.*;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;
import static java.nio.charset.StandardCharsets.UTF_8;

/** Local, temporary Guaranteed queues. No SEMP, administrative login or durable endpoints.
 * Deliberately uses the same process boundary and JCSMP adapter for every engine. */
public final class BrokerLoop implements AutoCloseable, JCSMPStreamingPublishCorrelatingEventHandler {
    private static final JCSMPFactory J = JCSMPFactory.onlyInstance();
    private final JCSMPSession session;
    private final XMLMessageProducer producer;
    private final Queue input,output;
    private final FlowReceiver in,out;
    private final Process worker;
    private final BufferedWriter toWorker;
    private final BufferedReader fromWorker;
    private final List<String> rows, expected;
    private final List<Frame> inputs,outputs;
    private final AtomicLong acks = new AtomicLong();
    private volatile Exception error;
    private long sent=0;
    @Override public void responseReceivedEx(Object id) { acks.incrementAndGet(); }
    @Override public void handleErrorEx(Object id,JCSMPException ex,long time){error=ex;}

    private FlowReceiver bind(Queue q) throws Exception {
        var props = new ConsumerFlowProperties().setEndpoint(q).setAckMode(JCSMPProperties.SUPPORTED_MESSAGE_ACK_CLIENT);
        var flow=session.createFlow(null,props);
        flow.start();
        return flow;
    }
    BrokerLoop(int port, String data, String truth, String[] cmd) throws Exception {
        var p=new JCSMPProperties();
        p.setProperty(JCSMPProperties.HOST,"tcp://127.0.0.1:"+port);
        p.setProperty(JCSMPProperties.VPN_NAME,"default");
        p.setProperty(JCSMPProperties.USERNAME,"default");
        p.setProperty(JCSMPProperties.PUB_ACK_WINDOW_SIZE,128);
        p.setProperty(JCSMPProperties.ACK_EVENT_MODE,JCSMPProperties.SUPPORTED_ACK_EVENT_MODE_PER_MSG);
        session=J.createSession(p);
        session.connect();
        producer=session.getMessageProducer(this);
        input=session.createTemporaryQueue();
        output=session.createTemporaryQueue();
        in=bind(input);
        out=bind(output);
        session.addSubscription(output,J.createTopic("mi/>"),JCSMPSession.WAIT_FOR_CONFIRM);
        rows=Files.readAllLines(Path.of(data));
        expected=Files.readAllLines(Path.of(truth));
        inputs=rows.stream().map(v->JSON.readValue(v,Frame.class)).toList();
        outputs=expected.stream().map(v->JSON.readValue(v,Frame.class)).toList();
        worker=new ProcessBuilder(cmd).redirectError(ProcessBuilder.Redirect.INHERIT).start();
        toWorker=worker.outputWriter(UTF_8);
        fromWorker=worker.inputReader(UTF_8);
    }
    record Frame(String topic, java.util.Map<String,String> headers, java.util.Map<String,Object> payload) {}
    static final tools.jackson.databind.json.JsonMapper JSON=tools.jackson.databind.json.JsonMapper.builder().build();
    private void send(Destination dest, Frame frame, int i) throws Exception {
        TextMessage msg=J.createMessage(TextMessage.class);
        msg.setDeliveryMode(DeliveryMode.PERSISTENT);
        msg.setApplicationMessageId(Integer.toString(i));
        var props=J.createMap();
        for(var e:frame.headers.entrySet()) props.putString(e.getKey(),e.getValue());
        msg.setProperties(props);
        if(frame.headers.containsKey("correlationId")) msg.setCorrelationId(frame.headers.get("correlationId"));
        msg.setText(JSON.writeValueAsString(frame.payload));
        msg.setCorrelationKey(sent);
        producer.send(msg,dest);
        sent++;
    }
    private static String envelope(TextMessage msg,Frame schema,boolean outgoing) throws Exception {
        var headers=new java.util.LinkedHashMap<String,String>();
        var props=msg.getProperties();
        if(props==null || !props.keySet().equals(schema.headers.keySet()))
            throw new IllegalStateException("Unexpected user properties");
        for(String key:schema.headers.keySet()) headers.put(key,props.getString(key));
        if(!schema.headers.equals(headers) || !java.util.Objects.equals(headers.get("correlationId"),msg.getCorrelationId()))
            throw new IllegalStateException("Header mapping mismatch");
        String prefix=outgoing?"{\"topic\":"+JSON.writeValueAsString(msg.getDestination().getName())+",":"{";
        return prefix+"\"headers\":"+JSON.writeValueAsString(headers)+",\"payload\":"+msg.getText()+"}";
    }
    private static final java.util.regex.Pattern SAFE_TOPIC=
        java.util.regex.Pattern.compile("mi(?:/[A-Za-z0-9_-]+)+");
    private void relay(TextMessage original,int i) throws Exception {
        String received=envelope(original,inputs.get(i%rows.size()),false);
        if(!rows.get(i%rows.size()).equals(received)) throw new IllegalStateException("Input mismatch "+i);
        var mapped=JSON.readValue(transform(received),Frame.class);
        if(!SAFE_TOPIC.matcher(mapped.topic).matches() || mapped.topic.length()>250)
            throw new IllegalArgumentException("Invalid demonstration topic");
        send(J.createTopic(mapped.topic),mapped,i);
    }
    private TextMessage take(FlowReceiver flow,int i) throws Exception {
        var msg=flow.receive(5000);
        if(error!=null) throw error;
        if(!(msg instanceof TextMessage text) || !Integer.toString(i).equals(msg.getApplicationMessageId()))
            throw new IllegalStateException("Missing, invalid or out-of-order delivery at "+i);
        return text;
    }
    private String transform(String src) throws Exception {
        toWorker.write(src);
        toWorker.newLine();
        toWorker.flush();
        var result=fromWorker.readLine();
        if(result==null) throw new EOFException("transform worker exited");
        return result;
    }
    private void drainAcks() throws Exception {
        long deadline=System.nanoTime()+5_000_000_000L;
        while(acks.get()!=sent && error==null && System.nanoTime()<deadline) Thread.sleep(1);
        if(error!=null) throw error;
        if(acks.get()!=sent) throw new IllegalStateException("ACK count "+acks.get()+" != "+sent);
    }
    private void cycle(int batch,int n,boolean report) throws Exception {
        if(n%batch!=0) throw new IllegalArgumentException();
        long[] times=new long[n], started=new long[batch];
        TextMessage[] originals=new TextMessage[batch];
        long begin=System.nanoTime();
        for(int i=0;i<n;i+=batch) {
            for(int j=0;j<batch;j++) {
                started[j]=System.nanoTime();
                send(input,inputs.get((i+j)%rows.size()),i+j);
            }
            for(int j=0;j<batch;j++) {
                originals[j]=take(in,i+j);
                relay(originals[j],i+j);
            }
            for(int j=0;j<batch;j++) {
                TextMessage result=take(out,i+j);
                times[i+j]=System.nanoTime()-started[j];
                if(!expected.get((i+j)%rows.size()).equals(envelope(result,outputs.get((i+j)%rows.size()),true)))
                    throw new IllegalStateException("Output mismatch at message "+(i+j));
                result.ackMessage();
                originals[j].ackMessage();
            }
        }
        long elapsed=System.nanoTime()-begin;
        drainAcks(); // producer confirmations checked outside the timed interval
        if(report) System.out.printf("MEASURE {\"batch\":%d,\"n\":%d,\"ns\":%d,\"times\":%s,\"acks\":%d}%n",
                batch,n,elapsed,Arrays.toString(times),2*n);
    }
    public void close() {
        try {
            toWorker.close();
            if(!worker.waitFor(5,TimeUnit.SECONDS)) worker.destroyForcibly();
        } catch(Exception e) {worker.destroyForcibly();}
        session.closeSession();
    }
    public static void main(String[] args) throws Exception {
        int count=Integer.parseInt(args[3]);
        try(var loop=new BrokerLoop(Integer.parseInt(args[0]),args[1],args[2],Arrays.copyOfRange(args,4,args.length))) {
            for(int i=0;i<Integer.parseInt(System.getProperty("prime","2048"));i++) {
                int k=i%loop.rows.size();
                if(!loop.expected.get(k).equals(loop.transform(loop.rows.get(k))))
                    throw new IllegalStateException("Worker warm-up mismatch");
            }
            loop.cycle(32,Math.min(count,512),false);
            loop.cycle(1,Math.min(count,128),false);
            loop.cycle(1,count,true);
            loop.cycle(32,4*count,true);
        }
    }

    /** Runnable, untimed source → topic → target example. Intended for the isolated demo broker. */
    public static final class Demo {
        public static void main(String[] args) throws Exception {
            try(var loop=new BrokerLoop(56551,args[0],args[1],new String[]{"work/bin/transform",args[2]})) {
                for(int i=0;i<loop.rows.size();i++) {
                    loop.send(loop.input,loop.inputs.get(i),i);
                    TextMessage original=loop.take(loop.in,i);
                    loop.relay(original,i);
                    TextMessage result=loop.take(loop.out,i);
                    String received=envelope(result,loop.outputs.get(i),true);
                    if(!received.equals(loop.expected.get(i))) throw new IllegalStateException("Mismatch "+i);
                    loop.drainAcks();
                    System.out.println("DELIVERED "+received);
                    result.ackMessage();
                    original.ackMessage();
                }
            }
        }
    }
}
