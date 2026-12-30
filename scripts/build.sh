#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p work/{tmp,bin,classes}
source scripts/env.sh
python3 scripts/get_processor.py
javac -proc:none -parameters -d work/classes java/Transform.java java/BrokerLoop.java
cargo build --release --locked --manifest-path rust/Cargo.toml
cargo test --release --locked --manifest-path rust/Cargo.toml
bash scripts/blood.sh
python3 scripts/bench.py --verify-only --out work/check
