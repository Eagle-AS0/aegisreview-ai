#!/usr/bin/env bash
# Vercel build: stage the static shell into public/ for the CDN and
# cache-bust asset URLs with the git commit SHA (?v=<sha>).
#
# This script exists because vercel.json's buildCommand is schema-limited
# to 256 characters: the inline version of this logic reached 497 chars
# (commit 18027aa on arena/38483fe4) and Vercel rejected the deployment
# at config-validation time, before any build ran. Keep vercel.json's
# buildCommand a one-line call to this file.
set -eu

mkdir -p public/static
cp -r aegis/static/. public/static/
cp aegis/static/landing.html public/index.html
cp aegis/static/index.html public/app.html
cp aegis/static/admin.html public/admin.html

# Append ?v=<commit> to /static asset references in the staged HTML shells
# so a new deployment is never served a stale JS/CSS bundle from cache.
# Files that are not staged at the public root are skipped, not errors.
V="${VERCEL_GIT_COMMIT_SHA:-$(date -u +%Y%m%d%H%M%S)}"
for f in public/index.html public/app.html public/admin.html public/superadmin.html public/404.html; do
  if [ -f "$f" ]; then
    sed -E -i "s#(/static/[A-Za-z0-9_./-]+[.](js|css|png|svg|jpeg|jpg|ico|webp))([\"'])#\1?v=$V\3#g" "$f"
  fi
done
