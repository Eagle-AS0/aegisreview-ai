"""Platform tests — roles (Admin/User/Developer/Support), tickets, notifications,
supported languages, reports, project health, AI recommendations, admin
management, and the project_id IDOR fix.

Each test docstring carries the test-case metadata (ID · feature · input ·
expected) used by the QA report in docs/REQUIREMENTS_AUDIT.md.
"""

from __future__ import annotations

import io
import json
import zipfile



VULN = 'import os\nfrom flask import request\nos.system("ls " + request.args["d"])\n'


def _register(client, email, name="Test User", password="password123"):
    r = client.post("/api/auth/register",
                    json={"email": email, "full_name": name, "password": password,
                    "accept_terms": True})
    assert r.status_code == 201, r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]


def _login(client, email, password="password123"):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# --------------------------------------------------------------------------- #
# roles & RBAC (M1/M2/M3/M4/M5)
# --------------------------------------------------------------------------- #
def test_registration_creates_plain_user_role(client):
    """TC-01 · Registration · new account · role must be 'user' (not admin/support)."""
    _, user = _register(client, "plain-role@test.dev")
    assert user["role"] == "user"
    assert user["is_active"] is True


def test_admin_can_assign_developer_and_support_roles(client, auth):
    """TC-02 · Role management · admin PATCH /api/admin/users · role change persisted."""
    _, user = _register(client, "to-promote@test.dev")
    r = client.patch(f"/api/admin/users/{user['id']}", json={"role": "developer"}, headers=auth)
    assert r.status_code == 200 and r.json()["role"] == "developer"
    r = client.patch(f"/api/admin/users/{user['id']}", json={"role": "support"}, headers=auth)
    assert r.status_code == 200 and r.json()["role"] == "support"


def test_admin_cannot_change_own_role_or_deactivate_self(client, auth):
    """TC-03 · Role management · admin self-modification · 400 (no lock-out)."""
    me = client.get("/api/auth/me", headers=auth).json()
    r = client.patch(f"/api/admin/users/{me['id']}", json={"role": "user"}, headers=auth)
    assert r.status_code == 400
    r = client.patch(f"/api/admin/users/{me['id']}", json={"is_active": False}, headers=auth)
    assert r.status_code == 400


def test_developer_cannot_access_admin_endpoints(client, auth):
    """TC-04 · RBAC · developer calls admin API · 403."""
    _, user = _register(client, "dev-rbac@test.dev")
    client.patch(f"/api/admin/users/{user['id']}", json={"role": "developer"}, headers=auth)
    h = _login(client, "dev-rbac@test.dev")
    for path in ("/api/admin/users", "/api/admin/logs", "/api/admin/scans",
                 "/api/admin/overview", "/api/admin/projects"):
        assert client.get(path, headers=h).status_code == 403, path
    # developer CAN use the working endpoints
    assert client.get("/api/scans", headers=h).status_code == 200
    assert client.get("/api/tickets", headers=h).status_code == 200


def test_plain_user_cannot_admin_or_respond_to_tickets(client, auth):
    """TC-05 · RBAC · user calls admin/support APIs · 403."""
    h, _ = _register(client, "plain-rbac@test.dev")
    assert client.get("/api/admin/users", headers=h).status_code == 403
    t = client.post("/api/tickets", json={"subject": "Need help", "message": "hi"},
                    headers=h).json()
    assert client.post(f"/api/tickets/{t['id']}/respond",
                       json={"response": "hello"}, headers=h).status_code == 403
    assert client.patch(f"/api/tickets/{t['id']}/status", json={"status": "closed"},
                        headers=h).status_code == 403


def test_disabled_account_cannot_login(client, auth):
    """TC-06 · Account status · admin deactivates user · login 403."""
    _, user = _register(client, "to-disable@test.dev")
    client.patch(f"/api/admin/users/{user['id']}", json={"is_active": False}, headers=auth)
    r = client.post("/api/auth/login",
                    json={"email": "to-disable@test.dev", "password": "password123"})
    assert r.status_code == 403


# --------------------------------------------------------------------------- #
# profile (DFD Developer 4.0)
# --------------------------------------------------------------------------- #
def test_profile_update_roundtrip(client):
    """TC-07 · Profile · PATCH /api/auth/profile · phone/bio persisted for self only."""
    h, user = _register(client, "profile@test.dev")
    r = client.patch("/api/auth/profile",
                     json={"full_name": "Dev One", "phone": "+91 9876543210",
                           "bio": "Backend engineer"},
                     headers=h)
    assert r.status_code == 200
    body = r.json()
    assert body["full_name"] == "Dev One"
    assert body["phone"] == "+91 9876543210"
    assert body["bio"] == "Backend engineer"
    me = client.get("/api/auth/me", headers=h).json()
    assert me["phone"] == "+91 9876543210" and me["bio"] == "Backend engineer"


