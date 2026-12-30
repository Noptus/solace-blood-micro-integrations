"""Exercise file ingestion and delivery with synthetic data. Offline by default, optionally via a loopback broker."""
import argparse
import csv
import json
from itertools import groupby
import sqlite3
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import quote

from corpus import EXAMPLES, CASES, BASE, wire

def sensor_events(path):
    """The source file groups adjacent readings belonging to the same observation."""
    with path.open(newline="") as stream:
        for trace, group in groupby(csv.DictReader(stream), lambda row: row["trace"]):
            batch=list(group)
            first=batch[0]
            if any(row[key]!=first[key] for row in batch for key in ["device","timestamp","site","tags"]):
                raise ValueError(f"Inconsistent readings for {trace}")
            yield dict(headers=dict(site=first["site"],traceId=trace,file=path.name),
                payload=dict(device=dict(id=first["device"],tags=first["tags"].split("|")),
                    timestamp=int(first["timestamp"]),measurements=[
                        dict(kind=r["kind"],value=int(r["value"]),unit=r["unit"]) for r in batch]))

def read(case,name):
    return [json.loads(row) for row in (EXAMPLES/case/(name+".jsonl")).read_text().splitlines()]

def blood(case,events):
    data="".join(wire(msg)+"\n" for msg in events)
    reply=subprocess.run([BASE/"work/bin/transform",EXAMPLES/case/"plan.json"],
        input=data,text=True,capture_output=True,check=True)
    return [json.loads(line) for line in reply.stdout.splitlines()]

def via_broker(case,events):
    """Use the benchmark adapter without timing. Keep actual delivered messages for downstream MIs."""
    with tempfile.TemporaryDirectory(dir=BASE/"work") as tmp:
        path=Path(tmp)/"input.jsonl"
        path.write_text("".join(wire(msg)+"\n" for msg in events))
        folder=EXAMPLES/case
        reply=subprocess.run(["java","-Xmx256m","BrokerLoop$Demo",path,folder/"output.jsonl",folder/"plan.json"],
            text=True,stdout=subprocess.PIPE,timeout=60,check=True)
    return [json.loads(row[10:]) for row in reply.stdout.splitlines() if row.startswith("DELIVERED ")]

def request(event):
    """Path relative to a versioned Salesforce REST API root. The custom object is fictional."""
    key=quote(event["headers"]["externalId"],safe="")
    return dict(method="PATCH",path=f"/sobjects/Order_Summary__c/Order_Id__c/{key}",body=event["payload"])

def store(db,event):
    """A single transaction records the delivery and upserts the simulated CRM row."""
    h=event["headers"]
    with db:
        inserted=db.execute("INSERT OR IGNORE INTO seen VALUES (?,?)",
            (h["tenant"],h["idempotencyKey"])).rowcount
        if not inserted:
            return False
        db.execute("""INSERT INTO orders VALUES (?,?,?)
            ON CONFLICT(tenant,external) DO UPDATE SET body=excluded.body""",
            (h["tenant"],h["externalId"],wire(request(event)["body"])))
    return True

def demo(quiet=False,broker=False):
    for case in CASES:
        if case=="target":
            # Use this run's actual order output.
            inputs=[dict(headers=m["headers"],payload=m["payload"]) for m in orders]
        elif case=="source":
            inputs=list(sensor_events(EXAMPLES/"source"/"sensors.csv"))
        else:
            inputs=read(case,"input")
        if inputs!=read(case,"input"):
            raise ValueError(f"Source mismatch in {case}")
        output=via_broker(case,inputs) if broker else blood(case,inputs)
        if output!=read(case,"output"):
            raise ValueError(f"Unexpected result in {case}")
        if case=="order":
            orders=output
        if not quiet:
            print(f"\n{case.upper()}   {len(output)} events   {output[0]['topic']}")
            print(json.dumps(output[0],ensure_ascii=False,indent=2))
    db=sqlite3.connect(":memory:")
    db.executescript("""
        CREATE TABLE seen(tenant TEXT,event TEXT,PRIMARY KEY(tenant,event));
        CREATE TABLE orders(tenant TEXT,external TEXT,body TEXT,PRIMARY KEY(tenant,external));
    """)
    writes=sum(store(db,m) for m in output)
    duplicates=sum(not store(db,m) for m in output)
    # A new event for an existing external ID should update the same record.
    revision=json.loads(wire(output[0]))
    revision["headers"]["idempotencyKey"]+="-rev2"
    revision["payload"]["Unit_Count__c"]+=1
    updated=store(db,revision)
    rows=db.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    h=revision["headers"]
    saved=db.execute("SELECT body FROM orders WHERE tenant=? AND external=?",
        (h["tenant"],h["externalId"])).fetchone()[0]
    db.close()
    if not (writes==duplicates==rows==len(output) and updated and json.loads(saved)==revision["payload"]):
        raise ValueError("Idempotent upsert check failed")
    if not quiet:
        print("\nSalesforce request preview (offline)")
        print(json.dumps(request(output[0]),indent=2,ensure_ascii=False))
    print(f"PASS · {writes} inserts · {duplicates} replays ignored · 1 revision · {rows} SQLite rows")

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--quiet",action="store_true")
    parser.add_argument("--broker",action="store_true",help="Deliver over the local broker and consume the mapped topics")
    args=parser.parse_args()
    demo(args.quiet,args.broker)
