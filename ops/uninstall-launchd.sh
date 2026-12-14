#!/bin/bash
# Stop and remove the X crawl agent.
set -uo pipefail
LABEL=dev.collect-hack-news.x-crawl
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
rm -f "$HOME/Library/LaunchAgents/$LABEL.plist"
echo "uninstalled $LABEL"
