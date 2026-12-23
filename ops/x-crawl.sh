#!/bin/bash
# The local job: the Claude session runs it at 7:00 after capturing X; launchd runs it again at 9:30 as a fallback
# (ops/launchd/dev.collect-hack-news.x-crawl.plist). Safe to run by hand; the lock keeps runs apart.
# X ingest -> have CI collect now and pull its data -> summarize the latest day's picks -> overview slides -> read them aloud -> commit and
# push data/x/, data/people/, data/summaries/, data/slides/ and data/narration.json only. A failed crawl does not stop the summaries; the job still exits non-zero afterwards.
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
# posts of the accounts in config/people.toml (LLM companies and AI tools, formal methods and verification people, engineers), captured the same way (ops/x-people.js) -> data/people/<day>.json
uv run digest people report || { echo "people report failed (exit $?)"; status=1; }

if [ "$(git branch --show-current)" != "main" ]; then
  echo "not on main; leaving data uncommitted"; exit "$status"
fi
# fresh items first: CI is the only writer of data/daily, so ask it to collect now and wait (GitHub's schedule runs late or not at all)
since=$(date -u +%Y-%m-%dT%H:%M:%SZ)
if gh workflow run digest.yml >/dev/null; then
  run=""
  for _ in $(seq 1 12); do
    sleep 5
    run=$(gh run list --workflow digest.yml --event workflow_dispatch -L 1 --json databaseId,createdAt -q ".[] | select(.createdAt >= \"$since\") | .databaseId")
    [ -n "$run" ] && break
  done
  if [ -n "$run" ]; then gh run watch "$run" --exit-status >/dev/null || echo "collect run $run failed; summarizing what is there"
  else echo "collect run did not start; summarizing what is there"; fi
else
  echo "could not start the collect run; summarizing what is there"
fi
git pull --rebase --autostash origin main || { echo "pull failed"; exit 1; }

# yesterday first: scheduled collects kept changing its 30 items after yesterday's run; today it is final
uv run digest summarize --date "$(TZ=Asia/Tokyo date -v-1d +%F)" || { echo "summarize (yesterday) failed (exit $?)"; status=1; }
uv run digest summarize || { echo "summarize failed (exit $?)"; status=1; }
# one-page overview slide for each new summary
uv run digest slides || { echo "slides failed (exit $?)"; status=1; }
# read new summaries aloud; each mp3 is uploaded to the media release before data/narration.json lists it
uv run digest narrate || { echo "narrate failed (exit $?)"; status=1; }

paths=()
for p in data/x data/people data/summaries data/slides data/narration.json; do [ -e "$p" ] && paths+=("$p"); done
[ ${#paths[@]} -gt 0 ] || { echo "no local data"; exit "$status"; }
git add -- "${paths[@]}"
if git diff --cached --quiet -- "${paths[@]}"; then
  echo "no data changes"; exit "$status"
fi
# commit only these paths even if others are staged; author = the repo's git identity
git commit -m "data: local job $(date -u +%Y-%m-%dT%H:%MZ)" -- "${paths[@]}" || exit 1
# rebases on what CI pushed meanwhile, then pushes only if gitleaks, authors, privacy and media checks pass
ops/push.sh || { echo "push.sh stopped; the commit stays local"; exit 1; }
exit "$status"
