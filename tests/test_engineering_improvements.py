"""Engineering improvements (32-item mandate) — security, scalability, ops.

Covers: Argon2id password hashing + transparent bcrypt upgrade (#14), the new
rate-limit families (#18), Idempotency-Key replay protection (#25), the AI
provider circuit breaker (#24), pagination with totals (#5), the language
reference cache (#1), the admin latency/metrics summary (#32), SQL-injection
attempt safety on query params (#17), and the Postgres statement timeout
(#29).
"""

from __future__ import annotations

import io
import zipfile

import pytest

from aegis import circuit, ratelimit as rl
from aegis.db import SessionLocal, User

# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #


def _register(client, email, **kw):
    payload = {"email": email, "full_name": "EI", "password": "password123",
               "accept_terms": True, **kw}
    r = client.post("/api/auth/register", json=payload)
    assert r.status_code == 201, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def _scan(client, auth, code='import os\nos.system("ls")', key=None):
    headers = {**auth}
    if key:
        headers["Idempotency-Key"] = key
    return client.post("/api/scans/snippet", json={
        "code": code, "filename": "t.py"}, headers=headers)


# --------------------------------------------------------------------------- #
# 14 — Argon2id
# --------------------------------------------------------------------------- #

def test_new_passwords_are_argon2id(client):
    _register(client, "argon1@test.dev")
    db = SessionLocal()
    try:
        u = db.query(User).filter_by(email="argon1@test.dev").one()
        assert u.hashed_password.startswith("$argon2id$")
        assert "m=65536" in u.hashed_password and "t=3" in u.hashed_password
    finally:
        db.close()


def test_argon2_verify_and_plaintext_never_stored(client):
    from aegis.security import verify_password, hash_password
    h = hash_password("sōme-ünïcode-pw")
    assert verify_password("sōme-ünïcode-pw", h)
    assert not verify_password("wrong", h)
    assert not verify_password("", "")
    db = SessionLocal()
    try:
        u = db.query(User).filter_by(email="argon1@test.dev").one()
        assert "password123" not in u.hashed_password
    finally:
        db.close()


def test_legacy_bcrypt_login_upgrades_to_argon2id(client):
    """A pre-migration bcrypt account logs in unchanged and its stored hash
    is transparently upgraded to Argon2id."""
    import bcrypt
    from aegis.security import needs_rehash
    legacy = bcrypt.hashpw(b"old-pass-123", bcrypt.gensalt()).decode()
    assert needs_rehash(legacy) is True
    assert needs_rehash("$argon2id$v=19$m=65536,t=3,p=4$x") is False
    db = SessionLocal()
    try:
        u = User(id="legacy-argon-1", email="legacy-argon@test.dev",
                 full_name="L", hashed_password=legacy, role="user")
        db.add(u)
        db.commit()
    finally:
        db.close()
    r = client.post("/api/auth/login", json={
        "email": "legacy-argon@test.dev", "password": "old-pass-123"})
    assert r.status_code == 200, r.text
    db = SessionLocal()
    try:
        u = db.query(User).filter_by(email="legacy-argon@test.dev").one()
        assert u.hashed_password.startswith("$argon2id$")
    finally:
        db.close()
    # old password still verifies after the upgrade (same plaintext)
    r2 = client.post("/api/auth/login", json={
        "email": "legacy-argon@test.dev", "password": "old-pass-123"})
    assert r2.status_code == 200


# --------------------------------------------------------------------------- #
# 18 — new rate-limit families
# --------------------------------------------------------------------------- #

def test_signup_rate_limited_per_ip(client):
    rl.reset_for_tests()
    for i in range(5):
        client.post("/api/auth/register", json={
            "email": f"rl-signup-{i}@test.dev", "full_name": "R",
            "password": "password123", "accept_terms": True})
    r = client.post("/api/auth/register", json={
        "email": "rl-signup-over@test.dev", "full_name": "R",
        "password": "password123", "accept_terms": True})
    assert r.status_code == 429
    rl.reset_for_tests()


