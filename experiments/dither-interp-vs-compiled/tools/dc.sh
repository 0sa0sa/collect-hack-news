#!/usr/bin/env bash
# Compile C that Dither generated, the way editor/cmdline/index.js does it on Linux
# (CFLAGS from the file's first-line comment), plus our flags. usage: dc.sh <dither> <in.c> <out> [extra]
set -eo pipefail
root=$1; in=$(realpath "$2"); out=$(realpath -m "$3"); extra=${4:-}
cd "$root"; source config.env; CFLAGS=""
eval "$(head -n 1 "$in" | cut -c 3-)"
gcc -include build/config.h -I. -O3 $extra -w "$in" $CFLAGS -lm -o "$out"
