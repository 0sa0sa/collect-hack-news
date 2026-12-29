#!/usr/bin/env bash
# Build the VM exactly as the Makefile does (gcc -O3, no extra flags) and run the empty program once.
# On arm64 Linux `char` is unsigned, so `char c; while ((c=fgetc(fd))!=EOF)` in the IR reader never sees EOF.
set -uo pipefail
src=$1; here=$(cd "$(dirname "$0")" && pwd)
bash "$here/build_dither.sh" "$src" /tmp/d-plain "" || exit 1
mkdir -p /tmp/plain && cd /tmp/plain
node /tmp/d-plain/editor/cmdline/index.js -t vm -o empty.dsm "$here/../progs/empty.dh" || exit 1
timeout 20 env DITHER_ROOT=/tmp/dither /tmp/d-plain/build/vm empty.dsm
echo "vm exit=$? (char is $(printf '#include <stdio.h>\nint main(){char c=-1;puts(c<0?\"signed\":\"unsigned\");}' | gcc -x c - -o /tmp/plain/sc && /tmp/plain/sc) on $(uname -m))"
grep -n 'while ((c=fgetc(fd))!=EOF)' /tmp/d-plain/src/interp.c | head -3
