"""Check raw measurement logs, summaries, fixtures and the published charts without a broker."""
import csv
import gzip
import hashlib
from itertools import product
import json
from pathlib import Path
import runpy
import statistics
import sys
from bench import ENGINES
from corpus import COUNTS, CASES, BASE, EXAMPLES, PLANS, wire

if not __debug__:
    raise RuntimeError("Run without -O so assertions are enabled")
folder=Path(sys.argv[1]) if len(sys.argv)>1 else BASE/"results"

def csv_rows(name,root=folder):
    with (root/name).open(newline="") as stream:
        return list(csv.DictReader(stream))

def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()

def validate():
    records=csv_rows("validation.csv") if (folder/"validation.csv").exists() else csv_rows("validation.csv",BASE/"results")
    assert len(records)==len(CASES)*len(ENGINES)
    assert {(r["case"],r["engine"]) for r in records}==set(product(CASES,ENGINES))
    for case,n in COUNTS.items():
        pairs=[CASES[case](i) for i in range(n)]
        inputs,outputs=zip(*pairs)
        plan=(EXAMPLES/case/"plan.json").read_text()
        assert json.loads(plan)==PLANS[case]
        data="".join(wire(obj)+"\n" for obj in inputs)
        truth="".join(wire(obj)+"\n" for obj in outputs)
        for k,events in (("input",inputs),("output",outputs)):
            assert (EXAMPLES/case/f"{k}.jsonl").read_text()=="".join(wire(obj)+"\n" for obj in events[:4])
        for r in records:
            if r["case"]!=case: continue
            assert int(r["records"])==n and r["plan_sha256"]==digest(plan)
            assert r["input_sha256"]==digest(data) and r["sha256"]==digest(truth)
            assert float(r["input_bytes_mean"])==round(len(data.encode())/n-1,2)
            assert float(r["output_bytes_mean"])==round(len(truth.encode())/n-1,2)
    print(f"PASS · plans, fixtures and hashes for {sum(COUNTS.values()):,} events × {len(ENGINES)} workers")

def audit(section,broker=False,archive=False):
    root=folder/"jcsmp" if archive else folder
    runs=csv_rows(section+".csv",root)
    summary=csv_rows(section+"-summary.csv",root)
    prefix="broker-" if broker else ""
    with gzip.open(root/(prefix+"samples.ndjson.gz"),"rt") as stream:
        raw=[json.loads(line) for line in stream]
    label=["case","engine"]+(["batch"] if broker else [])
    keys=["fork"]+label
    dimensions=[CASES,ENGINES]+[["1","32"]] if broker else [CASES,ENGINES]
    expected=set(product(*dimensions))
    assert {tuple(row[k] for k in label) for row in summary}==expected
    assert len(summary)==len(expected)
    assert len({tuple(row[k] for k in keys) for row in runs})==len(runs)
    forks=set(r["fork"] for r in runs)
    assert len(runs)==len(forks)*len(expected)
    if not broker:
        settings=json.loads((folder/"environment.json").read_text())["params"]
        assert len(forks)==settings["forks"]
    elif not archive:
        settings=json.loads((folder/"broker-environment.json").read_text())
        assert len(forks)==settings["forks"]
        assert settings["messages"][1]==4*settings["messages"][0]
        assert settings["prime"]==4096 and settings["warm"]==[256,128]
        for case,count in COUNTS.items():
            src,dst=zip(*(CASES[case](i) for i in range(count)))
            assert settings["corpus"][case]=={
                "json":digest((EXAMPLES/case/"plan.json").read_text()),
                "jsonl":digest("".join(wire(row)+"\n" for row in src)),
                "expected":digest("".join(wire(row)+"\n" for row in dst))}
        if folder.resolve()==(BASE/"results").resolve():
            assert settings["messages"]==[256,1024] and settings["forks"]==4
    else:
        assert len(forks)==4
    for row,obs in zip(runs,raw,strict=True):
        assert all(row[k]==str(obs[k]) for k in keys)
        assert obs["n"]==int(row["n" if broker else "messages"])
        assert obs["ns"]==int(row["ns"])>0
        assert round(1e9*obs["n"]/obs["ns"],2)==float(row["msg_s"])
        times=sorted(obs["times"])
        assert times[0]>0
        if broker:
            assert len(times)==obs["n"] and 2*obs["n"]==obs["acks"]==int(row["acks"])
            if not archive:
                assert obs["input_confirms"]==obs["n"]
                assert obs["n"]==settings["messages"][0 if obs["batch"]==1 else 1]
                total=sum(settings["warm"])+sum(settings["messages"])
                assert obs["worker_total"]==obs["worker_confirms"]==obs["input_acks"]==total
        else:
            assert obs["check"]>0 and obs["ns"]>=settings["ms"]*1000000
            assert len(times)==settings["samples"] and obs["warm"]==int(row["warm_messages"])
            assert round(obs["max_rss"]/1024**2,3)==float(row["peak_rss_mib"])
            assert str(obs["startup_ms"])==row["startup_ms"]
        for p in (50,95,99):
            latency=times[(len(times)*p+99)//100-1]
            val=round(latency/1e6,4) if broker else latency/1000
            assert val==float(row[f"p{p}_"+("ms" if broker else "us")])
    for s in summary:
        group=[r for r in runs if all(s[k]==r[k] for k in label)]
        assert {r["fork"] for r in group}==forks
        speeds=[float(r["msg_s"]) for r in group]
        assert float(s["low"])==min(speeds) and float(s["high"])==max(speeds)
        for k in s:
            if k in label or k in {"low","high"} or not s[k]: continue
            assert float(s[k])==round(statistics.median(float(r[k]) for r in group),4)
    label="archived JCSMP" if archive else section
    print(f"PASS · {len(raw)} {label} observations and {len(summary)} summary rows")
    if broker:
        print(f"PASS · {sum(r['n'] for r in raw):,} timed events and {sum(r['acks'] for r in raw):,} publish confirmations")

if __name__=="__main__":
    validate()
    assert (folder/"engine-summary.csv").exists() or (folder/"broker-summary.csv").exists()
    if (folder/"engine-summary.csv").exists(): audit("engine")
    if (folder/"broker-summary.csv").exists(): audit("broker",True)
    if (folder/"jcsmp").exists(): audit("broker",True,archive=True)
    if folder.resolve()==(BASE/"results").resolve() and (folder/"broker-summary.csv").exists():
        assert (folder/"jcsmp/broker-summary.csv").exists()
        make_data=runpy.run_path(str(BASE/"scripts/site.py"))["make_data"]
        assert (BASE/"docs/data.js").read_text()==make_data(folder)
        report=runpy.run_path(str(BASE/"scripts/report.py"))["report"]
        assert (BASE/"BENCHMARK.md").read_text()==report()
        print("PASS · public report and page match all summaries and examples")
