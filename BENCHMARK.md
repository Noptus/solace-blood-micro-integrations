# Benchmark notes

[Interactive charts](https://noptus.github.io/solace-blood-micro-integrations/#benchmarks) · [Raw observations](results) · [Reproduction steps](README.md#run-locally)

## Reading the results

The most demanding mapping takes an order with 1, 4, 12 or 32 lines and emits a summary, SKU list, headers and a destination. Blood reached **14.19×** the released Solace Java handler’s transform-only throughput on this case. With the local broker, Blood’s rate relative to that worker was **1.36×** at one message in flight and **1.46×** with batches of 32.

These ratios compare medians of four runs. Broker runs varied widely. The experiment supports investigating a faster mapping stage in CPU-bound flows. It cannot establish a dependable broker throughput gain or the cost of a real Salesforce call.

## Transform results

**Throughput** in messages per second, higher is better.

| Workload | Blood | Solace Java | Jackson | Rust |
| --- | ---: | ---: | ---: | ---: |
| Salesforce | 1,148,069 | 46,269 | 557,111 | 252,894 |
| Orders | 348,165 | 24,536 | 166,246 | 93,712 |
| Source | 1,026,824 | 43,027 | 533,822 | 236,480 |
| Target | 1,069,045 | 48,122 | 539,928 | 245,876 |

**p99 time per transform** in microseconds, lower is better.

| Workload | Blood | Solace Java | Jackson | Rust |
| --- | ---: | ---: | ---: | ---: |
| Salesforce | 1.12 | 27.23 | 2.35 | 5.12 |
| Orders | 7.08 | 66.79 | 14.73 | 24.17 |
| Source | 1.31 | 29.77 | 2.62 | 5.81 |
| Target | 1.33 | 26.54 | 2.73 | 5.79 |

**Peak resident memory** in MiB, including startup, runtime and input loading.

| Workload | Blood | Solace Java | Jackson | Rust |
| --- | ---: | ---: | ---: | ---: |
| Salesforce | 2.60 | 209.02 | 124.18 | 2.47 |
| Orders | 4.88 | 157.72 | 123.01 | 3.41 |
| Source | 2.42 | 211.43 | 120.38 | 2.41 |
| Target | 2.67 | 207.44 | 121.68 | 2.45 |

The [engine summary](results/engine-summary.csv) also gives p50, p95, min and max rates and the order worker’s time to first correct response. That last value includes process startup, plan loading and a single stream round trip. Filesystem caches were uncontrolled.

## Broker results

**Batch of one.** Each input and output completes before the next input. Values are events per second.

| Workload | Blood | Solace Java | Jackson | Rust |
| --- | ---: | ---: | ---: | ---: |
| Salesforce | 161.7 | 125.0 | 245.5 | 145.5 |
| Orders | 225.3 | 165.3 | 167.8 | 212.5 |
| Source | 286.6 | 150.4 | 207.4 | 254.7 |
| Target | 238.8 | 137.3 | 205.1 | 247.4 |

**Batch of 32.** The harness sends 32 inputs, transforms them sequentially, then drains all 32 outputs. Each worker still processes one line at a time. Values are events per second.

| Workload | Blood | Solace Java | Jackson | Rust |
| --- | ---: | ---: | ---: | ---: |
| Salesforce | 1,297.7 | 881.3 | 852.1 | 863.9 |
| Orders | 1,052.3 | 719.5 | 821.1 | 948.0 |
| Source | 1,056.0 | 1,034.2 | 1,301.4 | 857.2 |
| Target | 934.0 | 883.1 | 998.1 | 1,163.6 |

**Spread and latency.** Ranges give the lowest and highest rates observed in four runs. Latency includes waiting for other messages in the batch.

| Workload | Batch | Worker | Events/s range | p50 ms | p99 ms |
| --- | ---: | --- | ---: | ---: | ---: |
| Salesforce | 1 | Blood | 146.3–265.9 | 2.58 | 62.63 |
| Salesforce | 1 | Solace Java | 117.3–213.1 | 2.86 | 75.32 |
| Salesforce | 1 | Jackson | 165.4–289.1 | 2.50 | 39.07 |
| Salesforce | 1 | Rust | 73.4–257.0 | 2.80 | 54.56 |
| Orders | 1 | Blood | 208.2–256.9 | 2.59 | 43.23 |
| Orders | 1 | Solace Java | 135.6–236.7 | 2.73 | 54.76 |
| Orders | 1 | Jackson | 136.4–226.6 | 2.66 | 55.79 |
| Orders | 1 | Rust | 153.7–239.9 | 2.62 | 42.33 |
| Source | 1 | Blood | 274.8–621.8 | 2.44 | 31.61 |
| Source | 1 | Solace Java | 124.0–226.5 | 2.66 | 81.93 |
| Source | 1 | Jackson | 127.2–321.0 | 2.58 | 49.03 |
| Source | 1 | Rust | 83.9–469.6 | 2.50 | 41.45 |
| Target | 1 | Blood | 131.4–733.4 | 2.54 | 37.50 |
| Target | 1 | Solace Java | 76.5–707.9 | 2.93 | 53.52 |
| Target | 1 | Jackson | 108.0–643.0 | 2.57 | 58.07 |
| Target | 1 | Rust | 146.2–645.1 | 2.48 | 32.97 |
| Salesforce | 32 | Blood | 541.2–1,904.1 | 9.90 | 75.18 |
| Salesforce | 32 | Solace Java | 812.6–1,524.8 | 13.14 | 95.68 |
| Salesforce | 32 | Jackson | 597.6–1,401.8 | 11.02 | 172.66 |
| Salesforce | 32 | Rust | 432.9–1,095.7 | 11.38 | 152.85 |
| Orders | 32 | Blood | 676.4–1,539.0 | 11.45 | 165.72 |
| Orders | 32 | Solace Java | 271.5–1,108.8 | 16.32 | 214.45 |
| Orders | 32 | Jackson | 637.0–1,035.0 | 12.81 | 207.36 |
| Orders | 32 | Rust | 803.7–1,633.6 | 11.87 | 183.15 |
| Source | 32 | Blood | 684.8–4,753.9 | 10.18 | 116.27 |
| Source | 32 | Solace Java | 422.9–1,576.9 | 17.49 | 77.12 |
| Source | 32 | Jackson | 707.3–1,400.7 | 11.32 | 75.90 |
| Source | 32 | Rust | 464.3–3,061.3 | 10.72 | 180.03 |
| Target | 32 | Blood | 634.1–4,616.1 | 12.10 | 110.24 |
| Target | 32 | Solace Java | 370.0–2,796.6 | 12.86 | 195.33 |
| Target | 32 | Jackson | 579.7–4,073.3 | 11.36 | 212.10 |
| Target | 32 | Rust | 1,057.4–2,230.1 | 10.71 | 86.49 |

There were **81,920 timed events** and **163,840 publisher confirmations**, two per event. The adapter checks both the inbound and outbound deliveries. These totals exclude priming, warm-up and demonstrations.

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

Apple M4, 16 GiB RAM, macOS 27.3.1 on arm64. Blood 0.0.28, Rust 1.101.0, OpenJDK 25.0.2 and Python 3.14.4. [Environment metadata](results/environment.json) includes compiler builds, process flags and binary hashes. The [processor loader](scripts/get_processor.py) verifies the pinned public image manifest and library layers. The [broker helper](scripts/local-broker.sh) pins a separate broker image by digest.

Run `make audit` from the repository root to verify the results offline. The audit recomputes rates and percentile statistics from the archived samples and checks the public page data. All measurements are from the native and JVM workers. The browser build is provided for interactive correctness demonstrations.
