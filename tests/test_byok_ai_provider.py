"""Bring-your-own-key AI provider configuration.

Covers the business model (users supply their own provider key), the secure
storage guarantees, the real connection-test contract, the AI review path and
the Developer / Support assistance workflows.

Provider responses are supplied by a protocol-accurate double because this
suite must run without network access; the classification under test is the
code that maps a real HTTP response to a user-visible status.
"""

from __future__ import annotations

import json

import pytest

KEY_A = "sk-user-alpha-AAAABBBBCCCC1111"
KEY_B = "sk-user-beta-DDDDEEEEFFFF2222"
# a snippet the deterministic engine genuinely flags (command injection)
VULN = 'import os\nfrom flask import request\nos.system("ls " + request.args["d"])\n'


# --------------------------------------------------------------------------- #
# doubles + helpers
# --------------------------------------------------------------------------- #
class _Resp:
    """A 200 response whose body mimics an OpenAI-compatible /models reply."""

    def __init__(self, body, status=200):
        self._body = body
        self.status = status

    def __enter__(self): return self
    def __exit__(self, *a): return False
    def read(self): return json.dumps(self._body).encode()


def models_body(*ids):
    return {"object": "list", "data": [{"id": i, "object": "model"} for i in ids]}


def http_error(code):
    from urllib.error import HTTPError
    return HTTPError("https://api.openai.com/v1/models", code, "err", {}, None)


def login(client, email, password="correct-horse-9"):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def register(client, email, role=None):
    payload = {"email": email, "full_name": "T " + email.split("@")[0],
               "password": "correct-horse-9", "accept_terms": True}
    if role:
        payload["role"] = role
    r = client.post("/api/auth/register", json=payload)
    # fixtures are function-scoped but share one database: an account created
    # by an earlier test is simply logged into again.
    assert r.status_code in (200, 201, 409), r.text
    return login(client, email)


@pytest.fixture
def user_a(client):
    return register(client, "byok-a@test.dev")


@pytest.fixture
def user_b(client):
    return register(client, "byok-b@test.dev")


@pytest.fixture
def super_h(client):
    """Super Admin, created via the production env bootstrap."""
    from aegis.api.app import ensure_admin_from_env
    from aegis.config import settings

    old = (settings.SUPER_ADMIN_EMAIL, settings.SUPER_ADMIN_PASSWORD, settings.SUPER_ADMIN_NAME)
    settings.SUPER_ADMIN_EMAIL = "byok-super@test.dev"
    settings.SUPER_ADMIN_PASSWORD = "Sup3r-Str0ng-Pass!"
    settings.SUPER_ADMIN_NAME = "Root"
    try:
        ensure_admin_from_env()
    finally:
        (settings.SUPER_ADMIN_EMAIL, settings.SUPER_ADMIN_PASSWORD,
         settings.SUPER_ADMIN_NAME) = old
    return login(client, "byok-super@test.dev", "Sup3r-Str0ng-Pass!")


def make_staff(client, super_h, email, role):
    r = client.post("/api/admin/users", headers=super_h, json={
        "email": email, "full_name": "Staff " + role, "password": "correct-horse-9",
        "role": role,
    })
    assert r.status_code == 201, r.text
    return login(client, email), r.json()["id"]


def configure(client, headers, key=KEY_A, provider="openai", model="gpt-4o-mini"):
    return client.put("/api/ai-provider/config", headers=headers, json={
        "provider": provider, "api_key": key, "model": model, "is_enabled": True,
    })


# --------------------------------------------------------------------------- #
# 1 · provider registry — only providers we can genuinely talk to
# --------------------------------------------------------------------------- #
def test_supported_providers_are_openai_compatible_only(client):
    body = client.get("/api/ai/providers").json()
    ids = {p["id"] for p in body["providers"]}
    assert {"openai", "openrouter", "groq", "mistral", "together", "custom"} <= ids
    for p in body["providers"]:
        assert p["protocol"] == "openai-chat-completions"
    # Anthropic/Google are explicitly declared unsupported rather than faked
    unsupported = {u["id"] for u in body["not_supported"]}
    assert {"anthropic", "google"} <= unsupported
    assert body["mode"] == "bring_your_own_key"


def test_unsupported_provider_is_rejected(client, user_a):
    r = configure(client, user_a, provider="totally-made-up-ai")
    assert r.status_code == 400
    assert "Unsupported provider" in r.json()["detail"]