# --------------------------------------------------------------------------- #
# support tickets (M4 — statuses per PDF §4.1.6)
# --------------------------------------------------------------------------- #
def test_ticket_lifecycle_open_responded_closed(client, auth):
    """TC-08 · Support tickets · user raises, support responds, support closes ·
    statuses open→responded→closed, response stored, creator notified."""
    h, _ = _register(client, "ticket-user@test.dev")
    # promote a second account to support
    _, sup = _register(client, "ticket-support@test.dev")
    client.patch(f"/api/admin/users/{sup['id']}", json={"role": "support"}, headers=auth)
    sh = _login(client, "ticket-support@test.dev")

    r = client.post("/api/tickets",
                    json={"subject": "Upload fails", "message": "ZIP upload returns 500"},
                    headers=h)
    assert r.status_code == 201
    t = r.json()
    assert t["status"] == "open" and t["creator_email"] == "ticket-user@test.dev"

    # support sees the queue, user only sees own
    assert any(x["id"] == t["id"] for x in client.get("/api/tickets", headers=sh).json())
    mine = client.get("/api/tickets", headers=h).json()
    assert [x["id"] for x in mine] == [t["id"]]

    r = client.post(f"/api/tickets/{t['id']}/respond",
                    json={"response": "Re-uploading as .zip fixed it — closing."},
                    headers=sh)
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "responded"
    assert body["response"].startswith("Re-uploading")
    assert body["assigned_to_name"] == "Ticket Support" or body["assigned_to_id"]

    # creator got a notification for the response
    notifs = client.get("/api/notifications", headers=h).json()
    assert any(n["title"] == "Ticket responded" for n in notifs["items"])

    r = client.patch(f"/api/tickets/{t['id']}/status", json={"status": "closed"}, headers=sh)
    assert r.status_code == 200 and r.json()["status"] == "closed"

    # a closed ticket cannot be responded to again
    r = client.post(f"/api/tickets/{t['id']}/respond",
                    json={"response": "late"}, headers=sh)
    assert r.status_code == 409


def test_ticket_forwarded_status(client, auth):
    """TC-09 · Support tickets · status forwarded (PDF enum) · accepted for support."""
    _, sup = _register(client, "fwd-support@test.dev")
    client.patch(f"/api/admin/users/{sup['id']}", json={"role": "support"}, headers=auth)
    sh = _login(client, "fwd-support@test.dev")
    h, _ = _register(client, "fwd-user@test.dev")
    t = client.post("/api/tickets", json={"subject": "Billing question",
                                          "message": "invoice wrong"}, headers=h).json()
    r = client.patch(f"/api/tickets/{t['id']}/status", json={"status": "forwarded"},
                     headers=sh)
    assert r.status_code == 200 and r.json()["status"] == "forwarded"


def test_ticket_is_invisible_to_other_users(client, auth):
    """TC-10 · Support tickets · IDOR · other user gets 404, not 403 (no existence leak)."""
    h1, _ = _register(client, "own-ticket@test.dev")
    h2, _ = _register(client, "stranger-ticket@test.dev")
    t = client.post("/api/tickets", json={"subject": "Private issue",
                                          "message": "secret"}, headers=h1).json()
    assert client.get(f"/api/tickets/{t['id']}", headers=h2).status_code == 404
    assert client.get("/api/tickets", headers=h2).json() == []


def test_ticket_input_validation(client):
    """TC-11 · Support tickets · empty/short subject · 422 validation error."""
    h, _ = _register(client, "validation-ticket@test.dev")
    r = client.post("/api/tickets", json={"subject": "x", "message": "y"}, headers=h)
    assert r.status_code == 422


