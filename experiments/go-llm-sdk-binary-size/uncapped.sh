#!/usr/bin/env bash
# Supplementary run of peakmem.py with a 6 GB memory limit (the steps run with 2 GB).
# Same image, same pinned modules from the fetch phase (.cache/term/<slug>), --network none,
# and the same machine-wide measurement lock as `digest term`.
# Usage (repo root): bash experiments/go-llm-sdk-binary-size/uncapped.sh
set -euo pipefail
slug=go-llm-sdk-binary-size
root=$(pwd)
out=$root/sandbox/out/$slug/extra
mkdir -p "$out" && chmod 777 "$out"
exec python3 -c '
import fcntl, subprocess, sys
lock = open(sys.argv[1], "w")
fcntl.flock(lock, fcntl.LOCK_EX)
sys.exit(subprocess.call(sys.argv[2:]))
' "$root/.cache/sandbox-measure.lock" \
  docker run --rm --cap-drop=ALL --security-opt no-new-privileges --memory 6g --cpus 2 --pids-limit 512 \
  --network none --env HOME=/tmp/home --env GOPROXY=off --env GOFLAGS=-modcacherw \
  --env GOMODCACHE=/work/cache/go/pkg/mod \
  -v "$root/experiments/$slug:/work/exp:ro" -v "$root/.cache/term/$slug:/work/cache:ro" -v "$out:/work/out" \
  --entrypoint bash digest-sandbox -c \
  'cp -r /work/exp /tmp/ws && cd /tmp/ws/app && python3 ../peakmem.py /work/out/peak-rss-uncapped.json sdk-anthropic sdk-openai sdk-both direct'
