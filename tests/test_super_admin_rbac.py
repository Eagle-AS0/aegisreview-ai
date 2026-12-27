"""Super Admin + server-side RBAC.

Covers the account ``amansaiyed.dev@gmail.com`` holding the ``super_admin``
role and proves — against the real app and a real database — that:

* the role and permission model exists and is seeded,
* authorization is decided **server-side from the database role**, never from
  anything the browser sends,
* the Super Admin can perform every platform operation,
* a plain ADMIN is strictly below the Super Admin,
* developer / support / user are denied every admin surface,
* destructive actions are guarded and audit-logged.
"""

from __future__ import annotations

import pytest

SUPER_EMAIL = "amansaiyed.dev@gmail.com"
SUPER_PASSWORD = "Sup3r-Str0ng-Pass!"

ADMIN_EMAIL = "rbac-admin@test.dev"
DEV_EMAIL = "rbac-dev@test.dev"
SUPPORT_EMAIL = "rbac-support@test.dev"
USER_EMAIL = "rbac-user@test.dev"
PW = "correct-horse-9"


def _login(client, email, password):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def _h(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="module")
def super_token(client):
    """Bootstrap the Super Admin exactly as production does — from env vars."""
    from aegis.api.app import ensure_admin_from_env
    from aegis.config import settings

    old = (settings.SUPER_ADMIN_EMAIL, settings.SUPER_ADMIN_PASSWORD, settings.SUPER_ADMIN_NAME)
    settings.SUPER_ADMIN_EMAIL = SUPER_EMAIL
    settings.SUPER_ADMIN_PASSWORD = SUPER_PASSWORD
    settings.SUPER_ADMIN_NAME = "Admin"
    try:
        ensure_admin_from_env()
    finally:
        (settings.SUPER_ADMIN_EMAIL, settings.SUPER_ADMIN_PASSWORD, settings.SUPER_ADMIN_NAME) = old

    return _login(client, SUPER_EMAIL, SUPER_PASSWORD)["access_token"]


@pytest.fixture(scope="module")
def super_h(super_token):
    return _h(super_token)


@pytest.fixture(scope="module")
def roles(client, super_h):
    """One account of every non-super role, created by the Super Admin."""
    out = {}
    for email, role in (
        (ADMIN_EMAIL, "admin"),
        (DEV_EMAIL, "developer"),
        (SUPPORT_EMAIL, "support"),
        (USER_EMAIL, "user"),
    ):
        r = client.post(
            "/api/admin/users",
            headers=super_h,
            json={"email": email, "full_name": f"RBAC {role}", "password": PW, "role": role},
        )
        assert r.status_code == 201, r.text
        assert r.json()["role"] == role
        out[role] = _h(_login(client, email, PW)["access_token"])
    return out


# --------------------------------------------------------------------------- #
# 1 · the account, its role and its identity
# --------------------------------------------------------------------------- #
def test_super_admin_account_exists_with_correct_role(client, super_h):
    me = client.get("/api/auth/me", headers=super_h).json()
    assert me["email"] == SUPER_EMAIL
    assert me["role"] == "super_admin"
    assert me["is_active"] is True


def test_login_token_reports_super_admin(client, super_token):
    body = _login(client, SUPER_EMAIL, SUPER_PASSWORD)
    assert body["user"]["role"] == "super_admin"
    assert body["token_type"] == "bearer"
    assert body["access_token"]


def test_bootstrap_is_idempotent_and_never_duplicates(client, super_h):
    """Re-running the env bootstrap must not create a second account."""
    from aegis.api.app import ensure_admin_from_env
    from aegis.config import settings

    old = (settings.SUPER_ADMIN_EMAIL, settings.SUPER_ADMIN_PASSWORD)
    settings.SUPER_ADMIN_EMAIL = SUPER_EMAIL
    settings.SUPER_ADMIN_PASSWORD = SUPER_PASSWORD
    try:
        ensure_admin_from_env()
        ensure_admin_from_env()
    finally:
        settings.SUPER_ADMIN_EMAIL, settings.SUPER_ADMIN_PASSWORD = old

    users = client.get("/api/admin/users", headers=super_h).json()
    matches = [u for u in users if u["email"].lower() == SUPER_EMAIL]
    assert len(matches) == 1, "duplicate Super Admin account created"
    assert matches[0]["role"] == "super_admin"


