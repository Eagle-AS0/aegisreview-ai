"""TTL cache with a Redis backend and an in-process fallback.

Used ONLY for data that is safe to cache:
* reference data (e.g. the supported-language registry),
* non-sensitive, frequently read settings snapshots.

Security findings, scan results and anything private per-user are explicitly
NOT cached here — the database is always the source of truth for those, so
stale security findings are impossible by construction. Values are JSON;
TTLs are mandatory (no unbounded entries); invalidation is explicit and
prefix-scoped so related keys can be dropped together.

Redis is the shared store when available (multi-instance correctness); when
it is not, the in-process fallback keeps behaviour working on single
instances with a shorter effective coherence horizon — the same trade-off
the rate limiter documents.
"""

from __future__ import annotations

import json
import threading
import time

from . import redis_client

_mem: dict[str, tuple[float, str]] = {}
_lock = threading.Lock()
_mem_cap = 5_000


def get_json(key: str):
    """Return the cached JSON value or None (expired/missing/Redis error)."""
    r = redis_client.client()
    name = redis_client.key(f"cache:{key}")
    if r is not None:
        try:
            raw = r.get(name)
            return json.loads(raw) if raw is not None else None
        except Exception:  # noqa: BLE001 — cache must never break a request
            pass
    with _lock:
        entry = _mem.get(key)
        if entry is None:
            return None
        expires, raw = entry
        if expires < time.monotonic():
            _mem.pop(key, None)
            return None
        return json.loads(raw)


def set_json(key: str, value, ttl_s: int) -> None:
    raw = json.dumps(value)
    r = redis_client.client()
    if r is not None:
        try:
            r.setex(redis_client.key(f"cache:{key}"), max(1, int(ttl_s)), raw)
        except Exception:  # noqa: BLE001
            pass
    with _lock:
        if len(_mem) >= _mem_cap:
            _mem.clear()          # crude bound; entries are cheap to refill
        _mem[key] = (time.monotonic() + ttl_s, raw)


def delete_prefix(prefix: str) -> int:
    """Invalidate every cached key starting with ``prefix``. Returns count."""
    n = 0
    r = redis_client.client()
    if r is not None:
        try:
            it = r.scan_iter(match=redis_client.key(f"cache:{prefix}*"), count=200)
            pipe = r.pipeline()
            for name in it:
                pipe.delete(name)
                n += 1
            pipe.execute()
        except Exception:  # noqa: BLE001
            pass
    with _lock:
        for k in [k for k in _mem if k.startswith(prefix)]:
            _mem.pop(k, None)
            n += 1
    return n


def remember_json(key: str, ttl_s: int, producer):
    """get-or-produce helper: returns cached value, else computes + stores."""
    cached = get_json(key)
    if cached is not None:
        return cached
    value = producer()
    set_json(key, value, ttl_s)
    return value
