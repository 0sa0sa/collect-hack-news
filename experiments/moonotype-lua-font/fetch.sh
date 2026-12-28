#!/usr/bin/env bash
# The only phase with network. Every file is pinned by SHA-256 (GitHub's own release-asset digests for the font).
# The font and its licence come from the author's GitHub release v1.7.0 only, into a directory of their own.
set -euo pipefail
C=/work/cache; mkdir -p $C/font $C/src $C/wheels
get() { # url dest sha256
  if ! echo "$3  $2" | sha256sum -c --status 2>/dev/null; then curl -fsSL --retry 3 "$1" -o "$2"; fi
  echo "$3  $2" | sha256sum -c --quiet && echo "ok $(basename "$2") $(stat -c %s "$2") bytes"
}
R=https://github.com/Cherry/moonotype/releases/download/v1.7.0
get $R/moonotype.ttf   $C/font/moonotype.ttf   640049b284389fa9917984adb6f857f8a015211601cde174b39227bc41558d09
get $R/moonotype.woff2 $C/font/moonotype.woff2 e041144a03a3ace923319592c90913cf3aaa5cdf6fbc7048acdf11cc31407675
get $R/OFL.txt         $C/font/OFL.txt         403581b69dac5cff4079205e01c6b467e56af449ecbd7247693ddb1baafa005b
# Real Lua for the Before side: the official source release, compiled offline in a step.
get https://www.lua.org/ftp/lua-5.4.9.tar.gz $C/src/lua-5.4.9.tar.gz 2335b6c582a52654f94612bf10d2f4672805d05329aa6568b1d8cd9e5c6fb8e6
# HarfBuzz 15.0.0 C++ sources, as bundled in the uharfbuzz 0.57.0 source release: compiled offline in a step
# (lab/build-hb.sh) with different per-line limits. No setup.py runs.
get https://files.pythonhosted.org/packages/e6/48/0b293baafb87b5ccfec082f427fb1e81ce4d27098a8b2ac8db6c76e07e65/uharfbuzz-0.57.0.tar.gz \
    $C/src/uharfbuzz-0.57.0.tar.gz 55136df18a9dd09fec36d1ceb77965f3108de6d86c338b3825feedb0730d84b7
pip download -q --no-deps --only-binary=:all: --require-hashes -r requirements.txt -d $C/wheels
ls $C/wheels
