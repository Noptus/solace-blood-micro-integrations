SHELL := /bin/bash
.PHONY: bootstrap native native-check controls broker-check build test showcase bench broker-up broker-showcase broker broker-down audit audit-rerun report web web-test serve offline

bootstrap:
	bash scripts/bootstrap-mac.sh

native:
	bash scripts/bootstrap-mac.sh blood
	bash scripts/native-build.sh

native-check:
	python3 tests/native.py

controls:
	bash scripts/controls.sh

broker-check:
	source scripts/env.sh && python3 scripts/transport.py blood rust solace jackson

build:
	bash scripts/build.sh

test:
	source scripts/env.sh && python3 scripts/bench.py --verify-only --out work/check
	python3 scripts/showcase.py --quiet
	python3 tests/plans.py

showcase:
	python3 scripts/showcase.py

bench:
	source scripts/env.sh && python3 scripts/bench.py --out work/rerun

broker-up:
	bash scripts/local-broker.sh up

broker-showcase:
	source scripts/env.sh && python3 scripts/showcase.py --broker

broker:
	source scripts/env.sh && python3 scripts/broker.py --out work/rerun

broker-down:
	bash scripts/local-broker.sh down

audit:
	python3 scripts/audit.py results

audit-rerun:
	python3 scripts/audit.py work/rerun

report:
	mkdir -p work
	python3 scripts/report.py > work/BENCHMARK.md
	cp work/BENCHMARK.md BENCHMARK.md
	python3 scripts/site.py
	$(MAKE) audit

web:
	bash scripts/web-build.sh
	python3 scripts/site.py
	$(MAKE) web-test

web-test:
	python3 scripts/corpus.py
	node tests/web.cjs

serve:
	python3 -m http.server 8766 --bind 127.0.0.1 --directory docs

offline:
	python3 scripts/offline.py