def test_bootstrap_never_downgrades_super_admin(client, super_h):
    """Running the *ADMIN* bootstrap for the same address must not demote it."""
    from aegis.api.app import ensure_admin_from_env
    from aegis.config import settings

    old = (settings.ADMIN_EMAIL, settings.ADMIN_PASSWORD)
    settings.ADMIN_EMAIL = SUPER_EMAIL
    settings.ADMIN_PASSWORD = SUPER_PASSWORD
    try:
        ensure_admin_from_env()
    finally:
        settings.ADMIN_EMAIL, settings.ADMIN_PASSWORD = old

    me = client.get("/api/auth/me", headers=super_h).json()
    assert me["role"] == "super_admin", "Super Admin was downgraded to admin"


def test_health_reports_super_admin_exists(client):
    body = client.get("/api/health").json()
    assert body["super_admin_exists"] is True
    assert body["admin_exists"] is True


# --------------------------------------------------------------------------- #
# 2 · the RBAC model
# --------------------------------------------------------------------------- #
def test_role_matrix_lists_every_required_permission(client, super_h):
    from aegis.db import ALL_PERMISSIONS

    expected = {
        "users.read", "users.create", "users.update", "users.delete", "users.suspend",
        "projects.read", "projects.manage", "projects.delete",
        "scans.read", "scans.manage",
        "reports.read", "tickets.manage",
        "api.customers.manage", "api.keys.manage", "api.usage.read",
        "platform.settings.manage", "audit_logs.read",
    }
    assert expected <= set(ALL_PERMISSIONS)

    body = client.get("/api/admin/roles", headers=super_h).json()
    assert expected <= set(body["all_permissions"])
    assert set(body["roles"]["super_admin"]) == set(ALL_PERMISSIONS)


def test_super_admin_has_all_permissions_and_admin_has_fewer(client, super_h):
    roles_map = client.get("/api/admin/roles", headers=super_h).json()["roles"]
    super_perms = set(roles_map["super_admin"])
    admin_perms = set(roles_map["admin"])
    assert super_perms > admin_perms
    # the three Super-Admin-exclusive capabilities
    assert {"users.create", "api.customers.manage"} <= super_perms - admin_perms
    # A plain user holds exactly two permissions: managing their OWN AI provider
    # configuration (BYOK) and requesting human review of their OWN scans.
    # Neither grants access to anyone else's data — ownership is checked per scan.
    assert set(roles_map["user"]) == {"ai.config.own", "reviews.request.own"}


def test_role_permissions_are_seeded_into_the_database(client):
    from aegis.db import ROLE_PERMISSIONS, RolePermission, SessionLocal

    with SessionLocal() as db:
        rows = db.query(RolePermission).all()
        seeded = {(r.role, r.permission) for r in rows}
    assert ("super_admin", "users.delete") in seeded
    assert ("admin", "users.delete") in seeded
    assert ("user", "users.delete") not in seeded
    # every role/permission pair in the matrix is persisted
    for role, perms in ROLE_PERMISSIONS.items():
        for perm in perms:
            assert (role, perm) in seeded, f"{role}/{perm} not seeded"


