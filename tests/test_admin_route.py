"""The /admin entry URL: serves the SPA shell, stays noindex, and the
admin-only rule is enforced server-side (non-admin API access → 403)."""

from __future__ import annotations


def test_admin_url_serves_app_shell(client):
    for path in ("/admin", "/admin/", "/admin/overview"):
        r = client.get(path)
        assert r.status_code == 200, path
        assert "boot-splash" in r.text  # same SPA shell as /app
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
            "role": "user",
        },
    )
    assert r.status_code == 201, r.text
    token = r.json()["access_token"]
    r = client.get("/api/admin/overview", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 403, r.text
    r = client.get("/api/admin/users", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 403, r.text
