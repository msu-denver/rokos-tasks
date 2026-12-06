#!/usr/bin/env bash
# File: publish-pages.sh
# Description: Publishes the loading page to the gh-pages branch (served at
#     https://msu-denver.github.io/rokos-tasks/). It copies the game's own
#     tokens.css and components.css so the page always matches the style
#     guide, and fills in the wake Function's and the game's URLs.
# Author(s): Tyler Black
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$HERE/../.." && pwd)"
source "$HERE/settings.sh"

require_pushed deploy/wake-page src/presentation/static/css
wake_host="$(function_host)"
[[ -n "$wake_host" ]] || { echo "No wake Function host" >&2; exit 1; }
site="$(mktemp -d)"
trap 'git -C "$REPO_ROOT" worktree remove --force "$site" 2>/dev/null || true' EXIT

git -C "$REPO_ROOT" fetch -q origin gh-pages 2>/dev/null || true
if git -C "$REPO_ROOT" rev-parse -q --verify origin/gh-pages >/dev/null; then
  git -C "$REPO_ROOT" worktree add -q -B gh-pages "$site" origin/gh-pages
else
  git -C "$REPO_ROOT" worktree add -q --orphan -b gh-pages "$site"
fi
find "$site" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +

mkdir -p "$site/css"
cp "$REPO_ROOT"/deploy/wake-page/{index.html,wake.js} "$site/"
cp "$REPO_ROOT"/deploy/wake-page/wake.css "$site/css/"
cp "$REPO_ROOT"/src/presentation/static/css/{tokens.css,components.css} \
  "$site/css/"
sed -e "s#__WAKE_URL__#https://$wake_host/api/wake#" \
  -e "s#__SITE_URL__#https://$SITE_HOST#" \
  "$REPO_ROOT/deploy/wake-page/config.js" > "$site/config.js"
touch "$site/.nojekyll"

git -C "$site" add -A
if git -C "$site" diff --cached --quiet; then
  echo "gh-pages is already up to date"
  exit 0
fi
git -C "$site" commit -q -m "chore(deploy): publish the loading page"
git -C "$site" push -q origin gh-pages
echo "Published: https://msu-denver.github.io/rokos-tasks/"
