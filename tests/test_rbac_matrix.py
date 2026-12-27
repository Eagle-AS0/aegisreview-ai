"""Role × capability matrix (§F) — permanent regression gate.

Every row of the matrix in docs/ROLE_PERMISSION_MATRIX.md is asserted here
through real HTTP calls; hiding a frontend button is never the authorization
mechanism, so each row is checked against the SERVER's answer.
"""

from __future__ import annotations

import pytest


def login(client, email, password="correct-horse-9"):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def register(client, email):
    r = client.post("/api/auth/register", json={
        "email": email, "full_name": "T " + email.split("@")[0], "password": "correct-horse-9", "accept_terms": True})
    assert r.status_code in (200, 201, 409), r.text
    return login(client, email)


@pytest.fixture(scope="module")
def roles(client):
    out = {"user": register(client, "matrix-user@test.dev")}
    # bootstrap super admin once (module scope, shared client)
    from aegis.api.app import ensure_admin_from_env
    from aegis.config import settings

    old = (settings.SUPER_ADMIN_EMAIL, settings.SUPER_ADMIN_PASSWORD, settings.SUPER_ADMIN_NAME)
    settings.SUPER_ADMIN_EMAIL = "matrix-super@test.dev"
    settings.SUPER_ADMIN_PASSWORD = "Sup3r-Str0ng-Pass!"
    try:
        ensure_admin_from_env()
    finally:
        (settings.SUPER_ADMIN_EMAIL, settings.SUPER_ADMIN_PASSWORD,
         settings.SUPER_ADMIN_NAME) = old
    out["super"] = login(client, "matrix-super@test.dev", "Sup3r-Str0ng-Pass!")

    for role, email in (("admin", "matrix-admin@test.dev"),
                        ("developer", "matrix-dev@test.dev"),
                        ("support", "matrix-support@test.dev")):
        r = client.post("/api/admin/users", headers=out["super"], json={
            "email": email, "full_name": "Matrix " + role,
            "password": "correct-horse-9", "role": role})
        assert r.status_code in (201, 409), r.text
        out[role] = login(client, email)
    return out


def create_scan(client, headers):
    r = client.post("/api/scans/snippet", headers=headers, json={
        "code": "import os\ndef run(i):\n    os.system(i)\n", "filename": "x.py"})
    assert r.status_code in (200, 201), r.text
    return r.json()


def create_project(client, headers, name):
    r = client.post("/api/projects", headers=headers, json={"name": name})
    assert r.status_code in (200, 201), r.text
    return r.json()


# --------------------------------------------------------------------------- #
# user & role management
# --------------------------------------------------------------------------- #
def test_manage_users_is_staff_only(client, roles):
    assert client.get("/api/admin/users", headers=roles["admin"]).status_code == 200
    for role in ("user", "developer", "support"):
        assert client.get("/api/admin/users", headers=roles[role]).status_code == 403, role


def test_role_changes_admin_tier_only(client, roles):
    # account creation is Super-Admin-only (users.create); admin still holds
    # users.update, which is what role changes use.
    r = client.post("/api/admin/users", headers=roles["super"], json={
        "email": "matrix-new@test.dev", "full_name": "New",
        "password": "correct-horse-9", "role": "user"})
    assert r.status_code in (201, 409)
    for role in ("user", "developer", "support"):
        me = client.get("/api/auth/me", headers=roles[role]).json()
        rr = client.patch(f"/api/admin/users/{me['id']}", headers=roles[role],
                          json={"role": "admin"})
        assert rr.status_code == 403, role


def test_support_cannot_escalate_itself(client, roles):
    me = client.get("/api/auth/me", headers=roles["support"]).json()
    r = client.patch(f"/api/admin/users/{me['id']}", headers=roles["support"],
                     json={"role": "admin"})
    assert r.status_code == 403
    assert client.get("/api/auth/me", headers=roles["support"]).json()["role"] == "support"


# --------------------------------------------------------------------------- #
# projects & scans
# --------------------------------------------------------------------------- #
def test_users_own_projects_and_scans(client, roles):
    project = create_project(client, roles["user"], "Matrix Project")
    scan = create_scan(client, roles["user"])
    assert client.get(f"/api/projects/{project['id']}", headers=roles["user"]).status_code == 200
    assert client.get(f"/api/scans/{scan['id']}", headers=roles["user"]).status_code == 200


def test_users_cannot_read_others_projects(client, roles):
    project = create_project(client, roles["user"], "Matrix Private")
    for role in ("developer", "support"):
        r = client.get(f"/api/projects/{project['id']}", headers=roles[role])
        assert r.status_code == 404, role  # existence hidden from non-participants


def test_unassigned_developer_blocked_from_projects(client, roles):
    project = create_project(client, roles["user"], "Matrix Dev-Gate")
    r = client.get(f"/api/projects/{project['id']}", headers=roles["developer"])
    assert r.status_code == 404, "developers see only ASSIGNED projects"


