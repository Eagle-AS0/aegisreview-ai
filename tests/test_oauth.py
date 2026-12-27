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
from aegis.legal import TERMS_VERSION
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
        "email": email, "full_name": "Pre-existing", "password": "correct-horse-9", "accept_terms": True})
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
        "email": admin_email, "full_name": "Will Be Admin", "password": "correct-horse-9", "accept_terms": True})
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
        "email": "victim@test.dev", "full_name": "Victim", "password": "correct-horse-9", "accept_terms": True})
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


# --------------------------------------------------------------------------- #
# Google Identity Services (GIS / FedCM): ID-token sign-in.
# The network seam (_fetch_google_jwks) is monkeypatched to a test keypair,
# exactly like the redirect-flow seams above; every validation step runs.
# --------------------------------------------------------------------------- #

import json as _json

from cryptography.hazmat.primitives.asymmetric import rsa
from jose import jwt as jose_jwt

GIS_CLIENT_ID = "test-client-id"
GIS_SUB = "gis-sub-fixed-1"
GIS_EMAIL = "gis-user@test.dev"

_KID = "gis-test-kid"


def _b64url_uint(v: int) -> str:
    import base64
    raw = v.to_bytes((v.bit_length() + 7) // 8, "big")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _jwk_from_private(priv, kid: str) -> dict:
    """Public JWK dict for a private RSA key (manual, version-proof)."""
    pub = priv.public_key().public_numbers()
    return {"kty": "RSA", "kid": kid, "alg": "RS256", "use": "sig",
            "n": _b64url_uint(pub.n), "e": _b64url_uint(pub.e)}


def _pem(priv) -> bytes:
    from cryptography.hazmat.primitives import serialization
    return priv.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


_RSA = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_OTHER_RSA = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_GIS_JWKS = {"keys": [_jwk_from_private(_RSA, _KID)]}
_GIS_SIGN_KEY = _pem(_RSA)
_OTHER_SIGN_KEY = _pem(_OTHER_RSA)


@pytest.fixture
def gis(google, monkeypatch):
    """GIS environment: google configured + JWKS seam returns the test key."""
    monkeypatch.setattr(oauth, "_fetch_google_jwks", lambda: _GIS_JWKS)
    oauth._google_jwks_cache.update({"jwks": None, "fetched_at": None})
    return google


def _gis_token(nonce=None, **overrides):
    now = int(__import__("datetime").datetime.now(__import__("datetime").timezone.utc).timestamp())
    claims = {
        "iss": "https://accounts.google.com", "azp": GIS_CLIENT_ID, "aud": GIS_CLIENT_ID,
        "sub": GIS_SUB, "email": GIS_EMAIL, "email_verified": True, "name": "GIS User",
        "iat": now, "exp": now + 3600,
    }
    if nonce is not None:
        claims["nonce"] = nonce
    claims.update(overrides)
    key = overrides.pop("_key", _GIS_SIGN_KEY)
    if key is None:  # sign with an unrelated key → bad signature
        key = _OTHER_SIGN_KEY
    return jose_jwt.encode(claims, key, algorithm="RS256", headers={"kid": _KID})


def _gis_nonce(client) -> str:
    return client.get("/api/auth/google/gis-nonce").json()["nonce"]


def _gis_call(client, token, nonce):
    return client.post("/api/auth/google/gis",
                       json={"credential": token, "nonce": nonce})


def _gis_ok(client, **overrides):
    """The full happy-path handshake: server nonce → Google token carrying
    that nonce → POST. Returns the JSON session response."""
    nonce = _gis_nonce(client)
    token = _gis_token(nonce=nonce, **overrides)
    r = _gis_call(client, token, nonce)
    assert r.status_code == 200, r.text
    return r.json()


def test_gis_providers_expose_public_client_id(gis):
    body = gis.get("/api/auth/oauth/providers").json()
    assert body["google"] is True and body["google_client_id"] == GIS_CLIENT_ID
    assert "client_secret" not in _json.dumps(body)


def test_gis_nonce_is_signed_shortlived(gis):
    claims = oauth.decode(_gis_nonce(gis), expect="gis_nonce")
    assert claims and claims["sub"] == "google-gis"


def test_gis_new_user_created_with_user_role(gis):
    d = _gis_ok(gis)
    assert d["user"]["email"] == GIS_EMAIL
    assert d["user"]["role"] == "user"           # social sign-up is always User
    assert d["access_token"] and d["refresh_token"]
    me = gis.get("/api/auth/me", headers={"Authorization": f"Bearer {d['access_token']}"})
    assert me.status_code == 200 and me.json()["email"] == GIS_EMAIL


def test_gis_returning_user_no_duplicate(gis):
    d1 = _gis_ok(gis)
    d2 = _gis_ok(gis)
    assert d1["user"]["id"] == d2["user"]["id"]
    db = SessionLocal()
    try:
        n = len(db.query(UserIdentity).filter_by(
            provider="google", provider_sub=GIS_SUB).all())
        assert n == 1
    finally:
        db.close()


def test_gis_links_existing_account_by_verified_email(gis):
    """§7: an existing e-mail account is signed into (identity linked), not
    duplicated; §8: the existing role is preserved untouched. (Own sub so the
    identity lookup misses and the verified-e-mail link path runs.)"""
    LINK_EMAIL, LINK_SUB = "gis-link@test.dev", "gis-sub-link-1"
    reg = gis.post("/api/auth/register", json={
        "email": LINK_EMAIL, "full_name": "Pre-existing", "password": "Password!234", "accept_terms": True,
    })
    assert reg.status_code == 201
    existing_id = reg.json()["user"]["id"]
    d = _gis_ok(gis, sub=LINK_SUB, email=LINK_EMAIL)
    assert d["user"]["id"] == existing_id
    db = SessionLocal()
    try:
        u = db.get(User, existing_id)
        assert u.role.value == "user"            # role unchanged by Google
        assert len(u.identities) == 1
    finally:
        db.close()


def test_gis_developer_role_preserved(gis):
    DEV_EMAIL, DEV_SUB = "gis-dev@test.dev", "gis-sub-dev-1"
    reg = gis.post("/api/auth/register", json={
        "email": DEV_EMAIL, "full_name": "Dev", "password": "Password!234", "accept_terms": True,
    })
    assert reg.status_code == 201
    uid = reg.json()["user"]["id"]
    db = SessionLocal()
    try:
        u = db.get(User, uid); u.role = __import__("aegis.db", fromlist=["UserRole"]).UserRole.DEVELOPER
        db.commit()
    finally:
        db.close()
    d = _gis_ok(gis, sub=DEV_SUB, email=DEV_EMAIL)
    assert d["user"]["role"] == "developer"


def test_gis_rejects_wrong_audience(gis):
    r = _gis_call(gis, _gis_token(nonce=_gis_nonce(gis), aud="someone-elses-client"), _gis_nonce(gis))
    assert r.status_code == 401


def test_gis_rejects_wrong_issuer(gis):
    r = _gis_call(gis, _gis_token(nonce=_gis_nonce(gis), iss="https://evil.example"), _gis_nonce(gis))
    assert r.status_code == 401


def test_gis_rejects_bad_signature(gis):
    r = _gis_call(gis, _gis_token(nonce=_gis_nonce(gis), _key=None), _gis_nonce(gis))
    assert r.status_code == 401


def test_gis_rejects_expired_token(gis):
    r = _gis_call(gis, _gis_token(nonce=_gis_nonce(gis), exp=1), _gis_nonce(gis))
    assert r.status_code == 401


def test_gis_rejects_unverified_email(gis):
    UNV_EMAIL, UNV_SUB = "gis-unverified@test.dev", "gis-sub-unv-1"
    r = _gis_call(gis, _gis_token(nonce=_gis_nonce(gis), email_verified=False,
                                  sub=UNV_SUB, email=UNV_EMAIL), _gis_nonce(gis))
    assert r.status_code == 401
    db = SessionLocal()
    try:
        assert db.query(User).filter_by(email=UNV_EMAIL).first() is None
        assert db.query(UserIdentity).filter_by(provider_sub=UNV_SUB).first() is None
    finally:
        db.close()


def test_gis_rejects_missing_nonce(gis):
    token = _gis_token(nonce=_gis_nonce(gis))
    # an empty nonce field is a malformed request → 400 (server never trusts it)
    assert _gis_call(gis, token, "").status_code == 400


def test_gis_rejects_foreign_nonce(gis):
    other = create_token("not-gis", "gis_nonce", timedelta(minutes=5))
    assert _gis_call(gis, _gis_token(nonce=other), other).status_code == 401


def test_gis_rejects_expired_nonce(gis):
    stale = create_token("google-gis", "gis_nonce", timedelta(seconds=-10))
    assert _gis_call(gis, _gis_token(nonce=stale), stale).status_code == 401


def test_gis_rejects_nonce_not_in_token(gis):
    """Server-issued nonce + token that carries no nonce claim → mismatch."""
    r = _gis_call(gis, _gis_token(), _gis_nonce(gis))
    assert r.status_code == 401


def test_gis_unconfigured_returns_401_not_crash(google, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "", raising=False)
    r = _gis_call(google, "x.y.z", _gis_nonce(google))
    assert r.status_code == 401
    assert "not configured" in r.json()["detail"].lower()


def test_gis_missing_fields_400(gis):
    assert gis.post("/api/auth/google/gis", json={}).status_code == 400
    assert gis.post("/api/auth/google/gis", json={"credential": "x"}).status_code == 400


# --------------------------------------------------------------------------- #
# brief §8/§6 chain tests: session persistence, onboarding → developer
# request (never auto-approved), redirect-manipulation safety
# --------------------------------------------------------------------------- #
def test_gis_session_persists_and_refreshes(gis):
    """An OAuth-minted session behaves exactly like a password session:
    /me works, the refresh token issues a fresh access token."""
    body = _gis_ok(gis)
    auth = {"Authorization": "Bearer " + body["access_token"]}
    me = gis.get("/api/auth/me", headers=auth)
    assert me.status_code == 200 and me.json()["email"] == GIS_EMAIL

    r = gis.post("/api/auth/refresh", json={"refresh_token": body["refresh_token"]})
    assert r.status_code == 200 and r.json()["access_token"]
    me2 = gis.get("/api/auth/me",
                  headers={"Authorization": "Bearer " + r.json()["access_token"]})
    assert me2.status_code == 200 and me2.json()["email"] == GIS_EMAIL


def test_gis_onboarding_developer_request_never_auto_approves(gis):
    """The full §8 flow: new Google user → first-login onboarding → selects
    Developer → pending application → restricted tools stay blocked →
    returning Google login preserves the profile and pending state."""
    body = _gis_ok(gis)
    auth = {"Authorization": "Bearer " + body["access_token"]}

    me = gis.get("/api/auth/me", headers=auth).json()
    assert me["role"] == "user"
    assert me["onboarding_completed"] is False  # first-login wizard expected

    # complete onboarding choosing the Developer path
    r = gis.patch("/api/auth/onboarding", headers=auth,
                  json={"account_type": "developer", "display_name": "GIS Dev",
                        "headline": "security engineer", "skills": "python"})
    assert r.status_code == 200, r.text
    assert r.json()["role"] == "user"          # developer is NEVER auto-granted
    assert r.json()["onboarding_completed"] is True

    # application is on file, pending a Super Admin decision
    dr = gis.get("/api/auth/developer-request", headers=auth).json()
    assert dr["status"] == "pending"

    # restricted tools remain blocked before approval (no self-approval path)
    assert gis.get("/api/developer/review-queue", headers=auth).status_code == 403
    assert gis.get("/api/admin/settings", headers=auth).status_code == 403

    # returning Google login: same profile, role unchanged, wizard not re-shown
    body2 = _gis_ok(gis)
    assert body2["user"]["role"] == "user"
    assert body2["user"]["onboarding_completed"] is True
    dr2 = gis.get("/api/auth/developer-request",
                  headers={"Authorization": "Bearer " + body2["access_token"]}).json()
    assert dr2["status"] == "pending"


def test_oauth_fail_redirects_always_target_the_app_shell(google):
    """Fail paths redirect to the app shell with an error message — never to
    a caller-controlled URL (no open redirect via callback parameters)."""
    from urllib.parse import urlparse
    google.cookies.clear()
    r = google.get("/api/auth/oauth/google/callback",
                   params={"code": "x", "state": "forged"},
                   follow_redirects=False)
    assert r.status_code == 302
    loc = urlparse(r.headers["location"])
    assert loc.netloc == urlparse("http://testserver/app").netloc
    assert loc.path == "/app"
    assert "oauth_error" in loc.query


# --------------------------------------------------------------------------- #
# configuration-shape honesty: GIS needs only the client ID (PR-017 fix)
# --------------------------------------------------------------------------- #
def test_providers_gis_only_configuration(google, monkeypatch):
    """GOOGLE_CLIENT_ID without a secret is a complete GIS deployment:
    google=true (button must appear) + client id exposed + google_redirect
    honestly false (the code flow cannot exchange without the secret)."""
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "", raising=False)
    body = google.get("/api/auth/oauth/providers").json()
    assert body["google"] is True
    assert body["google_client_id"] == "test-client-id"
    assert body["google_redirect"] is False
    assert "secret" not in _json.dumps(body).lower()


