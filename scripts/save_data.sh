#!/usr/bin/env bash
# Replace the "data" branch with ONE fresh commit that holds the data folder.
# History never builds up, so the repository stays small forever.
# Usage: bash scripts/save_data.sh <remote-url> [data-folder]
set -euo pipefail
REMOTE_URL="$1"
DIR="${2:-data}"
cd "$DIR"
rm -rf .git
git init -q -b data
git config user.name "news-bot"
git config user.email "news-bot@users.noreply.github.com"
git add -A
git commit -q -m "data $(date -u +%Y-%m-%dT%H:%MZ)"
git remote add origin "$REMOTE_URL"
if [ -n "${GH_TOKEN:-}" ]; then
  AUTH="$(printf 'x-access-token:%s' "$GH_TOKEN" | base64 | tr -d '\n')"
  git -c "http.extraheader=AUTHORIZATION: basic ${AUTH}" push -q --force origin data
else
  git push -q --force origin data
fi
echo "Saved data branch."
