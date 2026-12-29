#!/usr/bin/env bash
# Offline build of the bench (rusqlite 0.41.1 with bundled SQLite) and the LD_PRELOAD fsync shim.
set -euo pipefail
(cd bench && cargo build --release --locked --offline 2>&1 | grep -E "Compiling (rusqlite|libsqlite3-sys|gf)|Finished|warning|error")
gcc -O2 -Wall -shared -fPIC -o /tmp/slowfsync.so shim/slowfsync.c -ldl
echo "SQLite $(grep -m1 '#define SQLITE_VERSION ' /work/cache/cargo/registry/src/*/libsqlite3-sys-0.39.1/sqlite3/sqlite3.c | awk '{print $3}' | tr -d '"'), shim built: $(ls -l /tmp/slowfsync.so | awk '{print $5}') bytes"
