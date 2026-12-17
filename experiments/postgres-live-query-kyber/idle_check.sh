#!/usr/bin/env bash
# Follow-up run (not part of steps.toml): bash experiments/postgres-live-query-kyber/idle_check.sh <out-dir>
# Needs the cache that `digest term` filled. No network; takes the shared measurement lock.
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd); slug=postgres-live-query-kyber
lockf "$root/.cache/sandbox-measure.lock" docker run --rm --network none --cap-drop=ALL --security-opt no-new-privileges \
  --memory 2g --cpus 2 --pids-limit 512 --env HOME=/tmp/home -v "$root/experiments/$slug:/work/exp:ro" \
  -v "$root/.cache/term/$slug:/work/cache" -v "$1:/work/out" --entrypoint bash digest-sandbox -c '
    cp -r /work/exp /tmp/w && cd /tmp/w && bash lab/build.sh && bash lab/server.sh up kyber &&
    python3 lab/idle_check.py /work/out/idle-check.json && bash lab/server.sh down'