def test_custom_endpoint_rejects_private_and_insecure_urls(client, user_a):
    """SSRF: a user must not be able to aim the server at internal services."""
    for bad in (
        "http://api.example.com/v1",        # plain http
        "https://127.0.0.1/v1",             # loopback literal
        "https://localhost/v1",             # localhost
        "https://169.254.169.254/latest",   # cloud metadata service
        "https://10.0.0.5/v1",              # private range
        "https://192.168.1.10/v1",          # private range
        "https://user:pass@api.example.com/v1",  # credentials in URL
    ):
        r = client.put("/api/ai-provider/config", headers=user_a, json={
            "provider": "custom", "api_key": KEY_A, "model": "m",
            "custom_base_url": bad,
        })
        assert r.status_code == 400, f"{bad} was accepted ({r.status_code})"


def test_fixed_provider_rejects_custom_base_url(client, user_a):
    """A user's key must never be sent to an arbitrary host for a fixed provider."""
    r = client.put("/api/ai-provider/config", headers=user_a, json={
        "provider": "openai", "api_key": KEY_A, "model": "gpt-4o-mini",
        "custom_base_url": "https://evil.example.com/v1",
    })
    assert r.status_code == 400
    assert "fixed endpoint" in r.json()["detail"]


# --------------------------------------------------------------------------- #
# 2 · secure storage — the key is encrypted and never returned
# --------------------------------------------------------------------------- #
def test_saved_key_is_encrypted_at_rest_and_never_returned(client, user_a):
    r = configure(client, user_a)
    assert r.status_code == 200, r.text
    body = r.json()["config"]
    assert body["configured"] is True
    assert body["provider"] == "openai" and body["model"] == "gpt-4o-mini"
    # masked only — the full key must not appear anywhere in the response
    assert KEY_A not in r.text
    assert body["key_tail"] == KEY_A[-4:]
    assert body["key_mask"].endswith(KEY_A[-4:])
    assert "key_mask" in body and "api_key" not in body

    # and it is not plaintext in the database either
    from aegis.db import SessionLocal, User, UserAIProviderConfig
    with SessionLocal() as db:
        u = db.query(User).filter(User.email == "byok-a@test.dev").first()
        cfg = db.query(UserAIProviderConfig).filter(
            UserAIProviderConfig.user_id == u.id).first()
        assert cfg is not None
        assert cfg.encrypted_api_key != KEY_A
        assert KEY_A not in (cfg.encrypted_api_key or "")
        assert cfg.encrypted_api_key.startswith("gAAAA")   # Fernet token


def test_config_endpoint_never_leaks_the_key(client, user_a):
    configure(client, user_a)
    r = client.get("/api/ai-provider/config", headers=user_a)
    assert r.status_code == 200
    assert KEY_A not in r.text
    assert "encrypted_api_key" not in r.text
    cfg = r.json()["config"]
    assert set(cfg) & {"api_key", "encrypted_api_key"} == set()


def test_plaintext_is_never_stored_when_encryption_is_unavailable(client, user_a, monkeypatch):
    """Fail closed: no encryption secret → refuse to store, never write plaintext.

    Only the encryption subsystem is disabled here (patching SECRET_KEY itself
    would also invalidate JWTs and mask the behaviour under test).
    """
    from aegis import crypto

    def _unavailable():
        raise crypto.EncryptionUnavailable(
            "User API key storage is unavailable: set USER_KEY_ENCRYPTION_KEY "
            "(recommended) or SECRET_KEY in the server environment. Keys are "
            "never stored unencrypted."
        )

    monkeypatch.setattr(crypto, "encryption_available", lambda: False)
    monkeypatch.setattr(crypto, "unavailable_reason", lambda: (
        "User API key storage is unavailable: set USER_KEY_ENCRYPTION_KEY "
        "(recommended) or SECRET_KEY in the server environment. Keys are "
        "never stored unencrypted."
    ))
    monkeypatch.setattr(crypto, "_resolve", _unavailable)

    r = configure(client, user_a, key="sk-should-never-be-stored-9999")
    assert r.status_code == 503
    assert "never stored unencrypted" in r.json()["detail"]

    from aegis.db import SessionLocal, User, UserAIProviderConfig
    with SessionLocal() as db:
        u = db.query(User).filter(User.email == "byok-a@test.dev").first()
        cfg = db.query(UserAIProviderConfig).filter(
            UserAIProviderConfig.user_id == u.id).first()
        assert cfg is None or "sk-should-never-be-stored-9999" not in (
            cfg.encrypted_api_key or "")


