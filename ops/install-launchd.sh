#!/bin/bash
# Install (or reinstall) the local job agent for the current user. Idempotent.
# It runs at 9:30, after the Claude session's 7:00 run, as a fallback: the session's schedule fires only while the
# session is idle, so a pending question once skipped five mornings. Summaries and the people report still happen.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
LABEL=dev.collect-hack-news.x-crawl
DEST="$HOME/Library/LaunchAgents/$LABEL.plist"
mkdir -p "$HOME/Library/LaunchAgents" "$REPO/private"
sed "s#__REPO__#$REPO#g" "$REPO/ops/launchd/$LABEL.plist" >"$DEST"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$DEST"
echo "installed $DEST (9:30 daily fallback: ingest + collect + summaries + people report; log: private/x-crawl.log)"
