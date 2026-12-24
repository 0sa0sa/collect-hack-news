#!/usr/bin/env bash
# The only phase with network. Every file is pinned by SHA-256.
# The font and its licence come from the author's page only, into a directory of their own.
set -euo pipefail
C=/work/cache; mkdir -p $C/font $C/src $C/wheels
get() { # url dest sha256
  if ! echo "$3  $2" | sha256sum -c --status 2>/dev/null; then curl -fsSL --retry 3 "$1" -o "$2"; fi
  echo "$3  $2" | sha256sum -c --quiet && echo "ok $(basename "$2") $(stat -c %s "$2") bytes"
}
P=https://eieio.games/shellvetica
get "$P/Shellvetica.ttf?v=7b4e6ae7" $C/font/Shellvetica.ttf 7b4e6ae70ca9a248c302c3e2c1bfa0ea542590b1b048733955038b6c8d19608a
get "$P/OFL.txt?v=ef144262"         $C/font/OFL.txt         ef14426248ca0404eae1ae65e61802b1627b5ec33aab117fb36edf401a81636e
# uharfbuzz 0.57.0 source release: only its bundled HarfBuzz 15.0.0 C++ sources are compiled (in a step, offline).
get https://files.pythonhosted.org/packages/e6/48/0b293baafb87b5ccfec082f427fb1e81ce4d27098a8b2ac8db6c76e07e65/uharfbuzz-0.57.0.tar.gz \
    $C/src/uharfbuzz-0.57.0.tar.gz 55136df18a9dd09fec36d1ceb77965f3108de6d86c338b3825feedb0730d84b7
pip download -q --no-deps --only-binary=:all: --require-hashes -r requirements.txt -d $C/wheels
ls $C/wheels
