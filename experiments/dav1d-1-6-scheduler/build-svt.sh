#!/usr/bin/env bash
# Build the SVT-AV1 encoder app (offline) once; it only makes the test clips.
# Cached in /work/cache across runs: rebuilt only if the binary is missing.
set -euo pipefail
source "$(dirname "$0")/env.sh"
SRC=$C/svt-av1; B=$C/build/svt
APP=$SRC/Bin/Release/SvtAv1EncApp
echo "source: SVT-AV1 v4.3.0 @ $(git -C "$SRC" rev-parse HEAD)"
mkdir -p "$C/build"
if [ ! -x "$APP" ]; then
  cmake -S "$SRC" -B "$B" -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DBUILD_TESTING=OFF \
    -DBUILD_APPS=ON >"$B.cmake.log" 2>&1 || { tail -30 "$B.cmake.log"; exit 1; }
  ninja -C "$B" -j2 SvtAv1EncApp >"$B.build.log" 2>&1 || { grep -m5 -A8 error "$B.build.log"; exit 1; }
else
  echo "(cached build from an earlier run)"
fi
echo "built: $("$APP" --version 2>&1 | head -1)"