def test_admin_reads_any_project(client, roles):
    project = create_project(client, roles["user"], "Matrix Admin View")
    assert client.get(f"/api/projects/{project['id']}", headers=roles["admin"]).status_code == 200


# --------------------------------------------------------------------------- #
# chat participation
# --------------------------------------------------------------------------- #
def test_chat_participants_exact(client, roles):
    project = create_project(client, roles["user"], "Matrix Chat")
    pid = project["id"]
    assert client.post(f"/api/projects/{pid}/messages", headers=roles["user"],
                       json={"body": "owner speaks"}).status_code == 201
    assert client.post(f"/api/projects/{pid}/messages", headers=roles["admin"],
                       json={"body": "admin speaks"}).status_code == 201
    assert client.get(f"/api/projects/{pid}/messages", headers=roles["support"]).status_code == 404
    assert client.get(f"/api/projects/{pid}/messages", headers=roles["developer"]).status_code == 404


# --------------------------------------------------------------------------- #
# human review: developer-only verification loop
# --------------------------------------------------------------------------- #
def test_review_loop_roles(client, roles):
    scan = create_scan(client, roles["user"])
    r = client.post(f"/api/scans/{scan['id']}/review-request", headers=roles["user"],
                    json={"question": "please verify"})
    assert r.status_code == 201, r.text
    rid = r.json()["id"]

    # admins route, users cannot set developer statuses
    me_dev = client.get("/api/auth/me", headers=roles["developer"]).json()
    dev_id = me_dev["id"]  # assign OUR developer, not whatever the shared DB has first
    assert client.post(f"/api/reviews/{rid}/assign", headers=roles["admin"],
                       json={"developer_id": dev_id}).status_code == 200
    assert client.post(f"/api/reviews/{rid}/status", headers=roles["user"],
                       json={"status": "fix_suggested"}).status_code == 403

    assert client.post(f"/api/reviews/{rid}/status", headers=roles["developer"],
                       json={"status": "fix_suggested", "note": "parametrise"}).status_code == 200
    # requester may submit the fix; nobody else
    assert client.post(f"/api/reviews/{rid}/status", headers=roles["developer"],
                       json={"status": "fix_submitted"}).status_code == 403
    assert client.post(f"/api/reviews/{rid}/status", headers=roles["user"],
                       json={"status": "fix_submitted", "note": "done"}).status_code == 200
    # support: neither queue actions nor verdicts
    assert client.post(f"/api/reviews/{rid}/status", headers=roles["support"],
                       json={"status": "resolved"}).status_code in (403, 409)


def test_verdicts_developer_only(client, roles):
    scan = create_scan(client, roles["user"])
    rid = client.post(f"/api/scans/{scan['id']}/review-request", headers=roles["user"],
                      json={"question": "verify"}).json()["id"]
    fid = scan["findings"][0]["id"]
    for role in ("user", "support", "admin", "super"):
        r = client.post(f"/api/reviews/{rid}/findings/{fid}/verdict",
                        headers=roles[role], json={"verdict": "verified"})
        assert r.status_code == 403, role


# --------------------------------------------------------------------------- #
# tickets: staff respond, creator replies/closes
# --------------------------------------------------------------------------- #
def test_ticket_lifecycle_roles(client, roles):
    r = client.post("/api/tickets", headers=roles["user"],
                    json={"subject": "Matrix ticket", "message": "body"})
    assert r.status_code == 201, r.text
    tid = r.json()["id"]

    assert client.post(f"/api/tickets/{tid}/respond", headers=roles["support"],
                       json={"response": "staff here"}).status_code == 200
    for role in ("user", "developer"):
        t = client.post("/api/tickets", headers=roles[role],
                        json={"subject": f"other {role}", "message": "b"})
        other = t.json()["id"]
        assert client.post(f"/api/tickets/{other}/respond", headers=roles[role],
                           json={"response": "self"}).status_code == 403, role
        client.post(f"/api/tickets/{other}/close", headers=roles[role])

    # creator replies and closes; strangers cannot touch it
    assert client.post(f"/api/tickets/{tid}/messages", headers=roles["user"],
                       json={"body": "thanks"}).status_code == 201
    assert client.post(f"/api/tickets/{tid}/messages", headers=roles["developer"],
                       json={"body": "sneaky"}).status_code == 404
    assert client.post(f"/api/tickets/{tid}/close", headers=roles["user"]).status_code == 200


# --------------------------------------------------------------------------- #
# platform admin surfaces
# --------------------------------------------------------------------------- #
def test_platform_settings_super_admin_only(client, roles):
    for role in ("admin", "developer", "support", "user"):
        assert client.get("/api/admin/platform", headers=roles[role]).status_code == 403, role
    assert client.get("/api/admin/platform", headers=roles["super"]).status_code == 200