def test_key_can_be_replaced_and_removed(client, user_a):
    configure(client, user_a, key=KEY_A)
    r = configure(client, user_a, key=KEY_B)
    assert r.status_code == 200 and r.json()["config"]["key_tail"] == KEY_B[-4:]
    assert KEY_B not in r.text

    assert client.delete("/api/ai-provider/config", headers=user_a).status_code == 204
    r = client.get("/api/ai-provider/config", headers=user_a).json()
    assert r["config"]["configured"] is False
    # deleting again is an honest 404
    assert client.delete("/api/ai-provider/config", headers=user_a).status_code == 404


def test_changing_model_keeps_the_stored_key(client, user_a):
    configure(client, user_a, key=KEY_A, model="gpt-4o-mini")
    r = client.put("/api/ai-provider/config", headers=user_a, json={
        "provider": "openai", "model": "gpt-4o", "is_enabled": True,
    })
    assert r.status_code == 200
    assert r.json()["config"]["model"] == "gpt-4o"
    assert r.json()["config"]["key_tail"] == KEY_A[-4:], "key was lost on a model-only update"


def test_missing_key_for_a_new_configuration_is_rejected(client, user_b):
    r = client.put("/api/ai-provider/config", headers=user_b, json={
        "provider": "openai", "model": "gpt-4o-mini",
    })
    assert r.status_code == 400
    assert "API key is required" in r.json()["detail"]


# --------------------------------------------------------------------------- #
# 3 · connection test — statuses are earned, not asserted
# --------------------------------------------------------------------------- #
def test_connection_connected_only_after_a_real_success(client, user_a, monkeypatch):
    import aegis.providers as prov
    configure(client, user_a, key=KEY_A, model="gpt-4o-mini")
    monkeypatch.setattr(prov, "urlopen", lambda *a, **k: _Resp(
        models_body("gpt-4o-mini", "gpt-4o")))
    r = client.post("/api/ai-provider/test", headers=user_a, json={})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "connected" and body["label"] == "Connected"
    assert body["model_available"] is True and body["models_found"] == 2
    assert KEY_A not in r.text, "the API key leaked into the test response"
    # the config now records a successful connection
    cfg = client.get("/api/ai-provider/config", headers=user_a).json()["config"]
    assert cfg["status"] == "connected" and cfg["last_success_at"]


def test_connection_invalid_api_key(client, user_a, monkeypatch):
    import aegis.providers as prov
    configure(client, user_a, key=KEY_A)
    def boom(*a, **k): raise http_error(401)
    monkeypatch.setattr(prov, "urlopen", boom)
    body = client.post("/api/ai-provider/test", headers=user_a, json={}).json()
    assert body["status"] == "invalid_api_key" and body["label"] == "Invalid API Key"
    assert body["http_status"] == 401 and body["error_category"] == "invalid_api_key"
    assert KEY_A not in json.dumps(body)
    assert KEY_A not in body["message"]


def test_connection_revoked_key_is_reported_as_invalid(client, user_a, monkeypatch):
    """A revoked key is indistinguishable from a wrong one at the provider: 401."""
    import aegis.providers as prov
    configure(client, user_a, key=KEY_A)
    def boom(*a, **k): raise http_error(401)
    monkeypatch.setattr(prov, "urlopen", boom)
    assert client.post("/api/ai-provider/test", headers=user_a,
                       json={}).json()["status"] == "invalid_api_key"


def test_connection_insufficient_permissions(client, user_a, monkeypatch):
    import aegis.providers as prov
    configure(client, user_a, key=KEY_A)
    def boom(*a, **k): raise http_error(403)
    monkeypatch.setattr(prov, "urlopen", boom)
    body = client.post("/api/ai-provider/test", headers=user_a, json={}).json()
    assert body["status"] == "insufficient_permissions"
    assert body["label"] == "Insufficient Permissions"


def test_connection_model_not_available(client, user_a, monkeypatch):
    import aegis.providers as prov
    configure(client, user_a, key=KEY_A, model="gpt-9-does-not-exist")
    monkeypatch.setattr(prov, "urlopen", lambda *a, **k: _Resp(
        models_body("gpt-4o-mini", "gpt-4o")))
    body = client.post("/api/ai-provider/test", headers=user_a, json={}).json()
    assert body["status"] == "model_not_available"
    assert body["label"] == "Model Not Available"
    assert body["model_available"] is False


