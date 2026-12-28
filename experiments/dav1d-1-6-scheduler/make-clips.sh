#!/usr/bin/env bash
# Make the two test clips (8-bit and 10-bit 1080p AV1 in IVF) from the synthetic source.
#   make-clips.sh <frames>
# Same generator, same encoder settings; only the bit depth differs. The encoder also
# writes its own reconstruction of every frame; we keep only its md5 (the file is
# deleted) so that check.py can compare each decoder's output with it.
set -euo pipefail
source "$(dirname "$0")/env.sh"
N=${1:?frames}
APP=$C/svt-av1/Bin/Release/SvtAv1EncApp
rm -rf "$CLIPS"; mkdir -p "$CLIPS" /tmp/gen
gcc -O2 -o /tmp/gen/synth "$(dirname "$0")/gen/synth.c" -lm
for bd in 8 10; do
  out=$CLIPS/synth-1080p-${bd}bit.ivf
  t0=$(date +%s)
  /tmp/gen/synth "$N" "$bd" | "$APP" -i stdin --input-depth "$bd" --preset 8 --crf 32 --keyint 120 \
      --lp 2 -n "$N" -b "$out" -o /tmp/gen/recon.yuv >"/tmp/gen/enc-$bd.log" 2>&1 \
      || { tail -20 "/tmp/gen/enc-$bd.log"; exit 1; }
  t1=$(date +%s)
  md5sum < /tmp/gen/recon.yuv | cut -d' ' -f1 > "$out.recon.md5"
  rm -f /tmp/gen/recon.yuv
  kbps=$(python3 -c "import os;print(round(os.path.getsize('$out')*8/($N/30)/1000))")
  printf '%s: %d frames, %s kbit/s, encode %d s, encoder recon md5 %s\n' "$(basename "$out")" "$N" "$kbps" \
    "$((t1 - t0))" "$(cut -c1-12 "$out.recon.md5")"
done
