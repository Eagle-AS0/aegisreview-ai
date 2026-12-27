"""Admin platform-management APIs: severity overview, settings status,
guarded user/project deletion, ticket handling, users limit, health
diagnostics, and login rate limiting."""

from __future__ import annotations


def _register(client, email, role="user"):
    r = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "full_name": "Mgmt Tester",
            "password": "correct-horse-9",
            "accept_terms": True,
            "role": role,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_health_reports_engine_and_admin_presence(client):
    r = client.get("/api/health")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["database_engine"] in ("sqlite", "postgresql")
    # conftest seeds the demo admin, so an admin must exist
    assert body["admin_exists"] is True


def test_admin_overview_severity_counts(client, auth):
    r = client.get("/api/admin/overview", headers=auth)
    assert r.status_code == 200, r.text
    body = r.json()
    buckets = [
        body["findings_critical"],
        body["findings_high"],
        body["findings_medium"],
        body["findings_low"],
    ]
    assert all(isinstance(n, int) and n >= 0 for n in buckets)
    # seeded demo scan has findings; buckets never exceed the total
    assert sum(buckets) > 0
    assert sum(buckets) <= body["findings"]


def test_admin_settings_endpoint(client, auth):
    r = client.get("/api/admin/settings", headers=auth)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["engine_version"]
    assert body["rules"] >= 1
    assert isinstance(body["ai_configured"], bool)
    assert isinstance(body["smtp_configured"], bool)
    assert body["admin_exists"] is True
    # never leak secret values through the settings view
    assert "test-secret-key" not in r.text

    other = _register(client, "mgmt-settings@example.com")
    r = client.get(
        "/api/admin/settings",
        headers={"Authorization": f"Bearer {other['access_token']}"},
    )
    assert r.status_code == 403, r.text


def test_admin_users_limit_param(client, auth):
    r = client.get("/api/admin/users?limit=1", headers=auth)
    assert r.status_code == 200, r.text
    assert len(r.json()) == 1


def test_admin_cannot_delete_self_but_can_delete_user(client, auth):
    me = client.get("/api/auth/me", headers=auth).json()

    victim = _register(client, "mgmt-delete-me@example.com")
    victim_id = victim["user"]["id"]
    victim_auth = {"Authorization": f"Bearer {victim['access_token']}"}

    # non-admin cannot delete accounts at all
    r = client.delete(f"/api/admin/users/{victim_id}", headers=victim_auth)
    assert r.status_code == 403, r.text

    # safeguard: an admin cannot delete their own account
    r = client.delete(f"/api/admin/users/{me['id']}", headers=auth)
    assert r.status_code == 400, r.text

    # admin deletes the user; the account is really gone
    r = client.delete(f"/api/admin/users/{victim_id}", headers=auth)
    assert r.status_code == 204, r.text
    r = client.post(
        "/api/auth/login",
        json={"email": "mgmt-delete-me@example.com", "password": "correct-horse-9"},
    )
    assert r.status_code == 401, r.text
    r = client.get("/api/admin/users?limit=2000", headers=auth)
    assert all(u["id"] != victim_id for u in r.json())


def test_admin_delete_project_with_scan(client, auth):
    r = client.post("/api/projects", json={"name": "Mgmt Delete Project"}, headers=auth)
    assert r.status_code == 201, r.text
    project_id = r.json()["id"]

    r = client.post(
        "/api/scans/snippet",
        json={"code": "x = 1\n", "filename": "a.py", "project_id": project_id},
        headers=auth,
    )
    assert r.status_code == 200, r.text
    scan_id = r.json()["id"]

    other = _register(client, "mgmt-proj@example.com")
    r = client.delete(
        f"/api/admin/projects/{project_id}",
        headers={"Authorization": f"Bearer {other['access_token']}"},
    )
    assert r.status_code == 403, r.text

    r = client.delete(f"/api/admin/projects/{project_id}", headers=auth)
    assert r.status_code == 204, r.text

    r = client.get("/api/admin/projects", headers=auth)
    assert all(p["id"] != project_id for p in r.json())
    r = client.get("/api/admin/scans", headers=auth)
    assert all(s["id"] != scan_id for s in r.json())


def test_admin_ticket_respond_and_status_flow(client, auth):
    user = _register(client, "mgmt-ticket@example.com")
    user_auth = {"Authorization": f"Bearer {user['access_token']}"}

    r = client.post(
        "/api/tickets",
        json={"subject": "Help needed", "message": "Something broke"},
        headers=user_auth,
    )
    assert r.status_code == 201, r.text
    ticket_id = r.json()["id"]

    # the ticket owner cannot respond to their own ticket
    r = client.post(
        f"/api/tickets/{ticket_id}/respond",
        json={"response": "self reply"},
        headers=user_auth,
    )
    assert r.status_code == 403, r.text

    # admin responds (existing support endpoint admits admins)
    r = client.post(
        f"/api/tickets/{ticket_id}/respond",
        json={"response": "We are looking into it."},
        headers=auth,
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "responded"
    assert r.json()["response"] == "We are looking into it."

    # admin changes status; the owner sees the outcome
    r = client.patch(
        f"/api/tickets/{ticket_id}/status", json={"status": "closed"}, headers=auth
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "closed"

    r = client.get(f"/api/tickets/{ticket_id}", headers=user_auth)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "closed"


def test_login_rate_limit_blocks_after_repeated_failures(client):
    _register(client, "ratelimit-check@example.com")
    codes = []
    for _ in range(11):
        r = client.post(
            "/api/auth/login",
            json={"email": "ratelimit-check@example.com", "password": "wrong-password"},
        )
        codes.append(r.status_code)
    assert codes[0] == 401
    assert all(c == 401 for c in codes[:10])
    assert codes[10] == 429