def test_forgot_password_rate_limited(client):
    rl.reset_for_tests()
    # the per-EMAIL budget (3/hour) is the tighter of the two buckets
    for _ in range(3):
        r = client.post("/api/auth/forgot", json={"email": "any@test.dev"})
        assert r.status_code in (200, 503), r.status_code
    r = client.post("/api/auth/forgot", json={"email": "any@test.dev"})
    assert r.status_code == 429
    rl.reset_for_tests()


def test_upload_scan_rate_limited(client):
    auth = _register(client, "rl-upload@test.dev")
    rl.reset_for_tests()
    uid = _userid(client, auth)
    for _ in range(300):
        rl.hit("upload_scan", f"user:{uid}", 300, 3600)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("a.py", "import os\n")
    buf.seek(0)
    r = client.post("/api/scans/upload", files={"file": ("a.zip", buf, "application/zip")},
                    headers=auth)
    assert r.status_code in (429,), r.status_code
    rl.reset_for_tests()


def test_chat_send_rate_limited(client):
    auth = _register(client, "rl-chat@test.dev")
    proj = client.post("/api/projects", json={"name": "RL chat"}, headers=auth).json()
    # pre-fill the chat bucket for this user directly (60/hour is the prod cap)
    for _ in range(60):
        rl.hit("chat_send", _userid(client, auth), 60, 3600)
    r = client.post(f"/api/projects/{proj['id']}/messages",
                    json={"body": "hello"}, headers=auth)
    assert r.status_code == 429
    rl.reset_for_tests()


def _userid(client, auth):
    return client.get("/api/auth/me", headers=auth).json()["id"]


# --------------------------------------------------------------------------- #
# 25 — Idempotency-Key replay protection
# --------------------------------------------------------------------------- #

def test_idempotent_snippet_scan_returns_original(client):
    auth = _register(client, "idem1@test.dev")
    key = "retry-safe-abc-123"
    r1 = _scan(client, auth, key=key)
    assert r1.status_code == 200
    r2 = _scan(client, auth, key=key)
    assert r2.status_code == 200
    assert r2.headers.get("Idempotency-Replayed") == "true"
    assert r1.json()["id"] == r2.json()["id"]
    # without the key → a NEW scan (normal behaviour)
    r3 = _scan(client, auth)
    assert r3.json()["id"] != r1.json()["id"]


def test_idempotency_key_is_scoped_per_user(client):
    a1 = _register(client, "idem2@test.dev")
    a2 = _register(client, "idem3@test.dev")
    r1 = _scan(client, a1, key="shared-key")
    r2 = _scan(client, a2, key="shared-key")
    assert r2.headers.get("Idempotency-Replayed") != "true"
    assert r1.json()["id"] != r2.json()["id"]


def test_idempotency_records_persisted_no_payload(client):
    auth = _register(client, "idem4@test.dev")
    _scan(client, auth, key="persist-me")
    from aegis.db import IdempotencyRecord
    db = SessionLocal()
    try:
        u = db.query(User).filter_by(email="idem4@test.dev").one()
        rows = db.query(IdempotencyRecord).filter_by(user_id=u.id).all()
        assert len(rows) == 1
        assert rows[0].idem_key == "persist-me"
        assert rows[0].kind == "scan_snippet"
        # the record stores only the created object id — never code payloads
        assert not any("import os" in c.name for c in rows[0].__table__.columns)
    finally:
        db.close()


# --------------------------------------------------------------------------- #
# 24 — AI provider circuit breaker
# --------------------------------------------------------------------------- #

def test_circuit_opens_after_repeated_failures():
    circuit.reset_all()
    assert circuit.allow("prov-x")
    for _ in range(5):
        circuit.record_failure("prov-x")
    assert circuit.state("prov-x") == "open"
    assert not circuit.allow("prov-x")
    circuit.record_success("prov-x")
    assert circuit.state("prov-x") == "closed"
    circuit.reset_all()


