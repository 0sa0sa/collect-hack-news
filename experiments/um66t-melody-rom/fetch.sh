#!/usr/bin/env bash
# Network phase (the only one). Two downloads, both checked against a fixed sha256:
#   1. the one Hacker News post (item 51039205) from the official HN API, public data, saved once
#      to /work/cache and never fetched again (later runs only re-check the saved copy);
#   2. the numpy 2.3.5 wheel (cp312, aarch64) from PyPI, installed with --require-hashes.
# Nothing fetched here is executed during the fetch.
set -euo pipefail
C=/work/cache
ARCH=$(dpkg --print-architecture)
[ "$ARCH" = arm64 ] || { echo "only the arm64 numpy wheel hash is pinned (got $ARCH)"; exit 1; }

POST=$C/hn-51039205.json
POST_SHA=01f19fe68d06be3c425882f8a2d60ed6c1a2814cd72c7abe517b3f959dab0784
if [ ! -f "$POST" ]; then
  curl -fsSL https://hacker-news.firebaseio.com/v0/item/51039205.json -o "$POST.tmp"
  mv "$POST.tmp" "$POST"
fi
echo "$POST_SHA  $POST" | sha256sum -c -

if [ ! -d $C/py/numpy ]; then
  rm -rf $C/py.tmp
  pip install -q --no-cache-dir --only-binary :all: --require-hashes --no-deps --target $C/py.tmp -r requirements.txt
  mv $C/py.tmp $C/py
fi
ls $C/py | grep dist-info