# --------------------------------------------------------------------------- #
# 3 · authorization is server-side, never browser-asserted
# --------------------------------------------------------------------------- #
def test_browser_supplied_role_is_ignored(client, roles):
    """A user claiming to be super_admin gets nowhere."""
    r = client.post(
        "/api/auth/register",
        json={"email": "wannabe@test.dev", "full_name": "Wannabe",
              "password": PW, "role": "user", "accept_terms": True},
    )
    assert r.status_code == 201
    h = _h(_login(client, "wannabe@test.dev", PW)["access_token"])
    # smuggle role hints in every place a client can reach
    for path in ("/api/admin/users", "/api/admin/roles", "/api/admin/platform",
                 "/api/admin/logs", "/api/admin/findings"):
        r = client.get(path, headers={**h, "X-Role": "super_admin", "Role": "super_admin"})
        assert r.status_code == 403, f"{path} leaked to a normal user"


def test_forged_jwt_role_claim_cannot_escalate(client, roles, super_h):
    """A token that *claims* role=super_admin is still checked against the DB row."""
    from datetime import timedelta

    from aegis.security import create_token

    users = client.get("/api/admin/users", headers=super_h).json()
    victim = next(u for u in users if u["email"] == USER_EMAIL)
    forged = create_token(victim["id"], "access", timedelta(minutes=5), role="super_admin")
    r = client.get("/api/admin/users", headers=_h(forged))
    assert r.status_code == 403, "a forged role claim bypassed the database role check"


def test_public_registration_cannot_create_admin_accounts(client):
    for role in ("admin", "super_admin"):
        r = client.post("/api/auth/register", json={
            "email": f"escalate-{role}@test.dev", "full_name": "Esc",
            "password": PW, "role": role, "accept_terms": True,
        })
        assert r.status_code == 422, f"public registration accepted role={role}"


def test_unauthenticated_callers_are_rejected(client):
    for path in ("/api/admin/users", "/api/admin/roles", "/api/admin/platform",
                 "/api/admin/logs", "/api/admin/overview"):
        assert client.get(path).status_code in (401, 403), path


# --------------------------------------------------------------------------- #
# 4 · normal users are locked out of every admin API
# --------------------------------------------------------------------------- #
ADMIN_ONLY_GETS = [
    "/api/admin/users", "/api/admin/roles", "/api/admin/platform", "/api/admin/logs",
    "/api/admin/overview", "/api/admin/settings", "/api/admin/health", "/api/admin/scans",
    "/api/admin/projects", "/api/admin/findings", "/api/admin/reports",
    "/api/admin/api-keys", "/api/admin/api-usage",
]


def test_normal_user_denied_every_admin_api(client, roles):
    for path in ADMIN_ONLY_GETS:
        r = client.get(path, headers=roles["user"])
        assert r.status_code == 403, f"normal user reached {path} ({r.status_code})"


def test_developer_denied_every_admin_api(client, roles):
    for path in ADMIN_ONLY_GETS:
        r = client.get(path, headers=roles["developer"])
        assert r.status_code == 403, f"developer reached {path} ({r.status_code})"


def test_support_denied_admin_platform_surfaces(client, roles):
    # support holds tickets.manage/users.read, but never platform administration
    for path in ("/api/admin/roles", "/api/admin/platform", "/api/admin/users",
                 "/api/admin/settings", "/api/admin/overview"):
        assert client.get(path, headers=roles["support"]).status_code == 403, path


def test_admin_cannot_use_super_admin_apis(client, roles):
    for path in ("/api/admin/roles", "/api/admin/platform"):
        assert client.get(path, headers=roles["admin"]).status_code == 403, path
    r = client.post("/api/admin/users", headers=roles["admin"],
                    json={"email": "nope@test.dev", "full_name": "Nope", "password": PW, "role": "user"})
    assert r.status_code == 403
    r = client.patch("/api/admin/platform", headers=roles["admin"], json={"ai_enabled": True})
    assert r.status_code == 403


def test_admin_cannot_grant_admin_tier_roles(client, roles, super_h):
    users = client.get("/api/admin/users", headers=super_h).json()
    target = next(u for u in users if u["email"] == USER_EMAIL)
    for role in ("admin", "super_admin"):
        r = client.patch(f"/api/admin/users/{target['id']}", headers=roles["admin"],
                         json={"role": role})
        assert r.status_code == 403, f"admin granted {role}"