def test_connection_provider_unavailable(client, user_a, monkeypatch):
    import aegis.providers as prov
    from urllib.error import URLError
    configure(client, user_a, key=KEY_A)
    def boom(*a, **k): raise URLError("no route to host")
    monkeypatch.setattr(prov, "urlopen", boom)
    body = client.post("/api/ai-provider/test", headers=user_a, json={}).json()
    assert body["status"] == "provider_unavailable"
    assert body["label"] == "Provider Unavailable"


def test_connection_without_any_key_is_a_configuration_error(client, user_b):
    r = client.post("/api/ai-provider/test", headers=user_b, json={"provider": "openai"})
    assert r.status_code == 400
    assert "No API key to test" in r.json()["detail"]


def test_connection_error_message_never_contains_the_key(client, user_a, monkeypatch):
    import aegis.providers as prov
    configure(client, user_a, key=KEY_A)
    def boom(*a, **k): raise http_error(500)
    monkeypatch.setattr(prov, "urlopen", boom)
    r = client.post("/api/ai-provider/test", headers=user_a, json={})
    assert KEY_A not in r.text
    assert client.get("/api/ai-provider/diagnostics",
                      headers=user_a).text.find(KEY_A) == -1


def test_pre_save_connection_test_uses_the_supplied_key(client, user_b, monkeypatch):
    """A key can be validated BEFORE it is saved — and is not stored by testing."""
    import aegis.providers as prov
    monkeypatch.setattr(prov, "urlopen", lambda *a, **k: _Resp(models_body("gpt-4o-mini")))
    r = client.post("/api/ai-provider/test", headers=user_b, json={
        "provider": "openai", "api_key": "sk-presave-test-1234", "model": "gpt-4o-mini",
    })
    assert r.status_code == 200 and r.json()["status"] == "connected"
    assert "sk-presave-test-1234" not in r.text
    # testing must not have persisted a configuration
    assert client.get("/api/ai-provider/config", headers=user_b).json()["config"]["configured"] is False


# --------------------------------------------------------------------------- #
# 4 · isolation — one user can never reach another's key or configuration
# --------------------------------------------------------------------------- #
def test_each_user_has_their_own_isolated_configuration(client, user_a, user_b):
    configure(client, user_a, key=KEY_A, model="gpt-4o-mini")
    configure(client, user_b, key=KEY_B, model="gpt-4o")

    a = client.get("/api/ai-provider/config", headers=user_a).json()["config"]
    b = client.get("/api/ai-provider/config", headers=user_b).json()["config"]
    assert a["key_tail"] == KEY_A[-4:] and b["key_tail"] == KEY_B[-4:]
    assert a["model"] == "gpt-4o-mini" and b["model"] == "gpt-4o"
    assert KEY_B not in json.dumps(a) and KEY_A not in json.dumps(b)


def test_user_cannot_read_another_users_configuration_via_any_route(client, user_a, user_b):
    configure(client, user_a, key=KEY_A)
    # there is no user_id parameter anywhere: every route is scoped to the caller
    for path in ("/api/ai-provider/config", "/api/ai-provider/diagnostics"):
        r = client.get(path, headers=user_b)
        assert r.status_code == 200
        assert KEY_A not in r.text
    # a supplied user id is ignored entirely
    r = client.get("/api/ai-provider/config?user_id=anything", headers=user_b)
    assert KEY_A not in r.text
    assert r.json()["config"]["configured"] in (False, True)


def test_user_without_config_gets_a_clear_empty_state(client, super_h):
    fresh = register(client, "byok-fresh@test.dev")
    cfg = client.get("/api/ai-provider/config", headers=fresh).json()["config"]
    assert cfg["configured"] is False and cfg["status_label"] == "Not configured"


def test_unauthenticated_callers_cannot_reach_provider_configuration(client):
    for path in ("/api/ai-provider/config", "/api/ai-provider/diagnostics",
                 "/api/ai/providers"):
        r = client.get(path)
        if path == "/api/ai/providers":
            assert r.status_code == 200      # public catalogue, no secrets
        else:
            assert r.status_code in (401, 403), path
    assert client.put("/api/ai-provider/config", json={
        "provider": "openai", "api_key": "sk-x", "model": "m"}).status_code in (401, 403)
    assert client.post("/api/ai-provider/test", json={}).status_code in (401, 403)


# --------------------------------------------------------------------------- #
# 5 · AI review uses the correct user's own key
# --------------------------------------------------------------------------- #
def _ai_response(recs):
    return _Resp({"choices": [{"message": {"content": json.dumps({"recommendations": recs})}}]})


