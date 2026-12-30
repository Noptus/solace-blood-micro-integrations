"""Exercise two temporary queues on a local PubSub+ broker; fail on mismatches and timeouts."""
import argparse, gzip, hashlib, json, os, platform, statistics, time
from pathlib import Path
import bench
from bench import pct, write_csv, BASE, DATA
from transport import exercise
from corpus import main as generate

ENGINES=bench.ENGINES
CASES=list(bench.COUNTS)

def metadata(opts):
    def sha(p):
        return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    files=["work/native/blood-mi","work/native/rust-mi","work/native/mi-probe",
           "work/native/lib/libmibus.dylib","work/classes/NativeWorker.class","work/classes/Transform.class"]
    info=dict(started_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()),
              chip=bench.run(["sysctl","-n","machdep.cpu.brand_string"]),
              macos=platform.mac_ver()[0],arch=platform.machine(),
              sdk="Solace C API 10.0.0",sdk_sha256=sha("work/csdk/sdk.pkg"),
              json_c=bench.run(["pkg-config","--modversion","json-c"]),
              compiler=bench.run(["clang","--version"]).splitlines()[0],
              java=bench.run(["java","-version"]).splitlines()[0],blood=bench.run(["blood","--version"]),
              rust=bench.run(["rustc","-V"]),java_flags=bench.JAVA[1:]+["--enable-native-access=ALL-UNNAMED"],
              harness="Solace C API, separate producer/observer and MI processes",
              forks=opts.forks,prime=4096,warm=[256,128],messages=[opts.count,opts.count*4],
              binary_sha256={f:sha(f) for f in files},
              corpus={name:{ext:sha(DATA/f"{name}.{ext}") for ext in ["json","jsonl","expected"]} for name in CASES})
    (bench.RESULTS/"broker-environment.json").write_text(json.dumps(info,indent=2)+"\n")

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=56551)
    parser.add_argument("--count",type=int,default=256,help="Single-message count per trial. Batch-32 sends 4 times this number.")
    parser.add_argument("--forks",type=int,default=4)
    parser.add_argument("--out",default="work/rerun")
    opts=parser.parse_args()
    assert opts.count>=32 and opts.count%32==0
    bench.RESULTS=Path(opts.out)
    bench.RESULTS.mkdir(exist_ok=True,parents=True)
    generate()
    metadata(opts)
    records=[]
    with gzip.open(bench.RESULTS/"broker-samples.ndjson.gz","wt") as raw:
        for i in range(opts.forks):
            for j,case in enumerate(CASES):
                for engine in bench.order(i+2*j):
                    print(time.strftime("%H:%M:%S"), i+1,case,engine,flush=True)
                    for r in exercise(engine,case,opts.port,opts.count):
                        assert r["acks"]==2*r["n"] and len(r["times"])==r["n"]
                        tag=dict(fork=i+1,case=case,engine=engine)
                        raw.write(json.dumps({**tag,**r})+"\n")
                        raw.flush()
                        row=dict(**tag,batch=r["batch"],n=r["n"],acks=r["acks"],ns=r["ns"],
                           msg_s=round(1e9*r["n"]/r["ns"],2),
                           p50_ms=round(pct(r["times"],50)/1e6,4),
                           p95_ms=round(pct(r["times"],95)/1e6,4),
                           p99_ms=round(pct(r["times"],99)/1e6,4))
                        print(" ",row["batch"],row["msg_s"],row["p50_ms"],row["p99_ms"],flush=True)
                        records.append(row)
                        write_csv("broker.csv",records)
    summary=[]
    for case in CASES:
        for batch in [1,32]:
            for engine in ENGINES:
                group=[r for r in records if r["case"]==case and r["engine"]==engine and r["batch"]==batch]
                vals={k:round(statistics.median(r[k] for r in group),4) for k in ("msg_s","p50_ms","p95_ms","p99_ms")}
                summary.append(dict(case=case,engine=engine,batch=batch,**vals,
                    low=min(r["msg_s"] for r in group), high=max(r["msg_s"] for r in group)))
    write_csv("broker-summary.csv",summary)

if __name__=="__main__":
    os.chdir(BASE)
    main()