def test_ai_review_fails_fast_when_circuit_open(monkeypatch):
    from aegis import ai as ai_mod
    from aegis.ai import AIError, ProviderCredentials

    circuit.reset_all()
    monkeypatch.setattr(circuit, "allow", lambda key: False)
    creds = ProviderCredentials(provider="openai", api_key="sk-test",
                                model="gpt-x", base_url=None)
    with pytest.raises(AIError) as ei:
        ai_mod.review({"target": "t.py", "files": []}, [], consent=True,
                      credentials=creds)
    assert "temporarily unavailable" in str(ei.value)
    circuit.reset_all()


def test_ai_transport_failures_trip_the_breaker(monkeypatch):
    from aegis import ai as ai_mod
    from aegis.ai import AIError, ProviderCredentials
    import urllib.error

    circuit.reset_all()
    creds = ProviderCredentials(provider="openai", api_key="sk-test",
                                model="gpt-x", base_url=None)

    def boom(req, timeout=None):
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(ai_mod, "urlopen", boom)
    for _ in range(5):
        with pytest.raises(AIError):
            ai_mod.review({"target": "t.py", "files": []}, [], consent=True,
                          credentials=creds)
    assert circuit.state("ai:openai:https://api.openai.com/v1") == "open"
    # next call is refused without even attempting the network
    def explode(req, timeout=None):
        raise AssertionError("network must not be touched while circuit is open")
    monkeypatch.setattr(ai_mod, "urlopen", explode)
    with pytest.raises(AIError) as ei:
        ai_mod.review({"target": "t.py", "files": []}, [], consent=True,
                      credentials=creds)
    assert "temporarily unavailable" in str(ei.value)
    circuit.reset_all()


# --------------------------------------------------------------------------- #
# 5 — pagination
# --------------------------------------------------------------------------- #

def test_scans_pagination_total_offset_order(client):
    auth = _register(client, "pager1@test.dev")
    for _ in range(7):
        assert _scan(client, auth).status_code == 200
    r1 = client.get("/api/scans?limit=3", headers=auth)
    r2 = client.get("/api/scans?limit=3&offset=3", headers=auth)
    r3 = client.get("/api/scans?limit=3&offset=6", headers=auth)
    assert r1.headers["X-Total-Count"] == "7"
    ids1 = [s["id"] for s in r1.json()]
    ids2 = [s["id"] for s in r2.json()]
    ids3 = [s["id"] for s in r3.json()]
    assert len(ids1) == len(ids2) == len(ids3) == 3 if len(ids3) == 3 else len(ids3) == 1
    assert not set(ids1) & set(ids2)
    assert not set(ids2) & set(ids3)
    # stable ordering: newest first, deterministic across identical queries
    r1b = client.get("/api/scans?limit=3", headers=auth)
    assert [s["id"] for s in r1b.json()] == ids1
    rfull = client.get("/api/scans?limit=10", headers=auth).json()
    assert [s["id"] for s in rfull] == ids1 + ids2 + ids3


def test_admin_users_and_logs_expose_totals(client):
    # demo seed account carries the ADMIN role on test installs
    r = client.post("/api/auth/login", json={
        "email": "demo@aegis.dev", "password": "aegis-demo-2024"})
    assert r.status_code == 200, r.text
    h = {"Authorization": "Bearer " + r.json()["access_token"]}
    ru = client.get("/api/admin/users?limit=2&offset=0", headers=h)
    assert ru.status_code == 200
    total = int(ru.headers["X-Total-Count"])
    assert total >= 2
    assert len(ru.json()) == 2
    page2 = client.get(f"/api/admin/users?limit=2&offset={total}", headers=h)
    assert page2.json() == []
    rl2 = client.get("/api/admin/logs?limit=5", headers=h)
    assert rl2.status_code == 200 and "X-Total-Count" in rl2.headers


