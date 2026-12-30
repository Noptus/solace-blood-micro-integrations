"""Launch the bounded MI and separate observer. Only readiness and counters cross stdout."""
import json
from pathlib import Path
import selectors
import subprocess
import tempfile

from bench import JAVA
from corpus import BASE, DATA, EXAMPLES

BIN=BASE/"work/native"
PORT=56551

def command(engine,plan,topic,port,total,prime):
    flags=[topic,str(port),str(total)]
    if prime:
        flags.append(str(prime))
    if engine=="blood":
        return [str(BIN/"blood-mi"),str(plan),*flags]
    if engine=="rust":
        return [str(BIN/"rust-mi"),str(plan),"--mi",*flags]
    if engine not in ("solace","jackson"):
        raise ValueError(engine)
    return JAVA+["--enable-native-access=ALL-UNNAMED",f"-Ddirect={str(engine=='jackson').lower()}",
                 "NativeWorker",str(plan),*flags]

def exercise(engine,case,port=PORT,count=None,custom=None,reference=None):
    """Actual Solace input → native worker → Solace output. The reference stays in the observer."""
    demo=count is None
    data=custom or (EXAMPLES/case/"input.jsonl" if demo else DATA/f"{case}.jsonl")
    expected=reference or (EXAMPLES/case/"output.jsonl" if demo else DATA/f"{case}.expected")
    plan=EXAMPLES/case/"plan.json" if demo else DATA/f"{case}.json"
    topic="bench/in/"+case
    total=len(expected.read_bytes().splitlines()) if demo else 384+5*count
    worker=command(engine,plan,topic,port,total,None if demo else data)
    probe=[str(BIN/"mi-probe"),topic,str(port),str(data),str(expected),"demo" if demo else str(count)]
    with tempfile.TemporaryFile(dir=BASE/"work") as err, subprocess.Popen(
            worker,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=err,cwd=BASE,text=True) as proc:
        try:
            with selectors.DefaultSelector() as sel:
                sel.register(proc.stdout,selectors.EVENT_READ)
                if not sel.select(60):
                    raise TimeoutError("no ready signal from MI")
                if proc.stdout.readline().strip()!="READY":
                    raise RuntimeError("MI stopped before the input subscription was confirmed")
            result=subprocess.run(probe,capture_output=True,text=True,cwd=BASE,timeout=180)
            if result.returncode:
                raise RuntimeError("Observer: "+result.stderr[-1800:])
            trace,_=proc.communicate(timeout=45)
            if proc.returncode or trace.strip()!=f"CLOSED {total} {total} {total}":
                raise RuntimeError(f"Unexpected MI counters: {trace!r}, exit {proc.returncode}")
        except BaseException:
            if proc.poll() is None:
                proc.kill()
            proc.wait()
            err.seek(0)
            print(err.read().decode(errors="replace")[-2000:],flush=True)
            raise
    outputs=[json.loads(line) for line in result.stdout.splitlines()]
    if demo:
        if len(outputs)!=total:
            raise ValueError("Missing demo deliveries")
        return outputs
    if [(r["batch"],r["n"]) for r in outputs]!=[(1,count),(32,count*4)]:
        raise ValueError("Unexpected measurement windows")
    # The worker has confirmed every publish, including 384 warm-up events.
    # An MI sequence is complete only if the probe received each corresponding application ID.
    _,published,confirms,acknowledged=trace.strip().split()
    for r in outputs:
        if r["input_confirms"]!=r["n"] or len(r["times"])!=r["n"]:
            raise ValueError("Incomplete publish confirmations or latency observations")
        r.update(acks=r["input_confirms"]+r["n"],worker_total=int(published),worker_confirms=int(confirms),
                 input_acks=int(acknowledged))
    return outputs

if __name__=="__main__":
    import sys
    for name in (sys.argv[1:] or ["blood"]):
        for case in ["salesforce","order","source","target"]:
            print("PASS",name,case,len(exercise(name,case)),flush=True)
