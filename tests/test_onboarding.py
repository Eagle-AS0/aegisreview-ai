"""§17 — Authentication, Password Recovery & First-Time Onboarding.

Server-side coverage of the 20 scenarios recorded in
docs/AUTHENTICATION_AND_ONBOARDING_TESTS.md. UI-level behaviour (wizard
rendering, type cards, redirections) is covered by tests/ui/assert_onboarding.js.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

PW = "correct-horse-9"


def _register(client, email, role=None, developer=None, password=PW):
    payload = {"email": email, "full_name": "T " + email.split("@")[0],
               "password": password, "accept_terms": True}
    if role:
        payload["role"] = role
    if developer:
        payload["developer"] = developer
    r = client.post("/api/auth/register", json=payload)
    assert r.status_code == 201, r.text
    return r.json()


def _login(client, email, password=PW):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def _hdr(tokens):
    return {"Authorization": "Bearer " + tokens["access_token"]}


@pytest.fixture(scope="module")
def super_admin(client):
    from aegis.api.app import ensure_admin_from_env
    from aegis.config import settings

    old = (settings.SUPER_ADMIN_EMAIL, settings.SUPER_ADMIN_PASSWORD, settings.SUPER_ADMIN_NAME)
    settings.SUPER_ADMIN_EMAIL = "onb-super@test.dev"
    settings.SUPER_ADMIN_PASSWORD = "Sup3r-Str0ng-Pass!"
    try:
        ensure_admin_from_env()
    finally:
        (settings.SUPER_ADMIN_EMAIL, settings.SUPER_ADMIN_PASSWORD,
         settings.SUPER_ADMIN_NAME) = old
    d = _login(client, "onb-super@test.dev", "Sup3r-Str0ng-Pass!")
    assert "access_token" in d, f"fixture login body: {d}"
    return d


# --- scenarios 1 & 2: signup paths ---------------------------------------- #
def test_user_signup_and_developer_application(client):
    user = _register(client, "onb-user@test.dev")
    assert user["user"]["role"] == "user"
    assert user["user"]["developer_request_status"] is None
    assert user["user"]["onboarding_completed"] is False

    dev = _register(client, "onb-dev@test.dev", role="developer", developer={
        "headline": "AppSec engineer", "skills": "python, flask",
        "expertise": "Application Security, API Security",
        "experience_level": "senior",
        "portfolio_url": "https://github.com/onbdev",
        "introduction": "I review web app security.",
    })
    assert dev["user"]["role"] == "user", "developer signup must NOT grant the role"
    assert dev["user"]["developer_request_status"] == "pending"

    hdr = _login(client, "onb-dev@test.dev")
    me = client.get("/api/auth/me", headers=_hdr(hdr)).json()
    assert me["headline"] == "AppSec engineer"
    assert me["developer_request_status"] == "pending"


# --- scenarios 3 & 18: pending = no developer powers; no self-approval ----- #
def test_pending_developer_cannot_use_developer_or_admin_surfaces(client, super_admin):
    dev = _login(client, "onb-dev@test.dev")
    me = client.get("/api/auth/me", headers=_hdr(dev)).json()

    # still a plain user — the role itself gates every developer surface
    me = client.get("/api/auth/me", headers=_hdr(dev)).json()
    assert me["role"] == "user"
    assert me["developer_request_status"] == "pending"

    # cannot see, approve or reject applications (Super-Admin only)
    r = client.get("/api/admin/developer-requests", headers=_hdr(dev))
    assert r.status_code == 403
    apps = client.get("/api/admin/developer-requests", headers=_hdr(super_admin)).json()
    target = next(a for a in apps if a["user"]["id"] == me["id"])
    assert client.post(f"/api/admin/developer-requests/{target['id']}/approve",
                       headers=_hdr(dev)).status_code == 403


# --- scenario 4: approval activates the role ------------------------------- #
def test_super_admin_approval_activates_developer(client, super_admin):
    _register(client, "onb-approve@test.dev", role="developer", developer={
        "headline": "Reviewer", "expertise": "Secure Code Review"})
    hdr = _login(client, "onb-approve@test.dev")
    me = client.get("/api/auth/me", headers=_hdr(hdr)).json()

    apps = client.get("/api/admin/developer-requests", headers=_hdr(super_admin)).json()
    target = next(a for a in apps if a["user"]["id"] == me["id"])
    r = client.post(f"/api/admin/developer-requests/{target['id']}/approve",
                    headers=_hdr(super_admin))
    assert r.status_code == 200 and r.json()["user_role"] == "developer"

    me2 = client.get("/api/auth/me", headers=_hdr(hdr)).json()
    assert me2["role"] == "developer"
    assert me2["developer_request_status"] == "approved"
    # a real developer surface now answers
    assert client.get("/api/reviews", headers=_hdr(hdr)).status_code == 200


# --- scenario 5: rejection + resubmission ---------------------------------- #
def test_rejection_and_resubmission(client, super_admin):
    _register(client, "onb-reject@test.dev", role="developer")
    hdr = _login(client, "onb-reject@test.dev")
    me = client.get("/api/auth/me", headers=_hdr(hdr)).json()
    apps = client.get("/api/admin/developer-requests", headers=_hdr(super_admin)).json()
    target = next(a for a in apps if a["user"]["id"] == me["id"])

    r = client.post(f"/api/admin/developer-requests/{target['id']}/reject",
                    headers=_hdr(super_admin), json={"note": "Needs more detail"})
    assert r.status_code == 200 and r.json()["user_role"] == "user"
    status = client.get("/api/auth/developer-request", headers=_hdr(hdr)).json()
    assert status["status"] == "rejected" and status["can_resubmit"] is True

    # resubmit → pending again
    r = client.post("/api/auth/developer-request/resubmit", headers=_hdr(hdr))
    assert r.status_code == 200 and r.json()["status"] == "pending"
    assert client.get("/api/auth/developer-request", headers=_hdr(hdr)).json()["status"] == "pending"


# --- scenario "Additional Information Required" ---------------------------- #
def test_info_required_flow(client, super_admin):
    _register(client, "onb-info@test.dev", role="developer")
    hdr = _login(client, "onb-info@test.dev")
    me = client.get("/api/auth/me", headers=_hdr(hdr)).json()
    apps = client.get("/api/admin/developer-requests", headers=_hdr(super_admin)).json()
    target = next(a for a in apps if a["user"]["id"] == me["id"])

    r = client.post(f"/api/admin/developer-requests/{target['id']}/info-required",
                    headers=_hdr(super_admin), json={"note": "Add your GitHub portfolio."})
    assert r.status_code == 200 and r.json()["status"] == "info_required"
    status = client.get("/api/auth/developer-request", headers=_hdr(hdr)).json()
    assert status["note"] == "Add your GitHub portfolio." and status["can_resubmit"] is True
    assert client.post("/api/auth/developer-request/resubmit", headers=_hdr(hdr)).status_code == 200


# --- scenarios 6/7/8/19: OAuth first-time + existing + linking ------------- #
def _oauth_signin(client, monkeypatch, sub, email):
    from aegis.api import oauth as oauth_mod

    ident = {"sub": sub, "email": email, "email_verified": True, "name": "OAuth " + sub}
    monkeypatch.setattr(oauth_mod, "token_exchange",
                        lambda *a, **k: {"access_token": "at", "id_token": "it"})
    monkeypatch.setattr(oauth_mod, "fetch_identity", lambda p, t: ident)
    monkeypatch.setattr(oauth_mod, "credentials", lambda name: ("id", "secret"))
    start = client.get("/api/auth/oauth/google", follow_redirects=False)
    assert start.status_code == 302
    from urllib.parse import parse_qs, urlparse
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    cb = client.get(f"/api/auth/oauth/google/callback?code=c&state={state}",
                    follow_redirects=False)
    assert cb.status_code == 302
    code = parse_qs(urlparse(cb.headers["location"]).query)["otc"][0]
    ex = client.post("/api/auth/oauth/exchange", json={"code": code})
    assert ex.status_code == 200, ex.text
    return ex.json()


def test_oauth_first_time_login_needs_onboarding_and_stays_user(client, monkeypatch):
    d = _oauth_signin(client, monkeypatch, "onb-oauth-1", "onb-oauth1@test.dev")
    assert d["user"]["role"] == "user"
    assert d["user"]["onboarding_completed"] is False
    assert d["user"]["has_password"] is False

    # OAuth-only account cannot unlink its only login method
    unlink = client.post("/api/auth/identities/unlink", headers=_hdr(d),
                         json={"provider": "google"})
    assert unlink.status_code == 409

    # choose Developer during onboarding → application, never the role
    r = client.patch("/api/auth/onboarding", headers=_hdr(d), json={
        "account_type": "developer", "display_name": "o1",
        "headline": "Reviewer", "expertise": "Web Application Security",
    })
    assert r.status_code == 200 and r.json()["onboarding_completed"] is True
    assert r.json()["developer_request_status"] == "pending"
    assert r.json()["role"] == "user"


def test_oauth_existing_account_preserves_role_and_status(client, monkeypatch):
    # pending applicant signs in with a matching verified OAuth e-mail
    d = _oauth_signin(client, monkeypatch, "onb-oauth-2", "onb-dev@test.dev")
    assert d["user"]["role"] == "user", "OAuth must never elevate"
    assert d["user"]["developer_request_status"] == "pending", "status preserved"


def test_oauth_approved_developer_not_demoted_by_oauth(client, monkeypatch, super_admin):
    d = _oauth_signin(client, monkeypatch, "onb-oauth-3", "onb-approve@test.dev")
    assert d["user"]["role"] == "developer", "existing role preserved on re-login"


# --- scenarios 9-12: forgot/reset ------------------------------------------ #
def _setup_mail(monkeypatch, sent):
    from aegis.config import settings
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.test")
    monkeypatch.setattr(settings, "SMTP_FROM", "no-reply@test")
    monkeypatch.setattr(settings, "PUBLIC_ORIGIN", "http://testserver")
    monkeypatch.setattr("aegis.api.auth_email.send_mail",
                        lambda to, subj, body, html=None: sent.update(to=to, subj=subj, body=body))


def test_forgot_password_is_uniform_and_sends_link(client, monkeypatch):
    sent = {}
    _setup_mail(monkeypatch, sent)
    # unknown address → same generic answer as a known one (no enumeration)
    unknown = client.post("/api/auth/forgot", json={"email": "nobody-7f3a@example.com"})
    known = client.post("/api/auth/forgot", json={"email": "onb-user@test.dev"})
    assert unknown.status_code == known.status_code == 200
    assert unknown.json()["detail"] == known.json()["detail"]
    assert "reset" in sent["body"].lower() and "/app?reset=" in sent["body"]


def test_reset_flow_and_single_use(client, monkeypatch):
    sent = {}
    _setup_mail(monkeypatch, sent)
    client.post("/api/auth/forgot", json={"email": "onb-user@test.dev"})
    token = sent["body"].split("/app?reset=")[1].split("\n")[0].strip()
    hdr = _login(client, "onb-user@test.dev")

    r = client.post("/api/auth/reset", json={"token": token, "password": "fresh-pass-123"})
    assert r.status_code == 200
    # single-use
    assert client.post("/api/auth/reset",
                       json={"token": token, "password": "again-pass-123"}).status_code == 400
    # old password dead, new works
    assert client.post("/api/auth/login",
                       json={"email": "onb-user@test.dev", "password": PW}).status_code == 401
    assert client.post("/api/auth/login",
                       json={"email": "onb-user@test.dev",
                             "password": "fresh-pass-123"}).status_code == 200
    # every session issued before the reset is revoked (§G)
    assert client.get("/api/auth/me", headers=_hdr(hdr)).status_code == 401


def test_reset_expired_and_invalid_tokens(client):
    from aegis.security import create_token
    from aegis.db import SessionLocal, User

    db = SessionLocal()
    try:
        uid = db.query(User).filter_by(email="onb-user@test.dev").one().id
    finally:
        db.close()
    expired = create_token(uid, "reset", timedelta(seconds=-10))
    r = client.post("/api/auth/reset", json={"token": expired, "password": "whatever-123"})
    assert r.status_code == 400
    r = client.post("/api/auth/reset", json={"token": "z" * 48, "password": "whatever-123"})
    assert r.status_code == 400


# --- scenarios 13/16: profile completion + recovery ------------------------ #
def test_onboarding_completion_and_avatar_validation(client):
    hdr = _login(client, "onb-user@test.dev", "fresh-pass-123")
    r = client.patch("/api/auth/onboarding", headers=_hdr(hdr), json={
        "display_name": "Ana", "organization": "Acme", "country": "Portugal",
        "profession": "Founder",
        "avatar": "data:image/png;base64," + "A" * 40,
    })
    assert r.status_code == 200 and r.json()["onboarding_completed"] is True
    assert r.json()["display_name"] == "Ana"

    bad = client.patch("/api/auth/onboarding", headers=_hdr(hdr),
                       json={"avatar": "data:text/html;base64,AAAA"})
    assert bad.status_code == 422

    # "incomplete profile recovery": /api/auth/me always carries the flag,
    # so a user who abandoned the wizard is routed back exactly once
    me = client.get("/api/auth/me", headers=_hdr(hdr)).json()
    assert me["onboarding_completed"] is True

    skip = _register(client, "onb-skip@test.dev")
    sh = _hdr(skip)
    r = client.post("/api/auth/onboarding/complete", headers=sh)
    assert r.status_code == 200 and r.json()["onboarding_completed"] is True


# --- scenarios 14/15/17/20: returning logins, sessions --------------------- #
def test_returning_logins_and_change_password_revocation(client):
    toks = _login(client, "onb-user@test.dev", "fresh-pass-123")
    hdr = toks
    assert client.get("/api/auth/me", headers=_hdr(hdr)).status_code == 200

    wrong = client.post("/api/auth/change-password", headers=_hdr(hdr),
                        json={"current_password": "nope-wrong-1", "new_password": "later-pass-9"})
    assert wrong.status_code == 401
    same = client.post("/api/auth/change-password", headers=_hdr(hdr),
                       json={"current_password": "fresh-pass-123",
                             "new_password": "fresh-pass-123"})
    assert same.status_code == 422

    r = client.post("/api/auth/change-password", headers=_hdr(hdr),
                    json={"current_password": "fresh-pass-123", "new_password": "later-pass-9"})
    assert r.status_code == 200
    # old access token revoked; refresh token revoked too
    assert client.get("/api/auth/me", headers=_hdr(hdr)).status_code == 401
    assert client.post("/api/auth/refresh",
                       json={"refresh_token": toks["refresh_token"]}).status_code == 401
    assert client.post("/api/auth/login",
                       json={"email": "onb-user@test.dev",
                             "password": "later-pass-9"}).status_code == 200


def test_logout_all_revokes_every_session(client):
    a = _login(client, "onb-user@test.dev", "later-pass-9")
    b = _login(client, "onb-user@test.dev", "later-pass-9")
    assert client.get("/api/auth/me", headers=_hdr(b)).status_code == 200
    assert client.post("/api/auth/logout-all", headers=_hdr(a)).status_code == 200
    assert client.get("/api/auth/me", headers=_hdr(b)).status_code == 401
    assert client.get("/api/auth/me", headers=_hdr(a)).status_code == 401


def test_identities_and_deletion_request(client):
    # dedicated account — password state of onb-user varies across scenarios
    _register(client, "onb-settings@test.dev")
    hdr = _login(client, "onb-settings@test.dev")
    # no linked providers for a local account
    assert client.get("/api/auth/identities", headers=_hdr(hdr)).json() == []
    unlink = client.post("/api/auth/identities/unlink", headers=_hdr(hdr),
                         json={"provider": "github"})
    assert unlink.status_code == 404

    r = client.post("/api/account/delete-request", headers=_hdr(hdr))
    assert r.status_code == 200 and r.json()["ticket_id"]
    # rides the normal ticket queue (creator can see it)
    tickets = client.get("/api/tickets", headers=_hdr(hdr)).json()
    ids = [t["id"] for t in (tickets if isinstance(tickets, list) else tickets.get("tickets", []))]
    assert r.json()["ticket_id"] in ids


def test_profile_update_cannot_touch_role_or_permissions(client):
    hdr = _login(client, "onb-settings@test.dev")
    r = client.patch("/api/auth/profile", headers=_hdr(hdr),
                     json={"display_name": "Renamed", "role": "admin"})
    assert r.status_code in (200, 422)  # 422 = unknown field rejected; never applied
    me = client.get("/api/auth/me", headers=_hdr(hdr)).json()
    assert me["role"] == "user"
    if r.status_code == 200:
        assert me["display_name"] == "Renamed"
