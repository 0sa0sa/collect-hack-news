#!/usr/bin/env bash
# Build the mGBA test suite ROM from the pinned source with devkitARM (offline).
set -euo pipefail
C=${1:?cache dir}; OUT=${2:?out dir}
export DEVKITPRO=$C/devkitpro DEVKITARM=$C/devkitpro/devkitARM
export PATH=$DEVKITPRO/tools/bin:$DEVKITARM/bin:$PATH
rm -rf /tmp/suite-src && cp -r "$C/suite" /tmp/suite-src
echo "suite @ $(git -C /tmp/suite-src rev-parse --short HEAD), $(arm-none-eabi-gcc --version | head -1)"
make -C /tmp/suite-src -j2 --no-print-directory 2>&1 | grep -v '^\s*$' | tail -n 6
mkdir -p "$OUT" && cp /tmp/suite-src/suite.gba /tmp/suite-src/suite.elf "$OUT"/
ls -l "$OUT/suite.gba" | awk '{print $5, "bytes"}'
sha256sum "$OUT/suite.gba" | cut -c1-64 > "$OUT/suite.gba.sha256"
echo "sha256 $(cat "$OUT/suite.gba.sha256")"
