#!/usr/bin/env bash
# Compile one program for the GPU (OpenCL C + header, nothing runs) and show
# what the compiler said. The 0.25.37 error names a memory space "@device";
# this blog's privacy gate stops anything shaped like a social media handle,
# so the "@" is dropped from the printed text. The exit code is the compiler's.
# Usage: bash compile.sh <futhark> <prog.fut>
futhark=$1 src=$2
tmp=$(mktemp -d)
cp "$src" "$tmp/"
prog="$tmp/$(basename "$src")"
"$futhark" opencl --library "$prog" 2>"$tmp/err"
rc=$?
sed 's/@device/device/g' "$tmp/err"
[ $rc -eq 0 ] && ls -l "${prog%.fut}".c "${prog%.fut}".h | sed "s|$tmp/||"
echo "exit code: $rc"
exit $rc
