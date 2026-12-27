"""Platform transformation tests: dependency hygiene, secret redaction,
API request history, admin API management, stats remediation, the public
sample demo, and the new documentation/trust pages."""

from __future__ import annotations

import uuid

from aegis.engine.analyzer import analyze_source, scan_path

FAKE_SECRET = "sk_live_EXAMPLE_DEMO_NOT_A_REAL_KEY"


def make_user(client, tag="upg"):
    email = f"{tag}-{uuid.uuid4().hex[:8]}@test.dev"
    r = client.post(
        "/api/auth/register",
        json={"email": email, "full_name": "Upgrade Tester", "password": "password123",
              "accept_terms": True},
    )
    assert r.status_code == 201, r.text
    return r.json()["access_token"]


def auth_h(token):
    return {"Authorization": f"Bearer {token}"}


# --------------------------------------------------------------------------- #
# dependency hygiene (Phase 4/8)
# --------------------------------------------------------------------------- #
def test_dependency_findings_on_python_sample():
    result = scan_path("samples/vulnerable-app")
    deps = [f for f in result.findings if f.rule_id.startswith(("DEPS-", "AEGIS-DEPS-"))]
    by_code = {f.code: f.rule_id for f in deps}
    assert by_code.get("requests") == "AEGIS-DEPS-001"          # unpinned
    assert by_code.get("pyyaml") == "AEGIS-DEPS-001"            # unpinned
    assert by_code.get("flask>=2") == "AEGIS-DEPS-002"          # open-ended
    # pinned exactly -> no finding
    assert not any("pyjwt" in f.code for f in deps)
    assert all(f.confidence == "medium" for f in deps)    # labelled heuristic


def test_dependency_findings_on_javascript_sample():
    result = scan_path("samples/demo-javascript")
    deps = [f for f in result.findings if f.rule_id.startswith(("DEPS-", "AEGIS-DEPS-"))]
    codes = " ".join(f.code for f in deps)
    assert "express@*" in codes
    assert "lodash@>=4.0.0" in codes
    assert not any("react" in f.code for f in deps)       # pinned exactly


# --------------------------------------------------------------------------- #
# secret redaction (Phase 8): discovered values must never leak
# --------------------------------------------------------------------------- #
def test_secret_values_redacted_in_findings():
    report = analyze_source(f'api_key = "{FAKE_SECRET}"\n', "x.py", "python")
    secret_findings = [f for f in report.findings if f.rule_id == "AEGIS-SECRET-001"]
    assert secret_findings, "expected a hardcoded-secret finding"
    for f in secret_findings:
        assert f.redacted is True
        assert FAKE_SECRET not in f.code
        assert FAKE_SECRET not in f.message
        assert all(FAKE_SECRET not in (e.code or "") for e in f.evidence)


# --------------------------------------------------------------------------- #
# public sample demo (Phase 10)
# --------------------------------------------------------------------------- #
def test_demo_scan_endpoints(client):
    r = client.get("/api/demo?sample=web")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["is_sample"] is True
    assert body["id"] == "demo-web"
    rule_ids = {f["rule_id"] for f in body["findings"]}
    assert "AEGIS-SQLI-001" in rule_ids
    assert any(f["rule_id"].startswith(("DEPS-", "AEGIS-DEPS-")) for f in body["findings"])
    # secret canary in the web sample must be masked, never returned raw
    assert "EXAMPLE_DEMO_NOT_A_REAL" not in r.text

    r = client.get("/api/demo?sample=javascript")
    assert r.status_code == 200, r.text
    assert r.json()["findings"], "JS sample should produce findings"
    assert "EXAMPLE_DEMO_NOT_A_REAL" not in r.text

    assert client.get("/api/demo?sample=nope").status_code == 400
    assert client.get("/api/demo/report?sample=web&fmt=bogus").status_code == 400

    r = client.get("/api/demo/report?sample=web&fmt=pdf")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    r = client.get("/api/demo/report?sample=javascript&fmt=json")
    assert r.status_code == 200 and r.json()["findings"]


def test_demo_and_new_pages(client):
    r = client.get("/demo")
    assert r.status_code == 200 and "Sample data" in r.text and "noindex" in r.text

    r = client.get("/trust")
    assert r.status_code == 200, r.text
    assert "Responsible disclosure" in r.text and "redacted" in r.text.lower()

    r = client.get("/documentation")
    assert r.status_code == 200, r.text
    assert "AEGIS_API_KEY" in r.text           # JS/Python examples present
    assert 'data-ap-tab="py"' in r.text        # language tabs present
    assert "/api/v1/scans/snippet" in r.text

    r = client.get("/")
    assert r.status_code == 200
    assert ("Understand Your Code. Discover Security Risks. Fix Them With Confidence." in r.text)
    assert "Explore Developer API" in r.text
    assert 'href="/demo"' in r.text


