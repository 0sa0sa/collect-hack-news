#!/usr/bin/env bash
# Push main only when every pre-push check passes: rebase on origin, gitleaks over the
# unpushed commits, commit authors are the noreply address, the privacy gate, and every
# image and video posts reference is published. Any failure stops before `git push`.
set -euo pipefail
cd "$(dirname "$0")/.."
NOREPLY=34133484+0sa0sa@users.noreply.github.com
git pull -q --rebase --autostash
[ -n "$(git log origin/main..HEAD --format=%h)" ] || { echo "nothing to push"; exit 0; }
docker run --rm -v "$PWD:/repo" zricethezav/gitleaks:latest git /repo --log-opts="origin/main..HEAD" --no-banner --redact
bad=$(git log origin/main..HEAD --format=%ae | grep -vx "$NOREPLY" || true)
[ -z "$bad" ] || { echo "commit author is not $NOREPLY"; exit 1; }
uv run python -c "
import sys; from pathlib import Path; from digest.privacy import find_leaks
leaks = find_leaks(Path('.')); print(*leaks, sep='\n'); sys.exit(1 if leaks else 0)"
uv run digest media check
git push -q origin main
echo "pushed $(git rev-parse --short HEAD)"
