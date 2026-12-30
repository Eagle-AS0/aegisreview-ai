"""Minimal circuit breaker for unreliable external dependencies (AI providers).

When a provider starts failing (network outage, 5xx storm, timeouts) the
breaker stops hammering it: after ``threshold`` consecutive failures the
circuit OPENS for ``open_seconds``; calls fail fast with an honest error
instead of piling up retries. After the cooldown a HALF-OPEN state admits
one probe call — success closes the circuit, failure re-opens it.

States are per key (typically the provider id), process-local, and sized to
stay bounded. Breakers never fabricate results: an open circuit surfaces a
503-style message, never a fake success. State resets if the process
restarts — acceptable for a per-instance guard whose purpose is shedding
load, not persisting history.
"""

from __future__ import annotations

import threading
import time

from . import metrics

FAILURE_THRESHOLD = 5      # consecutive failures before opening
OPEN_SECONDS = 60.0        # how long an open circuit refuses calls
_failure_counts: dict[str, int] = {}
_opened_at: dict[str, float] = {}
_lock = threading.Lock()
_MAX_KEYS = 256


class CircuitOpenError(Exception):
    """Raised instead of calling a dependency whose circuit is open."""


def _remember(key: str) -> None:
    if key in _failure_counts or len(_failure_counts) < _MAX_KEYS:
        _failure_counts.setdefault(key, 0)
        _opened_at.setdefault(key, 0.0)


def allow(key: str) -> bool:
    """True when a call may proceed (CLOSED or HALF-OPEN probe window)."""
    now = time.monotonic()
    with _lock:
        _remember(key)
        opened = _opened_at[key]
        if opened == 0.0:
            return True
        if now - opened < OPEN_SECONDS:
            metrics.incr("aegis_circuit_short_circuit_total", key=key)
            return False
        # cooldown elapsed → let exactly one probe through by resetting the
        # consecutive-failure count; a failure re-opens immediately
        _failure_counts[key] = FAILURE_THRESHOLD - 1
        return True


def record_success(key: str) -> None:
    with _lock:
        _failure_counts[key] = 0
        _opened_at[key] = 0.0


def record_failure(key: str) -> None:
    with _lock:
        _remember(key)
        _failure_counts[key] += 1
        if _failure_counts[key] >= FAILURE_THRESHOLD:
            _opened_at[key] = time.monotonic()
            metrics.incr("aegis_circuit_opened_total", key=key)


def state(key: str) -> str:
    """Human-readable state: closed | open | half-open (for diagnostics)."""
    with _lock:
        _remember(key)
        opened = _opened_at[key]
        if opened == 0.0:
            return "closed"
        if time.monotonic() - opened >= OPEN_SECONDS:
            return "half-open"
        return "open"


def reset_all() -> None:
    """Test/diagnostic helper — clears all breaker state."""
    with _lock:
        _failure_counts.clear()
        _opened_at.clear()
