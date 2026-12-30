#!/bin/bash
set -euo pipefail
source scripts/env.sh
mkdir -p work/bin
cd blood
blood check
blood test --release
BLOOD_CPU=native blood build --release --opt=3 -o ../work/bin/transform
