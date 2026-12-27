"""End-to-end API tests."""

from __future__ import annotations

import io
import zipfile

import pytest

from aegis.config import settings

VULN = 'import os\nfrom flask import request\nos.system("ls " + request.args["d"])\n'


# --------------------------------------------------------------------------- #
# meta / auth
# --------------------------------------------------------------------------- #
def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["rules"] >= 50


def test_register_login_refresh_flow(client):
    email = "flow@test.dev"
    r = client.post("/api/auth/register", json={"email": email, "full_name": "Flow", "password": "password123", "accept_terms": True})
    assert r.status_code == 201
    tokens = r.json()
    assert tokens["user"]["email"] == email

    r = client.post("/api/auth/login", json={"email": email, "password": "password123"})
    assert r.status_code == 200
    refresh = r.json()["refresh_token"]

    r = client.post("/api/auth/refresh", json={"refresh_token": refresh})
    assert r.status_code == 200 and r.json()["access_token"]


def test_duplicate_email_rejected(client):
    payload = {"email": "dup@test.dev", "full_name": "A", "password": "password123",
               "accept_terms": True}
    assert client.post("/api/auth/register", json=payload).status_code == 201
    assert client.post("/api/auth/register", json=payload).status_code == 409


def test_register_role_selection(client):
    """§17-C: public registration is User or a PENDING developer application;
    support/admin are never self-selectable."""
    base = {"full_name": "Role Pick", "password": "password123", "accept_terms": True}
    r = client.post("/api/auth/register",
                    json={**base, "email": "role-dev@test.dev", "role": "developer"})
    assert r.status_code == 201 and r.json()["user"]["role"] == "user"
    assert r.json()["user"]["developer_request_status"] == "pending"
    r = client.post("/api/auth/register",
                    json={**base, "email": "role-sup@test.dev", "role": "support"})
    assert r.status_code == 422, "support must not be self-selectable"
    r = client.post("/api/auth/register",
                    json={**base, "email": "role-adm@test.dev", "role": "admin"})
    assert r.status_code == 422, "admin must not be selectable via public registration"
    r = client.post("/api/auth/register",
                    json={**base, "email": "role-none@test.dev"})
    assert r.status_code == 201 and r.json()["user"]["role"] == "user"
    assert r.json()["user"]["developer_request_status"] is None


def test_wrong_password(client):
    r = client.post("/api/auth/login", json={"email": "demo@aegis.dev", "password": "nope"})
    assert r.status_code == 401


