#!/usr/bin/env bash
# Build lab/hbshape.c against the HarfBuzz 15.0.0 sources bundled in the uharfbuzz 0.57.0 source release
# (fetched and SHA-256 checked in [fetch]). Offline. Two binaries that differ in one define only:
#   bin/hbshape-stock  HarfBuzz's limits (HB_BUFFER_MAX_OPS_FACTOR 4096, see hb-limits.hh)
#   bin/hbshape-ops    HB_BUFFER_MAX_OPS_FACTOR 1048576 (256x the operation budget per shape)
set -euo pipefail
src=/tmp/uharfbuzz-0.57.0/harfbuzz/src
[ -d $src ] || tar -xzf /work/cache/src/uharfbuzz-0.57.0.tar.gz -C /tmp uharfbuzz-0.57.0/harfbuzz/src
grep -E "define (HB_BUFFER_MAX_OPS_FACTOR|HB_BUFFER_MAX_OPS_MIN) " $src/hb-limits.hh
grep -E "define HB_VERSION_STRING" $src/hb-version.h
mkdir -p bin
build() { # name extra-flags...
  local out=$1; shift
  g++ -O2 -std=c++17 -DHB_NO_MT "$@" -I $src -x c++ lab/hbshape.c $src/harfbuzz.cc -o bin/$out -lm
  echo "built bin/$out $*"
}
build hbshape-stock &
build hbshape-ops -DHB_BUFFER_MAX_OPS_FACTOR=1048576 &
wait
