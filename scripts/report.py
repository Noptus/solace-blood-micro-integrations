"""Regenerate the public Markdown measurement tables, using only archived observations."""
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
    current=read("broker-summary")
    historical=read("jcsmp/broker-summary")
    measured=read("broker")
    machine=json.loads((D/"broker-environment.json").read_text())
    assert machine["forks"]==4 and len(measured)==128 and len(read("engine"))==64
    assert {int(r["n"]) for r in measured}=={256,1024}
    count=sum(int(r["n"]) for r in measured)
    acks=sum(int(r["acks"]) for r in measured)
    single=[r for r in current if r["batch"]=="1"]
    batch=[r for r in current if r["batch"]=="32"]
    idx=lambda rows:{(r["case"],r["engine"],r["batch"]):r for r in rows}
    now,old=idx(current),idx(historical)
    def rate(r):
        return f'{float(r["msg_s"]):,.1f}'
    def spread(r):
        return f'{float(r["low"]):,.1f}–{float(r["high"]):,.1f}'
    details=[]
    paired=[]
    for case in CASES:
        for size in ["1","32"]:
            for key,worker in WORKERS.items():
                r=now[case,key,size]
                details.append(f'| {LABELS[case]} | {size} | {worker} | {spread(r)} | '
                               f'{float(r["p50_ms"]):.2f} | {float(r["p95_ms"]):.2f} | {float(r["p99_ms"]):.2f} |')
            n,b=now[case,"blood",size],old[case,"blood",size]
            paired.append(f'| {LABELS[case]} | {size} | {rate(n)} | {spread(n)} | {rate(b)} | {spread(b)} |')
    detail="\n".join(details)
    history="\n".join(paired)
    blood=now["order","blood","32"]
    java=now["order","solace","32"]
    prior=old["order","blood","32"]
    return f"""# Native Solace C API benchmarks

[Interactive charts](https://noptus.github.io/solace-blood-micro-integrations/#benchmarks) · [Raw observations](results) · [Reproduction steps](README.md#run-locally)

## Reading the results

**The Blood worker runs without a JVM.** It compiles a mapping plan once, receives persistent Solace messages, transforms their envelopes in Blood and publishes to the generated topic. An independent C program publishes the inputs and receives the results. Neither process sends events through a child process pipe.

For orders in batches of 32, the native Blood worker delivered **{rate(blood)} events/s** with a **{float(blood["p99_ms"]):.2f} ms p99**. Solace Java with the same C transport delivered **{rate(java)} events/s**. Blood with the earlier JCSMP harness recorded **{rate(prior)} events/s**. These are medians across four runs.

For these orders, the ranges overlapped. Blood delivered {spread(blood)} events/s and Solace Java delivered {spread(java)} events/s. Blood’s median latency was **{float(blood["p50_ms"]):.2f} ms**. Its much higher p99 shows how long some events waited. With a single event in flight, Blood delivered **{rate(now["order","blood","1"])} events/s** at **{float(now["order","blood","1"]["p99_ms"]):.2f} ms p99**.

The broker’s startup test measured 10.8 MB/s on the container’s /tmp overlay against a 20 MB/s recommendation. It also flagged the VM’s lack of an invariant timestamp counter. The probe used the host’s monotonic clock. We did not measure the broker’s message spool separately or isolate the source of the delays. These measurements cannot establish a general language ranking, a causal speedup from removing Java or maximum broker throughput.

## Broker results

The new matrix covers **{count:,} timed events** and **{acks:,} publish confirmations**. That is two persistent publishes per event. Checks cover application message IDs, ordering, output topic, body, SDT user properties and native correlation ID. Counts exclude all warm-up events.

**One message at a time** · Median events per second. The next input waits until the previous result has been checked and acknowledged by the observer.

{table(single,"msg_s",",.1f")}

**Batches of 32** · Median events per second. The probe sends 32 events and collects all 32 before the next batch. Each MI runs one application thread and can start processing as inputs arrive.

{table(batch,"msg_s",",.1f")}

### Throughput ranges and latency

Ranges give the lowest and highest rates observed in four runs. Latency spans the start of preparing an input to the moment the observer dequeues its result, including waiting behind other messages in the batch.

| Workload | Batch | Worker | Events/s range | p50 ms | p95 ms | p99 ms |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
{detail}

[All 128 windows](results/broker.csv) · [Medians](results/broker-summary.csv) · [Raw nanosecond samples](results/broker-samples.ndjson.gz) · [Build and corpus hashes](results/broker-environment.json)

### Blood across the two setups

The [earlier run](results/jcsmp) used one Java JCSMP 10.30.2 session for both queues and a line-oriented worker subprocess. The new run uses two independent sessions, a separate observer, a C codec and per-message broker confirmations before the MI acknowledges its input. The output timing boundary moved slightly and the VM was recreated. These changes prevent isolating the cost of the old bridge. Rates are events per second.

| Workload | Batch | Native median | Native range | Earlier median | Earlier range |
| --- | ---: | ---: | ---: | ---: | ---: |
{history}

Blood’s batched medians were higher in the new run for Salesforce, source and target. The order median was lower. All four batched ranges overlapped with the earlier ranges. With single events, only the Salesforce median was higher in the new run.

The [old integration harness](https://github.com/Noptus/solace-blood-micro-integrations/blob/05166c263543cbf1273c75a01cfcaac686734dcd/java/BrokerLoop.java) remains in Git history. Reproduction commands on the main branch use the new transport.

## What runs in each process

| Worker | Transform | Transport binding |
| --- | --- | --- |
| [Blood](native/worker.blood) | Walk the JSON tree and emit values with precomputed object punctuation. | Blood `extern service` calls the C transport in process. |
| [Solace Java](java/Transform.java) | Processor 3.3.0, transform platform 4.4.1, generated SpEL and `TransformMessageHandler`. | [JDK 25 foreign functions](java/NativeWorker.java) in the Java worker. |
| [Java with Jackson](java/Transform.java) | Jackson 3.2.4, compiled paths and ordered maps, without the transform platform. | The same JDK foreign functions. |
| [Rust](rust/src/main.rs) | Ordered `serde_json::Value` objects and compiled paths. | [Rust C FFI](rust/src/broker.rs) in the Rust worker. |

[bus.c](native/bus.c) links the Solace C SDK and json-c. It reconstructs a JSON envelope from the text message and string user properties, then decodes the mapped result for publishing. It validates the destination, sets native correlation metadata when present and preserves the application message ID. The SDK context thread places messages and publisher callbacks into bounded queues. The application thread handles mapping and drains acknowledgements. Each publish has a separate correlation ticket that identifies its input.

## Measurement protocol

1. Generate 1,024 envelopes per case from [synthetic data](scripts/corpus.py). Mean input sizes for Salesforce, orders, source and target are 371, 1,284, 276 and 377 UTF-8 bytes, excluding the line terminator. The independent Python reference supplies the expected result for each event.
2. Start a fresh MI process for each worker, case and trial. Load its plan and prime it with 4,096 local transformations. Bind a temporary queue to `bench/in/<case>`. Start the [C probe](native/probe.c) with a second session and a separate temporary queue subscribed to `mi/>`. The MI gets no expected-output file.
3. Warm the complete path with 256 events at batch 32 and 128 singles. Then measure 256 single events followed by 1,024 events in batches of 32. The single-message window uses the first 256 fixtures. Worker order is balanced over four trials.
4. Start a per-event timer immediately before creating its persistent input. Deliver the mapped output on its dynamic topic. The MI acknowledges the input only after receiving the broker’s per-message output confirmation. The observer stops its latency timer upon taking the output from its SDK callback queue, then checks the result and acknowledges the output. The throughput window includes these checks and acknowledgement calls. Final confirmation drains and process startup are outside the timed interval.
5. Reject missing deliveries, incorrect fields, incomplete confirmations and out-of-order results. Require 1,664 publishes, confirmations and input acknowledgements per MI process, including warm-up. Measure the input publisher acknowledgements per window and reconcile the worker’s cumulative counts. Summarize throughput and nearest-rank p50, p95 and p99 separately for each run, then take the median across runs.

The machine was an Apple M4 with 16 GiB RAM on macOS {machine["macos"]} arm64. The broker was PubSub+ Standard 10.26.0.9375 in a three-vCPU, 4 GiB Lima VM on an external volume. Workers ran on the host. Versions include {machine["sdk"]}, json-c {machine["json_c"]}, Blood 0.0.28, Rust 1.101.0 and OpenJDK 25.0.2. The [SDK downloader](scripts/get_c_api.py) verifies the archive digest before local extraction.

## Transform results

The following earlier in-memory results are retained unchanged. These measurements exclude the broker, C transport, CSV adapter, SQLite and Salesforce requests. Each call parses a preloaded JSON string, evaluates the plan and serializes the result. Each process warms up for 2.5 seconds, times throughput for 1.5 seconds in groups of 64 and samples another 4,096 calls. Figures are medians over four fresh processes.

**Throughput** in messages per second.

{table(engine,"msg_s",",.0f")}

**p99 time per transform** in microseconds.

{table(engine,"p99_us",".2f")}

**Peak resident memory** in MiB, including process startup and input loading.

{table(engine,"peak_rss_mib",".2f")}

Differences in serialization strategy, allocation and expression evaluation affect the ranking. The Solace Java measurement covers the published transform handler. The full connector lifecycle and any private deployment configuration are outside this comparison.

[Engine measurements](results/engine.csv) · [Summary](results/engine-summary.csv) · [Latency samples](results/samples.ndjson.gz) · [Environment](results/environment.json) · [Validation hashes](results/validation.csv)

Run `make audit` to verify the two broker datasets, original engine measurements, fixture digests, published report and chart data offline. Run `make web-test` to check the WebAssembly build against the full corpus.
"""

if __name__=="__main__":
    print(report(),end="")