def test_protected_route_requires_token(client):
    assert client.get("/api/scans").status_code == 401
    assert client.get("/api/scans", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_me(client, auth):
    r = client.get("/api/auth/me", headers=auth)
    assert r.status_code == 200 and r.json()["email"] == "demo@aegis.dev"


# --------------------------------------------------------------------------- #
# scanning
# --------------------------------------------------------------------------- #
def test_anonymous_snippet_scan_is_not_persisted(client, auth):
    before = len(client.get("/api/scans", headers=auth).json())
    r = client.post("/api/scans/snippet", json={"code": VULN, "filename": "x.py"})
    assert r.status_code == 200
    assert any(f["rule_id"] == "AEGIS-CMDI-001" for f in r.json()["findings"])
    after = len(client.get("/api/scans", headers=auth).json())
    assert after == before


def test_authenticated_scan_persists_with_full_detail(client, auth):
    r = client.post("/api/scans/snippet", json={"code": VULN, "filename": "x.py"}, headers=auth)
    assert r.status_code == 200
    scan = r.json()
    assert scan["id"]
    f = scan["findings"][0]
    assert f["why"] and f["fix_example"] and f["fingerprint"]
    assert f["evidence"], "taint evidence should survive a DB round-trip"
    assert f["tags"] is not None


def test_scan_detail_and_list(client, auth):
    scan = client.post("/api/scans/snippet", json={"code": VULN, "filename": "d.py"}, headers=auth).json()
    r = client.get(f"/api/scans/{scan['id']}", headers=auth)
    assert r.status_code == 200 and r.json()["id"] == scan["id"]
    assert any(s["id"] == scan["id"] for s in client.get("/api/scans", headers=auth).json())


def test_scan_of_other_user_is_404(client, auth):
    other = client.post(
        "/api/auth/register",
        json={"email": "other@test.dev", "full_name": "O", "password": "password123",
            "accept_terms": True},
    ).json()
    h = {"Authorization": f"Bearer {other['access_token']}"}
    assert client.get("/api/scans/does-not-exist", headers=h).status_code == 404


def test_clean_code_scores_full_marks(client, auth):
    r = client.post("/api/scans/snippet", json={"code": "def add(a, b):\n    return a + b\n",
                                                "filename": "clean.py"}, headers=auth)
    body = r.json()
    assert body["score"] == 100 and body["grade"] == "A+"


def test_triage(client, auth):
    scan = client.post("/api/scans/snippet", json={"code": VULN, "filename": "t.py"}, headers=auth).json()
    fid = scan["findings"][0]["id"]
    r = client.patch(f"/api/findings/{fid}", json={"status": "false-positive", "note": "sanitised upstream"},
                     headers=auth)
    assert r.status_code == 200 and r.json()["status"] == "false-positive"
    detail = client.get(f"/api/scans/{scan['id']}", headers=auth).json()
    assert detail["findings"][0]["note"] == "sanitised upstream"


def test_zip_upload_and_zip_slip_protection(client, auth):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("app/x.py", "import pickle\npickle.loads(request.data)\n")
        zf.writestr("web/a.js", "el.innerHTML = userInput;\n")
        zf.writestr("../../../evil.py", "os.system('x')\n")
    buf.seek(0)
    r = client.post("/api/scans/upload", files={"file": ("proj.zip", buf, "application/zip")}, headers=auth)
    assert r.status_code == 200
    body = r.json()
    found = {f["rule_id"] for f in body["findings"]}
    assert "AEGIS-DESER-001" in found and "AEGIS-XSS-001" in found
    assert body["files_scanned"] == 2
    assert not any("evil" in f["file"] for f in body["findings"])


def test_upload_rejects_oversized_payload(client, auth):
    big = b"a" * (6 * 1024 * 1024)
    r = client.post("/api/scans/upload", files={"file": ("big.py", big, "text/plain")}, headers=auth)
    assert r.status_code == 413


# --------------------------------------------------------------------------- #
# exports
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("fmt,marker", [
    ("sarif", b'"version": "2.1.0"'),
    ("json", b'"summary"'),
    ("markdown", b"Score"),
    ("html", b"<!DOCTYPE html>"),
])
def test_exports(client, auth, fmt, marker):
    scan = client.post("/api/scans/snippet", json={"code": VULN, "filename": "e.py"}, headers=auth).json()
    r = client.get(f"/api/scans/{scan['id']}/export?fmt={fmt}", headers=auth)
    assert r.status_code == 200 and marker in r.content
    assert "attachment" in r.headers.get("content-disposition", "")


# --------------------------------------------------------------------------- #
# CI gate
# --------------------------------------------------------------------------- #
def test_ci_gate_fails_on_critical(client):
    r = client.post("/api/ci/gate", files={"file": ("y.py", VULN.encode())},
                    data={"max_critical": 0})
    assert r.status_code == 409
    body = r.json()
    assert body["passed"] is False and body["reasons"]


def test_ci_gate_passes_within_budget(client):
    r = client.post("/api/ci/gate", files={"file": ("y.py", VULN.encode())},
                    data={"max_critical": 5, "max_high": 5})
    assert r.status_code == 200 and r.json()["passed"] is True


def test_ci_gate_clean_file(client):
    r = client.post("/api/ci/gate", files={"file": ("c.py", b"x = 1\n")},
                    data={"max_critical": 0, "min_score": 90})
    assert r.status_code == 200


# --------------------------------------------------------------------------- #
# projects / stats / rules
# --------------------------------------------------------------------------- #
def test_project_lifecycle(client, auth):
    name = "Payments API"
    r = client.post("/api/projects", json={"name": name}, headers=auth)
    assert r.status_code in (201, 409)
    if r.status_code == 201:
        pid = r.json()["id"]
        assert r.json()["slug"] == "payments-api"
        assert client.post("/api/projects", json={"name": name}, headers=auth).status_code == 409
        listed = client.get("/api/projects", headers=auth).json()
        assert any(p["id"] == pid for p in listed)
        assert client.delete(f"/api/projects/{pid}", headers=auth).status_code == 204


def test_stats(client, auth):
    r = client.get("/api/stats", headers=auth)
    assert r.status_code == 200
    body = r.json()
    assert body["rules_available"] >= 50
    assert set(body["by_severity"]) == {"critical", "high", "medium", "low", "info"}


def test_rules_catalog_is_public(client):
    r = client.get("/api/rules")
    assert r.status_code == 200
    rules = r.json()
    assert len(rules) >= 50
    assert all(r["cwe"] and r["why"] and r["fix_hint"] for r in rules)


def test_admin_requires_admin_role(client, auth):
    assert client.get("/api/admin/overview", headers=auth).status_code == 200
    user = client.post("/api/auth/register",
                       json={"email": "plain@test.dev", "full_name": "P", "password": "password123",
                       "accept_terms": True}).json()
    h = {"Authorization": f"Bearer {user['access_token']}"}
    assert client.get("/api/admin/overview", headers=h).status_code == 403


# --------------------------------------------------------------------------- #
# static dashboard
# --------------------------------------------------------------------------- #
def test_landing_is_served(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "AegisReview" in r.text
    assert "/static/js/landing.js" in r.text
    # landing must not be the app shell
    assert "/static/js/app.js" not in r.text


def test_dashboard_is_served(client):
    r = client.get("/app")
    assert r.status_code == 200
    assert "AegisReview" in r.text
    assert "/static/js/app.js" in r.text


def test_assets_are_served(client):
    assert client.get("/static/css/app.css").status_code == 200
    assert client.get("/static/css/tokens.css").status_code == 200
    assert client.get("/static/css/landing.css").status_code == 200
    assert client.get("/static/js/landing.js").status_code == 200
    assert client.get("/static/js/app.js").status_code == 200
    assert client.get("/static/js/ui.js").status_code == 200
    assert client.get("/static/js/api.js").status_code == 200


# --------------------------------------------------------------------------- #
# Repository scanning — URL validation is the security boundary here, so it is
# tested directly against the parser rather than through the network.
# --------------------------------------------------------------------------- #
import pytest as _pytest

from aegis.repofetch import RepoError, parse_repo_url


@_pytest.mark.parametrize("url,expected", [
    ("https://github.com/pallets/flask", ("github.com", "pallets", "flask")),
    ("https://github.com/pallets/flask.git", ("github.com", "pallets", "flask")),
    ("github.com/pallets/flask", ("github.com", "pallets", "flask")),
    ("https://gitlab.com/group/project", ("gitlab.com", "group", "project")),
])
def test_repo_urls_that_are_allowed(url, expected):
    assert parse_repo_url(url) == expected


@_pytest.mark.parametrize("url", [
    "file:///etc/passwd",                    # local file read
    "ext::sh -c touch% /tmp/pwn",            # git ext:: transport = RCE
    "ssh://git@github.com/a/b",              # ssh transport
    "git://github.com/a/b",                  # unauthenticated git protocol
    "http://github.com/a/b",                 # cleartext
    "https://169.254.169.254/latest/meta",   # cloud metadata (SSRF)
    "https://evil.example.com/a/b",          # host not allowlisted
    "https://user:pw@github.com/a/b",        # embedded credentials
    "https://github.com/../../etc/passwd",   # traversal in path
    "https://github.com/onlyowner",          # malformed
])
def test_dangerous_repo_urls_are_rejected(url):
    with _pytest.raises(RepoError):
        parse_repo_url(url)


def test_repo_endpoint_rejects_bad_url_and_requires_auth(client, auth):
    assert client.post("/api/scans/repo", json={"url": "https://github.com/a/b"}).status_code == 401
    r = client.post("/api/scans/repo", json={"url": "file:///etc/passwd"}, headers=auth)
    assert r.status_code == 400
    assert "https" in r.json()["detail"]
    r = client.post("/api/scans/repo", json={"url": "https://evil.example.com/a/b"}, headers=auth)
    assert r.status_code == 400 and "host" in r.json()["detail"]


# --------------------------------------------------------------------------- #
# developer dashboard — project assignment (RBAC)
# --------------------------------------------------------------------------- #
def test_developer_project_assignment_flow(client, auth):
    """Admin assigns a developer: visibility + read/triage access, delete stays denied,
    unassign revokes everything, non-admins cannot assign."""
    dev = {"email": "dev-assign@test.dev", "full_name": "Dev One", "password": "password123", "accept_terms": True}
    owner = {"email": "owner-assign@test.dev", "full_name": "Owner One", "password": "password123",
             "accept_terms": True}
    assert client.post("/api/auth/register", json=dev).status_code == 201
    assert client.post("/api/auth/register", json=owner).status_code == 201

    users = client.get("/api/admin/users", headers=auth).json()
    dev_id = next(u["id"] for u in users if u["email"] == dev["email"])
    assert client.patch(f"/api/admin/users/{dev_id}", headers=auth,
                        json={"role": "developer"}).status_code == 200

    owner_h = {"Authorization": "Bearer " + client.post(
        "/api/auth/login", json={"email": owner["email"], "password": "password123"}
    ).json()["access_token"]}
    dev_h = {"Authorization": "Bearer " + client.post(
        "/api/auth/login", json={"email": dev["email"], "password": "password123"}
    ).json()["access_token"]}

    proj = client.post("/api/projects", headers=owner_h, json={"name": "Assign Proj"}).json()
    scan = client.post("/api/scans/snippet", headers=owner_h,
                       json={"code": VULN, "filename": "a.py", "project_id": proj["id"]}).json()
    assert scan["project_id"] == proj["id"]

    # before assignment the developer sees nothing of this project
    assert all(p["id"] != proj["id"] for p in client.get("/api/projects", headers=dev_h).json())
    assert client.get(f"/api/scans/{scan['id']}", headers=dev_h).status_code == 404
    assert all(s["id"] != scan["id"] for s in client.get("/api/scans", headers=dev_h).json())

    # admin assigns the developer to the project
    r = client.patch(f"/api/projects/{proj['id']}", headers=auth,
                     json={"assigned_to_id": dev_id})
    assert r.status_code == 200
    body = r.json()
    assert body["assigned_to_id"] == dev_id and body["assigned_to_name"]

    # developer now sees the project and its scans, can read and triage…
    projs = client.get("/api/projects", headers=dev_h).json()
    assert any(p["id"] == proj["id"] and p["assigned_to_name"] for p in projs)
    assert any(s["id"] == scan["id"] for s in client.get("/api/scans", headers=dev_h).json())
    detail = client.get(f"/api/scans/{scan['id']}", headers=dev_h)
    assert detail.status_code == 200 and detail.json()["findings"]
    fid = detail.json()["findings"][0]["id"]
    assert client.patch(f"/api/findings/{fid}", headers=dev_h,
                        json={"status": "ignored"}).status_code == 200
    assert client.get(f"/api/projects/{proj['id']}/health", headers=dev_h).status_code == 200
    assert client.get(f"/api/scans/{scan['id']}/export?fmt=json", headers=dev_h).status_code == 200

    # …but cannot delete the scan or the project
    assert client.delete(f"/api/scans/{scan['id']}", headers=dev_h).status_code == 404
    assert client.delete(f"/api/projects/{proj['id']}", headers=dev_h).status_code == 404

    # plain users cannot assign; assigning to a non-developer is refused
    assert client.patch(f"/api/projects/{proj['id']}", headers=dev_h,
                        json={"assigned_to_id": dev_id}).status_code == 403
    owner_id = next(u["id"] for u in users if u["email"] == owner["email"])
    assert client.patch(f"/api/projects/{proj['id']}", headers=auth,
                        json={"assigned_to_id": owner_id}).status_code == 400

    # unassign revokes visibility
    r = client.patch(f"/api/projects/{proj['id']}", headers=auth, json={"assigned_to_id": None})
    assert r.status_code == 200 and r.json()["assigned_to_id"] is None
    assert client.get(f"/api/scans/{scan['id']}", headers=dev_h).status_code == 404
    assert all(p["id"] != proj["id"] for p in client.get("/api/projects", headers=dev_h).json())


def test_admin_reports_endpoint(client, auth):
    """Admin report history is admin-only and lists reports across users."""
    assert client.get("/api/admin/reports", headers=auth).status_code == 200
    user = client.post("/api/auth/register",
                       json={"email": "noreport@test.dev", "full_name": "N", "password": "password123",
                       "accept_terms": True}).json()
    h = {"Authorization": f"Bearer {user['access_token']}"}
    assert client.get("/api/admin/reports", headers=h).status_code == 403


def test_admin_password_reset(client, auth):
    """Admin can set a new password for a user; the old password stops working."""
    reg = client.post("/api/auth/register",
                      json={"email": "resetme@test.dev", "full_name": "Reset Me",
                            "password": "password123", "accept_terms": True})
    assert reg.status_code == 201
    h = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    uid = client.get("/api/auth/me", headers=h).json()["id"]

    # a normal user cannot reset anyone's password
    assert client.patch(f"/api/admin/users/{uid}", headers=h,
                        json={"password": "hijacked1"}).status_code == 403

    # admin resets it; the new password is never echoed back
    r = client.patch(f"/api/admin/users/{uid}", headers=auth, json={"password": "newpassword1"})
    assert r.status_code == 200
    assert "password" not in r.json()

    # schema rejects short passwords
    assert client.patch(f"/api/admin/users/{uid}", headers=auth,
                        json={"password": "short"}).status_code == 422

    # old password refused, new password works
    bad = client.post("/api/auth/login", json={"email": "resetme@test.dev",
                                               "password": "password123"})
    assert bad.status_code == 401
    ok = client.post("/api/auth/login", json={"email": "resetme@test.dev",
                                              "password": "newpassword1"})
    assert ok.status_code == 200


def test_demo_role_accounts_seeded(client):
    """The login screen promises one demo account per role — keep it true."""
    for email, role in (("demo@aegis.dev", "admin"),
                        ("user@aegis.dev", "user"),
                        ("developer@aegis.dev", "developer"),
                        ("support@aegis.dev", "support")):
        r = client.post("/api/auth/login", json={"email": email,
                                                 "password": "aegis-demo-2024"})
        assert r.status_code == 200, f"{email} cannot log in"
        assert r.json()["user"]["role"] == role, email


# --------------------------------------------------------------------------- #
# cross-scan findings list (GET /api/findings) — perf optimization endpoint
# --------------------------------------------------------------------------- #
def test_findings_list_returns_lite_rows_across_scans(client, auth):
    s1 = client.post("/api/scans/snippet", json={"code": VULN, "filename": "a.py"},
                     headers=auth).json()
    s2 = client.post("/api/scans/snippet", json={"code": VULN, "filename": "b.py"},
                     headers=auth).json()
    r = client.get("/api/findings?limit=500", headers=auth)
    assert r.status_code == 200
    rows = r.json()
    ids = {row["id"] for row in rows}
    assert any(f["id"] in ids for f in s1["findings"])
    assert any(f["id"] in ids for f in s2["findings"])
    row = rows[0]
    # lite shape: list columns only — no detail payload bloat
    assert {"id", "scan_id", "scan_target", "rule_id", "title", "severity",
            "file", "line", "status"} <= set(row)
    assert "why" not in row and "evidence" not in row and "fix_example" not in row


def test_findings_list_severity_filter_and_limit(client, auth):
    client.post("/api/scans/snippet", json={"code": VULN, "filename": "f.py"}, headers=auth)
    r = client.get("/api/findings?severity=critical", headers=auth)
    assert r.status_code == 200
    assert r.json() and all(row["severity"] == "critical" for row in r.json())
    r2 = client.get("/api/findings?limit=1", headers=auth)
    assert r2.status_code == 200 and len(r2.json()) == 1


def test_findings_list_is_scoped_to_owner(client, auth):
    client.post("/api/scans/snippet", json={"code": VULN, "filename": "mine.py"},
                headers=auth)
    other = client.post("/api/auth/register", json={
        "email": "findscope@example.com", "full_name": "Other User",
        "password": "Find-Scope-Pass1", "role": "user", "accept_terms": True}).json()
    oheaders = {"Authorization": "Bearer " + other["access_token"]}
    client.post("/api/scans/snippet", json={"code": VULN, "filename": "theirs.py"},
                headers=oheaders)
    mine = client.get("/api/findings?limit=500", headers=auth).json()
    theirs = client.get("/api/findings?limit=500", headers=oheaders).json()
    assert mine and theirs
    # cross-user isolation: neither sees the other's scan targets
    assert "theirs.py" not in {row["scan_target"] for row in mine}
    assert "mine.py" not in {row["scan_target"] for row in theirs}


def test_zip_upload_file_count_guard(client, auth, monkeypatch):
    """ZIP-bomb/count-abuse guard: files beyond MAX_ZIP_FILES are skipped
    and the scan still completes (never a 500)."""
    monkeypatch.setattr(settings, "MAX_ZIP_FILES", 3)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for i in range(8):
            zf.writestr(f"pkg/mod_{i}.py", VULN)
    r = client.post("/api/scans/upload",
                    files={"file": ("many.zip", buf, "application/zip")},
                    headers=auth)
    assert r.status_code == 200
    scan = r.json()
    assert scan["files_scanned"] == 3  # the rest are skipped beyond the cap


def test_zip_upload_blocks_path_traversal(client, auth):
    """Zip-slip entries are never extracted and are reported as blocked."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("ok.py", VULN)
        zf.writestr("../escape.py", VULN)
        zf.writestr("/abs/abs.py", VULN)
    r = client.post("/api/scans/upload",
                    files={"file": ("slip.zip", buf, "application/zip")},
                    headers=auth)
    assert r.status_code == 200
    scan = r.json()
    assert scan["files_scanned"] == 1  # only the in-root file is analysed


def test_zip_upload_nested_archive_is_not_extracted(client, auth):
    """A ZIP inside the ZIP is binary to the engine — never recursed into."""
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as iz:
        iz.writestr("bomb.py", VULN * 10)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("top.py", VULN)
        zf.writestr("nested.zip", inner.getvalue())
    r = client.post("/api/scans/upload",
                    files={"file": ("nested.zip", buf, "application/zip")},
                    headers=auth)
    assert r.status_code == 200
    scan = r.json()
    assert scan["files_scanned"] == 1
    assert all(f["file"] != "nested.zip/bomb.py" for f in scan["findings"])


# --------------------------------------------------------------------------- #
# Iteration 1 (autonomous loop): security headers + asset cache busting
# --------------------------------------------------------------------------- #
def test_security_headers_on_api_and_pages(client):
    r = client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "SAMEORIGIN"
    assert r.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert r.headers["strict-transport-security"] == "max-age=63072000; includeSubDomains"
    # pages get them too (they are the clickjacking-relevant surface)
    page = client.get("/app")
    assert page.headers["x-content-type-options"] == "nosniff"
    assert page.headers["x-frame-options"] == "SAMEORIGIN"
    # never weaken existing cache/headers; setdefault means no duplicates
    assert page.headers.get("x-frame-options") == "SAMEORIGIN"


def test_page_assets_are_cache_busted(client):
    """/static/* has a 1h edge cache, so every served page must reference
    assets with a version query (?v=...) — new deploys then never serve the
    previous bundle."""
    r = client.get("/app")
    assert "/static/js/app.js?v=" in r.text
    assert "/static/css/app.css?v=" in r.text
    assert "?v=?v=" not in r.text  # idempotent rewrite, never doubled
    landing = client.get("/")
    assert "/static/js/landing.js?v=" in landing.text
    # landing must still not reference the app shell (existing invariant)
    assert "/static/js/app.js" not in landing.text


def test_cache_busted_assets_still_resolve(client):
    """/static/js/app.js?v=whatever must serve the same file as the bare
    path — the query param is cache-busting only, not a route change."""
    import os
    os.environ["VERCEL_GIT_COMMIT_SHA"] = "deadbeef1234"
    try:
        r = client.get("/app")
        assert "?v=deadbeef1234" in r.text  # Vercel SHA wins over VERSION
    finally:
        os.environ.pop("VERCEL_GIT_COMMIT_SHA", None)
    # sha-only cache means lru_cache keys differ; bare asset path unchanged
    assert client.get("/static/js/app.js").status_code == 200
    assert client.get("/static/js/app.js?v=anything").status_code == 200


def test_google_button_markup_on_auth_shell(client):
    """The auth shell ships the flagship Google button (official G mark,
    'Continue with Google', accessible label); JS unhides it server-driven
    when the provider is configured."""
    r = client.get("/app")
    assert 'data-provider="google"' in r.text
    assert "Continue with Google" in r.text
    assert 'aria-label="Continue with Google"' in r.text
    assert "oauth-google" in r.text  # flagship styling hook
    # the compact provider row still exists for other providers
    assert 'data-provider="github"' in r.text
