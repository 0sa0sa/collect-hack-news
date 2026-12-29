#!/usr/bin/env bash
# Offline phase (--network none): build BamboUI's random_bench example
# against the Dawn built from source. Every dependency CMake would download
# (GLFW, FreeType, HarfBuzz, tree-sitter) is pointed at the commit-pinned
# clones from fetch.sh, and FetchContent is told to stay disconnected.
set -euo pipefail
SRC=/work/cache/src
B=/work/cache/build/bamboui
JOBS=${JOBS:-2}
# Prebuilt binaries committed to the repository are not used: delete them so
# the build cannot pick them up (GLFW is built from source below).
rm -rf "$SRC/bamboui/third_party/glfw/lib" "$SRC/bamboui/assets/fonts/bamboo_font_blob.o" "$SRC/bamboui/tools/__pycache__"
# BamboUI looks for Tint at third_party/dawn/bin/tint (where its prebuilt
# Dawn package would put it); point that at the Tint built from source.
mkdir -p "$SRC/bamboui/third_party/dawn/bin"
cp /work/cache/prefix/dawn/bin/tint "$SRC/bamboui/third_party/dawn/bin/tint"
cmake -S "$SRC/bamboui" -B "$B" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DBAMBOO_DAWN_MODE=local -DBAMBOO_DAWN_ROOT=/work/cache/prefix/dawn \
  -DBAMBOO_TREESITTER_ROOT="$SRC" \
  -DBAMBOO_IME_IBUS=OFF \
  -DFETCHCONTENT_FULLY_DISCONNECTED=ON \
  -DFETCHCONTENT_SOURCE_DIR_BAMBOO_GLFW="$SRC/glfw" \
  -DFETCHCONTENT_SOURCE_DIR_BAMBOO_FREETYPE="$SRC/freetype" \
  -DFETCHCONTENT_SOURCE_DIR_BAMBOO_HARFBUZZ="$SRC/harfbuzz" \
  > /work/cache/logs/bamboui-configure.log 2>&1
cmake --build "$B" -j "$JOBS" --target bamboo_random_bench_example > /work/cache/logs/bamboui-build.log 2>&1
ls -la "$B/bamboo_random_bench_example" "$B/libbamboo.so"
