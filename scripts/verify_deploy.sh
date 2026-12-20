#!/usr/bin/env bash
# Waits until Cloudflare Pages serves the given commit (read from /build.json).
set -uo pipefail
BASE="${1:?site base url}"; SHA="${2:?commit sha}"; LIMIT="${3:-900}"
end=$((SECONDS + LIMIT))
while [ $SECONDS -lt $end ]; do
  got="$(curl -fsS -H 'Cache-Control: no-cache' "${BASE%/}/build.json?t=$SECONDS" 2>/dev/null | python3 -c 'import sys,json;print(json.load(sys.stdin).get("commit",""))' 2>/dev/null || true)"
  if [ "$got" = "$SHA" ]; then
    echo "deployed: $BASE serves $SHA"
    for p in / /sitemap-index.xml /rss.xml /robots.txt; do
      code=$(curl -s -o /dev/null -w '%{http_code}' "${BASE%/}$p"); echo "$p -> $code"; [ "$code" = 200 ] || exit 2
    done
    exit 0
  fi
  echo "waiting for deployment (live: ${got:-none})"; sleep 30
done
echo "deployment of $SHA not visible after ${LIMIT}s"; exit 1