def test_ai_review_uses_the_requesting_users_own_key(client, user_a, user_b, monkeypatch):
    import aegis.ai as ai_mod
    configure(client, user_a, key=KEY_A)
    configure(client, user_b, key=KEY_B)

    seen = []
    def fake_urlopen(req, timeout=None):
        seen.append(req.headers.get("Authorization"))
        return _ai_response([{"title": "Fix it", "message": "Bind parameters.",
                              "severity": "high", "file": "a.py", "line": 2,
                              "fix_example": "cur.execute('SELECT * FROM u WHERE n=?', (u,))"}])
    monkeypatch.setattr(ai_mod, "urlopen", fake_urlopen)

    scan_a = client.post("/api/scans/snippet", headers=user_a,
                         json={"code": VULN, "filename": "a.py"}).json()
    r = client.post(f"/api/scans/{scan_a['id']}/ai-review", headers=user_a,
                    json={"consent": True})
    assert r.status_code == 200, r.text
    assert seen[-1] == "Bearer " + KEY_A, "AI review did not use the caller's own key"

    scan_b = client.post("/api/scans/snippet", headers=user_b,
                         json={"code": VULN, "filename": "b.py"}).json()
    r = client.post(f"/api/scans/{scan_b['id']}/ai-review", headers=user_b,
                    json={"consent": True})
    assert r.status_code == 200
    assert seen[-1] == "Bearer " + KEY_B, "user B's review did not use user B's key"

    # the key is not echoed back in the stored recommendations
    assert KEY_A not in r.text and KEY_B not in r.text


def test_ai_suggestions_are_marked_unverified_and_distinct(client, user_a, monkeypatch):
    import aegis.ai as ai_mod
    configure(client, user_a, key=KEY_A)
    monkeypatch.setattr(ai_mod, "urlopen", lambda *a, **k: _ai_response([
        {"title": "Parameterise", "message": "Use bound parameters.",
         "severity": "critical", "file": "a.py", "line": 2}]))
    scan = client.post("/api/scans/snippet", headers=user_a,
                       json={"code": VULN, "filename": "a.py"}).json()
    recs = client.post(f"/api/scans/{scan['id']}/ai-review", headers=user_a,
                       json={"consent": True}).json()
    assert recs and all(x["source"] == "ai" for x in recs)
    assert all(x["verified"] is False for x in recs), \
        "an AI suggestion was presented as a verified finding"
    assert all(x["provider"] == "openai" for x in recs)


def test_ai_review_without_a_configured_key_explains_and_never_uses_platform_key(
        client, monkeypatch):
    """No platform-owned key is ever spent on a user's behalf."""
    import aegis.ai as ai_mod
    monkeypatch.setattr(ai_mod.settings, "AI_ENABLED", True, raising=False)
    monkeypatch.setattr(ai_mod.settings, "AI_API_KEY", "sk-platform-owned-key",
                        raising=False)
    # a fresh account that has genuinely never configured a provider
    no_key_user = register(client, "byok-nokey@test.dev")
    assert client.get("/api/ai-provider/config",
                      headers=no_key_user).json()["config"]["configured"] is False
    scan = client.post("/api/scans/snippet", headers=no_key_user,
                       json={"code": VULN, "filename": "c.py"}).json()
    r = client.post(f"/api/scans/{scan['id']}/ai-review", headers=no_key_user,
                    json={"consent": True})
    assert r.status_code == 503
    detail = r.json()["detail"]
    assert "AI provider" in detail and "Settings" in detail
    assert "sk-platform-owned-key" not in r.text


def test_ai_review_handles_provider_errors_gracefully(client, user_a, monkeypatch):
    import aegis.ai as ai_mod
    from urllib.error import HTTPError
    configure(client, user_a, key=KEY_A)
    scan = client.post("/api/scans/snippet", headers=user_a,
                       json={"code": VULN, "filename": "d.py"}).json()

    def boom(*a, **k): raise HTTPError("u", 401, "err", {}, None)
    monkeypatch.setattr(ai_mod, "urlopen", boom)
    r = client.post(f"/api/scans/{scan['id']}/ai-review", headers=user_a,
                    json={"consent": True})
    assert r.status_code == 502
    assert KEY_A not in r.text, "the key leaked in a provider error"
    # the failure is recorded in sanitized diagnostics for troubleshooting
    hist = client.get("/api/ai-provider/diagnostics", headers=user_a).json()["history"]
    assert hist and hist[0]["trigger"] == "review"
    assert hist[0]["error_category"] == "invalid_api_key"
    assert KEY_A not in json.dumps(hist)


