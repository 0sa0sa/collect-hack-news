#!/usr/bin/env bash
# The timing step again, outside `digest term`: same image, limits and lock, no network.
# Usage (from the repo root, after one `digest term` run has filled .cache/term/): bash experiments/apfmt-vs-rustfmt/repeat.sh 2
set -euo pipefail
root="$(cd "$(dirname "$0")/../.." && pwd)"; slug=apfmt-vs-rustfmt
out="$root/sandbox/out/$slug/repeats"; mkdir -p "$out"; chmod 777 "$out"
for n in $(seq 1 "${1:-2}"); do
  lockf "$root/.cache/sandbox-measure.lock" docker run --rm --network none --cap-drop=ALL \
    --security-opt no-new-privileges --memory 2g --cpus 2 --pids-limit 512 \
    --env HOME=/tmp/home --env CARGO_HOME=/work/cache/cargo --env CARGO_NET_OFFLINE=true \
    -v "$root/experiments/$slug:/work/exp:ro" -v "$root/.cache/term/$slug:/work/cache" -v "$out:/work/out" \
    --entrypoint bash digest-sandbox -c "mkdir -p /tmp/home && cp -r /work/exp /tmp/ws && cd /tmp/ws && . ./env.sh &&
      cargo build -q --release --locked --manifest-path /work/cache/src/apfmt/Cargo.toml --target-dir /tmp/apfmt &&
      python3 lab.py time apfmt rustfmt rustfmt-again apfmt apfmt-j1 && cp results/apfmt/time.json /work/out/repeat$n.json"
done
