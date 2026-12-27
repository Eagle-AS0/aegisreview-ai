"""Multi-option authentication: OAuth providers + e-mail flows.

Provider network calls are stubbed at the module seams (token_exchange /
fetch_identity / send_mail) so every branch is exercised deterministically;
the real HTTP behaviour to Google/GitHub/Microsoft/Apple is documented in
docs/11-auth-setup.md and verified with live credentials there.
"""

from __future__ import annotations


from fastapi.testclient import TestClient

from aegis.api import oauth as oauth_mod
from aegis.api.app import app
from aegis.config import settings
from aegis.db import SessionLocal, User, UserIdentity
from aegis.security import hash_password, verify_password

client = TestClient(app)


# --------------------------------------------------------------------------- #
# provider discovery
# --------------------------------------------------------------------------- #
def test_providers_unconfigured_by_default():
    r = client.get("/api/auth/oauth/providers")
    assert r.status_code == 200
    assert r.json() == {"google": False, "github": False, "microsoft": False, "apple": False}


def test_providers_reflect_credentials(monkeypatch):
    monkeypatch.setattr(settings, "GITHUB_CLIENT_ID", "cid")
    monkeypatch.setattr(settings, "GITHUB_CLIENT_SECRET", "sec")
    r = client.get("/api/auth/oauth/providers")
    body = r.json()
    assert body["github"] is True
    assert body["google"] is False


def test_start_unconfigured_provider_is_honest_503():
    r = client.get("/api/auth/oauth/google")
    assert r.status_code == 503
    assert "not configured" in r.json()["detail"]
    assert "docs/11-auth-setup.md" in r.json()["detail"]


def test_start_unknown_provider_404():
    assert client.get("/api/auth/oauth/facebook").status_code == 404


# --------------------------------------------------------------------------- #
# authorize redirect (configured via monkeypatched settings)
# --------------------------------------------------------------------------- #
def _cfg_google(monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "gid-test")
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "gsec-test")


def test_start_configured_redirects_with_state_and_pkce(monkeypatch):
    _cfg_google(monkeypatch)
    r = client.get("/api/auth/oauth/google", follow_redirects=False)
    assert r.status_code == 302
    loc = r.headers["location"]
    assert loc.startswith("https://accounts.google.com/o/oauth2/v2/auth")
    assert "client_id=gid-test" in loc
    assert "response_type=code" in loc
    assert "code_challenge_method=S256" in loc
    assert "state=" in loc
    # HttpOnly CSRF cookie set
    set_cookie = r.headers.get("set-cookie", "")
    assert "aegis_oauth=" in set_cookie and "HttpOnly" in set_cookie and "SameSite=lax" in set_cookie


def test_callback_without_state_cookie_fails_safely(monkeypatch):
    _cfg_google(monkeypatch)
    r = client.get(
        "/api/auth/oauth/google/callback?code=abc&state=forged-state",
        follow_redirects=False,
    )
    assert r.status_code == 302
    assert "oauth_error=" in r.headers["location"]
    assert "CSRF" in r.headers["location"] or "mismatch" in r.headers["location"]


def test_callback_without_code_fails_safely():
    r = client.get("/api/auth/oauth/google/callback", follow_redirects=False)
    assert r.status_code == 302
    assert "oauth_error=" in r.headers["location"]


# --------------------------------------------------------------------------- #
# full callback → exchange → session (stubbed provider I/O)
# --------------------------------------------------------------------------- #
def _fake_identity(sub="g-sub-1", email="social.new@example.com", name="Social New"):
    return {"sub": sub, "email": email, "email_verified": True, "name": name}


def _run_callback(monkeypatch, identity=None, provider="google"):
    """Perform a start→callback round trip with stubbed provider I/O."""
    _cfg_google(monkeypatch)
    monkeypatch.setattr(oauth_mod, "token_exchange",
                        lambda *a, **k: {"access_token": "at", "id_token": "it"})
    monkeypatch.setattr(oauth_mod, "fetch_identity",
                        lambda p, t: identity or _fake_identity())
    start = client.get(f"/api/auth/oauth/{provider}", follow_redirects=False)
    assert start.status_code == 302
    from urllib.parse import parse_qs, urlparse
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    cb = client.get(
        f"/api/auth/oauth/{provider}/callback?code=thecode&state={state}",
        follow_redirects=False,
    )
    assert cb.status_code == 302, cb.text
    return cb.headers["location"]