def test_ai_review_requires_consent(client, user_a):
    configure(client, user_a, key=KEY_A)
    scan = client.post("/api/scans/snippet", headers=user_a,
                       json={"code": VULN, "filename": "e.py"}).json()
    r = client.post(f"/api/scans/{scan['id']}/ai-review", headers=user_a,
                    json={"consent": False})
    assert r.status_code == 400 and "consent" in r.json()["detail"].lower()


def test_ai_review_disabled_in_configuration_is_explained(client, user_a):
    client.put("/api/ai-provider/config", headers=user_a, json={
        "provider": "openai", "api_key": KEY_A, "model": "gpt-4o-mini",
        "is_enabled": False})
    scan = client.post("/api/scans/snippet", headers=user_a,
                       json={"code": VULN, "filename": "f.py"}).json()
    r = client.post(f"/api/scans/{scan['id']}/ai-review", headers=user_a,
                    json={"consent": True})
    assert r.status_code == 503 and "disabled" in r.json()["detail"].lower()
    # re-enable for later tests
    client.put("/api/ai-provider/config", headers=user_a, json={
        "provider": "openai", "model": "gpt-4o-mini", "is_enabled": True})


def test_rule_based_scanning_works_without_any_ai_key(client):
    """The deterministic engine must stay fully independent of AI configuration."""
    fresh = register(client, "byok-noai@test.dev")
    scan = client.post("/api/scans/snippet", headers=fresh,
                       json={"code": VULN, "filename": "g.py"})
    assert scan.status_code == 200, scan.text
    body = scan.json()
    assert body["id"] and body["findings"], "rule-based scan produced no findings"
    assert body["score"] is not None
    # and the scan detail + export still work
    assert client.get(f"/api/scans/{body['id']}", headers=fresh).status_code == 200
    assert client.get(f"/api/scans/{body['id']}/export?fmt=json",
                      headers=fresh).status_code == 200


# --------------------------------------------------------------------------- #
# 6 · staff can help, but can never read a user's API key
# --------------------------------------------------------------------------- #
def _setup_ai_ticket(client, user_h, subject="My AI key is rejected"):
    r = client.post("/api/tickets", headers=user_h, json={
        "subject": subject,
        "message": "My OpenAI key stopped working, it says invalid API key.",
        "category": "invalid_api_key",
        "provider": "openai",
        "error_category": "invalid_api_key",
    })
    assert r.status_code == 201, r.text
    return r.json()


def test_developer_cannot_retrieve_raw_api_keys(client, user_a, super_h):
    configure(client, user_a, key=KEY_A)
    dev_h, dev_id = make_staff(client, super_h, "byok-dev1@test.dev", "developer")
    sup_h, _ = make_staff(client, super_h, "byok-sup-dev1@test.dev", "support")
    t = _setup_ai_ticket(client, user_a)
    # scoping: an unassigned developer cannot open the ticket at all
    assert client.get(f"/api/developer/ai-support/{t['id']}",
                      headers=dev_h).status_code == 404
    client.post(f"/api/support/ai-tickets/{t['id']}/assign-developer",
                headers=sup_h, json={"developer_id": dev_id})

    # the developer now sees sanitized configuration for the requester…
    d = client.get(f"/api/developer/ai-support/{t['id']}", headers=dev_h)
    assert d.status_code == 200, d.text
    body = d.json()
    summary = body["requester_ai_config"]
    assert summary["provider"] == "openai"
    notice = body["diagnostics_notice"].lower()
    assert "sanitized" in notice and "cannot be retrieved" in notice
    # …but no part of the key, anywhere in any developer response
    assert KEY_A not in d.text
    assert KEY_A[-4:] not in json.dumps(summary), "even the key tail was exposed to a developer"
    assert "encrypted_api_key" not in d.text
    # no key-bearing field is present (the sanitized category name
    # "invalid_api_key" legitimately contains the substring, so check fields)
    assert not (set(summary) & {"api_key", "encrypted_api_key", "key_mask", "key_tail"})
    # and the developer's own config route shows only THEIR configuration
    assert client.get("/api/ai-provider/config", headers=dev_h).json()["config"]["configured"] is False


