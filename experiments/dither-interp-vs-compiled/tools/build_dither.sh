#!/usr/bin/env bash
# Build the Dither VM and the std libraries these programs use, from the pinned source.
# usage: build_dither.sh <src> <dst> [extra CFLAGS]   (no network: third_party/pull.sh is NOT run)
set -euo pipefail
src=$1; dst=$2; extra=${3:-}
rm -rf "$dst"; cp -r "$src" "$dst"; cd "$dst"; mkdir -p build
make -s config.env build/config.h
for l in io list; do make -s std_one src=$l OPT="-O3 $extra" > /dev/null; done
gcc -O3 $extra -w src/run.c -lm -o build/vm
ls -l build/vm | awk '{print "built build/vm", $5, "bytes"}'
