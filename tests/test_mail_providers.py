"""Outbound-email transports: Resend HTTP API + classic SMTP dispatch.

The forgot/reset flow must work on platforms that block raw SMTP (Vercel
serverless): when RESEND_API_KEY is set, mail goes over HTTPS to the Resend
API with the same branded content. Failures stay honest (never a fake ok).
"""

from __future__ import annotations

import pytest

from aegis.config import settings
from aegis.api import mail


def test_email_configured_matrix(monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "", raising=False)
    monkeypatch.setattr(settings, "SMTP_FROM", "", raising=False)
    monkeypatch.setattr(settings, "RESEND_API_KEY", "", raising=False)
    assert settings.email_configured is False      # honest when unset
    monkeypatch.setattr(settings, "RESEND_API_KEY", "re_test_key", raising=False)
    assert settings.email_configured is True       # HTTP transport alone
    monkeypatch.setattr(settings, "RESEND_API_KEY", "", raising=False)
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.test", raising=False)
    monkeypatch.setattr(settings, "SMTP_FROM", "no-reply@test", raising=False)
    assert settings.email_configured is True       # SMTP alone


def test_resend_transport_sends_branded_payload(monkeypatch):
    captured = {}

    class _Resp:
        status_code = 200

    def fake_post(url, headers=None, json=None, timeout=None):
        captured.update(url=url, headers=headers, json=json)
        return _Resp()

    monkeypatch.setattr(settings, "RESEND_API_KEY", "re_test_key", raising=False)
    monkeypatch.setattr(settings, "RESEND_FROM", "AegisReview AI <no-reply@test.dev>",
                        raising=False)
    monkeypatch.setattr(mail.httpx, "post", fake_post)

    mail.send_mail("user@test.dev", "Reset your AegisReview AI password",
                   "plain body", html="<b>branded</b>")
    assert captured["url"] == "https://api.resend.com/emails"
    assert captured["headers"]["Authorization"] == "Bearer re_test_key"
    assert captured["json"]["to"] == ["user@test.dev"]
    assert captured["json"]["from"].startswith("AegisReview AI")
    assert captured["json"]["subject"] == "Reset your AegisReview AI password"
    assert captured["json"]["text"] == "plain body"
    assert captured["json"]["html"] == "<b>branded</b>"


def test_resend_failure_is_honest(monkeypatch):
    class _Resp:
        status_code = 500

    monkeypatch.setattr(settings, "RESEND_API_KEY", "re_test_key", raising=False)
    monkeypatch.setattr(settings, "RESEND_FROM", "no-reply@test.dev", raising=False)
    monkeypatch.setattr(mail.httpx, "post",
                        lambda *a, **k: _Resp())
    with pytest.raises(RuntimeError, match="HTTP 500"):
        mail.send_mail("user@test.dev", "s", "b")


def test_forgot_uses_resend_when_configured(client, monkeypatch):
    """End-to-end: with only the HTTP transport configured, the forgot flow
    actually dispatches a branded reset email and the token still works."""
    sent = {}

    class _Resp:
        status_code = 200

    def fake_post(url, headers=None, json=None, timeout=None):
        sent.update(url=url, json=json)
        return _Resp()

    monkeypatch.setattr(settings, "SMTP_HOST", "", raising=False)
    monkeypatch.setattr(settings, "RESEND_API_KEY", "re_test_key", raising=False)
    monkeypatch.setattr(settings, "RESEND_FROM", "no-reply@test.dev", raising=False)
    monkeypatch.setattr(settings, "PUBLIC_ORIGIN", "http://testserver")
    monkeypatch.setattr(mail.httpx, "post", fake_post)

    r = client.post("/api/auth/forgot", json={"email": "demo@aegis.dev"})
    assert r.status_code == 200 and r.json()["ok"] is True
    assert sent["url"] == "https://api.resend.com/emails"
    assert "Set a new password" in sent["json"]["html"]
    assert "/app?reset=" in sent["json"]["text"]
