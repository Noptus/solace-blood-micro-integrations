#!/bin/bash
# Optional controls, all using the same in-process Solace C transport.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/env.sh
mkdir -p work/classes
python3 scripts/get_processor.py
javac -proc:none -parameters -d work/classes java/Transform.java java/NativeWorker.java
cargo rustc --release --locked --manifest-path rust/Cargo.toml --features solace -- \
  -L "native=$PWD/work/native/lib" -C "link-arg=-Wl,-rpath,@loader_path/lib"
cp work/target/release/mi-transform work/native/rust-mi
# Restore the ordinary Rust CLI for the independent transform-only test.
cargo build --release --locked --manifest-path rust/Cargo.toml
cargo test --release --locked --manifest-path rust/Cargo.toml
