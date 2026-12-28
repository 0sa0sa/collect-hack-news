#!/usr/bin/env bash
# Build one dav1d tag from source, offline, with the same meson options for both
# versions (release build, static library, the dav1d CLI, no tests).
set -euo pipefail
source "$(dirname "$0")/env.sh"
V=${1:?version}; SRC=$C/dav1d-$V; B=$C/build/$V
echo "source: dav1d $V @ $(git -C "$SRC" rev-parse HEAD)"
rm -rf "$B"; mkdir -p "$C/build"
python3 -m mesonbuild.mesonmain setup "$B" "$SRC" --buildtype release -Ddefault_library=static \
  -Denable_tools=true -Denable_tests=false -Denable_examples=false >"$B.setup.log" 2>&1 \
  || { tail -30 "$B.setup.log"; exit 1; }
grep -E "^ *(C compiler for the host|Host machine cpu family|Checking for function \"pthread)" "$B.setup.log" | sed 's/^ *//' | head -3 || true
ninja -C "$B" -j2 tools/dav1d >"$B.build.log" 2>&1 || { grep -m5 -A8 error "$B.build.log"; exit 1; }
echo "built: $("$B/tools/dav1d" --version 2>&1)  ($(stat -c %s "$B/tools/dav1d") bytes)"
