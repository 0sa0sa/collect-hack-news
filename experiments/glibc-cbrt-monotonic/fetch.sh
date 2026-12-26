#!/usr/bin/env bash
# [fetch] phase, the only one with network. Everything is pinned and checked.
#  - MPFR/GMP headers: Ubuntu 24.04 (noble-updates) arm64 -dev packages, the same
#    versions as the libmpfr6/libgmp10 runtime already in the image; SHA256 from
#    the archive's Packages index. Unpacked with dpkg-deb -x (no install, no scripts).
#  - CORE-MATH cbrt.c / cbrtf.c, into /work/cache/cm/:
#      SOURCE=inria  INRIA's official repository at CORE_MATH_COMMIT
#      SOURCE=glibc  the CORE-MATH files as imported into glibc's own git
#                    (sourceware.org) at GLIBC_COMMIT, SHA256-checked
set -euo pipefail
deps=/work/cache/deps
rm -rf "$deps" && mkdir -p "$deps" && cd "$deps"
pool=http://ports.ubuntu.com/ubuntu-ports/pool/main
curl -fsSLO "$pool/m/mpfr4/libmpfr-dev_4.2.1-1build1.1_arm64.deb"
curl -fsSLO "$pool/g/gmp/libgmp-dev_6.3.0+dfsg-2ubuntu6.1_arm64.deb"
sha256sum -c <<'SUMS'
7db797041c5e1ffcd9c0beb8d1b56d3a395304fbbdec3aff63949ddea31fd320  libmpfr-dev_4.2.1-1build1.1_arm64.deb
f69fec9640bd3a21d1346aa15867b6f7c66a426a15ff902d29e5fb07e7844294  libgmp-dev_6.3.0+dfsg-2ubuntu6.1_arm64.deb
SUMS
for d in *.deb; do dpkg-deb -x "$d" root; done

cm=/work/cache/cm
rm -rf "$cm" && mkdir -p "$cm"
case "${SOURCE:?}" in
  inria)
    git clone -q --filter=blob:none --no-checkout https://gitlab.inria.fr/core-math/core-math.git "$cm/repo"
    git -C "$cm/repo" -c advice.detachedHead=false checkout -q "${CORE_MATH_COMMIT:?}"
    test "$(git -C "$cm/repo" rev-parse HEAD)" = "$CORE_MATH_COMMIT"
    cp "$cm/repo/src/binary64/cbrt/cbrt.c" "$cm/cbrt.c"
    cp "$cm/repo/src/binary32/cbrt/cbrtf.c" "$cm/cbrtf.c"
    echo "core-math from gitlab.inria.fr/core-math/core-math at $CORE_MATH_COMMIT" > "$cm/SOURCE.txt" ;;
  glibc)
    web="https://sourceware.org/git/?p=glibc.git;a=blob_plain;hb=${GLIBC_COMMIT:?}"
    curl -fsS "$web;f=sysdeps/ieee754/dbl-64/s_cbrt.c" -o "$cm/cbrt.c"
    curl -fsS "$web;f=sysdeps/ieee754/flt-32/s_cbrtf.c" -o "$cm/cbrtf.c"
    (cd "$cm" && sha256sum -c <<'SUMS'
f761f3a49657dee22d15235a14a80fa59e984c48787f14a3764b58c60fcad1f5  cbrt.c
b0e625f03c7e37c73c3be7ebd47d333aefed68934760a8b9304844d3db95757f  cbrtf.c
SUMS
    )
    echo "core-math (via glibc git $GLIBC_COMMIT: cbrt.c from core-math 2863c7f2, cbrtf.c from core-math f7c7408d)" > "$cm/SOURCE.txt" ;;
  *) echo "SOURCE must be inria or glibc" >&2; exit 2 ;;
esac
cat "$cm/SOURCE.txt"
head -6 "$cm/cbrt.c"
