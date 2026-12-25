"""Lightweight application metrics, rendered in Prometheus text format.

No external dependency, no scrape infrastructure required: counters and
latency histograms live in-process and ``GET /api/metrics`` exposes them in
the standard exposition format so Prometheus / Grafana Cloud / Vercel
observability integrations can scrape the endpoint directly.

What is measured
----------------
* HTTP requests per (route-template, method, status) + latency buckets.
* Scan jobs per status (queued/running/completed/failed/dead) and retries.
* AI provider calls per outcome (ok / unavailable / error).
* Redis state (available / disabled / error).

Secrets are never recorded — labels carry route templates and status codes
only, never URLs, queries or payloads.
"""

from __future__ import annotations

import re
import threading
import time
from collections import defaultdict

_lock = threading.Lock()

LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10)

# route templates are normalised so ids never become label values
_ID_SEG = re.compile(r"/[^/]{8,}")


def route_template(path: str) -> str:
    """Collapse object ids out of a path for label safety (bounded set)."""
    return _ID_SEG.sub("/{id}", path)


_counters: dict[str, float] = defaultdict(float)
_hist: dict[str, list[int]] = defaultdict(lambda: [0] * len(LATENCY_BUCKETS))
_sums: dict[str, float] = defaultdict(float)
_started = time.time()


def incr(name: str, value: float = 1, **labels: str) -> None:
    series = name + _labels(labels)
    with _lock:
        _counters[series] += value


def observe_latency(name: str, seconds: float, **labels: str) -> None:
    series = name + _labels(labels)
    with _lock:
        _sums[series] += seconds
        for i, bound in enumerate(LATENCY_BUCKETS):
            if seconds <= bound:
                _hist[series][i] += 1
                break
        else:
            _hist[series][i] += 1  # +Inf bucket


def _labels(labels: dict[str, str]) -> str:
    if not labels:
        return ""
    body = ",".join(f'{k}="{_esc(str(v))}"' for k, v in sorted(labels.items()))
    return "{" + body + "}"


def _esc(v: str) -> str:
    return v.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def render() -> str:
    lines = [
        "# HELP aegis_up AegisReview API is serving requests",
        "# TYPE aegis_up gauge",
        "aegis_up 1",
        "# TYPE aegis_process_uptime_seconds gauge",
        f"aegis_process_uptime_seconds {time.time() - _started:.0f}",
    ]
    with _lock:
        for series, value in sorted(_counters.items()):
            lines.append(f"# TYPE {series.split('{')[0]} counter")
            lines.append(f"{series} {value}")
        for series, buckets in sorted(_hist.items()):
            base = series.split("{")[0]
            lines.append(f"# TYPE {base} histogram")
            cumulative = 0
            total = sum(buckets)
            for i, bound in enumerate(LATENCY_BUCKETS):
                cumulative += buckets[i]
                lines.append(f"{series}_bucket{{le=\"{bound}\"}} {cumulative}")
            lines.append(f"{series}_bucket{{le=\"+Inf\"}} {total}")
            lines.append(f"{series}_sum {_sums[series]:.6f}")
            lines.append(f"{series}_count {total}")
    return "\n".join(lines) + "\n"
