"""The standalone Admin Panel at /admin: serves admin.html (not the /app
SPA), stays noindex, and admin-only access is enforced server-side
(non-admin API access → 403). Also covers the env-bootstrapped admin."""

from __future__ import annotations


def test_admin_url_serves_standalone_admin_panel(client):
    for path in ("/admin", "/admin/", "/admin/overview"):
        r = client.get(path)
        assert r.status_code == 200, path
        assert 'id="admin-root"' in r.text, path
        assert "Admin sign in" in r.text, path
        assert "boot-splash" not in r.text, path  # standalone page, not the SPA
        assert r.headers.get("X-Robots-Tag") == "noindex, nofollow", path


def test_only_admin_can_call_admin_api(client, auth):
    # seeded demo account is admin (conftest SEED_DEMO=true)
    r = client.get("/api/admin/overview", headers=auth)
    assert r.status_code == 200, r.text

    # a regular user must be refused by the API itself, not just the UI
    r = client.post(
        "/api/auth/register",
        json={
            "email": "plain-user@example.com",
            "full_name": "Plain User",
            "password": "correct-horse-9",
            "accept_terms": True,
            "role": "user",
        },
    )
    assert r.status_code == 201, r.text
    token = r.json()["access_token"]
    r = client.get("/api/admin/overview", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 403, r.text
    r = client.get("/api/admin/users", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 403, r.text


def test_ensure_admin_from_env_creates_and_promotes(client, monkeypatch):
    """ADMIN_EMAIL/ADMIN_PASSWORD (server env only) guarantee an admin:
    created when missing, promoted when present, password never reset."""
    from aegis.api.app import ensure_admin_from_env
    from aegis.config import settings

    def login(email, password):
        return client.post("/api/auth/login", json={"email": email, "password": password})

    # 1) missing account → created as admin with the env password
    monkeypatch.setattr(settings, "ADMIN_EMAIL", "root-admin@example.com")
    monkeypatch.setattr(settings, "ADMIN_NAME", "Root Admin")
    monkeypatch.setattr(settings, "ADMIN_PASSWORD", "correct-horse-9")
    ensure_admin_from_env()
    r = login("root-admin@example.com", "correct-horse-9")
    assert r.status_code == 200, r.text
    assert r.json()["user"]["role"] == "admin"
    assert r.json()["user"]["full_name"] == "Root Admin"

    # 2) idempotent: a second boot leaves a matching password untouched
    ensure_admin_from_env()
    assert login("root-admin@example.com", "correct-horse-9").status_code == 200

    # 3) existing non-admin account → promoted, original password kept
    r = client.post(
        "/api/auth/register",
        json={
            "email": "promote-me@example.com",
            "full_name": "Promote Me",
            "password": "correct-horse-9",
            "accept_terms": True,
            "role": "user",
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["user"]["role"] == "user"
    monkeypatch.setattr(settings, "ADMIN_EMAIL", "promote-me@example.com")
    monkeypatch.setattr(settings, "ADMIN_PASSWORD", "a-different-password-9")
    ensure_admin_from_env()
    # the env password is the recovery source of truth: a mismatched
    # hash is repaired on boot, so the OLD password must now fail…
    r = login("promote-me@example.com", "correct-horse-9")
    assert r.status_code == 401, r.text
    # …and the env password signs in as admin
    r = login("promote-me@example.com", "a-different-password-9")
    assert r.status_code == 200, r.text
    assert r.json()["user"]["role"] == "admin"
    token = r.json()["access_token"]
    r = client.get(
        "/api/admin/overview", headers={"Authorization": f"Bearer {token}"}
    )
    assert r.status_code == 200, r.text


def test_vercel_config_has_no_html_rewrites():
    """Regression guard: rewrites of /app* and /admin* to /app.html /
    /admin.html returned 404 for both pages on the live Vercel site
    (those files are not served at the site root — the FastAPI function
    routes serve them, like /features). Keep rewrites out of vercel.json."""
    import json
    from pathlib import Path

    cfg = json.loads((Path(__file__).parent.parent / "vercel.json").read_text())
    assert "rewrites" not in cfg


def test_ensure_admin_password_only_defaults_email(client, monkeypatch):
    """Only ADMIN_PASSWORD set (with paste artifacts) → the default
    admin@aegis.dev admin is created. This is the one-variable path."""
    from aegis.api.app import ensure_admin_from_env
    from aegis.config import settings

    monkeypatch.setattr(settings, "ADMIN_EMAIL", "")
    monkeypatch.setattr(settings, "ADMIN_NAME", "")
    monkeypatch.setattr(settings, "ADMIN_PASSWORD", '  "correct-horse-9"  ')
    ensure_admin_from_env()
    r = client.post(
        "/api/auth/login",
        json={"email": "admin@aegis.dev", "password": "correct-horse-9"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["user"]["role"] == "admin"
    assert r.json()["user"]["full_name"] == "Admin"
