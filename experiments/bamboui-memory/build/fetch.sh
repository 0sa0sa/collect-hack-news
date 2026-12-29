#!/usr/bin/env bash
# Network phase: shallow-clone every source at a pinned commit and verify it.
# Runs in the builder container as an unprivileged user; nothing is built or
# executed from the fetched trees here, except Dawn's own dependency fetcher
# (tools/fetch_dawn_dependencies.py), which only runs `git` on the commits
# pinned in Dawn's DEPS file.
set -euo pipefail
SRC=/work/cache/src
mkdir -p "$SRC"

pin() {  # pin <dir> <url> <commit>
  local dir="$SRC/$1" url="$2" rev="$3"
  if [ "$(git -C "$dir" rev-parse HEAD 2>/dev/null)" != "$rev" ]; then
    rm -rf "$dir"; mkdir -p "$dir"
    git -C "$dir" init -q
    git -C "$dir" fetch -q --depth 1 "$url" "$rev"
    git -C "$dir" -c advice.detachedHead=false checkout -q FETCH_HEAD
  fi
  test "$(git -C "$dir" rev-parse HEAD)" = "$rev"
  echo "pinned $1 $rev"
}

pin bamboui         https://github.com/Scrakk-Team/bamboui.git        e884c61662c8fdb6d9f8746970a2a2143275a2c2
pin dawn            https://github.com/google/dawn.git                5d740418dea3c204d82fc369305bd5f8c76f1d49
pin glfw            https://github.com/glfw/glfw.git                  7b6aead9fb88b3623e3b3725ebb42670cbe4c579  # 3.4
pin freetype        https://github.com/freetype/freetype.git          920c5502cc3ddda88f6c7d85ee834ac611bb11cc  # VER-2-13-2
pin harfbuzz        https://github.com/harfbuzz/harfbuzz.git          30485ee8c3d43c553afb9d78b9924cb71c8d2f19  # 8.5.0
pin tree-sitter     https://github.com/tree-sitter/tree-sitter.git    da6fe9beb4f7f67beb75914ca8e0d48ae48d6406  # v0.25.10
pin tree-sitter-cpp https://github.com/tree-sitter/tree-sitter-cpp.git f41e1a044c8a84ea9fa8577fdd2eab92ec96de02 # v0.23.4

# Dawn's third-party sources, each at the commit pinned in Dawn's DEPS.
cd "$SRC/dawn" && python3 tools/fetch_dawn_dependencies.py
du -sh "$SRC"
