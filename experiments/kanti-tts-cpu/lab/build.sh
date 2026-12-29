#!/usr/bin/env bash
# Builds, offline: Kanti's own CLI with its own Makefile (-O3 -std=c99 -ffp-contract=off), and two
# timing harnesses that link the same engine sources (Kanti) or the same library (espeak-ng).
set -euo pipefail
C=/work/cache
mkdir -p bin results
rm -rf /tmp/kanti && cp -r $C/kanti /tmp/kanti
make -s -C /tmp/kanti kanti
cp /tmp/kanti/kanti bin/kanti
K=/tmp/kanti/engine
cc -O3 -std=c99 -ffp-contract=off -I. -I$K '-DKT_WEIGHTS="kt_weights.h"' bench_kanti.c $K/kt.c $K/g2p.c -o bin/bench_kanti -lm
E=$C/espeak/usr
cc -O3 -std=c99 -I. -I$E/include bench_espeak.c -o bin/bench_espeak -L$E/lib/aarch64-linux-gnu -lespeak-ng \
   -Wl,--disable-new-dtags,-rpath,$E/lib/aarch64-linux-gnu
cc -O2 -std=c99 peakrss.c -o bin/peakrss
# Workload: Kanti's 50 test sentences + Harvard lists 1-5 (IEEE 1969, public domain).
cat $C/kanti/test/sentences.txt harvard.txt > results/workload.txt
cc --version | head -1
ls -l bin | awk 'NR>1 {print $5, $9}'
echo "workload: $(wc -l < results/workload.txt) lines, sha256 $(sha256sum results/workload.txt | cut -c1-16)"
