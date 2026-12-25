#!/usr/bin/env bash
# Sanity check: run every program on every input (the small ones and the
# measured ones) with one backend and compare with the expected output that
# gen.py computed in plain Python. Fails loudly on a wrong answer or a wrong
# workload. Then a negative control: tri with one expected value off by one
# must make `futhark test` fail, so the check is not vacuous.
# Usage: bash sanity.sh <futhark> <backend>
futhark=$1 backend=$2
here=$(cd "$(dirname "$0")" && pwd)
log=$(mktemp)
if ! "$futhark" test --backend="$backend" "$here/progs/" >"$log" 2>&1; then
  cat "$log"; echo "SANITY FAILED: $backend output differs from the Python reference"; exit 1
fi
echo "$backend: 5 programs x 2 inputs = $(ls "$here"/data/*.out | wc -l) outputs match the Python reference"
neg=$(mktemp -d)
mkdir "$neg/progs" "$neg/data"
cp "$here/progs/tri.fut" "$neg/progs/"
cp "$here"/data/tri-small.* "$here/data/tri.in" "$neg/data/"
python3 -c '
import re, sys
s = open(sys.argv[1]).read()
first = re.search(r"-?\d+i64", s).group()
open(sys.argv[2], "w").write(s.replace(first, str(int(first[:-3]) + 1) + "i64", 1))' "$here/data/tri.out" "$neg/data/tri.out"
if "$futhark" test --backend="$backend" "$neg/progs/" >"$log" 2>&1; then
  echo "SANITY FAILED: a wrong expected value was not caught"; exit 1
fi
echo "negative control: tri.out with one value off by one -> futhark test fails, as it should"
echo "SANITY-$backend-OK"
