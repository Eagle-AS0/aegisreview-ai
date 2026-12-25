"""OAuth sign-in (§E): authorization-code flow, CSRF, cancelled/invalid
callbacks, account linking and duplication prevention, role safety.

Provider network calls are monkeypatched at the module seams the code was
built for (token_exchange / fetch_identity) — the callback, state, linking
and exchange logic run for real. Live provider E2E requires real client
credentials and is documented in docs/OAUTH_CONFIGURATION.md.
"""

from __future__ import annotations

from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest

from aegis.api import oauth
from aegis.config import settings
from aegis.db import SessionLocal, User, UserIdentity
from aegis.security import create_token


@pytest.fixture
def google(client, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "test-client-id", raising=False)
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "test-client-secret", raising=False)
    return client


# NOTE: sub must stay unique ACROSS test files — auth_flows.py uses "g-sub-1",
# and identity linking matches (provider, sub) before e-mail.
IDENT = {"sub": "oauth-sub-fixed-1", "email": "oauth-user@test.dev",
         "email_verified": True, "name": "OAuth User"}


def start(google, provider="google"):
    """Fresh authorize redirect. The session-scoped client jar is cleared so
    cookies from earlier tests can never collide with this flow."""
    google.cookies.clear()
    r = google.get(f"/api/auth/oauth/{provider}", follow_redirects=False)
    assert r.status_code == 302, r.text
    q = parse_qs(urlparse(r.headers["location"]).query)
    return q["state"][0]


def oauth_error(response) -> str:
    """Decoded oauth_error message from a fail redirect."""
    q = parse_qs(urlparse(response.headers["location"]).query)
    return (q.get("oauth_error") or [""])[0]


def callback(google, state, code="good-code", error=None, follow_redirects=False):
    params = {"state": state}
    if error:
        params["error"] = error
    elif code:
        params["code"] = code
    return google.get("/api/auth/oauth/google/callback", params=params,
                      follow_redirects=follow_redirects)


def login_password(client, email):
    r = client.post("/api/auth/login", json={"email": email, "password": "correct-horse-9"})
    assert r.status_code == 200
    return r.json()


# --------------------------------------------------------------------------- #
# start / configuration honesty
# --------------------------------------------------------------------------- #
def test_unconfigured_provider_returns_503_not_redirect(client):
    r = client.get("/api/auth/oauth/google", follow_redirects=False)
    assert r.status_code == 503
    assert "not configured" in r.text


def test_unknown_provider_404(client):
    r = client.get("/api/auth/oauth/not-a-provider", follow_redirects=False)
    assert r.status_code == 404


def test_start_sets_signed_state_cookie_and_pkce(google):
    state = start(google)
    assert state, "authorize redirect must carry a state parameter"
    cookie = google.cookies.get(oauth.STATE_COOKIE)
    assert cookie == state, "state cookie must match the echoed state (CSRF)"


def test_providers_endpoint_reflects_configuration(google, monkeypatch):
    assert google.get("/api/auth/oauth/providers").json()["google"] is True
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "", raising=False)
    assert google.get("/api/auth/oauth/providers").json()["google"] is False


# --------------------------------------------------------------------------- #
# callback failure modes
# --------------------------------------------------------------------------- #
def test_cancelled_authorization(google):
    state = start(google)
    r = callback(google, state, error="access_denied")
    assert r.status_code == 302
    assert "oauth_error" in r.headers["location"]
    assert oauth_error(r) == "Google sign-in was cancelled or denied."


def test_incomplete_callback(google):
    state = start(google)
    r = google.get(f"/api/auth/oauth/google/callback?state={state}", follow_redirects=False)
    assert r.status_code == 302 and "incomplete" in oauth_error(r)


def test_state_mismatch_rejected_as_csrf(google):
    start(google)  # sets cookie for state A
    r = callback(google, "forged-state", code="x")
    assert r.status_code == 302 and "mismatch" in oauth_error(r)
    assert "otc=" not in r.headers["location"], "no session may be minted"


def test_expired_state_rejected(google):
    google.cookies.clear()  # avoid a stale jar cookie from another flow
    expired = create_token("google", "oauth_state", timedelta(seconds=-10), pkce="v")
    google.cookies.set(oauth.STATE_COOKIE, expired)
    r = callback(google, expired, code="x")
    assert r.status_code == 302 and "expired" in oauth_error(r)


def test_token_exchange_failure_is_safe(google, monkeypatch):
    state = start(google)

    def boom(provider, code, verifier, redirect_uri):
        raise oauth.OAuthError("Google rejected the sign-in attempt.")

    monkeypatch.setattr(oauth, "token_exchange", boom)
    r = callback(google, state)
    assert r.status_code == 302 and "rejected" in oauth_error(r)


# --------------------------------------------------------------------------- #
# success path: linking, roles, exchange codes
# --------------------------------------------------------------------------- #
def test_full_flow_creates_user_with_user_role_and_single_use_code(google, monkeypatch):
    state = start(google)
    monkeypatch.setattr(oauth, "token_exchange", lambda *a, **k: {"access_token": "t"})
    monkeypatch.setattr(oauth, "fetch_identity", lambda *a, **k: dict(IDENT))
    r = callback(google, state, follow_redirects=False)
    assert r.status_code == 302 and "otc=" in r.headers["location"]
    otc = parse_qs(urlparse(r.headers["location"]).query)["otc"][0]

    ex = google.post("/api/auth/oauth/exchange", json={"code": otc})
    assert ex.status_code == 200
    body = ex.json()
    assert body["user"]["email"] == IDENT["email"]
    assert body["user"]["role"] == "user", "OAuth profile must NEVER grant a staff role"

    # the exchange code is single-use
    ex2 = google.post("/api/auth/oauth/exchange", json={"code": otc})
    assert ex2.status_code == 401


