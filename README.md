# Solace micro-integrations in Blood

[**Run the playground**](https://noptus.github.io/solace-blood-micro-integrations/) · [Compare the workers](https://noptus.github.io/solace-blood-micro-integrations/#benchmarks) · [Read the measurements](BENCHMARK.md) · [Open the Blood code](blood/main.blood)

What happens when a micro-integration has to look inside an order, combine line items, remap headers and decide where to publish? This experiment implements the mapping once per worker, then tests the same events in memory and through a local Solace broker.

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

## Benchmark highlights

Median **messages per second**, one warm worker on Apple M4. Each call parses JSON, evaluates a mapping and serializes the full result including the destination and mapped headers.

| Workload | Blood | Solace Java | Java with Jackson | Rust |
| --- | ---: | ---: | ---: | ---: |
| Salesforce | 1,148,069 | 46,269 | 557,111 | 252,894 |
| Orders | 348,165 | 24,536 | 166,246 | 93,712 |
| Source | 1,026,824 | 43,027 | 533,822 | 236,480 |
| Target | 1,069,045 | 48,122 | 539,928 | 245,876 |

**For the order case**, Blood took 7.08 µs at p99 versus 66.79 µs for the Solace Java handler. Direct Jackson took 14.73 µs, which shows how much the worker design matters. Blood precomputes the output structure. Rust and Jackson build ordered output objects, and the Solace handler evaluates SpEL with a broader set of capabilities.

**With a broker in the loop**, the order comparison narrowed from 14.19× to 1.46× in batches of 32. Blood reached 1,052 events/s and Solace Java reached 719. The [broker measurements](BENCHMARK.md#broker-results) show wide, overlapping ranges. Transport, pipe handoffs and VM scheduling contribute to elapsed time. Treat the results as measurements of these implementations on one machine. They do not predict production connector throughput.

All four workers and the browser build produced byte-identical expected output for **4,096 synthetic events each**. See the [validation hashes](results/validation.csv), [raw observations](results) and [measurement method](BENCHMARK.md).

## Run locally

The automated setup targets **Apple Silicon macOS**. Install Xcode Command Line Tools, Python 3.11+ and JDK 25. Set `JAVA_HOME` if the JDK is outside `/opt/homebrew/opt/openjdk`. Use a short checkout path if you plan to run Lima.

```sh
git clone https://github.com/Noptus/solace-blood-micro-integrations.git
cd solace-blood-micro-integrations
make bootstrap
make build
make showcase
make test
```

Bootstrap installs Blood 0.0.28 and Rust 1.101.0 into `work/` and retrieves the published Solace processor libraries from a pinned image. It uses no Salesforce or Solace Cloud credentials. Network access is needed for downloads. The processor libraries, caches and broker data stay outside Git.

The [showcase](scripts/showcase.py) runs four events per case. The simulated target inserts four records, ignores all four replays and applies one revision without increasing row count.

**Blood only** works with a compatible Blood compiler on the path. From the repository root, run the following commands to process newline-delimited UTF-8 events.

```sh
mkdir -p work/bin
(cd blood && blood build --release --opt=3 -o ../work/bin/transform)
work/bin/transform examples/order/plan.json < examples/order/input.jsonl
```

**Broker demo and measurements** require Lima with Apple Virtualization support. The optional helper creates a dedicated 3-CPU, 4 GiB Linux VM with an isolated Solace PubSub+ Standard container. Its SMF port is bound to `127.0.0.1:56551`. Stop the VM after testing. Run these tasks sequentially since the demo and benchmark subscribe to `mi/>` on the same local VPN.

```sh
make broker-up
make broker-showcase
make bench
make broker
make audit-rerun
make broker-down
```

The broker showcase consumes the actual delivered order before sending it into the target stage. It checks topic, body, user properties and correlation ID. The SQLite write is outside the broker acknowledgement and offers no atomic end-to-end delivery guarantee.

**Verify the archived measurements** using Python alone. This recomputes input, plan and output digests, rates, percentiles, medians, confirmation counts and page data. Run `make bench` without Lima for the transform-only test. New measurements go to `work/rerun/`, separate from the published results.

```sh
make audit
```

**Run the website** from the checked-in assets with `make serve` and open [localhost](http://127.0.0.1:8766/). Run `make web-test` with Node.js 22+ for the full WebAssembly fixture comparison. After bootstrap, `make web` rebuilds the WASI module from the [same core](blood/main.blood) with a [stdio-only entry](blood/web-entry.txt) and regenerates the data from `results/`.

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
- [JCSMP adapter](java/BrokerLoop.java) and [local broker configuration](scripts/local-broker.sh)
- [Synthetic event generator and independent reference](scripts/corpus.py)
- [Timing drivers](scripts/bench.py), [broker runs](scripts/broker.py) and [audit](scripts/audit.py)
- [GitHub Pages](docs), [Blood runtime license](docs/third-party/LICENSE) and [third-party notices](docs/third-party/THIRD-PARTY-NOTICES.md)

An independent Noptus experiment using [Blood](https://blood-lang.org/).
