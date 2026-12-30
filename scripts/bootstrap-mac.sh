#!/bin/bash
# Optional, project-local toolchains for Apple Silicon macOS. No changes to shell profiles.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ "$(uname -sm)" != "Darwin arm64" ]]; then echo "Use Apple Silicon macOS for this bootstrap." >&2; exit 1; fi
mkdir -p work/{dl,tools/blood,tmp}
source scripts/env.sh
fetch() {
  local name="$1" url="$2" sha="$3"
  if [[ ! -s "$name" ]]; then curl -fLSs --retry 3 "$url" -o "$name"; fi
  printf '%s  %s\n' "$sha" "$name" | shasum -a 256 -c -
}
if [[ ! -x work/tools/blood/blood ]]; then
  fetch work/dl/blood.tgz https://github.com/anomalyco/blood/releases/download/v0.0.28/blood-0.0.28-macos-arm64.tar.gz \
    67037f4b13d6e8eacfd9f320dac2a02f9f6fe393263bed06d02ba281db2d9ee1
  tar -xzf work/dl/blood.tgz -C work/tools/blood
fi
if [[ "${1:-}" == "blood" ]]; then blood --version; exit 0; fi
if ! "$JAVA_HOME/bin/java" -version 2>&1 | grep -q 'version "25'; then
  echo "Point JAVA_HOME at a JDK 25 installation." >&2
  exit 1
fi
if [[ ! -x "$CARGO_HOME/bin/rustc" ]]; then
  fetch work/dl/rustup-init https://static.rust-lang.org/rustup/archive/1.29.4/aarch64-apple-darwin/rustup-init \
    217d1f3386b158fa54c14e234bf59b060abfb955d511e2603e94ace0467796f8
  chmod +x work/dl/rustup-init
  work/dl/rustup-init -y --profile minimal --no-modify-path --default-toolchain 1.101.0
fi
blood --version
rustc -V
java -version
python3 scripts/get_processor.py
