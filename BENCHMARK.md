# Native Solace C API benchmarks

[Interactive charts](https://noptus.github.io/solace-blood-micro-integrations/#benchmarks) · [Raw observations](results) · [Reproduction steps](README.md#run-locally)

## Reading the results

**The Blood worker runs without a JVM.** It compiles a mapping plan once, receives persistent Solace messages, transforms their envelopes in Blood and publishes to the generated topic. An independent C program publishes the inputs and receives the results. Neither process sends events through a child process pipe.

For orders in batches of 32, the native Blood worker delivered **669.6 events/s** with a **382.84 ms p99**. Solace Java with the same C transport delivered **658.9 events/s**. Blood with the earlier JCSMP harness recorded **1,052.3 events/s**. These are medians across four runs.

For these orders, the ranges overlapped. Blood delivered 624.9–776.6 events/s and Solace Java delivered 361.6–776.5 events/s. Blood’s median latency was **13.40 ms**. Its much higher p99 shows how long some events waited. With a single event in flight, Blood delivered **113.3 events/s** at **128.35 ms p99**.

The broker’s startup test measured 10.8 MB/s on the container’s /tmp overlay against a 20 MB/s recommendation. It also flagged the VM’s lack of an invariant timestamp counter. The probe used the host’s monotonic clock. We did not measure the broker’s message spool separately or isolate the source of the delays. These measurements cannot establish a general language ranking, a causal speedup from removing Java or maximum broker throughput.

## Broker results

The new matrix covers **81,920 timed events** and **163,840 publish confirmations**. That is two persistent publishes per event. Checks cover application message IDs, ordering, output topic, body, SDT user properties and native correlation ID. Counts exclude all warm-up events.

**One message at a time** · Median events per second. The next input waits until the previous result has been checked and acknowledged by the observer.

| Workload | Blood | Solace Java | Jackson | Rust |
| --- | ---: | ---: | ---: | ---: |
| Salesforce | 176.2 | 121.3 | 165.8 | 159.9 |
| Orders | 113.3 | 123.9 | 115.8 | 111.8 |
| Source | 184.7 | 138.2 | 122.4 | 244.1 |
| Target | 145.6 | 164.4 | 102.2 | 137.9 |

**Batches of 32** · Median events per second. The probe sends 32 events and collects all 32 before the next batch. Each MI runs one application thread and can start processing as inputs arrive.

| Workload | Blood | Solace Java | Jackson | Rust |
| --- | ---: | ---: | ---: | ---: |
| Salesforce | 1,354.5 | 954.2 | 1,211.9 | 1,582.6 |
| Orders | 669.6 | 658.9 | 656.8 | 963.1 |
| Source | 1,937.8 | 898.9 | 1,107.5 | 1,069.8 |
| Target | 1,530.8 | 934.9 | 1,631.5 | 1,356.2 |

### Throughput ranges and latency

Ranges give the lowest and highest rates observed in four runs. Latency spans the start of preparing an input to the moment the observer dequeues its result, including waiting behind other messages in the batch.

| Workload | Batch | Worker | Events/s range | p50 ms | p95 ms | p99 ms |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| Salesforce | 1 | Blood | 118.5–236.2 | 2.80 | 21.01 | 89.41 |
| Salesforce | 1 | Solace Java | 110.2–180.8 | 2.84 | 33.76 | 84.74 |
| Salesforce | 1 | Jackson | 119.7–291.3 | 2.51 | 28.83 | 60.12 |
| Salesforce | 1 | Rust | 89.8–194.2 | 2.93 | 28.13 | 69.58 |
| Salesforce | 32 | Blood | 1,210.3–1,381.8 | 6.90 | 88.20 | 120.99 |
| Salesforce | 32 | Solace Java | 679.3–1,139.8 | 11.22 | 90.06 | 171.75 |
| Salesforce | 32 | Jackson | 1,034.0–1,266.6 | 7.33 | 99.77 | 157.43 |
| Salesforce | 32 | Rust | 842.9–2,972.1 | 6.68 | 66.21 | 115.73 |
| Orders | 1 | Blood | 83.1–168.1 | 2.86 | 39.81 | 128.35 |
| Orders | 1 | Solace Java | 104.3–147.8 | 2.62 | 41.07 | 104.39 |
| Orders | 1 | Jackson | 86.5–139.8 | 2.93 | 43.54 | 124.63 |
| Orders | 1 | Rust | 80.0–140.9 | 2.92 | 47.01 | 105.36 |
| Orders | 32 | Blood | 624.9–776.6 | 13.40 | 116.05 | 382.84 |
| Orders | 32 | Solace Java | 361.6–776.5 | 14.46 | 125.30 | 464.63 |
| Orders | 32 | Jackson | 431.1–1,541.7 | 10.51 | 131.31 | 235.96 |
| Orders | 32 | Rust | 413.7–1,768.2 | 10.67 | 83.76 | 248.21 |
| Source | 1 | Blood | 102.9–216.1 | 2.58 | 23.86 | 70.40 |
| Source | 1 | Solace Java | 108.6–255.4 | 2.83 | 31.32 | 87.84 |
| Source | 1 | Jackson | 82.8–202.4 | 2.79 | 38.46 | 136.06 |
| Source | 1 | Rust | 91.4–290.8 | 2.48 | 10.57 | 42.89 |
| Source | 32 | Blood | 1,859.8–2,703.1 | 5.94 | 57.54 | 75.45 |
| Source | 32 | Solace Java | 587.8–1,147.0 | 9.92 | 61.84 | 214.29 |
| Source | 32 | Jackson | 708.6–2,409.1 | 7.25 | 63.21 | 246.44 |
| Source | 32 | Rust | 966.0–1,333.4 | 6.98 | 127.60 | 211.15 |
| Target | 1 | Blood | 100.8–206.4 | 2.88 | 25.33 | 102.27 |
| Target | 1 | Solace Java | 91.7–217.3 | 2.81 | 22.28 | 85.79 |
| Target | 1 | Jackson | 86.4–227.9 | 2.82 | 39.83 | 123.47 |
| Target | 1 | Rust | 97.6–278.2 | 2.77 | 28.50 | 105.65 |
| Target | 32 | Blood | 1,307.2–1,853.9 | 6.48 | 85.97 | 160.72 |
| Target | 32 | Solace Java | 493.9–1,327.3 | 9.15 | 127.57 | 243.45 |
| Target | 32 | Jackson | 1,037.6–2,367.2 | 6.74 | 58.57 | 87.62 |
| Target | 32 | Rust | 944.6–1,986.4 | 6.62 | 60.23 | 149.19 |

[All 128 windows](results/broker.csv) · [Medians](results/broker-summary.csv) · [Raw nanosecond samples](results/broker-samples.ndjson.gz) · [Build and corpus hashes](results/broker-environment.json)

### Blood across the two setups

The [earlier run](results/jcsmp) used one Java JCSMP 10.30.2 session for both queues and a line-oriented worker subprocess. The new run uses two independent sessions, a separate observer, a C codec and per-message broker confirmations before the MI acknowledges its input. The output timing boundary moved slightly and the VM was recreated. These changes prevent isolating the cost of the old bridge. Rates are events per second.

| Workload | Batch | Native median | Native range | Earlier median | Earlier range |
| --- | ---: | ---: | ---: | ---: | ---: |
| Salesforce | 1 | 176.2 | 118.5–236.2 | 161.7 | 146.3–265.9 |
| Salesforce | 32 | 1,354.5 | 1,210.3–1,381.8 | 1,297.7 | 541.2–1,904.1 |
| Orders | 1 | 113.3 | 83.1–168.1 | 225.3 | 208.2–256.9 |
| Orders | 32 | 669.6 | 624.9–776.6 | 1,052.3 | 676.4–1,539.0 |
| Source | 1 | 184.7 | 102.9–216.1 | 286.6 | 274.8–621.8 |
| Source | 32 | 1,937.8 | 1,859.8–2,703.1 | 1,056.0 | 684.8–4,753.9 |
| Target | 1 | 145.6 | 100.8–206.4 | 238.8 | 131.4–733.4 |
| Target | 32 | 1,530.8 | 1,307.2–1,853.9 | 934.0 | 634.1–4,616.1 |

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

The machine was an Apple M4 with 16 GiB RAM on macOS 27.3.1 arm64. The broker was PubSub+ Standard 10.26.0.9375 in a three-vCPU, 4 GiB Lima VM on an external volume. Workers ran on the host. Versions include Solace C API 10.0.0, json-c 0.19, Blood 0.0.28, Rust 1.101.0 and OpenJDK 25.0.2. The [SDK downloader](scripts/get_c_api.py) verifies the archive digest before local extraction.

## Transform results

The following earlier in-memory results are retained unchanged. These measurements exclude the broker, C transport, CSV adapter, SQLite and Salesforce requests. Each call parses a preloaded JSON string, evaluates the plan and serializes the result. Each process warms up for 2.5 seconds, times throughput for 1.5 seconds in groups of 64 and samples another 4,096 calls. Figures are medians over four fresh processes.

**Throughput** in messages per second.

| Workload | Blood | Solace Java | Jackson | Rust |
| --- | ---: | ---: | ---: | ---: |
| Salesforce | 1,148,069 | 46,269 | 557,111 | 252,894 |
| Orders | 348,165 | 24,536 | 166,246 | 93,712 |
| Source | 1,026,824 | 43,027 | 533,822 | 236,480 |
| Target | 1,069,045 | 48,122 | 539,928 | 245,876 |

**p99 time per transform** in microseconds.

| Workload | Blood | Solace Java | Jackson | Rust |
| --- | ---: | ---: | ---: | ---: |
| Salesforce | 1.12 | 27.23 | 2.35 | 5.12 |
| Orders | 7.08 | 66.79 | 14.73 | 24.17 |
| Source | 1.31 | 29.77 | 2.62 | 5.81 |
| Target | 1.33 | 26.54 | 2.73 | 5.79 |

**Peak resident memory** in MiB, including process startup and input loading.

| Workload | Blood | Solace Java | Jackson | Rust |
| --- | ---: | ---: | ---: | ---: |
| Salesforce | 2.60 | 209.02 | 124.18 | 2.47 |
| Orders | 4.88 | 157.72 | 123.01 | 3.41 |
| Source | 2.42 | 211.43 | 120.38 | 2.41 |
| Target | 2.67 | 207.44 | 121.68 | 2.45 |

Differences in serialization strategy, allocation and expression evaluation affect the ranking. The Solace Java measurement covers the published transform handler. The full connector lifecycle and any private deployment configuration are outside this comparison.

[Engine measurements](results/engine.csv) · [Summary](results/engine-summary.csv) · [Latency samples](results/samples.ndjson.gz) · [Environment](results/environment.json) · [Validation hashes](results/validation.csv)

Run `make audit` to verify the two broker datasets, original engine measurements, fixture digests, published report and chart data offline. Run `make web-test` to check the WebAssembly build against the full corpus.
