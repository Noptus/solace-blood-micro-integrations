"""Exercise the actual native transport with the local broker and no JVM on PATH."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from corpus import order, wire
from transport import BIN, exercise

def main():
    # The observer and Blood executable have absolute paths. Deny child tool lookup.
    os.environ["PATH"]=""
    os.environ.pop("CLASSPATH",None)
    os.environ.pop("JAVA_HOME",None)
    for name in ("salesforce","order","source","target"):
        assert len(exercise("blood",name))==4
    src,dst=order(0)
    src["headers"].update(tenant="plant-7",traceId="trace-7a")
    o=src["payload"]["order"]
    o["id"]="SO-CUSTOM"
    o["shipTo"]["country"]="NL"
    o["buyer"]["name"]='  Vélo "Blue"  '
    o["lines"][2]["qty"]+=4
    o["lines"][2]["sku"]="SKU-X"
    dst["headers"].update(tenant="plant-7",correlationId="trace-7a",region="NL")
    dst["topic"]="mi/orders/plant-7/NL/SO-CUSTOM"
    dst["payload"]["customer"]["name"]='Vélo "Blue"'
    dst["payload"]["orderId"]="SO-CUSTOM"
    dst["payload"]["units"]=14
    dst["payload"]["skus"][2]="SKU-X"
    with tempfile.TemporaryDirectory(dir=ROOT/"work") as d:
        data=Path(d)/"input.jsonl"
        reference=Path(d)/"reference.jsonl"
        data.write_text(wire(src)+"\n")
        reference.write_text(wire(dst)+"\n")
        assert exercise("blood","order",custom=data,reference=reference)==[dst]
    # The native demo must reject a subscription to its own outbound namespace.
    reply=subprocess.run([BIN/"blood-mi",ROOT/"examples/order/plan.json","mi/orders","56551","1"],
                        capture_output=True,text=True,timeout=10)
    assert reply.returncode!=0 and "READY" not in reply.stdout and "valid_topic" in reply.stderr
    print("PASS · four workloads, edited order, mapped headers and destination, invalid subscription, no JVM")

if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Run without -O so assertions are enabled")
    main()
