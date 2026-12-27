"""Customer API product tests: /api/v1 key auth, key lifecycle, throttling,
the /api product page, and the cosmic 404 page."""

from __future__ import annotations

import hashlib
import uuid

import aegis.api.app as app_module
from aegis.db import ApiKey, SessionLocal

VULN = 'import os\nfrom flask import request\nos.system("ls " + request.args["d"])\n'


def make_user(client, tag="user"):
    email = f"{tag}-{uuid.uuid4().hex[:8]}@test.dev"
    r = client.post(
        "/api/auth/register",
        json={"email": email, "full_name": "API Tester", "password": "password123",
              "accept_terms": True},
    )
    assert r.status_code == 201, r.text
    return r.json()["access_token"]


def auth_h(token):
    return {"Authorization": f"Bearer {token}"}


def make_key(client, token, name="test-key"):
    r = client.post("/api/v1/keys", json={"name": name}, headers=auth_h(token))
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["api_key"].startswith("ar_live_")
    return body


def key_h(raw):
    return {"X-API-Key": raw}


def snippet_scan(client, headers):
    return client.post(
        "/api/v1/scans/snippet",
        json={"code": VULN, "filename": "demo.py", "language": "python"},
        headers=headers,
    )


# --------------------------------------------------------------------------- #
# key lifecycle
# --------------------------------------------------------------------------- #
def test_key_create_list_and_hash_storage(client):
    token = make_user(client)
    created = make_key(client, token, name="ci")
    raw = created["api_key"]
    assert created["key_prefix"] == raw[:12]
    assert created["revoked"] is False

    # only the SHA-256 hash is persisted — never the plaintext secret
    db = SessionLocal()
    try:
        row = db.get(ApiKey, created["id"])
        assert row is not None
        assert row.key_hash == hashlib.sha256(raw.encode()).hexdigest()
        assert raw not in row.key_hash and raw not in row.key_prefix
    finally:
        db.close()

    r = client.get("/api/v1/keys", headers=auth_h(token))
    assert r.status_code == 200, r.text
    keys = r.json()
    assert len(keys) == 1
    assert "api_key" not in keys[0] and "key_hash" not in keys[0]
    assert keys[0]["name"] == "ci"


def test_key_management_requires_jwt(client):
    token = make_user(client)
    raw = make_key(client, token)["api_key"]
    # an API key must not be able to mint or list keys
    assert client.post("/api/v1/keys", json={"name": "x"}, headers=key_h(raw)).status_code == 401
    assert client.get("/api/v1/keys", headers=key_h(raw)).status_code == 401
    assert client.get("/api/v1/keys").status_code == 401


def test_key_revoke_and_ownership(client):
    token_a = make_user(client, "owner-a")
    token_b = make_user(client, "owner-b")
    created = make_key(client, token_a)
    raw = created["api_key"]

    # another account cannot revoke it
    assert client.delete(
        f"/api/v1/keys/{created['id']}", headers=auth_h(token_b)
    ).status_code == 404
    assert client.delete(
        "/api/v1/keys/does-not-exist", headers=auth_h(token_a)
    ).status_code == 404

    # the key works, then stops working immediately after revocation
    assert snippet_scan(client, key_h(raw)).status_code == 200
    assert client.delete(
        f"/api/v1/keys/{created['id']}", headers=auth_h(token_a)
    ).status_code == 204
    assert snippet_scan(client, key_h(raw)).status_code == 401

    # revoking twice is idempotent
    assert client.delete(
        f"/api/v1/keys/{created['id']}", headers=auth_h(token_a)
    ).status_code == 204


# --------------------------------------------------------------------------- #
# v1 scan endpoints
# --------------------------------------------------------------------------- #
def test_v1_snippet_scan_and_read_endpoints(client):
    token = make_user(client)
    raw = make_key(client, token)["api_key"]

    r = snippet_scan(client, key_h(raw))
    assert r.status_code == 200, r.text
    scan = r.json()
    assert scan["status"] == "complete"
    assert scan["findings"], "expected at least one finding"
    assert any(f["severity"] in ("high", "critical") for f in scan["findings"])
    assert all(f["file"] == "demo.py" for f in scan["findings"][:1])

    # status/detail by key
    r = client.get(f"/api/v1/scans/{scan['id']}", headers=key_h(raw))
    assert r.status_code == 200 and r.json()["id"] == scan["id"]

    # findings-only endpoint
    r = client.get(f"/api/v1/scans/{scan['id']}/findings", headers=key_h(raw))
    assert r.status_code == 200, r.text
    assert r.json() and r.json()[0]["cwe"]

    # reports: json, sarif, pdf — and a bad format is a 400
    r = client.get(f"/api/v1/scans/{scan['id']}/report?fmt=json", headers=key_h(raw))
    assert r.status_code == 200 and "summary" in r.text and "CWE-78" in r.text
    r = client.get(f"/api/v1/scans/{scan['id']}/report?fmt=sarif", headers=key_h(raw))
    assert r.status_code == 200 and b'"runs"' in r.content
    r = client.get(f"/api/v1/scans/{scan['id']}/report?fmt=pdf", headers=key_h(raw))
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    r = client.get(f"/api/v1/scans/{scan['id']}/report?fmt=bogus", headers=key_h(raw))
    assert r.status_code == 400