# --------------------------------------------------------------------------- #
# notifications (M14)
# --------------------------------------------------------------------------- #
def test_scan_completion_notifies_owner_and_marks_read(client):
    """TC-12 · Notifications · scan completes · owner gets unread notification;
    mark-read and read-all flip unread count."""
    h, _ = _register(client, "notif-user@test.dev")
    client.post("/api/scans/snippet", json={"code": VULN, "filename": "n.py"}, headers=h)
    box = client.get("/api/notifications", headers=h).json()
    assert box["unread"] >= 1
    scan_notif = next(n for n in box["items"] if n["title"] == "Analysis complete")
    assert scan_notif["is_read"] is False and scan_notif["scan_id"]

    r = client.post(f"/api/notifications/{scan_notif['id']}/read", headers=h)
    assert r.status_code == 200 and r.json()["unread"] == box["unread"] - 1

    r = client.post("/api/notifications/read-all", headers=h)
    assert r.status_code == 200 and r.json()["unread"] == 0


def test_notification_is_scoped_to_owner(client):
    """TC-13 · Notifications · IDOR · cannot read/mark someone else's notification."""
    h1, _ = _register(client, "notif-a@test.dev")
    h2, _ = _register(client, "notif-b@test.dev")
    client.post("/api/scans/snippet", json={"code": VULN, "filename": "a.py"}, headers=h1)
    n = client.get("/api/notifications", headers=h1).json()["items"][0]
    assert client.post(f"/api/notifications/{n['id']}/read", headers=h2).status_code == 404
    # b's inbox does not contain a's notification
    assert all(x["id"] != n["id"] for x in client.get("/api/notifications",
                                                      headers=h2).json()["items"])


# --------------------------------------------------------------------------- #
# supported languages (M15)
# --------------------------------------------------------------------------- #
def test_languages_listed_for_selection(client, auth):
    """TC-14 · Supported languages · GET /api/languages · all engine languages listed."""
    rows = client.get("/api/languages", headers=auth).json()
    names = {r["name"].lower() for r in rows}
    assert {"python", "javascript", "java", "php", "go"} <= names
    assert len(rows) >= 20
    assert all(r["engine_supported"] for r in rows)


def test_language_selection_validated_on_snippet(client, auth):
    """TC-15 · Language selection · unknown language · 400; valid language accepted."""
    h, _ = _register(client, "lang-user@test.dev")
    r = client.post("/api/scans/snippet",
                    json={"code": VULN, "filename": "x.txt", "language": "Klingon"},
                    headers=h)
    assert r.status_code == 400 and "Unsupported" in r.json()["detail"]
    r = client.post("/api/scans/snippet",
                    json={"code": VULN, "filename": "x.txt", "language": "python"},
                    headers=h)
    assert r.status_code == 200
    assert r.json()["findings"], "forced language must drive rule selection"


def test_admin_language_crud(client, auth):
    """TC-16 · Language management · admin enable/disable/create/delete ·
    disabled language rejected at selection; non-engine language refused (400)."""
    rows = client.get("/api/languages?enabled_only=false", headers=auth).json()
    py = next(r for r in rows if r["name"].lower() == "python")

    # non-admin cannot manage languages
    h, _ = _register(client, "lang-plain@test.dev")
    assert client.post("/api/admin/languages",
                       json={"name": "python", "file_extensions": ".py"},
                       headers=h).status_code == 403

    # disable python → selection rejected
    r = client.patch(f"/api/admin/languages/{py['id']}", json={"enabled": False},
                     headers=auth)
    assert r.status_code == 200 and r.json()["enabled"] is False
    hl, _ = _register(client, "lang-disabled@test.dev")
    r = client.post("/api/scans/snippet",
                    json={"code": "x = 1", "filename": "a.py", "language": "python"},
                    headers=hl)
    assert r.status_code == 400 and "disabled" in r.json()["detail"]

    # re-enable
    r = client.patch(f"/api/admin/languages/{py['id']}", json={"enabled": True},
                     headers=auth)
    assert r.status_code == 200 and r.json()["enabled"] is True

    # language the engine cannot analyse is refused — no fake capability
    r = client.post("/api/admin/languages",
                    json={"name": "Brainfuck", "file_extensions": ".bf"}, headers=auth)
    assert r.status_code == 400


# --------------------------------------------------------------------------- #
# reports (M13)
# --------------------------------------------------------------------------- #
def test_report_generation_records_history(client, auth):
    """TC-17 · Reports · POST /api/scans/{id}/reports · file returned + row in history."""
    scan = client.post("/api/scans/snippet",
                       json={"code": VULN, "filename": "r.py"}, headers=auth).json()
    r = client.post(f"/api/scans/{scan['id']}/reports", json={"format": "html"},
                    headers=auth)
    assert r.status_code == 200
    assert "attachment" in r.headers["content-disposition"]
    assert b"<!DOCTYPE html>" in r.content
    history = client.get("/api/reports", headers=auth).json()
    assert history and history[0]["format"] == "html"
    # download again via report id
    rid = history[0]["id"]
    r2 = client.get(f"/api/reports/{rid}", headers=auth)
    assert r2.status_code == 200 and b"<!DOCTYPE html>" in r2.content


