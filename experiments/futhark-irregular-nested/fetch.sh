#!/usr/bin/env bash
# Download the two official Futhark release tarballs and check them against the
# sha256 digests GitHub lists for the release assets
# (gh api repos/diku-dk/futhark/releases/tags/<tag> --jq '.assets[].digest').
set -euo pipefail
dst=$1
mkdir -p "$dst"
cd "$dst"
fetch() {  # version sha256
  local v=$1 sum=$2 f="futhark-$1-linux-x86_64.tar.xz"
  [ -f "$f" ] || curl -fsSL -o "$f" "https://github.com/diku-dk/futhark/releases/download/v$v/$f"
  echo "$sum  $f" | sha256sum -c -
  rm -rf "$v" && mkdir "$v" && tar -C "$v" --strip-components=1 -xf "$f"
  # The compiler is an x86-64 GHC binary; on this arm64 Docker VM it runs under
  # x86 emulation, where the GHC runtime's interval timer prints harmless
  # "Ticker: poll failed" lines. -V0 turns that timer off.
  printf '#!/bin/sh\nGHCRTS=-V0 exec %s/%s/bin/futhark "$@"\n' "$PWD" "$v" > "$v/futhark"
  chmod +x "$v/futhark"
}
fetch 0.25.37 de61b2e2d92506de00f6597ff190ec6febfd2118104c70cb15db71a28bb20fe8
fetch 1.0.1 29c4b4056cef83e0fc7983580cb0072e0416f4053be986f47848408acc163123
ls -l
