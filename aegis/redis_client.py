"""Redis connection factory.

Redis is **optional** infrastructure: when ``REDIS_URL`` is set the app uses it
for background-job queueing and rate limiting; when it is unset the app falls
back to in-process behaviour (inline scans, in-memory rate limits) so the
serverless Vercel deployment continues to work unchanged.

The client is created lazily on first use and pinged; failures degrade to the
no-Redis path instead of raising into request handling. Connection settings
follow the shared-pool pattern recommended by redis-py for forked/multi-worker
deployments.
"""

from __future__ import annotations

import logging
import threading
from typing import Any

from .config import settings

logger = logging.getLogger("aegis.redis")

_client: Any = None
_lock = threading.Lock()
_checked = False


def enabled() -> bool:
    """True when REDIS_URL is configured."""
    return bool(settings.REDIS_URL)


def client() -> Any | None:
    """Return a shared redis-py client, or None when Redis is unavailable.

    Never raises: connection problems are logged once and the caller falls
    back to the in-process path (jobs run inline, limits stay in memory).
    """
    global _client, _checked
    if not settings.REDIS_URL:
        return None
    with _lock:
        if _client is not None:
            return _client
        if _checked:
            return None
        try:
            import redis as redis_lib

            _client = redis_lib.Redis.from_url(
                settings.REDIS_URL,
                decode_responses=True,
                socket_connect_timeout=3,
                socket_timeout=5,
                health_check_interval=30,
            )
            _client.ping()
            logger.info("redis connected (%s)", settings.REDIS_URL.split("@")[-1])
        except Exception as exc:  # noqa: BLE001 — degrade, don't crash the app
            logger.warning("redis unavailable (%s); using in-process fallbacks", exc.__class__.__name__)
            _client = None
        _checked = True
        return _client


def reset_for_tests() -> None:
    """Close and forget the cached client (used by the test suite)."""
    global _client, _checked
    with _lock:
        if _client is not None:
            try:
                _client.close()
            except Exception:  # noqa: BLE001
                pass
        _client = None
        _checked = False


def key(name: str) -> str:
    """Namespaced Redis key (all app keys live under REDIS_KEY_PREFIX)."""
    return f"{settings.REDIS_KEY_PREFIX}:{name}"
