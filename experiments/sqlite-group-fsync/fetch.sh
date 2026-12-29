#!/usr/bin/env bash
# The only phase with network. Crates from crates.io as pinned in bench/Cargo.lock, and the
# Obelisk source at tag v0.43.0 (checked against the commit the tag points to). Obelisk is not
# built: it is read in a step to show the parts this experiment reimplements.
set -euo pipefail
C=${1:?cache dir}
here=$(cd "$(dirname "$0")" && pwd)
(cd "$here/bench" && cargo fetch --locked)
dir="$C/obelisk-0.43.0"
if [ ! -d "$dir/.git" ]; then
  git -c advice.detachedHead=false clone -q --depth 1 --branch v0.43.0 https://github.com/obeli-sk/obelisk.git "$dir"
fi
got=$(git -C "$dir" rev-parse HEAD)
[ "$got" = af8541686fbafb749ded1b434e4ee7b3da8d101a ] || { echo "FETCH FAIL: obelisk is $got"; exit 1; }
echo "ok obelisk v0.43.0 @ $got"
