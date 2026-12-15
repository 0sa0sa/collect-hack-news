#!/usr/bin/env bash
# The only script with network (steps.toml [fetch]). Builds the pinned tools into
# /work/cache/tools (host .cache/term/jxl-art-tiny-files/), once: a stamp skips the rebuild.
#   libjxl  v0.13.0 (commit 5a7da834...)  jxl_from_tree, cjxl, djxl   source, official GitHub repo
#   libwebp v1.6.0  (commit 4fa21912...)  cwebp, dwebp                  source, chromium.googlesource.com
#   oxipng  10.2.1                        cargo install --locked        source, crates.io
#   jxl-oxide-cli 0.12.6                  a second, independent JXL decoder (Rust), crates.io
#   CMake   3.31.12 linux-aarch64         build tool only               Kitware release, SHA-256 checked
set -euo pipefail
C=/work/cache
T=$C/tools
STAMP=$T/.stamp-v2
if [ -f "$STAMP" ]; then echo "tools already built: $(cat "$STAMP")"; exit 0; fi
mkdir -p "$T/bin" "$C/src"
JOBS=2

# CMake (build tool). Kitware's official binary release, checked against the published SHA-256.
CM=cmake-3.31.12-linux-aarch64
if [ ! -x "$C/src/$CM/bin/cmake" ]; then
  curl -fsSL -o "$C/src/$CM.tar.gz" "https://github.com/Kitware/CMake/releases/download/v3.31.12/$CM.tar.gz"
  echo "83f8fd91d2038a56556e1400390fcfe42f79602940c494f6c6f1cdae7f9e7f40  $C/src/$CM.tar.gz" | sha256sum -c -
  tar -C "$C/src" -xzf "$C/src/$CM.tar.gz"
fi
export PATH="$C/src/$CM/bin:$PATH"

clone() {  # url tag commit dir [submodules...]
  local url=$1 tag=$2 commit=$3 dir=$4; shift 4
  if [ ! -d "$dir/.git" ]; then git clone -q --depth 1 --branch "$tag" "$url" "$dir"; fi
  test "$(git -C "$dir" rev-parse HEAD)" = "$commit" || { echo "unexpected commit in $dir" >&2; exit 1; }
  if [ $# -gt 0 ]; then git -C "$dir" submodule update -q --init --depth 1 "$@"; fi
}

# libjxl: only the submodules the three tools need (no testdata, no gtest).
clone https://github.com/libjxl/libjxl v0.13.0 5a7da83447212fe4900fc29ce97430b881caa67e "$C/src/libjxl" \
  third_party/highway third_party/brotli third_party/skcms third_party/libpng
cmake -S "$C/src/libjxl" -B "$C/src/libjxl-build" -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF \
  -DBUILD_SHARED_LIBS=OFF -DJPEGXL_ENABLE_DEVTOOLS=ON -DJPEGXL_ENABLE_BENCHMARK=OFF \
  -DJPEGXL_ENABLE_EXAMPLES=OFF -DJPEGXL_ENABLE_MANPAGES=OFF -DJPEGXL_ENABLE_DOXYGEN=OFF \
  -DJPEGXL_ENABLE_JNI=OFF -DJPEGXL_ENABLE_SJPEG=OFF -DJPEGXL_ENABLE_OPENEXR=OFF \
  -DJPEGXL_ENABLE_JPEGLI=OFF -DJPEGXL_BUNDLE_LIBPNG=OFF -DJPEGXL_ENABLE_PLUGINS=OFF > "$C/src/libjxl-cmake.log"
cmake --build "$C/src/libjxl-build" -j "$JOBS" --target jxl_from_tree cjxl djxl
cp "$C/src/libjxl-build/tools/jxl_from_tree" "$C/src/libjxl-build/tools/cjxl" "$C/src/libjxl-build/tools/djxl" "$T/bin/"

# pngdec: our 30-line PNG decoder, linked against the image's own libpng (Ubuntu 24.04 libpng16-16t64,
# runtime only: the headers come from libjxl's pinned libpng submodule, same 1.6 API).
PNGSRC="$C/src/libjxl/third_party/libpng"
mkdir -p "$C/src/pngconf" && cp "$PNGSRC/scripts/pnglibconf.h.prebuilt" "$C/src/pngconf/pnglibconf.h"
gcc -O2 -o "$T/bin/pngdec" pngdec.c -I"$PNGSRC" -I"$C/src/pngconf" /usr/lib/$(uname -m)-linux-gnu/libpng16.so.16

# libwebp: cwebp/dwebp only (PNM in and out, no libpng needed).
clone https://chromium.googlesource.com/webm/libwebp v1.6.0 4fa21912338357f89e4fd51cf2368325b59e9bd9 "$C/src/libwebp"
cmake -S "$C/src/libwebp" -B "$C/src/libwebp-build" -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF \
  -DWEBP_BUILD_ANIM_UTILS=OFF -DWEBP_BUILD_GIF2WEBP=OFF -DWEBP_BUILD_IMG2WEBP=OFF -DWEBP_BUILD_VWEBP=OFF \
  -DWEBP_BUILD_WEBPINFO=OFF -DWEBP_BUILD_WEBPMUX=OFF -DWEBP_BUILD_EXTRAS=OFF -DWEBP_BUILD_LIBWEBPMUX=OFF \
  -DWEBP_BUILD_CWEBP=ON -DWEBP_BUILD_DWEBP=ON > "$C/src/libwebp-cmake.log"
cmake --build "$C/src/libwebp-build" -j "$JOBS" --target cwebp dwebp
cp "$C/src/libwebp-build/cwebp" "$C/src/libwebp-build/dwebp" "$T/bin/"

# oxipng from crates.io, dependency versions locked by its own Cargo.lock.
cargo install -q --locked oxipng --version 10.2.1 --root "$C/src/oxipng"
cp "$C/src/oxipng/bin/oxipng" "$T/bin/"

# jxl-oxide: an independent JPEG XL decoder written in Rust, used only to cross-check djxl's pixels.
cargo install -q --locked jxl-oxide-cli --version 0.12.6 --root "$C/src/jxl-oxide"
cp "$C/src/jxl-oxide/bin/jxl-oxide" "$T/bin/"

"$T/bin/cjxl" --version | head -1 > "$STAMP"
ls -l "$T/bin" && echo "built: $(cat "$STAMP")"
