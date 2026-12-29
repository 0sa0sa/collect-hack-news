#!/usr/bin/env bash
# [fetch] phase, the only one with network. Everything is pinned and checked by SHA-256.
#  1) Python wheels from PyPI (requirements.txt): no sdists, no build, no install scripts.
#  2) libzbar from Ubuntu 24.04 (noble, universe) arm64, SHA-256 from the archive's Packages
#     index; unpacked with dpkg-deb -x (no install, no maintainer scripts). Its runtime
#     dependencies (libjpeg8, libv4l, libdbus, libx11) are already in the sandbox image.
set -euo pipefail
c=/work/cache
if ! cmp -s requirements.txt "$c/py/.requirements.txt"; then
  rm -rf "$c/py"
  pip install -q --disable-pip-version-check --no-cache-dir --no-deps --only-binary=:all: --require-hashes --no-compile --target "$c/py" -r requirements.txt
  cp requirements.txt "$c/py/.requirements.txt"
fi
deb=libzbar0t64_0.23.93-4build3_arm64.deb
if [ ! -f "$c/zbar/root/usr/lib/aarch64-linux-gnu/libzbar.so.0" ]; then
  rm -rf "$c/zbar" && mkdir -p "$c/zbar" && cd "$c/zbar"
  curl -fsSLO "http://ports.ubuntu.com/ubuntu-ports/pool/universe/z/zbar/$deb"
  echo "624492a4d9a71aeb45c28d13754aa914d8103df991063074a49b2934f7e13639  $deb" | sha256sum -c -
  dpkg-deb -x "$deb" root
  ln -s libzbar.so.0 root/usr/lib/aarch64-linux-gnu/libzbar.so
fi
du -sh "$c/py" "$c/zbar"
