#!/usr/bin/env bash
# Copy the scripts and styles of the version now live into a new build.
# Usage: keep_last_assets.sh site/dist
set -euo pipefail
live=https://sarthak-sharma2003.github.io/fpl-ai-scout
for page in "" ucl/; do
  # the query skips the copy GitHub's own servers keep
  html=$(curl -fsS "$live/$page?fresh=$(date +%s)")
  for file in $(grep -oE 'assets/[A-Za-z0-9_-]+\.(js|css)' <<<"$html"); do
    [ -e "$1/$page$file" ] && continue
    curl -fsS -o "$1/$page$file" "$live/$page$file"
    echo "kept $page$file"
  done
done