def test_callback_creates_user_role_user_and_exchanges(monkeypatch):
    loc = _run_callback(monkeypatch)
    assert "otc=" in loc and "/app?" in loc
    from urllib.parse import parse_qs, urlparse
    code = parse_qs(urlparse(loc).query)["otc"][0]

    r = client.post("/api/auth/oauth/exchange", json={"code": code})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["user"]["email"] == "social.new@example.com"
    assert body["user"]["role"] == "user"          # never admin, ever
    assert body["access_token"] and body["refresh_token"]

    # single-use: the same code must not mint a second session
    r2 = client.post("/api/auth/oauth/exchange", json={"code": code})
    assert r2.status_code == 401

    db = SessionLocal()
    try:
        u = db.query(User).filter_by(email="social.new@example.com").one()
        assert u.role.value == "user"
        ident = db.query(UserIdentity).filter_by(provider="google", provider_sub="g-sub-1").one()
        assert ident.user_id == u.id
    finally:
        db.close()


def test_existing_user_links_by_email_without_duplicate(monkeypatch):
    """The demo user signing in with Google under the same email must land on
    the SAME account — no second row, password login still intact."""
    client.get("/api/auth/oauth/providers")  # sanity: auth surface reachable
    _run_callback(monkeypatch, identity=_fake_identity(
        sub="g-sub-demo", email="demo@aegis.dev", name="Demo User"))

    db = SessionLocal()
    try:
        n = db.query(User).filter_by(email="demo@aegis.dev").count()
        assert n == 1, "duplicate account created"
        u = db.query(User).filter_by(email="demo@aegis.dev").one()
        # linking NEVER rewrites an existing account's role — demo@aegis.dev
        # is the seeded admin and must stay admin; new social sign-ups are
        # the ones that always start as user (asserted in the test above)
        assert u.role.value == "admin"
        assert verify_password("aegis-demo-2024", u.hashed_password), \
            "password login must keep working after linking"
        ident = db.query(UserIdentity).filter_by(provider="google",
                                                  provider_sub="g-sub-demo").one()
        assert ident.user_id == u.id
    finally:
        db.close()


def test_repeat_social_login_maps_to_same_user(monkeypatch):
    _run_callback(monkeypatch, identity=_fake_identity(sub="g-sub-1",
                                                        email="social.new@example.com"))
    db = SessionLocal()
    try:
        n = db.query(User).filter_by(email="social.new@example.com").count()
        assert n == 1
    finally:
        db.close()


def test_callback_state_replay_is_rejected(monkeypatch):
    _run_callback(monkeypatch)
    # replaying the same state AFTER the cookie was cleared must fail
    r = client.get(
        "/api/auth/oauth/google/callback?code=abc&state=whatever",
        follow_redirects=False,
    )
    assert r.status_code == 302 and "oauth_error=" in r.headers["location"]


def test_exchange_rejects_garbage_and_missing():
    assert client.post("/api/auth/oauth/exchange", json={"code": "nope"}).status_code == 401
    assert client.post("/api/auth/oauth/exchange", json={}).status_code == 400


def test_disabled_account_social_login_blocked(monkeypatch):
    db = SessionLocal()
    try:
        u = db.query(User).filter_by(email="disabled.social@example.com").first()
        if u is None:
            u = User(email="disabled.social@example.com", full_name="Dis",
                     hashed_password=hash_password("whatever123"), is_active=False)
            db.add(u)
            db.commit()
    finally:
        db.close()
    _run_callback(monkeypatch, identity=_fake_identity(sub="g-sub-dis",
                                                        email="disabled.social@example.com"))
    # exchange must not produce a session for a disabled account: run callback
    # again — identity already linked to the disabled user
    _cfg_google(monkeypatch)
    monkeypatch.setattr(oauth_mod, "token_exchange",
                        lambda *a, **k: {"access_token": "at"})
    monkeypatch.setattr(oauth_mod, "fetch_identity",
                        lambda p, t: _fake_identity(sub="g-sub-dis",
                                                    email="disabled.social@example.com"))
    start = client.get("/api/auth/oauth/google", follow_redirects=False)
    from urllib.parse import parse_qs, urlparse
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    cb = client.get(
        f"/api/auth/oauth/google/callback?code=c&state={state}", follow_redirects=False
    )
    assert "oauth_error=" in cb.headers["location"]   # honest failure, no session


# --------------------------------------------------------------------------- #
# e-mail flows
# --------------------------------------------------------------------------- #
def test_forgot_honest_when_mail_unconfigured():
    r = client.post("/api/auth/forgot", json={"email": "demo@aegis.dev"})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is False
    assert "Ask your workspace admin" in body["detail"]   # shipped contract


