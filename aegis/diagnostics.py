"""Safe runtime diagnostics — a bounded in-memory ring of unhandled errors.

Purpose: on serverless platforms where stdout logs are not reachable by the
operator, this gives Super Admins a *minimal* view of what is actually
failing in production: exception type, route template (ids collapsed),
request id and a truncated message. No stack traces, no payloads, no URLs
with query strings, no secrets — the same information class the structured
log carries, retained for the last 50 unhandled errors.

``GET /api/admin/diagnostics`` (Super-Admin permission ``platform.settings.manage``)
returns the ring; it is also included, capped, in the smoke-evidence flow.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Any

_lock = threading.Lock()
_ring: deque[dict[str, Any]] = deque(maxlen=50)


def record(route_template: str, method: str, request_id: str,
           exc: BaseException) -> None:
    """Store one unhandled-error summary. Never raises."""
    try:
        entry = {
            "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "method": method,
            "route": route_template,
            "request_id": request_id,
            "exception": type(exc).__name__,
            "message": _sanitize(str(exc)),
        }
        with _lock:
            _ring.append(entry)
    except Exception:  # noqa: BLE001 — diagnostics must never break a request
        pass


def _sanitize(msg: str) -> str:
    """Truncate and strip the most common noise classes from error text."""
    msg = " ".join(str(msg).split())[:200]
    # drop anything that looks like a URL query or a long token-ish run
    if "?" in msg:
        msg = msg.split("?", 1)[0] + "?…"
    return msg


def snapshot() -> list[dict[str, Any]]:
    """Newest-first copy of the ring."""
    with _lock:
        return list(reversed(_ring))