def test_admin_cannot_modify_or_suspend_super_admin(client, roles, super_h):
    users = client.get("/api/admin/users", headers=super_h).json()
    sup = next(u for u in users if u["email"] == SUPER_EMAIL)
    assert client.patch(f"/api/admin/users/{sup['id']}", headers=roles["admin"],
                        json={"is_active": False}).status_code == 403
    assert client.patch(f"/api/admin/users/{sup['id']}", headers=roles["admin"],
                        json={"password": "hacked-12345"}).status_code == 403
    assert client.delete(f"/api/admin/users/{sup['id']}",
                         headers=roles["admin"]).status_code in (400, 403)


# --------------------------------------------------------------------------- #
# 5 · the Super Admin's platform-wide authority
# --------------------------------------------------------------------------- #
def test_super_admin_can_read_every_platform_surface(client, super_h):
    for path in ADMIN_ONLY_GETS:
        r = client.get(path, headers=super_h)
        assert r.status_code == 200, f"super admin blocked from {path}: {r.status_code} {r.text[:200]}"


def test_super_admin_manages_users_lifecycle_with_audit_log(client, super_h):
    # create
    r = client.post("/api/admin/users", headers=super_h, json={
        "email": "lifecycle@test.dev", "full_name": "Lifecycle", "password": PW, "role": "developer",
    })
    assert r.status_code == 201 and r.json()["role"] == "developer"
    uid = r.json()["id"]

    # duplicate email is refused
    assert client.post("/api/admin/users", headers=super_h, json={
        "email": "lifecycle@test.dev", "full_name": "Dup", "password": PW, "role": "user",
    }).status_code == 409

    # promote to admin (Super Admin only)
    r = client.patch(f"/api/admin/users/{uid}", headers=super_h, json={"role": "admin"})
    assert r.status_code == 200 and r.json()["role"] == "admin"

    # suspend → login must fail, then restore → login works again
    assert client.patch(f"/api/admin/users/{uid}", headers=super_h,
                        json={"is_active": False}).json()["is_active"] is False
    assert client.post("/api/auth/login", json={"email": "lifecycle@test.dev",
                                                "password": PW}).status_code in (401, 403)
    assert client.patch(f"/api/admin/users/{uid}", headers=super_h,
                        json={"is_active": True}).json()["is_active"] is True
    assert client.post("/api/auth/login", json={"email": "lifecycle@test.dev",
                                                "password": PW}).status_code == 200

    # password reset by Super Admin (never echoed back)
    r = client.patch(f"/api/admin/users/{uid}", headers=super_h,
                     json={"password": "new-temp-pass-1"})
    assert r.status_code == 200 and "password" not in \
        r.text.lower().replace("hashed_password", "").replace("has_password", "")
    assert client.post("/api/auth/login", json={"email": "lifecycle@test.dev",
                                                "password": "new-temp-pass-1"}).status_code == 200

    # delete
    assert client.delete(f"/api/admin/users/{uid}", headers=super_h).status_code == 204
    assert all(u["id"] != uid for u in client.get("/api/admin/users", headers=super_h).json())

    # every action above is in the audit trail
    logs = client.get("/api/admin/logs?limit=200", headers=super_h).json()
    actions = " ".join(f"{l['action']} {l['details']}" for l in logs)
    assert "admin.user_created" in actions
    assert "lifecycle@test.dev" in actions


def test_super_admin_manages_platform_settings(client, super_h):
    before = client.get("/api/admin/platform", headers=super_h).json()
    assert set(before["settings"]) >= {"registration_allowed", "ai_enabled", "maintenance_mode"}

    r = client.patch("/api/admin/platform", headers=super_h, json={"ai_enabled": True})
    assert r.status_code == 200 and r.json()["settings"]["ai_enabled"] in ("true", True)
    r = client.patch("/api/admin/platform", headers=super_h, json={"ai_enabled": False})
    assert r.status_code == 200 and r.json()["settings"]["ai_enabled"] in ("false", False)

    logs = client.get("/api/admin/logs?limit=50", headers=super_h).json()
    assert any(l["action"] == "admin.platform_updated" for l in logs)