def test_report_access_is_scoped(client, auth):
    """TC-18 · Reports · IDOR · another user's report id → 404."""
    scan = client.post("/api/scans/snippet",
                       json={"code": VULN, "filename": "own.py"}, headers=auth).json()
    client.post(f"/api/scans/{scan['id']}/reports", json={"format": "json"}, headers=auth)
    rid = client.get("/api/reports", headers=auth).json()[0]["id"]
    h2, _ = _register(client, "report-stranger@test.dev")
    assert client.get(f"/api/reports/{rid}", headers=h2).status_code == 404
    assert client.get("/api/reports", headers=h2).json() == []


def test_report_rejects_unknown_format(client, auth):
    """TC-19 · Reports · unsupported format · 400/422 (never a silent html fallback)."""
    scan = client.post("/api/scans/snippet",
                       json={"code": "x=1", "filename": "f.py"}, headers=auth).json()
    r = client.get(f"/api/scans/{scan['id']}/export?fmt=docx", headers=auth)
    assert r.status_code == 400
    r = client.post(f"/api/scans/{scan['id']}/reports", json={"format": "docx"},
                    headers=auth)
    assert r.status_code == 422


def test_empty_analysis_report(client, auth):
    """TC-20 · Reports · clean scan · report still generates with zero findings."""
    scan = client.post("/api/scans/snippet",
                       json={"code": "def add(a, b):\n    return a + b\n",
                             "filename": "clean.py"}, headers=auth).json()
    r = client.post(f"/api/scans/{scan['id']}/reports", json={"format": "markdown"},
                    headers=auth)
    assert r.status_code == 200
    assert b"Score" in r.content and b"No findings" in r.content


# --------------------------------------------------------------------------- #
# project health score (M11)
# --------------------------------------------------------------------------- #
def test_health_score_history_recorded(client, auth):
    """TC-21 · Health score · scan attached to project · row appended; history readable."""
    p = client.post("/api/projects", json={"name": "Health Proj"}, headers=auth).json()
    client.post("/api/scans/snippet",
                json={"code": VULN, "filename": "h.py", "project_id": p["id"]},
                headers=auth)
    client.post("/api/scans/snippet",
                json={"code": "x = 1\n", "filename": "h2.py", "project_id": p["id"]},
                headers=auth)
    hist = client.get(f"/api/projects/{p['id']}/health", headers=auth).json()
    assert len(hist) == 2
    assert all(0 <= row["score"] <= 100 for row in hist)
    # newest first: clean scan (100) should be on top
    assert hist[0]["score"] == 100


def test_scan_cannot_attach_to_foreign_project(client, auth):
    """TC-22 · Project ownership · IDOR fix · scan with someone else's project_id → 404."""
    h_owner, _ = _register(client, "proj-owner@test.dev")
    p = client.post("/api/projects", json={"name": "Victim Proj"}, headers=h_owner).json()
    h_att, _ = _register(client, "proj-attacker@test.dev")
    r = client.post("/api/scans/snippet",
                    json={"code": VULN, "filename": "x.py", "project_id": p["id"]},
                    headers=h_att)
    assert r.status_code == 404
    # and the victim's project gained no scans
    health = client.get(f"/api/projects/{p['id']}/health", headers=h_owner).json()
    assert health == []


# --------------------------------------------------------------------------- #
# upload metadata (project_files, PDF §4.1.10)
# --------------------------------------------------------------------------- #
def test_upload_records_project_file_metadata(client, auth):
    """TC-23 · Project upload · file + zip uploads · project_files row in scan detail."""
    r = client.post("/api/scans/upload",
                    files={"file": ("app.py", b"import os\nos.system(1)\n", "text/x-python")},
                    headers=auth)
    assert r.status_code == 200
    files = r.json()["meta"]["project_files"]
    assert files and files[0]["file_name"] == "app.py"
    assert files[0]["upload_type"] == "file"
    assert files[0]["file_size"] == len(b"import os\nos.system(1)\n")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("src/main.py", "import pickle\npickle.loads(b'x')\n")
    buf.seek(0)
    r = client.post("/api/scans/upload",
                    files={"file": ("bundle.zip", buf, "application/zip")},
                    headers=auth)
    assert r.status_code == 200
    files = r.json()["meta"]["project_files"]
    assert files and files[0]["upload_type"] == "zip" and files[0]["file_name"] == "bundle.zip"


