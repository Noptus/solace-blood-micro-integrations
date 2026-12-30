#!/bin/bash
# Build the native MI and independent producer/observer. No JDK required.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/env.sh
mkdir -p work/{native/lib,tmp}
if ! command -v pkg-config >/dev/null || ! pkg-config --exists json-c; then
  echo 'Install pkgconf and json-c (brew install pkgconf json-c).' >&2
  exit 1
fi
SDK=$(python3 scripts/get_c_api.py)
# Link the verified SDK archives locally. Never bundle them with the public playground.
clang -std=gnu11 -Wall -Wextra -Werror -O3 -mmacosx-version-min=15.0 -fPIC -dynamiclib \
  -I"$SDK/include" $(pkg-config --cflags json-c) native/bus.c \
  "$SDK/lib/libsolclient.a.10.0.0" "$SDK/lib/libssl.a" "$SDK/lib/libcrypto.a" \
  $(pkg-config --libs json-c) -framework Security \
  -framework CoreFoundation -lz -framework Kerberos -Wl,-install_name,@rpath/libmibus.dylib \
  -o work/native/lib/libmibus.dylib
clang -std=gnu11 -Wall -Wextra -Werror -O3 native/probe.c -Lwork/native/lib \
  -lmibus -Wl,-rpath,@loader_path/lib -o work/native/mi-probe
cp native/package.blood work/native/
sed '/^fn emit(/,$d' blood/main.blood >work/native/main.blood
cat native/worker.blood >>work/native/main.blood
(cd work/native && blood check && BLOOD_CPU=native blood build --release --opt=3 -o blood-mi)
otool -L work/native/blood-mi