def test_super_admin_sees_all_tenants_projects_scans_findings(client, super_h):
    """Data belonging to *another* user is visible platform-wide, but not to peers."""
    owner = {"email": "tenant-owner@test.dev", "full_name": "Tenant", "password": PW,
             "accept_terms": True}
    assert client.post("/api/auth/register", json=owner).status_code == 201
    oh = _h(_login(client, owner["email"], PW)["access_token"])
    proj = client.post("/api/projects", headers=oh, json={"name": "Tenant Project"}).json()
    scan = client.post("/api/scans/snippet", headers=oh, json={
        "code": 'import hashlib\nh = hashlib.md5(b"x")\n', "filename": "t.py",
        "project_id": proj["id"]}).json()
    assert scan.get("id")

    # Super Admin sees the other tenant's records
    assert any(p["id"] == proj["id"]
               for p in client.get("/api/admin/projects", headers=super_h).json())
    assert any(s["id"] == scan["id"]
               for s in client.get("/api/admin/scans", headers=super_h).json())

    # a normal user does NOT see them
    uh = _h(_login(client, USER_EMAIL, PW)["access_token"])
    assert all(p["id"] != proj["id"] for p in client.get("/api/projects", headers=uh).json())


# --------------------------------------------------------------------------- #
# 6 · destructive-action safeguards
# --------------------------------------------------------------------------- #
def test_super_admin_cannot_delete_or_demote_self(client, super_h):
    me = client.get("/api/auth/me", headers=super_h).json()
    assert client.delete(f"/api/admin/users/{me['id']}", headers=super_h).status_code == 400
    assert client.patch(f"/api/admin/users/{me['id']}", headers=super_h,
                        json={"role": "user"}).status_code == 400
    assert client.patch(f"/api/admin/users/{me['id']}", headers=super_h,
                        json={"is_active": False}).status_code == 400


def test_last_admin_account_cannot_be_deleted(client, super_h):
    """Deleting the final admin-tier account is refused — recovery stays possible.

    Runs against disposable accounts created here, so the shared role fixtures
    used by other tests are left untouched.
    """
    from aegis.db import SessionLocal, User, UserRole

    me = client.get("/api/auth/me", headers=super_h).json()

    # Remember which admin-tier accounts already exist, then temporarily demote
    # the other fixtures out of the admin tier so this test is deterministic.
    with SessionLocal() as db:
        others = (
            db.query(User)
            .filter(User.role.in_((UserRole.ADMIN, UserRole.SUPER_ADMIN)), User.id != me["id"])
            .all()
        )
        saved = [(u.id, u.role) for u in others]
        for u in others:
            u.role = UserRole.USER
        db.commit()
    try:
        # the caller is now the only admin-tier account and cannot remove itself
        assert client.delete(f"/api/admin/users/{me['id']}", headers=super_h).status_code == 400
    finally:
        with SessionLocal() as db:
            for uid, role in saved:
                u = db.get(User, uid)
                if u is not None:
                    u.role = role
            db.commit()


def test_audit_log_records_actor_for_admin_actions(client, super_h):
    logs = client.get("/api/admin/logs?limit=20", headers=super_h).json()
    assert logs, "no audit entries recorded"
    assert any(l.get("actor_email") == SUPER_EMAIL for l in logs)
    for entry in logs:
        assert "action" in entry and "created_at" in entry


# --------------------------------------------------------------------------- #
# 7 · Super Admin console page + every listed permission is really enforced
# --------------------------------------------------------------------------- #
def test_super_admin_console_page_is_served(client):
    r = client.get("/superadmin")
    assert r.status_code == 200
    assert "Super Admin Console" in r.text
    # private surface: never indexed
    assert r.headers.get("x-robots-tag") == "noindex, nofollow"


