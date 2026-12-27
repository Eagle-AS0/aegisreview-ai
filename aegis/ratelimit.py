"""Rate limiting with a Redis backend and an in-memory fallback.

Production (multi-instance serverless or a container fleet) must count
attempts **across** processes: an in-process dict lets an attacker rotate
between instances. When Redis is available every hit is an atomic
``INCR`` + ``EXPIRE`` — one counter per (bucket, key) window. When Redis is
unavailable the module keeps the previous per-process behaviour so nothing
regresses on single-instance deployments.
"""

from __future__ import annotations

import threading
import time

from . import redis_client

_mem: dict[str, list[float]] = {}
_mem_lock = threading.Lock()
_mem_cap = 20_000


def hit(bucket: str, key: str, limit: int, window_s: float) -> bool:
    """Record one hit; return False when the caller has exceeded ``limit``.

    Fixed-window counting (aligns with the documented 10/60s, hourly caps).
    Redis failures degrade to the in-memory counter rather than failing the
    request — availability of the product never depends on Redis.
    """
    r = redis_client.client()
    if r is not None:
        name = redis_client.key(f"rl:{bucket}:{key}")
        try:
            count = int(r.incr(name))
            if count == 1:
                # Arm the expiry only when the window opens. Re-arming it on
                # every hit would turn the fixed window into a sliding one:
                # a caller making one call per window would accumulate counts
                # forever and never reset.
                r.expire(name, max(1, int(window_s)))
            return count <= limit
        except Exception:  # noqa: BLE001 — fall through to memory
            pass
    return _mem_hit(bucket, key, limit, window_s)


def clear(bucket: str, key: str) -> None:
    """Forget all hits for (bucket, key) — e.g. a successful sign-in clears
    that account's recorded failures instead of leaving them to expire."""
    r = redis_client.client()
    if r is not None:
        try:
            r.delete(redis_client.key(f"rl:{bucket}:{key}"))
        except Exception:  # noqa: BLE001 — best effort, memory cleared below
            pass
    with _mem_lock:
        _mem.pop(f"{bucket}:{key}", None)


def current(bucket: str, key: str, window_s: float) -> int:
    """Best-effort current window count (diagnostics only)."""
    r = redis_client.client()
    if r is not None:
        try:
            v = r.get(redis_client.key(f"rl:{bucket}:{key}"))
            return int(v) if v else 0
        except Exception:  # noqa: BLE001
            pass
    now = time.time()
    with _mem_lock:
        stamps = [t for t in _mem.get(f"{bucket}:{key}", []) if now - t < window_s]
        return len(stamps)


def _mem_hit(bucket: str, key: str, limit: int, window_s: float) -> bool:
    now = time.time()
    with _mem_lock:
        if len(_mem) > _mem_cap:      # bound memory under key-space spray
            _mem.clear()
        name = f"{bucket}:{key}"
        stamps = [t for t in _mem.get(name, []) if now - t < window_s]
        if len(stamps) >= limit:
            _mem[name] = stamps
            return False
        stamps.append(now)
        _mem[name] = stamps
        return True


def reset_for_tests() -> None:
    with _mem_lock:
        _mem.clear()