def test_support_cannot_retrieve_raw_api_keys(client, user_a, super_h):
    configure(client, user_a, key=KEY_A)
    sup_h, _ = make_staff(client, super_h, "byok-sup1@test.dev", "support")
    t = _setup_ai_ticket(client, user_a, "Support: key rejected")

    d = client.get(f"/api/support/ai-tickets/{t['id']}", headers=sup_h)
    assert d.status_code == 200, d.text
    assert KEY_A not in d.text
    assert KEY_A[-4:] not in json.dumps(d.json()["requester_ai_config"])
    assert "never" in d.json()["diagnostics_notice"].lower()
    # the support queue never contains key material either
    q = client.get("/api/support/ai-tickets", headers=sup_h)
    assert q.status_code == 200 and KEY_A not in q.text


def test_super_admin_cannot_read_a_users_raw_api_key(client, user_a, super_h):
    """Even the platform owner has no route that returns a user's key."""
    configure(client, user_a, key=KEY_A)
    users = client.get("/api/admin/users", headers=super_h).text
    assert KEY_A not in users
    for path in ("/api/admin/users", "/api/admin/logs", "/api/admin/settings",
                 "/api/admin/overview", "/api/admin/platform", "/api/admin/roles"):
        r = client.get(path, headers=super_h)
        assert KEY_A not in r.text, f"{path} leaked a user's API key"
    # there is no endpoint that returns another user's provider configuration
    assert client.get("/api/ai-provider/config",
                      headers=super_h).json()["config"]["configured"] is False


def test_developer_and_support_cannot_call_admin_key_endpoints(client, user_a, super_h):
    configure(client, user_a, key=KEY_A)
    dev_h, _ = make_staff(client, super_h, "byok-dev2@test.dev", "developer")
    sup_h, _ = make_staff(client, super_h, "byok-sup2@test.dev", "support")
    for h in (dev_h, sup_h):
        assert client.get("/api/admin/users", headers=h).status_code == 403
        assert client.get("/api/admin/api-keys", headers=h).status_code == 403


def test_plain_user_cannot_reach_staff_dashboards(client, user_a):
    for path in ("/api/support/ai-tickets", "/api/developer/ai-support",
                 "/api/developer/ai-diagnostics", "/api/support/developers"):
        assert client.get(path, headers=user_a).status_code == 403, path


# --------------------------------------------------------------------------- #
# 7 · Developer assistance workflow
# --------------------------------------------------------------------------- #
def test_developer_sees_assigned_request_with_diagnostics_and_advice(client, user_a, super_h,
                                                                   monkeypatch):
    import aegis.providers as prov
    configure(client, user_a, key=KEY_A)
    # make the user's configuration fail with a known category
    from urllib.error import HTTPError
    def boom(*a, **k): raise HTTPError("u", 401, "err", {}, None)
    monkeypatch.setattr(prov, "urlopen", boom)
    client.post("/api/ai-provider/test", headers=user_a, json={})

    sup_h, _ = make_staff(client, super_h, "byok-sup3@test.dev", "support")
    dev_h, dev_id = make_staff(client, super_h, "byok-dev3@test.dev", "developer")
    t = _setup_ai_ticket(client, user_a, "Developer escalation test")

    # support escalates to the developer
    r = client.post(f"/api/support/ai-tickets/{t['id']}/assign-developer",
                    headers=sup_h, json={"developer_id": dev_id})
    assert r.status_code == 200, r.text
    assert r.json()["developer_id"] == dev_id and r.json()["status"] == "forwarded"

    q = client.get("/api/developer/ai-support", headers=dev_h)
    assert q.status_code == 200
    assert q.json()["counts"]["total"] >= 1
    assert any(x["id"] == t["id"] for x in q.json()["tickets"])

    d = client.get(f"/api/developer/ai-support/{t['id']}", headers=dev_h).json()
    summary = d["requester_ai_config"]
    assert summary["provider"] == "openai"
    assert summary["error_category"] == "invalid_api_key"
    assert summary["recent_tests"], "no troubleshooting history for the developer"
    assert d["troubleshooting"], "developer received no troubleshooting guidance"
    assert any("401" in a or "fresh key" in a for a in d["troubleshooting"])
    assert KEY_A not in json.dumps(d)


