#!/bin/bash
# Install (or reinstall) the local job agent (every morning at 7:00) (X crawl + pick summaries) for the current user. Idempotent.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
LABEL=dev.collect-hack-news.x-crawl
DEST="$HOME/Library/LaunchAgents/$LABEL.plist"
mkdir -p "$HOME/Library/LaunchAgents" "$REPO/private"
sed "s#__REPO__#$REPO#g" "$REPO/ops/launchd/$LABEL.plist" >"$DEST"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$DEST"
echo "installed $DEST (7:00 daily: x crawl + collect + pick summaries; log: private/x-crawl.log)"
