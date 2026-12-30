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

def csv_rows(name):
    with (folder/name).open(newline="") as stream:
        return list(csv.DictReader(stream))

def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()

def validate():
    records=csv_rows("validation.csv")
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

def audit(section,broker=False):
    runs=csv_rows(section+".csv")
    summary=csv_rows(section+"-summary.csv")
    prefix="broker-" if broker else ""
    with gzip.open(folder/(prefix+"samples.ndjson.gz"),"rt") as stream:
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
    settings=json.loads((folder/"environment.json").read_text())["params"]
    if not broker: assert len(forks)==settings["forks"]
    for row,obs in zip(runs,raw,strict=True):
        assert all(row[k]==str(obs[k]) for k in keys)
        assert obs["n"]==int(row["n" if broker else "messages"])
        assert obs["ns"]==int(row["ns"])>0
        assert round(1e9*obs["n"]/obs["ns"],2)==float(row["msg_s"])
        times=sorted(obs["times"])
        assert times[0]>0
        if broker:
            assert len(times)==obs["n"] and 2*obs["n"]==obs["acks"]==int(row["acks"])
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
    print(f"PASS · {len(raw)} {section} observations and {len(summary)} summary rows")
    if broker:
        print(f"PASS · {sum(r['n'] for r in raw):,} timed events and {sum(r['acks'] for r in raw):,} publish confirmations")

if __name__=="__main__":
    validate()
    audit("engine")
    if (folder/"broker-summary.csv").exists(): audit("broker",True)
    if folder.resolve()==(BASE/"results").resolve() and (folder/"broker-summary.csv").exists():
        make_data=runpy.run_path(str(BASE/"scripts/site.py"))["make_data"]
        assert (BASE/"docs/data.js").read_text()==make_data(folder)
        report=runpy.run_path(str(BASE/"scripts/report.py"))["report"]
        assert (BASE/"BENCHMARK.md").read_text()==report()
        print("PASS · public report and page match all summaries and examples")