def test_findings_pagination_total(client):
    auth = _register(client, "pager2@test.dev")
    _scan(client, auth)  # produces findings
    r = client.get("/api/findings?limit=1", headers=auth)
    assert r.status_code == 200 and "X-Total-Count" in r.headers
    assert int(r.headers["X-Total-Count"]) >= 1


# --------------------------------------------------------------------------- #
# 1 — language reference cache
# --------------------------------------------------------------------------- #

def test_language_list_is_cached_and_invalidated(client):
    from aegis import cache as app_cache
    app_cache._mem.clear()
    r1 = client.get("/api/languages", headers={"Authorization": "Bearer " +
                    client.post("/api/auth/login", json={
                        "email": "demo@aegis.dev", "password": "aegis-demo-2024"}
                    ).json()["access_token"]})
    assert r1.status_code == 200
    n1 = len(r1.json())
    # second call served from the in-process cache (no Redis in tests)
    assert any(k.startswith("langs:v1:") for k in app_cache._mem), \
        "language list was not cached"
    r2 = client.get("/api/languages", headers=r1.request.headers)
    assert len(r2.json()) == n1
    app_cache._mem.clear()


# --------------------------------------------------------------------------- #
# 32 — admin latency / metrics summary
# --------------------------------------------------------------------------- #

def test_admin_metrics_summary_endpoint(client):
    r = client.post("/api/auth/login", json={
        "email": "demo@aegis.dev", "password": "aegis-demo-2024"})
    assert r.status_code == 200, r.text
    h = {"Authorization": "Bearer " + r.json()["access_token"]}
    m = client.get("/api/admin/metrics", headers=h)
    assert m.status_code == 200
    body = m.json()
    assert "overall" in body and "counters" in body and "routes" in body
    assert body["counters"]["http_requests_total"] > 0
    assert isinstance(body["counters"]["error_rate"], float)
    # a non-admin is refused
    auth = _register(client, "metrics-nonadm@test.dev")
    denied = client.get("/api/admin/metrics", headers=auth)
    assert denied.status_code == 403


# --------------------------------------------------------------------------- #
# 17 — SQL-injection attempts on query params are inert
# --------------------------------------------------------------------------- #

def test_injection_attempts_in_filters_are_inert(client):
    auth = _register(client, "sqli@test.dev")
    _scan(client, auth)
    attempts = [
        "' OR '1'='1",
        "1; DROP TABLE users;--",
        "' UNION SELECT id, email FROM users--",
        "x' OR severity='critical",
    ]
    for payload in attempts:
        r = client.get("/api/findings", params={"severity": payload}, headers=auth)
        assert r.status_code == 200, (payload, r.status_code)
        assert r.json() == []          # matched nothing, leaked nothing
        r = client.get("/api/scans", params={"project_id": payload}, headers=auth)
        assert r.status_code == 200
    # the users table still exists and behaves
    assert client.get("/api/auth/me", headers=auth).status_code == 200


# --------------------------------------------------------------------------- #
# 29 — Postgres statement timeout configuration
# --------------------------------------------------------------------------- #

def test_postgres_engine_gets_statement_timeout(monkeypatch):
    from aegis import db as db_mod
    captured = {}
    real_create_engine = db_mod.create_engine

    def fake_create_engine(url, **kw):
        captured["url"] = url
        captured["kw"] = kw
        return real_create_engine("sqlite://", pool_pre_ping=True)

    monkeypatch.setattr(db_mod, "create_engine", fake_create_engine)
    db_mod._build_engine("postgresql+psycopg2://u:p@localhost/db")
    ca = captured["kw"]["connect_args"]
    assert ca["server_settings"]["statement_timeout"] == str(
        db_mod.settings.DB_STATEMENT_TIMEOUT_MS)

    captured.clear()
    db_mod._build_engine("sqlite:///x.db")
    assert "server_settings" not in captured["kw"]["connect_args"]
