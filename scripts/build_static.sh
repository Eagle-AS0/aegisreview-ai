#!/usr/bin/env bash
# Vercel build step: stage static files + cache-bust HTML asset references.
#
# Called by vercel.json buildCommand ("bash scripts/build_static.sh" — the
# inline version exceeded the 256-char schema limit). Behavior is identical
# to what shipped in PR #69:
#   1. copy aegis/static/* into public/ (Vercel serves it from the filesystem)
#   2. rewrite /static/<asset> refs in the copied HTML shells to
#      /static/<asset>?v=<commit-sha> so every deploy gets fresh asset URLs
#      (the /static/* edge cache is 1h + SWR; see tracker PR-005)
# Idempotent: the sed captures the closing quote, and the SHA contains no
# dots, so a second pass cannot double-bust.
set -euo pipefail

mkdir -p public/static
cp -r aegis/static/. public/static/
cp aegis/static/landing.html public/index.html
cp aegis/static/index.html public/app.html
cp aegis/static/admin.html public/admin.html

V="${VERCEL_GIT_COMMIT_SHA:-$(date -u +%Y%m%d%H%M%S)}"

for f in public/index.html public/app.html public/admin.html \
         public/superadmin.html public/404.html; do
  if [ -f "$f" ]; then
    sed -E -i "s#(/static/[A-Za-z0-9_./-]+[.](js|css|png|svg|jpeg|jpg|ico|webp))([\"'])#\1?v=$V\3#g" "$f"
  fi
done

echo "build_static: busted assets with v=$V"
