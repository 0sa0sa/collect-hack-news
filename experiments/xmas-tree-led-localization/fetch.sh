#!/usr/bin/env bash
# The only phase with network. Idempotent: reruns reuse /work/cache.
# 1) numpy + scipy wheels pinned by sha256 (no sdists, no build, no install scripts)
# 2) the club's Jelkulator repository at one commit; position_calculator.py checked by sha256
set -euo pipefail
c=/work/cache
if [ ! -f "$c/py/.ok" ]; then
  rm -rf "$c/py"
  pip install --quiet --disable-pip-version-check --no-deps --only-binary=:all: --require-hashes --no-compile --target "$c/py" -r requirements.txt
  touch "$c/py/.ok"
fi
if [ ! -d "$c/jelkulator/.git" ]; then
  git init -q "$c/jelkulator"
  git -C "$c/jelkulator" fetch -q --depth 1 https://github.com/Jelka-FMF/Jelkulator "$(cat JELKULATOR_COMMIT)"
  git -C "$c/jelkulator" -c advice.detachedHead=false checkout -q FETCH_HEAD
fi
test "$(git -C "$c/jelkulator" rev-parse HEAD)" = "$(cat JELKULATOR_COMMIT)"
echo "4faf21c04fdd388de2fdbf63be22a9bcfa4fe186291b0e772196e80c52d8abc8  $c/jelkulator/position_calculator.py" | sha256sum -c -
du -sh "$c/py" "$c/jelkulator"
