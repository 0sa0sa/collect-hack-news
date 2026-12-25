#!/usr/bin/env bash
# Network phase (the only one): Debian's own guile-3.0 packages, Haunt's source at two pinned
# commits, and three pinned Python wheels. Every download is checked against a fixed sha256 or
# git commit id; nothing fetched here is run during the fetch except `dpkg-deb -x` (unpacking).
set -euo pipefail
C=/work/cache
ARCH=$(dpkg --print-architecture)
[ "$ARCH" = arm64 ] || { echo "only arm64 checksums are pinned (got $ARCH)"; exit 1; }

# Debian 13 (trixie) arm64 packages: guile-3.0 and guile-3.0-libs (3.0.10+really3.0.10-4), and
# libgc1 (1:8.2.8-1), the one runtime library the image lacks. The rest (libffi8, libgmp10,
# libunistring5, libreadline8t64, libcrypt1) are already in the image at versions the
# package's Depends accept. Unpacked without root into /work/cache/guile.
D=https://deb.debian.org/debian/pool/main
debs=(
  "g/guile-3.0/guile-3.0_3.0.10+really3.0.10-4_arm64.deb 4ac60df2686663dd7b204b0019c87b721d0d6735c57cbad1249a04802195a17b"
  "g/guile-3.0/guile-3.0-libs_3.0.10+really3.0.10-4_arm64.deb f13513a00f1d328fe03ed020c3ebbcb92307c60a145dd63b64ee81842a31b7e2"
  "libg/libgc/libgc1_8.2.8-1_arm64.deb 58747952e7bd66396023aa8bf53f5039217fddd750b337dfa13352d4fc07f528"
)
if [ ! -x $C/guile/usr/bin/guile-3.0 ]; then
  mkdir -p /tmp/debs && rm -rf $C/guile.tmp && mkdir -p $C/guile.tmp
  for e in "${debs[@]}"; do
    set -- $e; f=/tmp/debs/$(basename "$1")
    curl -fsSL "$D/$1" -o "$f"
    echo "$2  $f" | sha256sum -c -
    dpkg-deb -f "$f" Package Version | paste -sd' '
    dpkg-deb -x "$f" $C/guile.tmp
  done
  mv $C/guile.tmp $C/guile
fi

# Haunt (GPL-3.0-or-later; git.dthompson.dev) at two commits:
#   v0.4.0  = 100da093... (2026-07-10), the latest release: (haunt html)
#   e3a548b = the 2015-04-10 commit that added the module the article shows, with its
#             ~250 named character references (haunt/build/html.scm).
H40=100da093a804f04d3b10c9db49da663f2246c446
H15=e3a548b777085a31b043de27ff7c494516d186c8
if [ ! -d $C/haunt-git ]; then
  git clone -q --no-checkout https://git.dthompson.dev/haunt.git $C/haunt-git.tmp
  mv $C/haunt-git.tmp $C/haunt-git
fi
for pair in "v0.4.0 $H40" "2015 $H15"; do
  set -- $pair
  test "$(git -C $C/haunt-git rev-parse "$2^{commit}")" = "$2"
  rm -rf $C/haunt-$1 && mkdir -p $C/haunt-$1
  git -C $C/haunt-git archive "$2" haunt | tar -x -C $C/haunt-$1
  echo "haunt $1 $2"
done
test "$(git -C $C/haunt-git rev-parse 'v0.4.0^{commit}')" = $H40

# html5lib and its two dependencies, by sha256.
if [ ! -d $C/py ]; then
  pip install -q --no-cache-dir --only-binary :all: --require-hashes --no-deps --target $C/py.tmp -r requirements.txt
  mv $C/py.tmp $C/py
fi
ls $C/py | grep dist-info
