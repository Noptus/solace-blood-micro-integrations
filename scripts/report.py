"""Regenerate the public Markdown measurement tables, using only the archived observations."""
import csv
import json
from pathlib import Path
import sys
from corpus import CASES, BASE

LABELS={"salesforce":"Salesforce","order":"Orders","source":"Source","target":"Target"}
WORKERS={"blood":"Blood","solace":"Solace Java","jackson":"Jackson","rust":"Rust"}
D=Path(sys.argv[1]) if len(sys.argv)>1 else BASE/"results"

def read(name):
    with (D/(name+".csv")).open() as stream:
        return list(csv.DictReader(stream))

def table(rows,metric,fmt):
    text=["| Workload | Blood | Solace Java | Jackson | Rust |", "| --- | ---: | ---: | ---: | ---: |"]
    index={(r["case"],r["engine"]):r for r in rows}
    for case in CASES:
        values=[format(float(index[case,engine][metric]),fmt) for engine in WORKERS]
        text.append("| "+" | ".join([LABELS[case],*values])+" |")
    return "\n".join(text)

def report():
    engine=read("engine-summary")
    broker=read("broker-summary")
    single=[r for r in broker if r["batch"]=="1"]
    batch=[r for r in broker if r["batch"]=="32"]
    measured=read("broker")
    machine=json.loads((D/"environment.json").read_text())
    assert machine["params"]["forks"]==4 and len(measured)==128 and len(read("engine"))==64
    assert {int(r["n"]) for r in measured}=={256,1024}
    count=sum(int(r["n"]) for r in measured)
    acks=sum(int(r["acks"]) for r in measured)
    lines=[]
    for group in (single,batch):
        for r in sorted(group,key=lambda r: (list(CASES).index(r["case"]),list(WORKERS).index(r["engine"]))):
            lines.append(f'| {LABELS[r["case"]]} | {r["batch"]} | {WORKERS[r["engine"]]} | '
                f'{float(r["low"]):,.1f}–{float(r["high"]):,.1f} | {float(r["p50_ms"]):.2f} | {float(r["p99_ms"]):.2f} |')
    detail="\n".join(lines)
    def ratio(rows):
        v={r["engine"]:float(r["msg_s"]) for r in rows if r["case"]=="order"}
        return v["blood"]/v["solace"]
    return f"""# Benchmark notes

[Interactive charts](https://noptus.github.io/solace-blood-micro-integrations/#benchmarks) · [Raw observations](results) · [Reproduction steps](README.md#run-locally)

## Reading the results

The most demanding mapping takes an order with 1, 4, 12 or 32 lines and emits a summary, SKU list, headers and a destination. Blood reached **{ratio(engine):.2f}×** the released Solace Java handler’s transform-only throughput on this case. With the local broker, Blood’s rate relative to that worker was **{ratio(single):.2f}×** at one message in flight and **{ratio(batch):.2f}×** with batches of 32.

These ratios compare medians of four runs. Broker runs varied widely. The experiment supports investigating a faster mapping stage in CPU-bound flows. It cannot establish a dependable broker throughput gain or the cost of a real Salesforce call.

## Transform results

**Throughput** in messages per second, higher is better.

{table(engine,"msg_s",",.0f")}

**p99 time per transform** in microseconds, lower is better.

{table(engine,"p99_us",".2f")}

**Peak resident memory** in MiB, including startup, runtime and input loading.

{table(engine,"peak_rss_mib",".2f")}

The [engine summary](results/engine-summary.csv) also gives p50, p95, min and max rates and the order worker’s time to first correct response. That last value includes process startup, plan loading and a single stream round trip. Filesystem caches were uncontrolled.

## Broker results

**Batch of one.** Each input and output completes before the next input. Values are events per second.

{table(single,"msg_s",",.1f")}

**Batch of 32.** The harness sends 32 inputs, transforms them sequentially, then drains all 32 outputs. Each worker still processes one line at a time. Values are events per second.

{table(batch,"msg_s",",.1f")}

**Spread and latency.** Ranges give the lowest and highest rates observed in four runs. Latency includes waiting for other messages in the batch.

| Workload | Batch | Worker | Events/s range | p50 ms | p99 ms |
| --- | ---: | --- | ---: | ---: | ---: |
{detail}

There were **{count:,} timed events** and **{acks:,} publisher confirmations**, two per event. The adapter checks both the inbound and outbound deliveries. These totals exclude priming, warm-up and demonstrations.

## How to reproduce the comparison

### Same event contract

- Generate 1,024 envelopes per workload. The mean input lengths are 371, 1,284, 276 and 377 UTF-8 bytes for Salesforce, orders, source and target respectively, excluding the line terminator. All cases contain nested objects or arrays. The [fixture generator](scripts/corpus.py) computes expected events with separate Python logic.
- Compile the mapping once per process. Compare every serialized line from each worker with its expected UTF-8 bytes. The [validation CSV](results/validation.csv) contains the expected counts and SHA-256 digests of the input, rule set and observed output. The [web test](tests/web.cjs) separately checks the compiled Blood module.
- Time the normalized envelope from JSON input to serialized output. Source CSV grouping, Salesforce transport, target request construction and SQLite are outside these timing windows.

### Four implementations

| Worker | Execution path |
| --- | --- |
| [Blood](blood/main.blood) | Decode to `std.json.Value`, walk paths by reference and emit values with precomputed object punctuation. Native release build with `--opt=3` and `BLOOD_CPU=native`. |
| [Solace Java](java/Transform.java) | Load the published 3.3.0 processor’s transform platform 4.4.1. Decode the envelope with Jackson, pass headers and the payload map to `TransformMessageHandler` with generated SpEL, then extract mapped headers and its dynamic destination. |
| [Jackson](java/Transform.java) | Use the same JDK and Jackson 3.2.4 directly with compiled paths and ordered maps. This control helps distinguish mapping framework overhead from the cost of Java itself. |
| [Rust](rust/src/main.rs) | Decode ordered `serde_json::Value` objects, evaluate paths and construct the output tree. Release build with thin LTO, one codegen unit and native CPU tuning. |

These workers share semantics for the test domain. They use different allocation strategies and JSON implementations. A streaming Rust implementation, a specialized Java serializer or a different mapping plan could change the ordering. The Solace measurement exercises the released transform handler. It excludes the broader connector lifecycle and any private deployment configuration.

### Transform-only measurements

The [driver](scripts/bench.py) starts four fresh processes per worker and workload, rotates workload order and balances each worker’s position. Each process preloads the corpus and cycles through it on one application thread. Warm up for 2.5 seconds, then measure for 1.5 seconds with the clock checked after each group of 64. Each loop consumes a length and midpoint character or byte from every output. The throughput numerator is the actual number completed.

Collect another 4,096 individually timed calls after the throughput window. Use nearest-rank p50, p95 and p99 inside each process and the median of those values across processes. Short calls include clock overhead. RSS comes from macOS `/usr/bin/time -l`. Java workers use `-Xms64m -Xmx512m`. See [all forks](results/engine.csv) and [raw nanosecond samples](results/samples.ndjson.gz).

### Broker measurements

The [adapter](java/BrokerLoop.java) connects via JCSMP 10.30.2 to a local PubSub+ Standard 10.26.0.9375 container. The three-vCPU, 4 GiB Lima 2.3.0 VM uses a disk image on an external volume. The worker runs on the macOS host. Treat the observed tails as properties of this particular setup.

1. Prime the worker over pipes with 4,096 verified envelopes, then warm the broker path with 256 events at batch 32 and 128 singles.
2. Start each message’s timer before preparing its persistent text message. Publish to a temporary input queue. Carry the original headers as SDT user properties and set the native correlation ID when present.
3. Receive, reconstruct and validate the event. Call the worker over stdin/stdout, parse the result and publish persistently to its computed topic. A second temporary queue subscribes to `mi/>`.
4. Stop the message timer on receipt after checking type and application message ID. Check the mapped topic, properties, correlation ID and JSON body, then acknowledge both deliveries. Throughput includes these checks and acknowledgement calls. Wait for publisher confirmations outside the timed interval.
5. For each of four fresh worker/adapter pairs, time 256 single events followed by 1,024 batched events. The single-message window uses the first 256 fixtures. Four runs × four workers × four cases × two modes give 128 timing windows.

The shared adapter, process pipes and two broker hops are part of this test. No attempt was made to saturate the broker. See the [64 pairs of measurements](results/broker.csv), [summary](results/broker-summary.csv) and [raw latency samples](results/broker-samples.ndjson.gz).

### Machine and provenance

Apple M4, 16 GiB RAM, macOS {machine["macos"]} on arm64. Blood 0.0.28, Rust 1.101.0, OpenJDK 25.0.2 and Python {machine["python"]}. [Environment metadata](results/environment.json) includes compiler builds, process flags and binary hashes. The [processor loader](scripts/get_processor.py) verifies the pinned public image manifest and library layers. The [broker helper](scripts/local-broker.sh) pins a separate broker image by digest.

Run `make audit` from the repository root to verify the results offline. The audit recomputes rates and percentile statistics from the archived samples and checks the public page data. All measurements are from the native and JVM workers. The browser build is provided for interactive correctness demonstrations.
"""

if __name__=="__main__":
    print(report(),end="")
