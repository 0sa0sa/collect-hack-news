#!/bin/bash
# One X crawl, then commit and push data/x/ only. Run by launchd every 6 hours
# (ops/launchd/dev.collect-hack-news.x-crawl.plist); safe to run by hand.
set -uo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO" || exit 1
export PATH="$HOME/.local/share/mise/shims:$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
mkdir -p private
exec >>private/x-crawl.log 2>&1
echo "== $(date -u +%Y-%m-%dT%H:%M:%SZ) x crawl"

uv run digest x crawl || { echo "crawl failed (exit $?)"; exit 1; }

if [ "$(git branch --show-current)" != "main" ]; then
  echo "not on main; leaving data/x uncommitted"; exit 0
fi
git pull --rebase --autostash origin main || { echo "pull failed"; exit 1; }
git add data/x
if git diff --cached --quiet -- data/x; then
  echo "no data/x changes"; exit 0
fi
# commit only data/x even if other paths are staged; author = the repo's git identity
git commit -m "data: x crawl $(date -u +%Y-%m-%dT%H:%MZ)" -- data/x || exit 1
git push origin HEAD:main || { echo "push failed"; exit 1; }
