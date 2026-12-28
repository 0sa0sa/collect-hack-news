#!/usr/bin/env bash
# The only phase with network. Sources are cloned at release tags and checked
# against the commit each tag points to; build tools are hash-pinned PyPI wheels.
# Nothing is built or run here; builds and decodes happen in the steps with --network none.
set -euo pipefail
C=${1:?cache dir}
mkdir -p "$C"
here=$(cd "$(dirname "$0")" && pwd)

clone() {  # url dir tag commit
  if [ ! -d "$C/$2/.git" ]; then git -c advice.detachedHead=false clone -q --depth 1 --branch "$3" "$1" "$C/$2"; fi
  got=$(git -C "$C/$2" rev-parse HEAD)
  [ "$got" = "$4" ] || { echo "FETCH FAIL: $2 is $got, want $4"; exit 1; }
  echo "ok $2 @ $got"
}
# dav1d: VideoLAN's official repository, the two release tags compared.
clone https://code.videolan.org/videolan/dav1d.git dav1d-1.5.5 1.5.5 6c7bee685677fd997a431302be4fea8ea4017606
clone https://code.videolan.org/videolan/dav1d.git dav1d-1.6.0 1.6.0 fea5342874fecce9020b0580073962b1e4999b15
# SVT-AV1: the AOMedia encoder (official repository), only used to make the test clips.
clone https://gitlab.com/AOMediaCodec/SVT-AV1.git svt-av1 v4.3.0 e3d63405f9ba8219913a7276c2c47d10e5d022fe

# meson + ninja (dav1d) and cmake (SVT-AV1): the image has none. Hash-pinned wheels.
if [ ! -x "$C/py/bin/ninja" ] || [ ! -x "$C/py/cmake/data/bin/cmake" ] || [ ! -d "$C/py/mesonbuild" ]; then
  pip install -q --no-deps --require-hashes --target "$C/py" -r "$here/tools/requirements.txt"
fi
PYTHONPATH="$C/py" python3 -m mesonbuild.mesonmain --version
"$C/py/bin/ninja" --version
"$C/py/cmake/data/bin/cmake" --version | head -1
du -sh "$C"/* | sort -h
