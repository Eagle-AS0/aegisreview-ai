"""Vercel serverless entrypoint.

Vercel detects this file as a Python function and runs the ASGI app behind
it. All routes (/, /app, /static fallback, /api/*) are served by this single
function; static assets are additionally copied to public/static at build
time so the CDN serves them directly.
"""
from aegis.api.app import app  # noqa: F401  (Vercel looks for `app`)