# --------------------------------------------------------------------------- #
# API request history (Phase 5)
# --------------------------------------------------------------------------- #
def test_v1_request_history_in_usage(client):
    token = make_user(client)
    r = client.post("/api/v1/keys", json={"name": "hist"}, headers=auth_h(token))
    raw = r.json()["api_key"]

    vuln = 'import os\nfrom flask import request\nos.system("ls " + request.args["d"])\n'
    r = client.post(
        "/api/v1/scans/snippet",
        json={"code": vuln, "filename": "demo.py"},
        headers={"X-API-Key": raw},
    )
    assert r.status_code == 200, r.text
    scan_id = r.json()["id"]

    r = client.get("/api/v1/usage", headers={"X-API-Key": raw})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["logged_requests"] >= 1
    actions = {row["action"] for row in body["recent"]}
    assert "scan.create_snippet" in actions
    create_row = next(row for row in body["recent"] if row["action"] == "scan.create_snippet")
    assert create_row["scan_id"] == scan_id


# --------------------------------------------------------------------------- #
# admin API customer management + health (Phase 2)
# --------------------------------------------------------------------------- #
def test_admin_api_management(client, auth):
    token = make_user(client, "apicust")
    r = client.post("/api/v1/keys", json={"name": "admin-managed"}, headers=auth_h(token))
    assert r.status_code == 201, r.text
    created = r.json()

    r = client.get("/api/admin/api-keys", headers=auth)
    assert r.status_code == 200, r.text
    keys = r.json()["keys"]
    mine = [k for k in keys if k["id"] == created["id"]]
    assert mine and mine[0]["owner_email"].endswith("@test.dev")
    assert "key_hash" not in mine[0]

    r = client.get("/api/admin/api-usage", headers=auth)
    assert r.status_code == 200, r.text
    usage = r.json()
    assert usage["total_keys"] >= 1 and usage["customers"] >= 1

    # admin revoke works and really disables the key
    assert client.delete(
        f"/api/admin/api-keys/{created['id']}", headers=auth
    ).status_code == 204
    r = client.post(
        "/api/v1/scans/snippet",
        json={"code": "x = 1\n"},
        headers={"X-API-Key": created["api_key"]},
    )
    assert r.status_code == 401

    assert client.delete("/api/admin/api-keys/nope", headers=auth).status_code == 404


def test_admin_health_counts(client, auth):
    r = client.get("/api/admin/health", headers=auth)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["database_engine"] in ("sqlite", "postgresql")
    counts = body["counts"]
    for key in ("users", "projects", "scans", "findings", "api_keys", "open_tickets", "audit_log_entries"):
        assert isinstance(counts[key], int) and counts[key] >= 0, key
    assert counts["users"] >= 1


def test_admin_endpoints_reject_non_admin(client):
    token = make_user(client, "plain")
    assert client.get("/api/admin/api-keys", headers=auth_h(token)).status_code == 403
    assert client.get("/api/admin/api-usage", headers=auth_h(token)).status_code == 403
    assert client.get("/api/admin/health", headers=auth_h(token)).status_code == 403


# --------------------------------------------------------------------------- #
# dashboard remediation progress (Phase 3)
# --------------------------------------------------------------------------- #
def test_stats_remediation_after_triage(client):
    token = make_user(client, "remed")
    vuln = 'import os\nfrom flask import request\nos.system("ls " + request.args["d"])\n'
    r = client.post(
        "/api/scans/snippet",
        json={"code": vuln, "filename": "demo.py"},
        headers=auth_h(token),
    )
    assert r.status_code == 200, r.text
    findings = r.json()["findings"]
    assert findings

    r = client.get("/api/stats", headers=auth_h(token))
    rem = r.json()["remediation"]
    assert rem["total"] >= len(findings)
    assert rem["open"] >= 1

    fid = findings[0]["id"]
    r = client.patch(f"/api/findings/{fid}", json={"status": "fixed"}, headers=auth_h(token))
    assert r.status_code == 200, r.text

    r = client.get("/api/stats", headers=auth_h(token))
    rem = r.json()["remediation"]
    assert rem["fixed"] >= 1
    assert rem["progress_pct"] > 0


# --------------------------------------------------------------------------- #
# PDF executive summary + limitations (Phase 9)
# --------------------------------------------------------------------------- #
def test_pdf_report_sections():
    from aegis.engine.exporters import to_pdf

    result = scan_path("samples/vulnerable-app")
    pdf = to_pdf(result, title="Test Report")
    assert pdf.startswith(b"%PDF")
    text = pdf.decode("latin-1", errors="ignore")
    assert "Executive summary" in text
    assert "Scan limitations" in text
    assert "Affected files" in text
