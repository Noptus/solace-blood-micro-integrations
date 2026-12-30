"""Exercise two temporary queues on a local PubSub+ broker; fail on mismatches and timeouts."""
import argparse, gzip, json, os, statistics, subprocess, time
from pathlib import Path
import bench
from bench import cmd, pct, write_csv, BASE, DATA

ENGINES=bench.ENGINES
CASES=list(bench.COUNTS)

def run_trial(engine,case,port,count):
    prime=4096
    args=bench.JAVA+[f"-Dprime={prime}","BrokerLoop",str(port),str(DATA/f"{case}.jsonl"),
           str(DATA/f"{case}.expected"),str(count)]+cmd(engine,case)
    p=subprocess.run(args,capture_output=True,text=True,timeout=180)
    if p.returncode:
        raise RuntimeError(f"Broker trial failed ({engine}, {case}): {p.stderr[-2000:]}\n{p.stdout[-800:]}")
    lines=[json.loads(line[8:]) for line in p.stdout.splitlines() if line.startswith("MEASURE ")]
    assert [l["batch"] for l in lines]==[1,32]
    assert [l["n"] for l in lines]==[count,count*4]
    return lines

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=56551)
    parser.add_argument("--count",type=int,default=256,help="Single-message count per trial. Batch-32 sends 4 times this number.")
    parser.add_argument("--forks",type=int,default=4)
    parser.add_argument("--out",default="results")
    opts=parser.parse_args()
    assert opts.count>=32 and opts.count%32==0
    bench.RESULTS=Path(opts.out)
    bench.RESULTS.mkdir(exist_ok=True,parents=True)
    records=[]
    with gzip.open(bench.RESULTS/"broker-samples.ndjson.gz","wt") as raw:
        for i in range(opts.forks):
            for j,case in enumerate(CASES):
                for engine in bench.order(i+2*j):
                    print(time.strftime("%H:%M:%S"), i+1,case,engine,flush=True)
                    for r in run_trial(engine,case,opts.port,opts.count):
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