def test_providers_full_configuration_reports_redirect(google, monkeypatch):
    """ID + secret: both flows usable — GIS primary, redirect fallback."""
    body = google.get("/api/auth/oauth/providers").json()
    assert body["google"] is True and body["google_redirect"] is True


def test_redirect_start_gis_only_is_honest_503(google, monkeypatch):
    """GIS-only deployment: the redirect start endpoint must not redirect to
    Google (no secret to exchange the code with) — honest 503 instead."""
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "", raising=False)
    google.cookies.clear()
    r = google.get("/api/auth/oauth/google", follow_redirects=False)
    assert r.status_code == 503
    assert "not configured" in r.json()["detail"].lower()


def test_gis_user_without_consent_is_flagged_by_status(gis):
    """Legal-consent chain for OAuth accounts: a fresh GIS user has no
    consent rows -> status honestly reports accepted=false; POST records
    consent with method=oauth_onboarding; status then reports accepted."""
    body = _gis_ok(gis)
    auth = {"Authorization": "Bearer " + body["access_token"]}
    st = gis.get("/api/auth/consent", headers=auth).json()
    assert st["accepted"] is False and st["terms_version"] == TERMS_VERSION
    rec = gis.post("/api/auth/consent", headers=auth)
    assert rec.status_code == 200
    assert rec.json()["consent_method"] == "oauth_onboarding"
    assert gis.get("/api/auth/consent", headers=auth).json()["accepted"] is True
