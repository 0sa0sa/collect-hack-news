#!/usr/bin/env bash
# The only phase with network. Everything is pinned and checked; the build
# itself happens later, in the steps, with --network none.
set -euo pipefail
C=${1:?cache dir}
mkdir -p "$C"
here=$(cd "$(dirname "$0")" && pwd)

# mGBA: two official tags, checked against the commit each tag points to.
clone() {  # url dir ref commit
  if [ ! -d "$C/$2/.git" ]; then git clone -q --depth 1 --branch "$3" "$1" "$C/$2"; fi
  got=$(git -C "$C/$2" rev-parse HEAD)
  [ "$got" = "$4" ] || { echo "FETCH FAIL: $2 is $got, want $4"; exit 1; }
  echo "ok $2 @ $got"
}
clone https://github.com/mgba-emu/mgba.git mgba-0.10.5 0.10.5 26b7884bc25a5933960f3cdcd98bac1ae14d42e2
clone https://github.com/mgba-emu/mgba.git mgba-0.11.0 0.11.0 d93e4449b8b2ed334e70bd1eb629d3a4484851cb

# The mGBA author's GBA test suite (MIT), pinned to one commit (no tags or releases exist).
SUITE=e6942030d25ffe3ba76c72b73a86da073ec857cc
if [ ! -d "$C/suite/.git" ]; then
  git init -q "$C/suite"
  git -C "$C/suite" fetch -q --depth 1 https://github.com/mgba-emu/suite.git "$SUITE"
  git -C "$C/suite" checkout -q FETCH_HEAD
fi
[ "$(git -C "$C/suite" rev-parse HEAD)" = "$SUITE" ] || { echo "FETCH FAIL: suite commit"; exit 1; }
echo "ok suite @ $SUITE"

# Lua 5.4.7 source (mGBA's scripting engine), sha256 from lua.org/ftp.
if [ ! -f "$C/lua-5.4.7.tar.gz" ]; then curl -fsSL -o "$C/lua-5.4.7.tar.gz" https://www.lua.org/ftp/lua-5.4.7.tar.gz; fi
echo "9fbf5e28ef86c69858f6d3d34eccc32e911c1a28b4120ff3e84aaa70cfbf1e30  $C/lua-5.4.7.tar.gz" | sha256sum -c -

# CMake (the image has none): the PyPI wheel, hash-pinned.
if [ ! -x "$C/py/cmake/data/bin/cmake" ]; then
  pip install -q --no-deps --require-hashes --target "$C/py" -r "$here/tools/cmake-requirements.txt"
fi
"$C/py/cmake/data/bin/cmake" --version | head -1

# devkitARM for building the suite ROM, from the official image, digest-pinned.
python3 -I "$here/tools/fetch_dkp.py" "$C/devkitpro"
du -sh "$C"/* | sort -h