def test_v1_bearer_key_and_jwt_auth(client):
    token = make_user(client)
    raw = make_key(client, token)["api_key"]
    # Bearer form of the API key
    assert snippet_scan(client, {"Authorization": f"Bearer {raw}"}).status_code == 200
    # plain account JWT also works on scan endpoints
    assert snippet_scan(client, auth_h(token)).status_code == 200


def test_v1_upload_scan(client):
    token = make_user(client)
    raw = make_key(client, token)["api_key"]
    r = client.post(
        "/api/v1/scans/upload",
        files={"file": ("app.py", VULN.encode(), "text/x-python")},
        data={"language": "python"},
        headers=key_h(raw),
    )
    assert r.status_code == 200, r.text
    assert r.json()["findings"]


def test_v1_auth_failures_and_validation(client):
    token = make_user(client)
    raw = make_key(client, token)["api_key"]

    assert snippet_scan(client, key_h("ar_live_wrong")).status_code == 401
    assert snippet_scan(client, {}).status_code == 401
    assert client.get(
        "/api/v1/scans/whatever", headers={"Authorization": "Bearer garbage"}
    ).status_code == 401
    # empty code fails validation even with a valid key
    r = client.post("/api/v1/scans/snippet", json={"code": ""}, headers=key_h(raw))
    assert r.status_code == 422


def test_v1_scan_isolation_between_accounts(client):
    token_a = make_user(client, "scan-a")
    token_b = make_user(client, "scan-b")
    raw_a = make_key(client, token_a)["api_key"]
    raw_b = make_key(client, token_b)["api_key"]

    scan = snippet_scan(client, key_h(raw_a)).json()
    # user B's key (and JWT) cannot see user A's scan — 404, no existence leak
    assert client.get(f"/api/v1/scans/{scan['id']}", headers=key_h(raw_b)).status_code == 404
    assert client.get(f"/api/v1/scans/{scan['id']}", headers=auth_h(token_b)).status_code == 404
    assert client.get(
        f"/api/v1/scans/{scan['id']}/findings", headers=key_h(raw_b)
    ).status_code == 404


def test_v1_usage_counters(client):
    token = make_user(client)
    raw = make_key(client, token)["api_key"]
    assert snippet_scan(client, key_h(raw)).status_code == 200
    assert snippet_scan(client, key_h(raw)).status_code == 200

    r = client.get("/api/v1/usage", headers=key_h(raw))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total_requests"] >= 2
    assert body["hourly_limit_per_key"] == app_module._API_KEY_HOURLY_LIMIT
    assert body["keys"] and body["keys"][0]["usage_count"] >= 2
    assert client.get("/api/v1/usage").status_code == 401


def test_v1_rate_limit(client, monkeypatch):
    monkeypatch.setattr(app_module, "_API_KEY_HOURLY_LIMIT", 3)
    token = make_user(client)
    raw = make_key(client, token)["api_key"]
    for _ in range(3):
        assert snippet_scan(client, key_h(raw)).status_code == 200
    assert snippet_scan(client, key_h(raw)).status_code == 429


# --------------------------------------------------------------------------- #
# product page + 404
# --------------------------------------------------------------------------- #
def test_api_product_page(client):
    for path in ("/api", "/api-product"):
        r = client.get(path)
        assert r.status_code == 200, path
        assert "text/html" in r.headers["content-type"]
        assert "Security Intelligence." in r.text
        assert "Integrated Into Your Workflow." in r.text
        assert "/api/v1/scans/snippet" in r.text
        assert "ar_live_" in r.text
        assert 'href="/docs"' in r.text


def test_cosmic_404_page(client):
    r = client.get("/definitely-not-a-page")
    assert r.status_code == 404
    assert "text/html" in r.headers["content-type"]
    assert "Lost in the Digital Universe?" in r.text
    assert "Return Home" in r.text and 'href="/app"' in r.text
    assert "prefers-reduced-motion" in r.text

    # unknown API paths stay JSON
    r = client.get("/api/no-such-endpoint")
    assert r.status_code == 404
    assert "application/json" in r.headers["content-type"]
    assert "detail" in r.json()

    # valid routes are never swallowed by the 404 handler
    for p in ("/", "/features", "/how-it-works", "/api", "/app", "/sitemap.xml"):
        assert client.get(p).status_code == 200, p


def test_health_includes_bootstrap_diagnostics(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body["admin_exists"], bool)
    assert isinstance(body["bootstrap_configured"], bool)
    assert isinstance(body["bootstrap_email_configured"], bool)
    # diagnostics are booleans only — no secret values ever leak into health
    assert "password" not in r.text.lower()