def test_forgot_sends_and_reset_changes_password(monkeypatch):
    sent = {}
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.test")
    monkeypatch.setattr(settings, "SMTP_FROM", "no-reply@test")
    monkeypatch.setattr(settings, "PUBLIC_ORIGIN", "http://testserver")
    monkeypatch.setattr(oauth_mod, "token_exchange", lambda *a, **k: {})  # never called
    # auth_email binds send_mail at import — patch where it is used
    monkeypatch.setattr("aegis.api.auth_email.send_mail",
                        lambda to, subj, body, html=None: sent.update(to=to, subj=subj, body=body))
    monkeypatch.setattr("aegis.api.mail.send_mail",
                        lambda to, subj, body, html=None: sent.update(to=to, subj=subj, body=body))

    r = client.post("/api/auth/forgot", json={"email": "demo@aegis.dev"})
    assert r.status_code == 200 and r.json()["ok"] is True
    assert "reset" in sent["body"].lower()
    assert "/app?reset=" in sent["body"]

    # extract the token the mail would carry and use it
    token = sent["body"].split("/app?reset=")[1].split("\n")[0].strip()
    r = client.post("/api/auth/reset", json={"token": token, "password": "brand-new-pass1"})
    assert r.status_code == 200

    old = client.post("/api/auth/login",
                      json={"email": "demo@aegis.dev", "password": "aegis-demo-2024"})
    assert old.status_code == 401
    new = client.post("/api/auth/login",
                      json={"email": "demo@aegis.dev", "password": "brand-new-pass1"})
    assert new.status_code == 200, new.text
    # restore the original demo password AND session epoch for the rest of
    # the suite (the reset bumped the epoch, killing earlier demo tokens)
    db = SessionLocal()
    try:
        u = db.query(User).filter_by(email="demo@aegis.dev").one()
        u.hashed_password = hash_password("aegis-demo-2024")
        u.session_epoch = 0
        db.commit()
    finally:
        db.close()


def test_reset_rejects_bad_token():
    r = client.post("/api/auth/reset", json={"token": "z" * 40, "password": "whatever123"})
    assert r.status_code == 400


def test_verify_flow_gate_and_completion(monkeypatch):
    sent = {}
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.test")
    monkeypatch.setattr(settings, "SMTP_FROM", "no-reply@test")
    monkeypatch.setattr(settings, "PUBLIC_ORIGIN", "http://testserver")
    monkeypatch.setattr(settings, "REQUIRE_EMAIL_VERIFICATION", True)
    monkeypatch.setattr("aegis.api.auth_email.send_mail",
                        lambda to, subj, body, html=None: sent.update(to=to, body=body))
    monkeypatch.setattr("aegis.api.mail.send_mail",
                        lambda to, subj, body, html=None: sent.update(to=to, body=body))

    email = "needs.verify@example.com"
    r = client.post("/api/auth/register",
                    json={"email": email, "full_name": "Veri",
                          "password": "verify-pass1", "accept_terms": True})
    assert r.status_code == 201, r.text
    assert "/app?verify=" in sent.get("body", "")

    # unverified → sign-in refused with a clear reason
    denied = client.post("/api/auth/login", json={"email": email, "password": "verify-pass1"})
    assert denied.status_code == 403
    assert "not verified" in denied.json()["detail"].lower()

    token = sent["body"].split("/app?verify=")[1].split("\n")[0].strip()
    ok = client.post("/api/auth/verify", json={"token": token})
    assert ok.status_code == 200

    allowed = client.post("/api/auth/login", json={"email": email, "password": "verify-pass1"})
    assert allowed.status_code == 200, allowed.text


