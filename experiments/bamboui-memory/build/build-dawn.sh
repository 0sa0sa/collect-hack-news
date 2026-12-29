#!/usr/bin/env bash
# Offline phase (--network none): build Dawn (WebGPU) from source, Vulkan
# backend only, X11 only, no GL/D3D/Metal, no tests/samples, as the static
# monolithic library BamboUI links (dawn::webgpu_dawn), plus the `tint`
# shader compiler BamboUI runs at build time.
set -euo pipefail
SRC=/work/cache/src/dawn
B=/work/cache/build/dawn
P=/work/cache/prefix/dawn
JOBS=${JOBS:-2}
cmake -S "$SRC" -B "$B" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=clang-18 -DCMAKE_CXX_COMPILER=clang++-18 \
  -DCMAKE_EXE_LINKER_FLAGS=-fuse-ld=lld-18 -DCMAKE_SHARED_LINKER_FLAGS=-fuse-ld=lld-18 \
  -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
  -DCMAKE_INSTALL_PREFIX="$P" \
  -DDAWN_FETCH_DEPENDENCIES=OFF \
  -DDAWN_BUILD_MONOLITHIC_LIBRARY=STATIC \
  -DDAWN_ENABLE_INSTALL=ON \
  -DDAWN_BUILD_SAMPLES=OFF -DDAWN_BUILD_TESTS=OFF -DDAWN_BUILD_BENCHMARKS=OFF \
  -DDAWN_BUILD_PROTOBUF=OFF -DDAWN_BUILD_NODE_BINDINGS=OFF \
  -DTINT_BUILD_TESTS=OFF -DTINT_BUILD_CMD_TOOLS=ON -DTINT_BUILD_BENCHMARKS=OFF \
  -DTINT_BUILD_IR_BINARY=OFF -DTINT_BUILD_FUZZERS=OFF \
  -DDAWN_ENABLE_VULKAN=ON -DDAWN_ENABLE_NULL=OFF \
  -DDAWN_ENABLE_OPENGLES=OFF -DDAWN_ENABLE_DESKTOP_GL=OFF \
  -DDAWN_USE_WAYLAND=OFF -DDAWN_USE_X11=ON -DDAWN_USE_GLFW=OFF \
  -DDAWN_USE_BUILT_DXC=OFF \
  > /work/cache/logs/dawn-configure.log 2>&1
cmake --build "$B" -j "$JOBS" > /work/cache/logs/dawn-build.log 2>&1
# BamboUI compiles its WGSL shaders to SPIR-V at build time with Dawn's
# `tint` command-line tool; it is built here from the same Dawn sources.
cmake --build "$B" -j "$JOBS" --target tint >> /work/cache/logs/dawn-build.log 2>&1
cmake --install "$B" > /work/cache/logs/dawn-install.log 2>&1
mkdir -p "$P/bin" && cp "$(find "$B" -maxdepth 2 -type f -name tint -perm -u+x | head -1)" "$P/bin/tint"
ls "$P"/lib*/libwebgpu_dawn.a "$P/bin/tint"