def test_developer_only_sees_tickets_assigned_to_them(client, user_a, super_h):
    sup_h, _ = make_staff(client, super_h, "byok-sup4@test.dev", "support")
    dev1_h, dev1 = make_staff(client, super_h, "byok-dev4a@test.dev", "developer")
    dev2_h, _ = make_staff(client, super_h, "byok-dev4b@test.dev", "developer")
    t = _setup_ai_ticket(client, user_a, "Scoped assignment test")
    client.post(f"/api/support/ai-tickets/{t['id']}/assign-developer",
                headers=sup_h, json={"developer_id": dev1})
    assert client.get(f"/api/developer/ai-support/{t['id']}", headers=dev1_h).status_code == 200
    # a different developer must not see it
    assert client.get(f"/api/developer/ai-support/{t['id']}", headers=dev2_h).status_code == 404


def test_developer_sanitized_diagnostics_feed_has_no_keys(client, user_a, super_h):
    configure(client, user_a, key=KEY_A)
    sup_h, _ = make_staff(client, super_h, "byok-sup5@test.dev", "support")
    dev_h, _ = make_staff(client, super_h, "byok-dev5@test.dev", "developer")
    feed = client.get("/api/developer/ai-diagnostics", headers=dev_h)
    assert feed.status_code == 200
    assert KEY_A not in feed.text and KEY_A[-4:] not in feed.text
    assert "no api keys" in feed.json()["notice"].lower()


# --------------------------------------------------------------------------- #
# 8 · Support workflow
# --------------------------------------------------------------------------- #
def test_support_full_ticket_workflow(client, user_a, super_h):
    sup_h, _ = make_staff(client, super_h, "byok-sup6@test.dev", "support")
    dev_h, dev_id = make_staff(client, super_h, "byok-dev6@test.dev", "developer")
    t = _setup_ai_ticket(client, user_a, "Full support workflow")
    assert t["category"] == "invalid_api_key" and t["provider"] == "openai"

    # 1. support sees it in the queue
    q = client.get("/api/support/ai-tickets", headers=sup_h).json()
    assert any(x["id"] == t["id"] for x in q["tickets"])
    assert q["counts"].get("invalid_api_key", 0) >= 1

    # 2. support replies to the user
    r = client.post(f"/api/support/ai-tickets/{t['id']}/message", headers=sup_h,
                    json={"body": "Please generate a fresh key and re-save it."})
    assert r.status_code == 200 and r.json()["status"] == "responded"

    # 3. internal notes are hidden from the requester
    client.post(f"/api/support/ai-tickets/{t['id']}/message", headers=sup_h,
                json={"body": "INTERNAL: likely provider outage", "is_internal": True})
    user_view = client.get(f"/api/tickets/{t['id']}", headers=user_a)
    assert user_view.status_code == 200
    assert "INTERNAL" not in user_view.text

    # 4. escalate to developer, then resolve with notes
    client.post(f"/api/support/ai-tickets/{t['id']}/assign-developer",
                headers=sup_h, json={"developer_id": dev_id})
    r = client.post(f"/api/support/ai-tickets/{t['id']}/resolve", headers=sup_h,
                    json={"resolution_notes": "User replaced the key; connection now succeeds."})
    assert r.status_code == 200 and r.json()["status"] == "closed"

    detail = client.get(f"/api/support/ai-tickets/{t['id']}", headers=sup_h).json()
    assert detail["ticket"]["resolution_notes"]
    assert detail["ticket"]["status"] == "closed"
    assert len(detail["messages"]) >= 2


def test_ticket_body_is_sanitized_so_a_pasted_key_never_lands_in_a_ticket(client, user_a):
    """Users sometimes paste their key into a ticket — it must be redacted."""
    r = client.post("/api/tickets", headers=user_a, json={
        "subject": "My key sk-pasted-into-subject-1234 fails",
        "message": f"It says invalid. My key is {KEY_A} please help",
        "category": "invalid_api_key",
    })
    assert r.status_code == 201
    body = r.json()
    assert KEY_A not in body["message"], "a pasted API key was stored in a ticket body"
    assert "[redacted]" in body["message"]


def test_developer_cannot_assign_tickets_to_non_developers(client, user_a, super_h):
    sup_h, _ = make_staff(client, super_h, "byok-sup7@test.dev", "support")
    sup2_h, sup2_id = make_staff(client, super_h, "byok-sup7b@test.dev", "support")
    t = _setup_ai_ticket(client, user_a, "Bad assignment test")
    r = client.post(f"/api/support/ai-tickets/{t['id']}/assign-developer",
                    headers=sup_h, json={"developer_id": sup2_id})
    assert r.status_code == 400 and "active developer" in r.json()["detail"]