def test_oauth_role_claims_never_escalate(google, monkeypatch):
    state = start(google)
    ident = {**IDENT, "name": "Root Admin", "role": "super_admin", "is_admin": True}
    monkeypatch.setattr(oauth, "token_exchange", lambda *a, **k: {"access_token": "t"})
    monkeypatch.setattr(oauth, "fetch_identity", lambda *a, **k: ident)
    r = callback(google, state, follow_redirects=False)
    otc = parse_qs(urlparse(r.headers["location"]).query)["otc"][0]
    body = google.post("/api/auth/oauth/exchange", json={"code": otc}).json()
    assert body["user"]["role"] == "user"


def test_existing_email_links_without_duplication(google, monkeypatch):
    import uuid

    email = f"oauth-link-{uuid.uuid4().hex[:8]}@test.dev"
    sub_id = f"link-sub-{uuid.uuid4().hex[:8]}"
    # a password account exists first
    reg = google.post("/api/auth/register", json={
        "email": email, "full_name": "Pre-existing", "password": "correct-horse-9"})
    assert reg.status_code in (200, 201), reg.text
    original_id = login_password(google, email)["user"]["id"]

    state = start(google)
    monkeypatch.setattr(oauth, "token_exchange", lambda *a, **k: {"access_token": "t"})
    monkeypatch.setattr(oauth, "fetch_identity",
                        lambda *a, **k: {**IDENT, "email": email, "sub": sub_id})
    r = callback(google, state, follow_redirects=False)
    otc = parse_qs(urlparse(r.headers["location"]).query)["otc"][0]
    body = google.post("/api/auth/oauth/exchange", json={"code": otc}).json()
    assert body["user"]["id"] == original_id, "same verified e-mail must link, not duplicate"

    s = SessionLocal()
    try:
        links = s.query(UserIdentity).filter_by(provider="google", provider_sub=sub_id).all()
        assert len(links) == 1 and links[0].user_id == original_id
        users = s.query(User).filter(User.email == email).all()
        assert len(users) == 1, "no duplicate account may be created"
    finally:
        s.close()


def test_existing_role_preserved_on_link(google, monkeypatch):
    import uuid

    from aegis.api.app import ensure_admin_from_env

    admin_email = f"oauth-admin-{uuid.uuid4().hex[:8]}@test.dev"
    reg = google.post("/api/auth/register", json={
        "email": admin_email, "full_name": "Will Be Admin", "password": "correct-horse-9"})
    assert reg.status_code in (200, 201, 409), reg.text
    # NOTE: on an empty database the FIRST registered account becomes admin;
    # in the shared test DB this account is usually a plain user. Promote it
    # explicitly through the real admin route — server-side role change only.
    reg_login = login_password(google, admin_email)
    admin_id = reg_login["user"]["id"]

    # promote server-side via the Super Admin bootstrap
    old = (settings.SUPER_ADMIN_EMAIL, settings.SUPER_ADMIN_PASSWORD, settings.SUPER_ADMIN_NAME)
    super_email = f"oauth-super-{uuid.uuid4().hex[:8]}@test.dev"
    settings.SUPER_ADMIN_EMAIL = super_email
    settings.SUPER_ADMIN_PASSWORD = "Sup3r-Str0ng-Pass!"
    try:
        ensure_admin_from_env()
    finally:
        (settings.SUPER_ADMIN_EMAIL, settings.SUPER_ADMIN_PASSWORD,
         settings.SUPER_ADMIN_NAME) = old
    sup = google.post("/api/auth/login", json={
        "email": super_email, "password": "Sup3r-Str0ng-Pass!"})
    assert sup.status_code == 200, sup.text
    promoted = google.patch(f"/api/admin/users/{admin_id}", headers={
        "Authorization": "Bearer " + sup.json()["access_token"],
    }, json={"role": "admin"})
    assert promoted.status_code == 200, promoted.text
    assert promoted.json()["role"] == "admin"

    state = start(google)
    ident = {**IDENT, "email": admin_email, "sub": "role-link-sub-1"}
    monkeypatch.setattr(oauth, "token_exchange", lambda *a, **k: {"access_token": "t"})
    monkeypatch.setattr(oauth, "fetch_identity", lambda *a, **k: ident)
    r = callback(google, state, follow_redirects=False)
    otc = parse_qs(urlparse(r.headers["location"]).query)["otc"][0]
    body = google.post("/api/auth/oauth/exchange", json={"code": otc}).json()
    assert body["user"]["role"] == "admin", "linking preserves the server-assigned role"


def test_unverified_provider_email_cannot_take_over_account(google, monkeypatch):
    """Unverified provider e-mail must not attach to an existing account."""
    reg = google.post("/api/auth/register", json={
        "email": "victim@test.dev", "full_name": "Victim", "password": "correct-horse-9"})
    assert reg.status_code in (200, 201)

    state = start(google)
    # the attacker controls a DIFFERENT provider identity (their own sub) but
    # claims the victim's e-mail address without provider verification
    ident = {**IDENT, "sub": "attacker-sub-9", "email": "victim@test.dev",
             "email_verified": False}
    monkeypatch.setattr(oauth, "token_exchange", lambda *a, **k: {"access_token": "t"})
    monkeypatch.setattr(oauth, "fetch_identity", lambda *a, **k: ident)
    r = callback(google, state)
    assert "not verified" in oauth_error(r)
    assert "otc=" not in r.headers["location"], "no session for an unverified claim"