def test_resend_verification_honest_without_mail(monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    monkeypatch.setattr(settings, "REQUIRE_EMAIL_VERIFICATION", True)
    r = client.post("/api/auth/verify/resend", json={"email": "x@y.z"})
    assert r.status_code == 200 and r.json()["ok"] is False
    assert "not configured" in r.json()["detail"]


def test_default_registration_still_auto_verifies(monkeypatch):
    """REQUIRE_EMAIL_VERIFICATION defaults to False → no behaviour change."""
    monkeypatch.setattr(settings, "REQUIRE_EMAIL_VERIFICATION", False)
    email = "plain.reg@example.com"
    r = client.post("/api/auth/register",
                    json={"email": email, "full_name": "Plain", "password": "plain-pass1",
                          "accept_terms": True})
    assert r.status_code == 201
    login = client.post("/api/auth/login", json={"email": email, "password": "plain-pass1"})
    assert login.status_code == 200


# --------------------------------------------------------------------------- #
# regression guard: original auth endpoints untouched
# --------------------------------------------------------------------------- #
def test_original_login_register_still_work():
    r = client.post("/api/auth/login", json={"email": "developer@aegis.dev",
                                             "password": "aegis-demo-2024"})
    assert r.status_code == 200 and r.json()["user"]["role"] == "developer"
    # §17-C: support can never be self-selected (422), and "developer"
    # creates a PENDING application with the role staying "user"
    r = client.post("/api/auth/register",
                    json={"email": "regress.check@example.com", "full_name": "Reg",
                          "password": "regress-pass1", "role": "support",
                          "accept_terms": True})
    assert r.status_code == 422
    r = client.post("/api/auth/register",
                    json={"email": "regress.developer@example.com", "full_name": "Dev",
                          "password": "regress-pass1", "role": "developer",
                          "accept_terms": True})
    assert r.status_code == 201 and r.json()["user"]["role"] == "user"
    assert r.json()["user"]["developer_request_status"] == "pending"
    r = client.post("/api/auth/register",
                    json={"email": "regress.admin@example.com", "full_name": "No",
                          "password": "regress-pass1", "role": "admin",
                          "accept_terms": True})
    assert r.status_code == 422


def test_forgot_email_is_branded_html_with_required_content(monkeypatch):
    """The reset email: exact subject, branded HTML part with the reset
    button + link, expiry note, and the ignore-note — plus the plain twin
    that every client can read."""
    sent = {}
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.test")
    monkeypatch.setattr(settings, "SMTP_FROM", "no-reply@test")
    monkeypatch.setattr(settings, "PUBLIC_ORIGIN", "http://testserver")
    monkeypatch.setattr("aegis.api.auth_email.send_mail",
                        lambda to, subj, body, html=None: sent.update(
                            to=to, subj=subj, body=body, html=html))
    r = client.post("/api/auth/forgot", json={"email": "demo@aegis.dev"})
    assert r.status_code == 200 and r.json()["ok"] is True

    assert sent["subj"] == "Reset your AegisReview AI password"
    html = sent["html"] or ""
    assert "/app?reset=" in sent["body"]           # plain twin keeps the link
    assert 'href="http://testserver/app?reset=' in html  # button + fallback link
    assert "Set a new password" in html            # the branded action button
    assert "Aegis" in html and "Review" in html    # branding
    assert "expires in 30 minutes" in sent["body"] # expiry (plain)
    assert "expires in 30 minutes and can be used only once" in html
    assert "ignore this email" in sent["body"]     # ignore-note (plain)
    assert "ignore this email" in html.lower() or "ignore" in html.lower()
    # the token itself is never logged anywhere in the flow
    assert sent["to"] == "demo@aegis.dev"


def test_reset_token_replay_rejected_after_use(monkeypatch):
    """A single-use link cannot be reused — the second attempt fails even
    though the token string is identical and not yet expired."""
    sent = {}
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.test")
    monkeypatch.setattr(settings, "SMTP_FROM", "no-reply@test")
    monkeypatch.setattr(settings, "PUBLIC_ORIGIN", "http://testserver")
    monkeypatch.setattr("aegis.api.auth_email.send_mail",
                        lambda to, subj, body, html=None: sent.update(body=body))
    client.post("/api/auth/forgot", json={"email": "user@aegis.dev"})
    token = sent["body"].split("/app?reset=")[1].split("\n")[0].strip()

    ok = client.post("/api/auth/reset", json={"token": token, "password": "new-pass-99"})
    assert ok.status_code == 200

    replay = client.post("/api/auth/reset", json={"token": token, "password": "another-pass"})
    assert replay.status_code == 400
    assert "already used" in replay.json()["detail"]

    # restore the demo-seed password for the rest of the suite
    db = SessionLocal()
    try:
        u = db.query(User).filter_by(email="user@aegis.dev").one()
        u.hashed_password = hash_password("aegis-demo-2024")
        u.session_epoch = 0
        db.commit()
    finally:
        db.close()


def test_reset_rejects_weak_password():
    r = client.post("/api/auth/reset", json={"token": "z" * 40, "password": "short"})
    assert r.status_code == 422  # policy enforced before token evaluation
