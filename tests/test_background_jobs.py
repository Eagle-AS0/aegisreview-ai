"""Background scan jobs, Redis rate limiting and metrics (§D + §H).

Uses fakeredis (a real RESP implementation in-process) so queue semantics are
exercised without a Redis server; CI additionally runs the same flow against
a real Redis service container (see .github/workflows/ci.yml).
"""

from __future__ import annotations

import time
from pathlib import Path

import fakeredis
import pytest

from aegis import jobs, ratelimit, redis_client
from aegis.db import Scan, ScanJob, SessionLocal, utcnow


def db():
    return SessionLocal()


def login(client, email, password="correct-horse-9"):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def register(client, email):
    r = client.post("/api/auth/register", json={
        "email": email, "full_name": "T " + email.split("@")[0],
        "password": "correct-horse-9", "accept_terms": True,
    })
    assert r.status_code in (200, 201, 409), r.text
    return login(client, email)


@pytest.fixture
def user_h(client):
    h = register(client, "jobs-user@test.dev")
    me = client.get("/api/auth/me", headers=h).json()
    return h, me["id"]


@pytest.fixture
def admin_h(client):
    from aegis.api.app import ensure_admin_from_env
    from aegis.config import settings

    old = (settings.SUPER_ADMIN_EMAIL, settings.SUPER_ADMIN_PASSWORD, settings.SUPER_ADMIN_NAME)
    settings.SUPER_ADMIN_EMAIL = "jobs-super@test.dev"
    settings.SUPER_ADMIN_PASSWORD = "Sup3r-Str0ng-Pass!"
    settings.SUPER_ADMIN_NAME = "Root"
    try:
        ensure_admin_from_env()
    finally:
        (settings.SUPER_ADMIN_EMAIL, settings.SUPER_ADMIN_PASSWORD,
         settings.SUPER_ADMIN_NAME) = old
    sup = login(client, "jobs-super@test.dev", "Sup3r-Str0ng-Pass!")
    r = client.post("/api/admin/users", headers=sup, json={
        "email": "jobs-admin@test.dev", "full_name": "Jobs Admin",
        "password": "correct-horse-9", "role": "admin",
    })
    assert r.status_code in (201, 409), r.text
    return login(client, "jobs-admin@test.dev")


@pytest.fixture()
def fake_redis(monkeypatch):
    fake = fakeredis.FakeStrictRedis(decode_responses=True)
    monkeypatch.setattr(redis_client, "client", lambda: fake)
    monkeypatch.setattr(redis_client, "enabled", lambda: True)
    yield fake