# --------------------------------------------------------------------------- #
# AI recommendations (M10)
# --------------------------------------------------------------------------- #
def test_ai_status_reports_byok_model(client, auth):
    """TC-24 · AI configuration · GET /api/ai/status · BYOK mode, no secrets.

    v2.2.0 switched AI review to bring-your-own-key: the platform never calls a
    model with a server-owned key, and the status says so explicitly. The
    endpoint is authenticated and answers *for the signed-in user*: without
    their own key, ``enabled`` is false with a machine-readable reason.
    """
    # authentication is required — the answer is scoped to one user
    assert client.get("/api/ai/status").status_code == 401

    body = client.get("/api/ai/status", headers=auth).json()
    assert body["mode"] == "bring_your_own_key"
    assert body["user_key_required"] is True
    assert body["platform_key_used_for_user_reviews"] is False
    assert body["consent_required"] is True
    # the feature exists, but THIS user has no key of their own yet
    assert body["platform_enabled"] is True
    assert body["enabled"] is False
    assert body["configured"] is False
    assert body["reason"] == "no_api_key"
    assert body["setup_url"] == "/settings/ai-provider"
    # never leaks key material or server configuration values
    assert body["model"] is None and body["base_url"] is None
    assert "sk-" not in json.dumps(body)
    assert set(body) == {
        "mode", "enabled", "user_key_required", "platform_key_configured",
        "platform_key_used_for_user_reviews", "model", "base_url",
        "consent_required", "providers", "platform_enabled", "reason",
        "configured", "provider", "provider_label", "connection_status",
        "connection_status_label", "last_success_at", "setup_url",
    }


def test_ai_review_requires_consent_then_configuration(client, auth):
    """TC-25 · AI review · consent=false → 400; consent=true without key → 503
    (clear configuration message; never a fabricated success)."""
    scan = client.post("/api/scans/snippet",
                       json={"code": VULN, "filename": "ai.py"}, headers=auth).json()
    r = client.post(f"/api/scans/{scan['id']}/ai-review", json={"consent": False},
                    headers=auth)
    assert r.status_code == 400 and "consent" in r.json()["detail"].lower()
    r = client.post(f"/api/scans/{scan['id']}/ai-review", json={"consent": True},
                    headers=auth)
    assert r.status_code == 503
    detail = r.json()["detail"]
    assert "AI provider" in detail and "Settings" in detail
    # the platform key is never used as a fallback for a user without one
    assert "AI_ENABLED" not in detail


def test_ai_review_happy_path_with_provider_double(client, auth, monkeypatch):
    """TC-26 · AI review · provider returns valid JSON · recommendations validated,
    redacted and persisted; hostile provider output is rejected."""
    import aegis.ai as ai_mod

    scan = client.post("/api/scans/snippet",
                       json={"code": VULN, "filename": "ai2.py"}, headers=auth).json()

    class _Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self):
            return json.dumps({
                "choices": [{"message": {"content": json.dumps({"recommendations": [
                    {"title": "Parameterise the query",
                     "message": "Use bound parameters instead of f-string interpolation.",
                     "severity": "critical", "file": "ai2.py", "line": 3},
                    {"title": "Bad line", "message": "x", "severity": "evil",
                     "file": "ai2.py", "line": "NaN"},
                ]})}}]
            }).encode()

    monkeypatch.setattr(ai_mod, "urlopen", lambda *a, **k: _Resp())
    # BYOK: the caller configures their OWN provider key. The platform key is
    # deliberately left unset — a platform-owned key must never be spent here.
    saved = client.put("/api/ai-provider/config", headers=auth, json={
        "provider": "openai", "api_key": "sk-user-own-key-not-real-0001",
        "model": "gpt-4o-mini", "is_enabled": True,
    })
    assert saved.status_code == 200, saved.text

    r = client.post(f"/api/scans/{scan['id']}/ai-review", json={"consent": True},
                    headers=auth)
    assert r.status_code == 200, r.text
    recs = r.json()
    assert recs, "expected stored recommendations"
    good = next(x for x in recs if x["title"] == "Parameterise the query")
    assert good["severity"] == "critical" and good["source"] == "ai"
    # invalid severity coerced to info, invalid line coerced to 0 — never 500
    assert all(x["severity"] in ("critical", "high", "medium", "low", "info")
               for x in recs)

    # persisted and readable via GET
    r = client.get(f"/api/scans/{scan['id']}/recommendations", headers=auth)
    assert r.status_code == 200 and len(r.json()) >= 1

    # a hostile/non-JSON provider must surface as 502, not silence
    class _Bad:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b"not json at all"

    monkeypatch.setattr(ai_mod, "urlopen", lambda *a, **k: _Bad())
    r = client.post(f"/api/scans/{scan['id']}/ai-review", json={"consent": True},
                    headers=auth)
    assert r.status_code == 502


