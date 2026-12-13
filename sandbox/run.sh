#!/usr/bin/env bash
# Usage: sandbox/run.sh experiments/<slug>
# Runs the experiment in an isolated container (no host env, no home mount,
# no capabilities) and writes content/media/<slug>.mp4 plus screenshots.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
exp="$(cd "$1" && pwd)"
slug="$(basename "$exp")"
out="$root/sandbox/out/$slug"
rm -rf "$out" && mkdir -p "$out"
chmod 777 "$out"
docker build -q -t digest-sandbox "$root/sandbox" >/dev/null
docker run --rm \
  --cap-drop=ALL --security-opt no-new-privileges \
  --memory 2g --cpus 2 --pids-limit 512 \
  --env HOME=/tmp/home --hostname sandbox \
  -v "$exp:/work/exp:ro" -v "$out:/work/out" \
  digest-sandbox 2>&1 | tee "$out/log.txt"
media="$root/content/media"
mkdir -p "$media"
ffmpeg -loglevel error -y -i "$out/recording.webm" -c:v libx264 -pix_fmt yuv420p -movflags +faststart -crf 28 "$media/$slug.mp4"
for png in "$out"/*.png; do
  [ -e "$png" ] && cp "$png" "$media/$slug-$(basename "$png")"
done
echo "video: content/media/$slug.mp4"
