#!/bin/bash
# Optional isolated ARM64 Lima VM. No host files are shared into the guest.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
mkdir -p work/v
if test -f work/limadir; then link=$(cat work/limadir); else link=""; fi
if [[ -z "$link" || ! -L "$link/lima" || "$(readlink "$link/lima")" != "$PWD/work/v" ]]; then
  link=$(mktemp -d /tmp/solace-mi-XXXXXXXX)
  ln -s "$PWD/work/v" "$link/lima"
  echo "$link" >work/limadir
fi
export LIMA_HOME="$link/lima"
export LIMA_CACHE_DIR="$PWD/work/lima-cache"
vm() { limactl shell --workdir / sm sudo docker "$@"; }
case "$1" in
  up)
    if [[ -e work/v/sm/lima.yaml ]]; then
      limactl start -y sm
    else
      limactl start -y --name sm ./scripts/sm.yaml
    fi
    if vm inspect xform >/dev/null 2>&1; then
      vm start xform
    else
      vm run --name xform --shm-size=1g --ulimit nofile=2448:1048576 \
        -p 127.0.0.1:56551:55555 -d \
        solace/solace-pubsub-standard@sha256:ba6557474239638d85e619935fe4deeed3ddf6715d667191632585b8826da16e
    fi
    source scripts/env.sh
    for _ in {1..60}; do
      if java -Xmx256m -Dprime=1 BrokerLoop 56551 examples/order/input.jsonl examples/order/output.jsonl 32 work/bin/transform examples/order/plan.json >work/smoke-test.log 2>&1; then
        echo 'Local broker ready on 127.0.0.1 port 56551'
        exit 0
      fi
      sleep 3
    done
    tail -10 work/smoke-test.log >&2
    exit 1
    ;;
  down)
    vm stop --timeout 60 xform
    limactl stop sm
    ;;
  *) echo 'Usage: bash scripts/local-broker.sh up|down' >&2; exit 1 ;;
esac