def test_ai_payload_redacts_secrets(monkeypatch):
    """TC-27 · AI privacy · credential findings never leave with their snippet."""
    captured = {}

    class _Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self):
            return json.dumps({"choices": [{"message": {"content":
                '{"recommendations":[{"title":"t","message":"m","severity":"low","file":"x","line":1}]}'}}]}).encode()

    def fake_urlopen(req, timeout=None):
        captured["body"] = req.data.decode()
        return _Resp()

    monkeypatch.setattr("aegis.ai.urlopen", fake_urlopen)
    from aegis.ai import ProviderCredentials, review

    # BYOK: the user's own credentials are passed in explicitly.
    creds = ProviderCredentials(provider="openai", api_key="sk-user-own-key-0002",
                                model="gpt-4o-mini", base_url="https://api.openai.com/v1")
    out = review(
        {"target": "t", "score": 10, "grade": "F", "verdict": "x",
         "n_critical": 1, "n_high": 0, "n_medium": 0, "n_low": 0},
        [{"title": "Hardcoded secret", "severity": "critical", "file": "a.py",
          "line": 1, "rule_id": "AEGIS-SEC-001", "cwe": "CWE-798",
          "why": "secret in source", "tags": ["secrets"],
          "code": 'API_KEY = "sk_live_SUPERSECRET"'},
         {"title": "SQLi", "severity": "high", "file": "b.py", "line": 2,
          "rule_id": "AEGIS-SQLI-001", "cwe": "CWE-89", "why": "sqli",
          "tags": [], "code": 'password = "hunter2hunter2"'}],
        consent=True,
        credentials=creds,
    )
    assert out
    assert "sk_live_SUPERSECRET" not in captured["body"]
    assert "hunter2hunter2" not in captured["body"]


# --------------------------------------------------------------------------- #
# admin dashboards / monitoring (M2, M12)
# --------------------------------------------------------------------------- #
def test_admin_monitoring_endpoints(client, auth):
    """TC-28 · Admin dashboard · users/scans/projects/logs/overview · populated,
    include other users' data, and system_logs capture activity."""
    _, other = _register(client, "admin-watch@test.dev")
    h = _login(client, "admin-watch@test.dev")
    client.post("/api/scans/snippet", json={"code": VULN, "filename": "w.py"}, headers=h)

    users = client.get("/api/admin/users", headers=auth).json()
    assert any(u["email"] == "admin-watch@test.dev" for u in users)

    scans = client.get("/api/admin/scans", headers=auth).json()
    assert any(s["owner_email"] == "admin-watch@test.dev" for s in scans)

    projects = client.get("/api/admin/projects", headers=auth).json()
    assert isinstance(projects, list)

    logs = client.get("/api/admin/logs", headers=auth).json()
    actions = {row["action"] for row in logs}
    assert "auth.register" in actions and "scan.completed" in actions

    overview = client.get("/api/admin/overview", headers=auth).json()
    for key in ("users", "scans", "findings", "projects", "tickets", "languages",
                "reports", "engine_version", "rules"):
        assert key in overview


def test_admin_sees_all_scans_but_user_scans_are_private(client, auth):
    """TC-29 · Data isolation · admin may read any scan; users only their own."""
    h1, _ = _register(client, "iso-a@test.dev")
    h2, _ = _register(client, "iso-b@test.dev")
    s1 = client.post("/api/scans/snippet",
                     json={"code": VULN, "filename": "iso.py"}, headers=h1).json()
    # owner and admin can read
    assert client.get(f"/api/scans/{s1['id']}", headers=h1).status_code == 200
    assert client.get(f"/api/scans/{s1['id']}", headers=auth).status_code == 200
    # unrelated user cannot
    assert client.get(f"/api/scans/{s1['id']}", headers=h2).status_code == 404
