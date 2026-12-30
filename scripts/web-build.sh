#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/env.sh
mkdir -p work/web docs/third-party
# Same compiler and core, separate entry point. Use rustup's bundled LLVM linker.
host=$(rustc -vV | awk '/^host:/ {print $2}')
export BLOOD_WASM_LD="${BLOOD_WASM_LD:-$(rustc --print sysroot)/lib/rustlib/$host/bin/gcc-ld/wasm-ld}"
cp blood/package.blood work/web/
sed '/^fn emit(/,$d' blood/main.blood > work/web/main.blood
cat blood/web-entry.txt >> work/web/main.blood
(cd work/web && blood build --release --opt=3 --target wasm32-wasip1 -o ../transform.wasm)
cp work/transform.wasm docs/
chmod 644 docs/transform.wasm
cp work/tools/blood/{LICENSE,THIRD-PARTY-NOTICES.md,UNICODE-LICENSE.txt} docs/third-party/
