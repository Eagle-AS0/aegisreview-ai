"""Sandbox/CI-friendly load ramp — no external tooling required.

Async httpx ramp against an EPHEMERAL local instance: phase 1 steady
concurrency, phase 2 increasing arrival rate, phase 3 spike. Reports per-
phase RPS, p50/p95 latency, error rate. Complements the k6 suite (which
runs in CI against Postgres+Redis) with numbers reproducible anywhere
Python runs. Never point this at production.
"""

from __future__ import annotations

import asyncio
import json
import statistics
import sys
import time
from collections import defaultdict

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8123"
EMAIL = "demo@aegis.dev"
PASSWORD = "aegis-demo-2024"

VULN = '''
import sqlite3, os, hashlib, pickle
def find_user(name):
    conn = sqlite3.connect("app.db")
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE name = '%s'" % name)
    return cur.fetchall()
API_KEY = "ak_live_9f8e7d6c5b4a3f2e1d0c7b6a5f4e3d2c"
def run(cmd):
    os.system("ls " + cmd)
def h(pw):
    return hashlib.md5(pw).hexdigest()
def load(data):
    return pickle.loads(data)
'''


async def one_session(client: httpx.AsyncClient, semaphore: asyncio.Semaphore,
                      latencies: dict, errors: list) -> None:
    async with semaphore:
        try:
            t0 = time.perf_counter()
            r = await client.post("/api/auth/login", json={
                "email": EMAIL, "password": PASSWORD}, timeout=30)
            latencies["login"].append((time.perf_counter() - t0) * 1000)
            r.raise_for_status()
            token = r.json()["access_token"]
            H = {"Authorization": f"Bearer {token}"}
            paths = ["/api/stats", "/api/scans?limit=20", "/api/projects",
                     "/api/findings?limit=200", "/api/notifications"]
            for p in paths:
                t0 = time.perf_counter()
                r = await client.get(p, headers=H, timeout=30)
                latencies[p.split("?")[0]].append((time.perf_counter() - t0) * 1000)
                r.raise_for_status()
            t0 = time.perf_counter()
            r = await client.post("/api/scans/snippet", headers=H,
                                  json={"code": VULN, "filename": "load.py",
                                        "language": "python"}, timeout=60)
            latencies["/api/scans/snippet"].append((time.perf_counter() - t0) * 1000)
            r.raise_for_status()
        except Exception as e:  # noqa: BLE001 — the ramp must not die mid-phase
            errors.append(repr(e))


async def phase(label: str, total_sessions: int, concurrency: int,
                client: httpx.AsyncClient) -> dict:
    semaphore = asyncio.Semaphore(concurrency)
    latencies: dict[str, list] = defaultdict(list)
    errors: list[str] = []
    t0 = time.perf_counter()
    await asyncio.gather(*[
        one_session(client, semaphore, latencies, errors) for _ in range(total_sessions)
    ])
    wall = time.perf_counter() - t0
    row = {"phase": label, "sessions": total_sessions, "concurrency": concurrency,
           "wall_s": round(wall, 1), "rps": round(total_sessions / wall, 1),
           "errors": len(errors)}
    for path, xs in sorted(latencies.items()):
        xs.sort()
        row[path] = {"p50": round(statistics.median(xs), 1),
                     "p95": round(xs[int(0.95 * (len(xs) - 1))], 1),
                     "max": round(xs[-1], 1), "n": len(xs)}
    return row


async def main() -> int:
    async with httpx.AsyncClient(base_url=BASE) as client:
        r = await client.get("/api/health", timeout=15)
        r.raise_for_status()
        print("health ok — starting ramp", file=sys.stderr)

        results = [
            await phase("steady-10x10", 30, 10, client),
            await phase("concurrent-25", 60, 25, client),
            await phase("spike-60", 120, 60, client),
        ]
        print(json.dumps(results, indent=2))
        with open("/tmp/loadtest_local.json", "w") as fh:
            json.dump({"base": BASE, "phases": results}, fh, indent=2)
        return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
