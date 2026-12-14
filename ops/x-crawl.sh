#!/bin/bash
# The local job, run by launchd every 6 hours (ops/launchd/dev.collect-hack-news.x-crawl.plist); safe to run by hand.
# X ingest -> pull the CI-collected data -> summarize the latest day's picks -> overview slides -> read them aloud -> commit and
# push data/x/, data/summaries/, data/slides/ and data/narration.json only. A failed crawl does not stop the summaries; the job still exits non-zero afterwards.
set -uo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO" || exit 1
export PATH="$HOME/.local/share/mise/shims:$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
mkdir -p private
exec >>private/x-crawl.log 2>&1
echo "== $(date -u +%Y-%m-%dT%H:%M:%SZ) local job"
# launchd and the Claude session's schedule both run this; only one at a time
LOCK=private/local-job.lock
if ! mkdir "$LOCK" 2>/dev/null; then echo "another run holds $LOCK; skipping"; exit 0; fi
trap 'rmdir "$LOCK"' EXIT
status=0

# X posts arrive as snapshots taken in the operator's own Chrome (ops/x-snapshot.js); ingest whatever is waiting.
uv run digest x ingest || { status=$?; echo "x ingest failed (exit $status); summarizing anyway"; }

if [ "$(git branch --show-current)" != "main" ]; then
  echo "not on main; leaving data uncommitted"; exit "$status"
fi
git pull --rebase --autostash origin main || { echo "pull failed"; exit 1; }

uv run digest summarize || { echo "summarize failed (exit $?)"; status=1; }
# one-page overview slide for each new summary
uv run digest slides || { echo "slides failed (exit $?)"; status=1; }
# read new summaries aloud; each mp3 is uploaded to the media release before data/narration.json lists it
uv run digest narrate || { echo "narrate failed (exit $?)"; status=1; }

paths=()
for p in data/x data/summaries data/slides data/narration.json; do [ -e "$p" ] && paths+=("$p"); done
[ ${#paths[@]} -gt 0 ] || { echo "no local data"; exit "$status"; }
git add -- "${paths[@]}"
if git diff --cached --quiet -- "${paths[@]}"; then
  echo "no data changes"; exit "$status"
fi
# commit only these paths even if others are staged; author = the repo's git identity
git commit -m "data: local job $(date -u +%Y-%m-%dT%H:%MZ)" -- "${paths[@]}" || exit 1
# summarizing takes minutes; CI may have pushed meanwhile
git pull --rebase --autostash origin main || { echo "pull failed"; exit 1; }
git push origin HEAD:main || { echo "push failed"; exit 1; }
exit "$status"
