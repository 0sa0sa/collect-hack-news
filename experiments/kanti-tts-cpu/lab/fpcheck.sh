#!/usr/bin/env bash
# Kanti's reference test compares an FNV checksum of every sample of 50 sentences with
# test/expected.txt (made on the authors' desktops). Here: the official build flags, and a control
# build that only lets the compiler fuse multiply-adds (-ffp-contract=fast, which arm64 has an
# instruction for). If the test is sensitive, the control should no longer match.
set -euo pipefail
K=/tmp/kanti
for fp in off fast; do
  cc -O3 -std=c99 -ffp-contract=$fp -I$K/engine '-DKT_WEIGHTS="kt_weights.h"' $K/kanti.c $K/engine/kt.c $K/engine/g2p.c -o /tmp/kanti-fp-$fp -lm
  /tmp/kanti-fp-$fp --lines $K/test/sentences.txt > /tmp/got-$fp.txt
  same=$(paste -d' ' /tmp/got-$fp.txt $K/test/expected.txt | awk '$1==$4 && $2==$5 && $3==$6' | wc -l)
  echo "-ffp-contract=$fp: $same of 50 sentences match test/expected.txt sample for sample"
done