@pytest.fixture()
def job_env(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # JOBS_DATA_DIR default ./job_artifacts
    yield tmp_path


def _mk_job(user_id: str, artifact: Path, **kw) -> ScanJob:
    s = db()
    try:
        job = ScanJob(kind="upload_zip", status="queued", owner_id=user_id,
                      target="probe.zip", artifact_path=str(artifact), max_attempts=2, **kw)
        s.add(job)
        s.commit()
        s.refresh(job)
        s.expunge(job)
        return job
    finally:
        s.close()


def _vulnerable_artifact(tmp_path: Path) -> Path:
    art = jobs.data_dir() / "art"     # artifacts live under JOBS_DATA_DIR in production
    art.mkdir(parents=True, exist_ok=True)
    (art / "app.py").write_text(
        "import sqlite3\n"
        "def q(user):\n"
        "    c = sqlite3.connect('x.db')\n"
        "    return c.execute('SELECT * FROM users WHERE name = ' + user)\n"
    )
    return art


def _process(job):
    """Run a claimed job through the real worker code path."""
    from aegis import worker as worker_module

    worker_module.process_job(job)


# --------------------------------------------------------------------------- #
# queue lifecycle
# --------------------------------------------------------------------------- #
def test_enqueue_pop_claim_complete(user_h, fake_redis, job_env):
    _, user_id = user_h
    art = _vulnerable_artifact(job_env)
    job = _mk_job(user_id, art)
    s = db()
    try:
        job = s.get(ScanJob, job.id)
        jobs.enqueue(s, job)
    finally:
        s.close()
    assert fake_redis.llen("aegis:jobs:queue") == 1

    popped = jobs.pop_job(timeout_s=1)
    assert popped is not None and popped.id == job.id

    # exactly one claim wins; the second is refused (duplicate prevention)
    assert jobs.claim(job.id, "w1") is True
    assert jobs.claim(job.id, "w2") is False

    _process(job)  # runs without re-claiming (the worker pops, then claims)
    row = jobs.get_job(job.id)
    assert row.status == "completed"
    assert row.scan_id is not None
    assert not Path(art).exists(), "artifact must be deleted after completion (retention)"

    s = db()
    try:
        scan = s.get(Scan, row.scan_id)
        assert scan is not None and scan.target == "probe.zip"
        assert scan.findings, "vulnerable artifact should produce findings"
    finally:
        s.close()


def test_failure_retries_with_backoff_then_dead(user_h, fake_redis, job_env, monkeypatch):
    monkeypatch.setattr("aegis.config.settings.JOB_RETRY_BACKOFF_SECONDS", 5)
    _, user_id = user_h
    art = job_env / "empty"
    art.mkdir()
    job = _mk_job(user_id, art)

    assert jobs.claim(job.id, "w1") is True
    jobs.fail(job.id, "engine exploded", retry=True)
    row = jobs.get_job(job.id)
    assert row.status == "queued" and row.attempts == 1
    assert fake_redis.zcard("aegis:jobs:retry") == 1

    # not due yet — pop_retries must not move it
    assert jobs.pop_retries() == 0
    fake_redis.zadd("aegis:jobs:retry", {job.id: time.time() - 1})
    assert jobs.pop_retries() == 1
    assert fake_redis.llen("aegis:jobs:queue") == 1

    # second failure exhausts attempts → dead
    assert jobs.claim(job.id, "w1") is True
    jobs.fail(job.id, "engine exploded again", retry=True)
    row = jobs.get_job(job.id)
    assert row.status == "dead"
    assert fake_redis.zcard("aegis:jobs:retry") == 0


def test_reconcile_recovers_stale_running(user_h, fake_redis, job_env):
    from datetime import timedelta

    _, user_id = user_h
    job = _mk_job(user_id, job_env / "art")
    s = db()
    try:
        row = s.get(ScanJob, job.id)
        row.status = "running"
        row.heartbeat_at = utcnow() - timedelta(seconds=4000)
        s.commit()
    finally:
        s.close()

    res = jobs.reconcile()
    assert res["requeued"] == 1
    assert jobs.get_job(job.id).status == "queued"
    # and the queued row is re-pushed onto the (empty) queue after a restart
    res2 = jobs.reconcile()
    assert res2["repushed"] == 1
    assert fake_redis.llen("aegis:jobs:queue") >= 1


def test_cleanup_prunes_old_finished_jobs(user_h, fake_redis, job_env, monkeypatch):
    from datetime import timedelta

    monkeypatch.setattr("aegis.config.settings.JOB_RETENTION_DAYS", 1)
    _, user_id = user_h
    job = _mk_job(user_id, job_env / "art")
    s = db()
    try:
        row = s.get(ScanJob, job.id)
        row.status = "completed"
        row.created_at = utcnow() - timedelta(days=30)
        s.commit()
    finally:
        s.close()

    assert jobs.cleanup() == 1
    assert jobs.get_job(job.id) is None


# --------------------------------------------------------------------------- #
# rate limiting: redis mode + memory fallback
# --------------------------------------------------------------------------- #
def test_ratelimit_redis_mode(fake_redis):
    for _ in range(5):
        assert ratelimit.hit("b", "k", 5, 60) is True
    assert ratelimit.hit("b", "k", 5, 60) is False  # 6th hit exceeds the cap
    assert ratelimit.current("b", "k", 60) == 6


def test_ratelimit_memory_fallback(monkeypatch):
    monkeypatch.setattr(redis_client, "client", lambda: None)
    ratelimit.reset_for_tests()
    for _ in range(3):
        assert ratelimit.hit("b", "k2", 3, 60) is True
    assert ratelimit.hit("b", "k2", 3, 60) is False


# --------------------------------------------------------------------------- #
# metrics
# --------------------------------------------------------------------------- #
def test_metrics_render():
    from aegis import metrics

    metrics.incr("test_total", 2, route="/api/scans")
    metrics.observe_latency("test_latency_seconds", 0.2)
    body = metrics.render()
    assert 'test_total{route="/api/scans"} 2' in body
    assert "test_latency_seconds_bucket" in body and "test_latency_seconds_count 1" in body


# --------------------------------------------------------------------------- #
# API surface
# --------------------------------------------------------------------------- #
def test_jobs_api_gating(client):
    import uuid

    h = register(client, f"jobs-gating-{uuid.uuid4().hex[:8]}@test.dev")
    r = client.get("/api/jobs/status")
    assert r.status_code == 200
    body = r.json()
    assert body["background_jobs"] is False  # no REDIS_URL in the test env
    r = client.post("/api/scans/jobs", files={"file": ("x.zip", b"PK\x05\x06", "application/zip")},
                    headers=h)
    assert r.status_code == 409  # queued path refuses instead of queueing nowhere
    r = client.get("/api/jobs", headers=h)
    assert r.status_code == 200 and r.json()["jobs"] == []


def test_job_isolation(client, user_h, admin_h):
    """Users see only their own jobs; admins see any; strangers get 404."""
    h, user_id = user_h
    job = _mk_job(user_id, Path("/nonexistent"))
    try:
        r = client.get(f"/api/jobs/{job.id}", headers=h)
        assert r.status_code == 200 and r.json()["id"] == job.id
        r = client.get(f"/api/jobs/{job.id}", headers=admin_h)
        assert r.status_code == 200
        stranger = register(client, "jobs-stranger@test.dev")
        r = client.get(f"/api/jobs/{job.id}", headers=stranger)
        assert r.status_code == 404
    finally:
        s = db()
        try:
            row = s.get(ScanJob, job.id)
            if row is not None:
                s.delete(row)
                s.commit()
        finally:
            s.close()


def test_metrics_endpoint_admin_only(client, user_h, admin_h):
    r = client.get("/api/metrics", headers=user_h[0])
    assert r.status_code == 403
    r = client.get("/api/metrics", headers=admin_h)
    assert r.status_code == 200
    assert "aegis_http_requests_total" in r.text
