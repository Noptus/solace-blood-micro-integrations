#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p work/{tmp,bin,classes}
source scripts/env.sh
bash scripts/native-build.sh
bash scripts/controls.sh
bash scripts/blood.sh
python3 scripts/bench.py --verify-only --out work/check
