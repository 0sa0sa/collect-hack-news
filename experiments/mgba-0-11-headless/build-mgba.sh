#!/usr/bin/env bash
# Build one mGBA tag from source (offline): Lua 5.4.7 + static libmgba + the
# version's command-line tools. Same flags for both versions; only the tool differs
# (0.10.5 has mgba-rom-test, 0.11.0 replaced it with mgba-headless).
set -euo pipefail
C=${1:?cache dir}; V=${2:?version}; B=$C/build/$V
CMAKE=$C/py/cmake/data/bin/cmake
rm -rf "$B" && mkdir -p "$B"
# Lua (mGBA's scripting engine), static, from the checked tarball.
tar -xzf "$C/lua-5.4.7.tar.gz" -C "$B"
make -s -C "$B/lua-5.4.7/src" -j2 liblua.a MYCFLAGS="-fPIC -DLUA_USE_LINUX" >/dev/null
case $V in
  0.10.*) TOOL=(-DBUILD_ROM_TEST=ON) ;;
  *)      TOOL=(-DBUILD_HEADLESS=ON) ;;
esac
"$CMAKE" -S "$C/mgba-$V" -B "$B/obj" -DCMAKE_BUILD_TYPE=Release -DBUILD_LTO=OFF \
  -DBUILD_QT=OFF -DBUILD_SDL=OFF -DBUILD_GL=OFF -DBUILD_GLES2=OFF -DBUILD_GLES3=OFF -DUSE_EPOXY=OFF \
  -DUSE_FFMPEG=OFF -DUSE_ZLIB=OFF -DUSE_MINIZIP=OFF -DUSE_PNG=OFF -DUSE_LIBZIP=OFF -DUSE_SQLITE3=OFF \
  -DUSE_ELF=OFF -DUSE_LZMA=OFF -DUSE_DISCORD_RPC=OFF -DUSE_EDITLINE=OFF -DUSE_JSON_C=OFF -DUSE_FREETYPE=OFF \
  -DM_CORE_GB=OFF -DBUILD_STATIC=ON -DBUILD_SHARED=OFF -DBUILD_PERF=ON "${TOOL[@]}" \
  -DUSE_LUA=5.4 -DLUA_INCLUDE_DIR="$B/lua-5.4.7/src" -DLUA_LIBRARY="$B/lua-5.4.7/src/liblua.a" \
  >"$B/cmake.log" 2>&1 || { tail -30 "$B/cmake.log"; exit 1; }
grep -E "Lua:|Scripting|Debuggers" "$B/cmake.log" | sed 's/^-- *//' || true
"$CMAKE" --build "$B/obj" -j2 >"$B/build.log" 2>&1 || { grep -m5 -B2 -A8 "error" "$B/build.log"; exit 1; }
# The suite driver in C (identical source for both versions).
# Same feature defines libmgba itself was compiled with, or struct layouts differ.
DEFS=$(sed -n 's/^C_DEFINES = //p' "$B/obj/CMakeFiles/mgba.dir/flags.make" | tr ' ' '\n' | grep -v LUA_VERSION_ONLY | tr '\n' ' ')
case $V in 0.11.*) DEFS="$DEFS -DMGBA_011" ;; esac
gcc -O2 $DEFS -I"$C/mgba-$V/include" -I"$B/obj/include" "$(dirname "$0")/harness/suite-run.c" \
  "$B/obj/libmgba.a" "$B/lua-5.4.7/src/liblua.a" -lm -lpthread -ldl -o "$B/suite-run"
find "$B/obj" "$B" -maxdepth 2 -type f -perm -u+x \( -name 'mgba-*' -o -name suite-run \) | sort | sed "s#^$B/#built: #"
