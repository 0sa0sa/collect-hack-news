#!/usr/bin/env bash
# Runs inside the sandbox container before scenario.py.
# 1. Installs the skill into a scratch project with the command from the project page.
# 2. Writes what it installed to /work/out/install.txt (owner handle and $HOME masked).
# 3. Serves the demo pages on 127.0.0.1:8000 for the recorder.
set -uo pipefail
export DO_NOT_TRACK=1 DISABLE_TELEMETRY=1 npm_config_update_notifier=false npm_config_fund=false
mkdir -p "$HOME" /tmp/scratch && cd /tmp/scratch
out=/work/out/install.txt
repo=https://github.com/LeoStehlik/no-slop-ui

clean() {  # strip ANSI/cursor codes, mask the repo owner handle and $HOME
  sed -E -e 's/\x1b\[[0-9;?]*[A-Za-z]//g' -e 's/((◒|◐|◓|◑)  Cloning repository…\.?)+//g' -e 's/LeoStehlik/<owner>/gI' -e "s#$HOME#\$HOME#g"
}

{
  echo "# node $(node -v), npm $(npm -v)"
  echo
  echo '$ npx skills@1.10.1 add <repo> --skill no-slop-ui      # exact command, stdin closed'
  timeout 90 npx -y skills@1.10.1 add "$repo" --skill no-slop-ui </dev/null 2>&1
  echo "[exit $?]"
  if [ ! -f .claude/skills/no-slop-ui/SKILL.md ]; then
    echo
    echo '$ npx skills@1.10.1 add <repo> --skill no-slop-ui --agent claude-code -y   # non-interactive retry'
    timeout 90 npx -y skills@1.10.1 add "$repo" --skill no-slop-ui --agent claude-code -y </dev/null 2>&1
    echo "[exit $?]"
  fi
  echo
  echo "## files written under the scratch project (lines for text, bytes for images)"
  find . -path ./node_modules -prune -o -type f -print | sort | while read -r f; do
    case "$f" in
      *.png|*.jpg) printf '%8s B  %s\n' "$(wc -c <"$f")" "$f" ;;
      *) printf '%8s L  %s\n' "$(wc -l <"$f")" "$f" ;;
    esac
  done
  echo
  echo "## skills-lock.json"
  cat skills-lock.json 2>/dev/null
  echo
  echo "## SKILL.md front matter"
  sed -n '1,6p' .claude/skills/no-slop-ui/SKILL.md 2>/dev/null
} 2>&1 | clean >"$out"
echo "install log: $(wc -l <"$out") lines"

mkdir -p /tmp/site && cp /work/exp/*.html /tmp/site/
python3 -m http.server 8000 --bind 127.0.0.1 -d /tmp/site >/dev/null 2>&1 &
for _ in $(seq 50); do curl -sf -o /dev/null http://127.0.0.1:8000/after.html && break; sleep 0.1; done
