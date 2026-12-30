import java.lang.foreign.*;
import java.lang.invoke.MethodHandle;
import java.nio.file.*;
import static java.lang.foreign.ValueLayout.*;
import static java.nio.charset.StandardCharsets.UTF_8;

/** Java controls call the same C transport in their own JVM. Never started for Blood or Rust. */
public final class NativeWorker {
    static final Linker LINKER=Linker.nativeLinker();
    static final SymbolLookup BUS=SymbolLookup.libraryLookup(
        Path.of("work/native/lib/libmibus.dylib").toAbsolutePath(),Arena.global());
    static MethodHandle bind(String name,MemoryLayout... args) {
        return LINKER.downcallHandle(BUS.find(name).orElseThrow(),FunctionDescriptor.of(JAVA_INT,args));
    }
    static final MethodHandle OPEN=bind("mi_open",ADDRESS,JAVA_LONG,JAVA_INT);
    static final MethodHandle RECEIVE=bind("mi_receive",ADDRESS,JAVA_LONG);
    static final MethodHandle PUBLISH=bind("mi_publish",ADDRESS,JAVA_LONG);
    static final MethodHandle FINISH=bind("mi_finish");
    static final int CAP=131072;

    static void check(int status) {
        if(status!=0) throw new IllegalStateException("Solace C API status "+status);
    }
    public static void main(String[] args) throws Throwable {
        if(args.length!=4 && args.length!=5) throw new IllegalArgumentException("PLAN TOPIC PORT N [PRIME]");
        try (var engine=new Transform(Path.of(args[0]),Boolean.getBoolean("direct"));
             var arena=Arena.ofConfined()) {
            int port=Integer.parseInt(args[2]), count=Integer.parseInt(args[3]);
            if (args.length==5) {
                var rows=Files.readAllLines(Path.of(args[4]));
                for(int i=0;i<4096;i++)
                    if(engine.apply(rows.get(i%rows.size())).isEmpty()) throw new IllegalStateException();
            }
            var buffer=arena.allocate(CAP,8);
            var topic=args[1].getBytes(UTF_8);
            buffer.copyFrom(MemorySegment.ofArray(topic));
            check((int)OPEN.invokeExact(buffer,(long)topic.length,port));
            for(int i=0;i<count;i++) {
                int n=(int)RECEIVE.invokeExact(buffer,(long)CAP);
                if(n<=0 || n>=CAP) throw new IllegalStateException("Bad envelope length");
                var src=new String(buffer.asSlice(0,n).toArray(JAVA_BYTE),UTF_8);
                var mapped=engine.apply(src).getBytes(UTF_8);
                buffer.copyFrom(MemorySegment.ofArray(mapped));
                check((int)PUBLISH.invokeExact(buffer,(long)mapped.length));
            }
            check((int)FINISH.invokeExact());
        }
    }
}
