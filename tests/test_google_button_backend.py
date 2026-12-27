"""Google sign-in backend surface (2026-12-27 mandate).

The button itself is frontend (tests/ui/assert_google_button.js); here we pin
the server contract it depends on:

- ``GET /auth/callback`` serves the SPA shell (the Supabase-style redirectTo
  landing; the SPA completes sign-in from ?otc= / shows ?oauth_error=).
- ``GET /api/auth/oauth/providers`` honestly reports configuration:
  ``google`` needs only the public client ID (GIS), ``google_redirect``
  additionally needs the server-side secret. Secrets never appear.
"""

from __future__ import annotations

from aegis.config import settings


def test_auth_callback_serves_spa_shell(client):
    r = client.get("/auth/callback")
    assert r.status_code == 200
    assert "Continue with Google" in r.text  # SPA shell with the auth card


def test_providers_unconfigured_by_default(client, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "")
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "")
    body = client.get("/api/auth/oauth/providers").json()
    assert body["google"] is False
    assert "google_client_id" not in body
    assert "google_redirect" not in body


def test_providers_gis_only_needs_client_id(client, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "test-client-id.apps.googleusercontent.com")
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "")
    body = client.get("/api/auth/oauth/providers").json()
    assert body["google"] is True
    assert body["google_client_id"] == "test-client-id.apps.googleusercontent.com"
    assert body["google_redirect"] is False


def test_providers_redirect_needs_id_and_secret(client, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "test-client-id.apps.googleusercontent.com")
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "test-secret-value")
    body = client.get("/api/auth/oauth/providers").json()
    assert body["google"] is True
    assert body["google_redirect"] is True
    # the secret must never leak through the providers response
    assert "test-secret-value" not in str(body)


def test_oauth_start_unconfigured_is_honest_503(client, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "")
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "")
    r = client.get("/api/auth/oauth/google")
    assert r.status_code == 503
    assert "not configured" in r.json()["detail"]
