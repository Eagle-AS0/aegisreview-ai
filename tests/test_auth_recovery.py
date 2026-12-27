"""Auth recovery regressions (2026-12-27 engineering recovery).

1. Forgot-password must send a real reset mail when SMTP is configured even
   if PUBLIC_ORIGIN is unset (the origin is derived from the request).
   Previously email_ready() required PUBLIC_ORIGIN, so a fully configured
   deployment answered "not configured" and sent nothing.
2. When the configured Postgres URL is unreachable the engine falls back to
   ephemeral SQLite; auth writes must then fail loudly with 503 instead of
   silently operating on a throwaway database (the production incident
   behind "admin login keeps breaking").
3. /api/health must flag the degraded config (config_warnings) without
   leaking the database host/project from the connection string.
"""
from __future__ import annotations

import pytest

from aegis.config import settings
from aegis.db import SessionLocal, User
from aegis.security import hash_password


@pytest.fixture(autouse=True)
def _restore_demo_password():
    yield
    db = SessionLocal()
    try:
        u = db.query(User).filter_by(email="demo@aegis.dev").first()
        if u is not None:
            u.hashed_password = hash_password("aegis-demo-2024")
            u.session_epoch = 0
            db.commit()
    finally:
        db.close()


def _patch_mail(monkeypatch, sent):
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.test")
    monkeypatch.setattr(settings, "SMTP_FROM", "no-reply@test")

    def fake(to, subj, body):
        sent.update(to=to, subj=subj, body=body)

    monkeypatch.setattr("aegis.api.auth_email.send_mail", fake)
    monkeypatch.setattr("aegis.api.mail.send_mail", fake)
    # belt and braces: patch the name in the handler's own globals, which is
    # the dict actually consulted at call time regardless of import aliasing
    from aegis.api.auth_email import forgot
    monkeypatch.setitem(forgot.__globals__, "send_mail", fake)


def test_forgot_without_public_origin_still_sends_real_mail(client, monkeypatch):
    sent = {}
    _patch_mail(monkeypatch, sent)
    monkeypatch.setattr(settings, "PUBLIC_ORIGIN", "")

    r = client.post("/api/auth/forgot", json={"email": "demo@aegis.dev"})
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is True, r.json()
    assert "reset=" in sent.get("body", ""), "a real reset link must be mailed"
    # origin derived from the request host (testserver), not empty/relative
    assert "http://testserver/app?reset=" in sent["body"]

    token = sent["body"].split("/app?reset=")[1].split("\n")[0].strip()
    r = client.post("/api/auth/reset",
                    json={"token": token, "password": "recovered-pass-9"})
    assert r.status_code == 200, r.text
    r = client.post("/api/auth/login",
                    json={"email": "demo@aegis.dev", "password": "recovered-pass-9"})
    assert r.status_code == 200, r.text


def test_db_fallback_guard_blocks_auth_writes(client, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL_FAILED", True)
    try:
        r = client.post("/api/auth/register", json={
            "email": "fallback@test.dev", "full_name": "F B",
            "password": "fallback-pass-9"})
        assert r.status_code == 503, r.text

        r = client.post("/api/auth/login", json={
            "email": "demo@aegis.dev", "password": "aegis-demo-2024"})
        assert r.status_code == 503, r.text

        r = client.post("/api/auth/forgot", json={"email": "demo@aegis.dev"})
        assert r.status_code == 503, r.text

        r = client.post("/api/auth/reset", json={
            "token": "z" * 40, "password": "fallback-pass-9"})
        assert r.status_code == 503, r.text

        r = client.post("/api/auth/google/gis",
                        json={"credential": "x.y.z", "nonce": "n"})
        assert r.status_code == 503, r.text
    finally:
        monkeypatch.setattr(settings, "DATABASE_URL_FAILED", False)


def test_health_flags_fallback_and_scrubs_db_host(client, monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL_FAILED", True)
    monkeypatch.setattr(
        settings, "DATABASE_URL_ERROR",
        "OperationalError connecting to "
        "postgresql://postgres:***@db.fakehost.pooler.supabase.com:6543/postgres: "
        "FATAL: password authentication failed")
    try:
        r = client.get("/api/health")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["database_fallback"] is True
        assert "database_fallback" in body["config_warnings"]
        reason = body["database_fallback_reason"]
        assert "fakehost" not in reason, reason
        assert "pooler.supabase.com" not in reason, reason
        assert "password authentication failed" in reason, reason
    finally:
        monkeypatch.setattr(settings, "DATABASE_URL_FAILED", False)
        monkeypatch.setattr(settings, "DATABASE_URL_ERROR", "")
