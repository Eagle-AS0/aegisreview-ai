"""Reproducible performance measurement harness.

Boots the real FastAPI app in-process against a fresh SQLite database, seeds
a realistic active-user workload through the public API (no direct DB writes),
then measures wall-clock latency and SQL query counts per endpoint using a
SQLAlchemy cursor listener. Emits a markdown table and a JSON file so
before/after comparisons are mechanical, not anecdotal.

Usage:
    DATABASE_URL=sqlite:////tmp/perf.db SECRET_KEY=perf \
        SEED_DEMO=true python scripts/perf/measure.py [--label baseline]

Numbers below are from the same machine class as CI runners; they characterise
relative cost (queries per request, latency shape), not production latency.
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fastapi.testclient import TestClient
from sqlalchemy import event

os_environ = __import__("os").environ
os_environ.setdefault("DATABASE_URL", "sqlite:////tmp/perf.db")
os_environ.setdefault("SECRET_KEY", "perf-measure-secret")
os_environ.setdefault("SEED_DEMO", "true")
os_environ.setdefault("SUPER_ADMIN_EMAIL", "owner@perf.dev")
os_environ.setdefault("SUPER_ADMIN_PASSWORD", "Perf-Super-Pass-1!")

DEMO_PW = "aegis-demo-2024"
PROJECTS = 12          # projects owned by the measured user
SCANS_PER_PROJECT = 5  # snippet scans each -> 60 scans
N_ITER = 10            # measured iterations per endpoint (after 1 warmup)

# A sample engineered to trip ~10 distinct deterministic rules.
VULN = '''
import sqlite3, hashlib, pickle, os, subprocess, yaml
def find_user(name):
    conn = sqlite3.connect("app.db")
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE name = '%s'" % name)
    return cur.fetchall()
API_KEY = "ak_live_9f8e7d6c5b4a3f2e1d0c7b6a5f4e3d2c"
def run(cmd):
    os.system("ls " + cmd)
def load(data):
    return pickle.loads(data)
def h(pw):
    return hashlib.md5(pw).hexdigest()
def parse(cfg):
    return yaml.load(cfg)
def render(name):
    return "<h1>" + name + "</h1>"
def fetch(url):
    import requests
    return requests.get(url, verify=False)
assert os.environ.get("X") == "1"
subprocess.call("echo " + os.environ["IN"], shell=True)
'''

from aegis.db import engine  # noqa: E402  (after env)


def main() -> int:
    label = "run"
    if "--label" in sys.argv:
        label = sys.argv[sys.argv.index("--label") + 1]

    queries = {"n": 0}

    def _count(*_a):
        queries["n"] += 1

    event.listen(engine, "before_cursor_execute", _count)

    from aegis.api.app import app
    client = TestClient(app)

    # ------------------------------------------------------------------ seed
    r = client.post("/api/auth/login",
                    json={"email": "demo@aegis.dev", "password": DEMO_PW})
    assert r.status_code == 200, r.text
    H = {"Authorization": "Bearer " + r.json()["access_token"]}

    existing = client.get("/api/projects", headers=H).json()
    if len(existing) < PROJECTS:
        for i in range(len(existing), PROJECTS):
            pr = client.post("/api/projects", headers=H,
                             json={"name": f"Service-{i:02d}", "language": "python",
                                   "description": "perf harness project"})
            assert pr.status_code in (200, 201), pr.text
            pid = pr.json()["id"]
            for j in range(SCANS_PER_PROJECT):
                sr = client.post("/api/scans/snippet", headers=H,
                                 json={"code": VULN, "filename": f"mod_{i}_{j}.py",
                                       "language": "python", "project_id": pid})
                assert sr.status_code in (200, 201), sr.text
    scans = client.get("/api/scans?limit=100", headers=H).json()
    scan_id = scans[0]["id"]
    print(f"seeded: {len(existing) if existing else PROJECTS} projects, "
          f"{len(scans)} scans", file=sys.stderr)

    # ------------------------------------------------------------- measuring
    def measure(method, path, *, headers=None, json_body=None, n=N_ITER):
        times, qcounts = [], []
        for _ in range(n):
            queries["n"] = 0
            t0 = time.perf_counter()
            kwargs = {"headers": headers or H}
            if json_body is not None:
                kwargs["json"] = json_body
            resp = getattr(client, method)(path, **kwargs)
            dt = (time.perf_counter() - t0) * 1000
            times.append(dt)
            qcounts.append(queries["n"])
        assert resp.status_code < 500, f"{path} -> {resp.status_code}"
        return {
            "path": path,
            "status": resp.status_code,
            "bytes": len(resp.content),
            "p50_ms": round(statistics.median(times), 1),
            "p95_ms": round(sorted(times)[int(0.95 * (len(times) - 1))], 1),
            "queries_p50": sorted(qcounts)[len(qcounts) // 2],
        }

    rows = [
        measure("get", "/"),
        measure("get", "/api/health"),
        measure("post", "/api/auth/login", headers={"Authorization": ""},
                json_body={"email": "demo@aegis.dev", "password": DEMO_PW}, n=5),
        measure("get", "/api/auth/me"),
        measure("get", "/api/stats"),
        measure("get", "/api/scans?limit=20"),
        measure("get", "/api/projects"),
        measure("get", f"/api/scans/{scan_id}"),
        measure("get", "/api/notifications"),
        measure("get", "/api/reports"),
        measure("get", "/api/metrics"),
    ]

    print(f"\n## {label}\n")
    print("| Endpoint | status | bytes | p50 ms | p95 ms | SQL queries (p50) |")
    print("|---|---|---|---|---|---|")
    for row in rows:
        print(f"| `{row['path']}` | {row['status']} | {row['bytes']} | "
              f"{row['p50_ms']} | {row['p95_ms']} | {row['queries_p50']} |")

    out = f"/tmp/perf_{label}.json"
    with open(out, "w") as fh:
        json.dump({"label": label, "projects": PROJECTS,
                   "scans": len(scans), "rows": rows}, fh, indent=2)
    print(f"\nwritten {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
