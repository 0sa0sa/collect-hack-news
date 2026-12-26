#!/usr/bin/env bash
# build.sh glibc|core-math  ->  bin/lab-<impl>
# Same harness, same flags; only the cube root under test differs.
set -euo pipefail
impl=$1
D=/work/cache/deps/root
CFLAGS="-O2 -Wall -I$D/usr/include -I$D/usr/include/aarch64-linux-gnu"
LIBS="-lm -L/usr/lib/aarch64-linux-gnu -l:libmpfr.so.6 -l:libgmp.so.10"
mkdir -p bin
case $impl in
  glibc)
    gcc $CFLAGS -DIMPL_GLIBC src/cbrtlab.c -o bin/lab-glibc $LIBS ;;
  core-math)
    cm=/work/cache/cm
    # shim/: stand-ins for the few glibc-internal headers, used only when the
    # files came from glibc's git (their entry points are __cbrt / __cbrtf)
    gcc $CFLAGS -Ishim -D__cbrt=cr_cbrt -c "$cm/cbrt.c" -o bin/cr_cbrt.o
    gcc $CFLAGS -Ishim -D__cbrtf=cr_cbrtf -c "$cm/cbrtf.c" -o bin/cr_cbrtf.o
    gcc $CFLAGS -DIMPL_COREMATH src/cbrtlab.c bin/cr_cbrt.o bin/cr_cbrtf.o -o bin/lab-core-math $LIBS ;;
  *) echo "usage: build.sh glibc|core-math" >&2; exit 2 ;;
esac
# which cbrt does the binary actually call?
nm -D --undefined-only "bin/lab-$impl" | grep -E ' (cbrtf?)(@|$)' || echo "libm cbrt/cbrtf: not imported"
nm "bin/lab-$impl" | grep -E ' T cr_cbrtf?$' || echo "cr_cbrt/cr_cbrtf: not linked in"
echo "built bin/lab-$impl"
