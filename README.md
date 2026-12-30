# Solace micro-integrations in Blood

[**Run the playground**](https://noptus.github.io/solace-blood-micro-integrations/) · [Compare the workers](https://noptus.github.io/solace-blood-micro-integrations/#benchmarks) · [Read the measurements](BENCHMARK.md) · [Open the Blood code](blood/main.blood)

The [native Blood worker](native/worker.blood) uses the [Solace C API](https://docs.solace.com/API-Developer-Online-Ref-Documentation/c/index.html) to receive persistent events and publish transformed messages without a JVM. The examples exercise nested JSON, arrays, header mapping and dynamic topic generation. We compare Blood with the Solace Java transform processor, Jackson and Rust on the same local broker.

In the browser, choose **Transformation MI**, change a line quantity and select **Run Blood**. Send the resulting order through **Target MI** to see how the updated value reaches a Salesforce-style request. The page runs the actual Blood mapping in WebAssembly. Events stay in the browser.

**Presenting offline?** [Download the standalone playground](https://github.com/Noptus/solace-blood-micro-integrations/raw/refs/heads/main/downloads/Solace-Blood-Micro-Integrations.zip), unzip it and open the HTML file in a modern browser. All four mappings, the WebAssembly runtime and the benchmark charts are included. Run `make offline` to rebuild the archive with Python.

## Four runnable examples

| Micro-integration | What it does | Try it |
| --- | --- | --- |
| [Salesforce MI](examples/salesforce) | Reads a synthetic, decoded Account change. Preserves grouped record IDs, maps the replay ID into headers and routes by tenant, entity and operation. | [Change an account event](https://noptus.github.io/solace-blood-micro-integrations/?mi=salesforce#lab) |
| [Transformation MI](examples/order) | Reduces 1–32 order lines to total units, projects SKUs and preserves typed buyer data. Routes by tenant, ship-to country and order ID. | [Edit an order](https://noptus.github.io/solace-blood-micro-integrations/?mi=order#lab) |
| [Source MI](examples/source) | Groups adjacent [CSV readings](examples/source/sensors.csv) for a device, then maps the first channel, all readings and tags to a telemetry event. | [Inspect a sample](https://noptus.github.io/solace-blood-micro-integrations/?mi=source#lab) |
| [Target MI](examples/target) | Maps the preceding order output to custom CRM fields, an external ID and an idempotency key. A local adapter previews a PATCH and tests upserts in SQLite. | [Preview an upsert](https://noptus.github.io/solace-blood-micro-integrations/?mi=target#lab) |

The two connected stages use an actual mapped event. For the first fixture, four lines with quantities 1, 2, 3 and 4 yield ten units.

```text
Order SO-100001
  → Blood order transform
  → mi/orders/north/CA/SO-100001
  → Blood target transform
  → mi/upsert/north/Order_Summary__c/SO-100001
  → PATCH /sobjects/Order_Summary__c/Order_Id__c/SO-100001
  → SQLite simulation, Unit_Count__c = 10
```

Salesforce data is synthetic. The example starts after CDC decoding, uses an illustrative custom object and makes no live Salesforce requests. Its PATCH path is relative to the versioned REST API root. See the [Salesforce change event structure](https://developer.salesforce.com/docs/platform/change-data-capture/guide/cdc-message-structure.html) and [external ID upsert reference](https://developer.salesforce.com/docs/platform/api-rest/guide/resources-sobject-upsert-patch.html).

## Native broker path

[Blood MI entry point](native/worker.blood) · [C transport](native/bus.c) · [Independent test client](native/probe.c) · [Benchmark report](BENCHMARK.md)

The Blood binary runs a bounded receive, map and publish loop. It links to a local C library built against **Solace C API 10.0.0**. Blood compiles the plan once, performs the mapping in its own process and sets the outbound topic and header values. The C library moves the values between the JSON envelope and Solace message fields. The native Blood demo requires no Java installation.

```text
Producer & observer process                   Native Blood process
  publish to bench/in/order ──→ Solace ──→ temporary input queue
                                             ↓
                                       Blood apply(plan, event)
                                             ↓
  queue subscribed to mi/> ←── Solace ←── publish mapped event
                                             ↓
                                       confirm publish, ack input
```

Both hops use persistent text messages. The worker keeps each input unacknowledged until the broker confirms its corresponding output publication. The two queues are temporary. A process or session failure can lose undelivered data. The demo has no durable recovery or exactly-once guarantee.

## End-to-end results

Median **events per second** through the local broker in batches of 32. Four fresh processes per worker and workload, 1,024 timed messages per run.

| Workload | Blood | Solace Java | Jackson | Rust |
| --- | ---: | ---: | ---: | ---: |
| Salesforce | 1,354.5 | 954.2 | 1,211.9 | 1,582.6 |
| Orders | 669.6 | 658.9 | 656.8 | 963.1 |
| Source | 1,937.8 | 898.9 | 1,107.5 | 1,069.8 |
| Target | 1,530.8 | 934.9 | 1,631.5 | 1,356.2 |

For orders, native Blood recorded **669.6 events/s** in batches of 32 and **113.3 events/s** one at a time. The earlier Java-bridge figure for batches of 32 was **1,052.3 events/s**. The session layout, timing boundary and VM run changed too. The VM reported storage writes below its recommendation, and rates varied widely. Interpret this as a comparison of complete setups.

The independent client checked **81,920 timed events** and the harness reconciled **163,840 publish confirmations**. See [single-message results, p99 latency and observed ranges](BENCHMARK.md#broker-results), [raw samples](results) and the [earlier JCSMP measurements](results/jcsmp).

## Run locally

The automated build targets Apple Silicon macOS. Install Xcode Command Line Tools, Python 3.11+, pkgconf, json-c and Lima. The optional helper runs an isolated broker in a three-vCPU, 4 GiB Linux VM. Use a short checkout path for Lima’s Unix sockets. A fresh setup needs internet access to download the SDK, compiler and VM images.

```sh
git clone https://github.com/Noptus/solace-blood-micro-integrations.git
cd solace-blood-micro-integrations
# With Homebrew, install any missing dependencies
brew install pkgconf json-c lima
make native
make broker-up
make native-check
make broker-showcase
make broker-down
```

`make native` builds `work/native/blood-mi`, `work/native/lib/libmibus.dylib` and `work/native/mi-probe`. [The SDK installer](scripts/get_c_api.py) verifies the SHA-256 of the [Solace C API download for macOS](https://products.solace.com/download/C_API_OSX). If the public download has advanced, supply the pinned archive as described by the installer. SDK files and linked binaries remain local under `work/`.

The [broker showcase](scripts/showcase.py) replays each case, consumes the delivered order and uses its headers and payload as the target’s input. The simulated target inserts four rows, ignores four replays and applies one revision. The SQLite write and the broker acknowledgement are separate operations.

### Try a single route

Start the local broker with `make broker-up`. The MI accepts `PLAN INPUT_TOPIC PORT MESSAGE_COUNT`. Run the first command in one terminal and wait for `READY`. In a second terminal at the same checkout, run the probe. It checks every delivery against the expected JSONL and prints the actual results.

```sh
work/native/blood-mi examples/order/plan.json bench/in/order 56551 4
```

```sh
work/native/mi-probe bench/in/order 56551 examples/order/input.jsonl examples/order/output.jsonl demo
```

The worker prints `CLOSED 4 4 4` for four publishes, four broker confirmations and four input acknowledgements. Stop the broker with `make broker-down`.

This PoC targets the local default VPN at `127.0.0.1:56551`. Use the supplied fixtures or compatible persistent SDT text messages with an application message ID, string user properties, and a matching native correlation ID when a correlationId header is present. The JSON body must be an object. Envelopes must be smaller than 128 KiB and the property map must fit 8 KiB. Routes use ASCII letters, digits, hyphens and underscores within levels. Empty levels are rejected. The worker exits on errors or a 30-second wait without progress. Run one exercise at a time because the observer subscribes to `mi/>`.

### Reproduce the four-worker comparison

The comparison also requires JDK 25. Set `JAVA_HOME` if the JDK is outside `/opt/homebrew/opt/openjdk`. The full bootstrap adds Rust 1.101.0 and the unmodified published Solace Java processor libraries. Rust calls the same C library through its FFI. Both Java controls use the JDK foreign function API in their own JVMs. The observer remains a separate native process in every run.

```sh
make bootstrap
make build
make test
make broker-up
make broker-check
make broker
make broker-down
make audit-rerun
```

New observations go under `work/rerun/`. The optional `make bench` command reruns the separate in-memory matrix. The [original transform-only measurements](BENCHMARK.md#transform-results) remain unchanged. The new results cover broker delivery.

**Offline checks** · `make audit` needs Python alone. It verifies corpus digests, rates, latencies, confirmations, medians, report tables and chart data. `make web-test` also needs Node.js 22+ and checks 4,096 WebAssembly outputs against independent references. Use `make serve` to open the [local page](http://127.0.0.1:8766/). Run `make web` after full bootstrap to rebuild the WASI module from the [shared core](blood/main.blood) and the [stdio-only entry](blood/web-entry.txt).

## Mapping contract

A [plan](examples/order/plan.json) is an ordered JSON array. Each rule has `source`, `target`, `op` and `arg`. The first builds the topic. Subsequent rules emit headers, then payload members. Keep sibling fields together. A sample rule for order quantity is shown below.

```json
{"source":"payload.order.lines","target":"payload.units","op":"sum","arg":"qty"}
```

| Operation | Behavior |
| --- | --- |
| `topic` | Split on `/`. Resolve segments beginning with `@` from the input, such as `@headers.tenant`. |
| `copy` | Copy a typed JSON value. A numeric path segment indexes a list, such as `payload.skus.0`. |
| `trim` | Remove surrounding spaces from a string. |
| `count` | Return the number of array items. |
| `pluck` | Return one named member from each array item, preserving order. |
| `sum` | Add unsigned integer members. The corpus uses small quantities exactly representable by every implementation. |

Use the bundled, trusted plans and well-formed inputs. The examples require nonempty arrays for indexed paths, string headers and safe topic segments. The Java adapter translates plan tokens into [Solace transformation expressions](https://docs.solace.com/Micro-Integrations/Self-Managed/Message-transforms.htm) and maps `scst_targetDestination` back to `topic`. The reduced rule set covers the demonstrated mappings. Error behavior, arbitrary expressions, numeric extremes, authentication, retries, durable replay and schema evolution remain outside the parity claim.

## Project map

- [Blood worker](blood/main.blood), [Java workers](java/Transform.java) and [Rust worker](rust/src/main.rs)
- [Native Solace C API adapter](native/bus.c) and [local broker configuration](scripts/local-broker.sh)
- [Synthetic event generator and independent reference](scripts/corpus.py)
- [Timing drivers](scripts/bench.py), [broker runs](scripts/broker.py) and [audit](scripts/audit.py)
- [GitHub Pages](docs), [Blood runtime license](docs/third-party/LICENSE) and [third-party notices](docs/third-party/THIRD-PARTY-NOTICES.md)

An independent Noptus experiment using [Blood](https://blood-lang.org/).
