#!/usr/bin/env bash
# Usage: sandbox/run.sh experiments/<slug>
# Runs the experiment in an isolated container (no host env, no home mount,
# no capabilities) and writes sandbox/out/<slug>/{recording.mp4,timeline.json,*.png},
# copying the screenshots to content/media/<slug>-*.png. Narrated videos come
# from `uv run digest video render <slug>`.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
exp="$(cd "$1" && pwd)"
slug="$(basename "$exp")"
out="$root/sandbox/out/$slug"
rm -rf "$out" && mkdir -p "$out"
chmod 777 "$out"
docker build -q -t digest-sandbox "$root/sandbox" >/dev/null
# one experiment measures at a time (same lock as `digest term`): concurrent runs skew each other's timings
mkdir -p "$root/.cache"
lockf "$root/.cache/sandbox-measure.lock" docker run --rm \
  --cap-drop=ALL --security-opt no-new-privileges \
  --memory 2g --cpus 2 --pids-limit 512 \
  --env HOME=/tmp/home --hostname sandbox \
  -v "$exp:/work/exp:ro" -v "$out:/work/out" \
  digest-sandbox 2>&1 | tee "$out/log.txt"
media="$root/content/media"
mkdir -p "$media"
# Constant 30 fps so timeline marks map straight onto video time.
ffmpeg -loglevel error -y -i "$out/recording.webm" -r 30 -c:v libx264 -pix_fmt yuv420p -crf 20 "$out/recording.mp4"
for png in "$out"/*.png; do
  [ -e "$png" ] && cp "$png" "$media/$slug-$(basename "$png")"
done
echo "recording: sandbox/out/$slug/recording.mp4"