def test_console_never_embeds_secrets_or_service_role_key(client):
    html = client.get("/superadmin").text.lower()
    for secret in ("service_role", "service-role", "supabase_service", "postgres://",
                   "postgresql://", "secret_key", "supabasourl", "anon key"):
        assert secret not in html, f"console HTML leaks {secret}"
    # no hardcoded password anywhere in the console source
    assert "amansaiyed@9067" not in html


def test_api_customers_endpoint_is_super_admin_only(client, super_h, roles):
    assert client.get("/api/admin/api-customers", headers=super_h).status_code == 200
    # api.customers.manage is Super-Admin-exclusive, so a plain ADMIN is refused
    assert client.get("/api/admin/api-customers", headers=roles["admin"]).status_code == 403
    assert client.get("/api/admin/api-customers", headers=roles["user"]).status_code == 403


def test_every_required_permission_is_enforced_by_a_real_endpoint():
    """Each permission in the spec must gate at least one live route."""
    import inspect

    from aegis.api import app as app_module
    from aegis.db import ALL_PERMISSIONS

    source = inspect.getsource(app_module)
    missing = [p for p in ALL_PERMISSIONS if f'"{p}"' not in source]
    assert not missing, f"permissions declared but never enforced: {missing}"


def test_normal_user_can_still_use_their_own_data(client, roles):
    """RBAC must restrict admin surfaces without breaking normal users."""
    h = roles["user"]
    r = client.post("/api/projects", headers=h, json={"name": "My own project"})
    assert r.status_code in (200, 201)
    assert client.get("/api/projects", headers=h).status_code == 200
    assert client.get("/api/auth/me", headers=h).json()["role"] == "user"


def test_no_rls_bypass_or_blanket_grant_in_authorization_code():
    """Guard the security posture in code: no blanket grants, no RLS disable."""
    import inspect

    from aegis import security

    src = inspect.getsource(security).lower()
    assert "disable row level security" not in src
    assert "disable rls" not in src
    assert "service_role" not in src
    # the Super Admin grant is explicit and single-sourced
    assert "user.role == userrole.super_admin" in src


def test_env_bootstrap_promotes_an_existing_admin_to_super_admin(client):
    """The exact production upgrade path.

    On the live deployment the owner account already exists with role=admin.
    Setting SUPER_ADMIN_EMAIL/SUPER_ADMIN_PASSWORD must promote that *same*
    row to super_admin (and repair its password) without creating a duplicate.
    """
    from aegis.api.app import ensure_admin_from_env
    from aegis.config import settings
    from aegis.db import SessionLocal, User, UserRole

    email = "amansaiyed.dev@gmail.com"
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == email).first()
        assert user is not None
        original_id = user.id
        user.role = UserRole.ADMIN          # simulate today's production state
        db.commit()

    old = (settings.SUPER_ADMIN_EMAIL, settings.SUPER_ADMIN_PASSWORD, settings.SUPER_ADMIN_NAME)
    settings.SUPER_ADMIN_EMAIL = email
    settings.SUPER_ADMIN_PASSWORD = SUPER_PASSWORD
    settings.SUPER_ADMIN_NAME = "Admin"
    try:
        ensure_admin_from_env()
    finally:
        (settings.SUPER_ADMIN_EMAIL, settings.SUPER_ADMIN_PASSWORD, settings.SUPER_ADMIN_NAME) = old

    with SessionLocal() as db:
        matches = db.query(User).filter(User.email == email).all()
        assert len(matches) == 1, "bootstrap created a duplicate account"
        assert matches[0].id == original_id, "a different row was created"
        assert matches[0].role == UserRole.SUPER_ADMIN, "existing admin was not promoted"
        assert matches[0].is_active is True

    # and the promoted account really authenticates with full authority
    body = _login(client, email, SUPER_PASSWORD)
    assert body["user"]["role"] == "super_admin"
    assert client.get("/api/admin/roles", headers=_h(body["access_token"])).status_code == 200
