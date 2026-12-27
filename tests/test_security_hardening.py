"""Regression tests for the audit hardening pass.

Covers the shared ZIP extractor (path containment, count/total caps,
symlink rejection), capped upload reads, the CI gate's per-IP budget, the
Redis fixed-window TTL bug, login-failure clearing on success, security
headers, the CORS default, and duplicate OpenAPI operation IDs.
"""

from __future__ import annotations

import io
import zipfile

import pytest


def _zip_bytes(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return buf.getvalue()


VULN = 'import os\nfrom flask import request\nos.system("ls " + request.args["d"])\n'


# --------------------------------------------------------------------------- #
# shared ZIP extractor
# --------------------------------------------------------------------------- #
def test_extract_blocks_zip_slip_and_sibling_prefix(tmp_path, monkeypatch):
    from aegis.api.app import _extract_zip_safely
    from aegis.config import settings

    monkeypatch.setattr(settings, "MAX_ZIP_FILES", 100)
    dest = tmp_path / "extract"
    data = _zip_bytes({
        "ok.py": b"x = 1\n",
        "../evil.py": b"pwned = 1\n",
        # Sibling-prefix escape: passes a naive startswith(dest) check,
        # must fail is_relative_to containment.
        "../extract_evil/evil.py": b"pwned = 1\n",
        "/abs/evil.py": b"pwned = 1\n",
    })
    stats = _extract_zip_safely(data, dest)
    assert stats["extracted"] == 1
    assert stats["blocked_count"] == 3
    assert (dest / "ok.py").exists()
    assert not (tmp_path / "evil.py").exists()
    assert not (tmp_path / "extract_evil").exists()


def test_extract_enforces_file_count_and_total_caps(tmp_path, monkeypatch):
    from aegis.api.app import _extract_zip_safely
    from aegis.config import settings

    monkeypatch.setattr(settings, "MAX_ZIP_FILES", 2)
    monkeypatch.setattr(settings, "MAX_ZIP_EXTRACTED_MB", 1)
    dest = tmp_path / "out"
    data = _zip_bytes({f"f{i}.py": b"x = 1\n" for i in range(5)})
    stats = _extract_zip_safely(data, dest)
    assert stats["extracted"] == 2
    assert stats["skipped_beyond_cap"] == 3


def test_extract_skips_symlink_entries(tmp_path):
    from aegis.api.app import _extract_zip_safely

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        info = zipfile.ZipInfo("link.py")
        info.external_attr = 0o120777 << 16  # symlink file type + rwxrwxrwx
        zf.writestr(info, "/etc/passwd")
        zf.writestr("real.py", b"x = 1\n")
    dest = tmp_path / "out"
    stats = _extract_zip_safely(buf.getvalue(), dest)
    assert stats["extracted"] == 1
    assert stats["skipped_symlinks"] == 1
    assert not (dest / "link.py").exists()
    assert (dest / "real.py").exists()


def test_extract_corrupt_zip_is_400_not_500(tmp_path):
    from fastapi import HTTPException

    from aegis.api.app import _extract_zip_safely

    with pytest.raises(HTTPException) as exc:
        _extract_zip_safely(b"this is not a zip", tmp_path / "out")
    assert exc.value.status_code == 400


def test_upload_zip_notes_blocked_paths(client, auth):
    data = _zip_bytes({"ok.py": VULN.encode(), "../evil.py": b"x = 1\n"})
    r = client.post("/api/scans/upload", headers=auth,
                    files={"file": ("proj.zip", data, "application/zip")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["files_scanned"] == 1  # only the in-root file is analysed
    assert not any("evil" in f["file"] for f in body["findings"])
    notes = body["meta"]["skipped_files"]
    assert any("zip-slip path rejected" in n for n in notes)


def test_ci_gate_rejects_corrupt_zip_gracefully(client):
    r = client.post("/api/ci/gate", files={"file": ("x.zip", b"not a zip")})
    assert r.status_code == 400


# --------------------------------------------------------------------------- #
# rate limits: CI gate budget + Redis fixed-window TTL + login clear
# --------------------------------------------------------------------------- #
def test_ci_gate_rate_limited_per_ip(client, monkeypatch):
    from aegis import ratelimit as rl
    from aegis.api import app as app_mod

    rl.reset_for_tests()
    monkeypatch.setattr(app_mod, "_CI_GATE_HOURLY_LIMIT", 2)
    kw = {"files": {"file": ("c.py", b"x = 1\n")}}
    assert client.post("/api/ci/gate", **kw).status_code == 200
    assert client.post("/api/ci/gate", **kw).status_code == 200
    assert client.post("/api/ci/gate", **kw).status_code == 429
    rl.reset_for_tests()


def test_redis_fixed_window_ttl_not_extended_by_hits(monkeypatch):
    fakeredis = pytest.importorskip("fakeredis")

    from aegis import ratelimit as rl
    from aegis import redis_client

    fake = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(redis_client.settings, "REDIS_URL", "redis://fake/0")
    monkeypatch.setattr(redis_client, "_client", fake)
    monkeypatch.setattr(redis_client, "_checked", True)
    try:
        assert rl.hit("ttl_bucket", "k", 10, 60) is True
        name = redis_client.key("rl:ttl_bucket:k")
        fake.expire(name, 5)  # window now has 5s left
        assert rl.hit("ttl_bucket", "k", 10, 60) is True
        ttl = fake.ttl(name)
        assert 0 < ttl <= 5, f"second hit re-armed the TTL to {ttl}s (sliding window bug)"
        assert rl.current("ttl_bucket", "k", 60) == 2
        rl.clear("ttl_bucket", "k")
        assert rl.current("ttl_bucket", "k", 60) == 0
    finally:
        fake.flushall()


def test_successful_login_clears_failure_counter(client):
    """9 failures, a success, then 9 more failures must not lock the user
    out mid-second-batch: the success resets the counter."""
    from aegis import ratelimit as rl

    rl.reset_for_tests()
    email = "clearcounter@test.dev"
    r = client.post("/api/auth/register",
                    json={"email": email, "full_name": "Clear", "password": "password123",
                    "accept_terms": True})
    assert r.status_code == 201
    for _ in range(9):
        assert client.post("/api/auth/login",
                           json={"email": email, "password": "wrong-password"}).status_code == 401
    assert client.post("/api/auth/login",
                       json={"email": email, "password": "password123"}).status_code == 200
    for _ in range(9):
        assert client.post("/api/auth/login",
                           json={"email": email, "password": "wrong-password"}).status_code == 401
    # Without clearing, the first failure above would have been #10 and this
    # correct login would be 429-blocked.
    assert client.post("/api/auth/login",
                       json={"email": email, "password": "password123"}).status_code == 200
    rl.reset_for_tests()


def test_unknown_user_login_still_verifies_dummy_hash(client):
    # Behavioural pin for the timing-parity path: unknown email gets the
    # same generic 401 as a wrong password (and does not 500 on the marker
    # hashes used for OAuth-only accounts).
    r = client.post("/api/auth/login",
                    json={"email": "ghost@nowhere.dev", "password": "whatever123"})
    assert r.status_code == 401
    assert r.json()["detail"] == "Incorrect email or password"


# --------------------------------------------------------------------------- #
# headers / CORS / OpenAPI hygiene
# --------------------------------------------------------------------------- #
def test_security_headers_present(client):
    r = client.get("/api/health")
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert r.headers.get("X-Frame-Options") == "SAMEORIGIN"
    assert "max-age=" in r.headers.get("Strict-Transport-Security", "")
    assert "frame-ancestors 'none'" in r.headers.get("Content-Security-Policy", "")
    assert "geolocation=()" in r.headers.get("Permissions-Policy", "")


def test_auth_responses_are_not_cacheable(client, auth):
    r = client.post("/api/auth/login",
                    json={"email": "demo@aegis.dev", "password": "aegis-demo-2024"})
    assert r.status_code == 200
    assert r.headers.get("Cache-Control") == "no-store"


def test_cors_default_is_same_origin_only():
    from aegis.config import Settings

    assert Settings(CORS_ORIGINS="").cors_origins == []
    assert Settings(CORS_ORIGINS="https://app.example.com").cors_origins == [
        "https://app.example.com"]
    # "*" only when an operator sets it deliberately.
    assert Settings(CORS_ORIGINS="*").cors_origins == ["*"]


# --------------------------------------------------------------------------- #
# Vercel project configuration (version-controlled, overrides dashboard drift)
# --------------------------------------------------------------------------- #
def _vercel_cfg() -> dict:
    import json
    from pathlib import Path

    return json.loads((Path(__file__).parent.parent / "vercel.json").read_text())


def test_vercel_config_pins_framework_install_and_output():
    cfg = _vercel_cfg()
    # Pinned in-repo per Vercel docs (vercel.json overrides Project Settings):
    # a recreated project or a dashboard change cannot silently drift the
    # framework preset, the dependency install, or the output directory.
    assert cfg["framework"] == "fastapi"
    assert cfg["installCommand"] == "pip install -r requirements.txt"
    assert cfg["outputDirectory"] == "public"
    assert "rewrites" not in cfg  # regression guard (see test_admin_route.py)
    # Regression (commit 18027aa deployment failure): Vercel's schema limits
    # buildCommand to 256 chars; the inline copy+cache-bust chain reached
    # 497 and the deployment was rejected before building. The logic lives
    # in scripts/vercel_build.sh; the inline command stays a short call.
    assert len(cfg["buildCommand"]) <= 256
    assert cfg["buildCommand"] == "bash scripts/vercel_build.sh"


def test_vercel_build_script_stages_and_cache_busts(tmp_path):
    """scripts/vercel_build.sh: copies the shell into public/ and stamps
    ?v=<sha> onto /static asset references (idempotent on re-run)."""
    import subprocess
    from pathlib import Path

    static = tmp_path / "aegis" / "static"
    (static / "js").mkdir(parents=True)
    (static / "js" / "app.js").write_text("// app\n", encoding="utf-8")
    shell = ('<link href="/static/css/app.css">\n'
             '<script src="/static/js/app.js"></script>\n'
             '<img src="/static/img/logo.png">\n')
    for name in ("landing.html", "index.html", "admin.html"):
        (static / name).write_text(shell, encoding="utf-8")
    script = Path(__file__).parent.parent / "scripts" / "vercel_build.sh"
    env = {"PATH": "/usr/bin:/bin", "VERCEL_GIT_COMMIT_SHA": "abc123sha"}
    for _ in range(2):  # second run must not double-stamp ?v=
        r = subprocess.run(["bash", str(script)], cwd=tmp_path, env=env,
                           capture_output=True, text=True, timeout=30)
        assert r.returncode == 0, r.stderr
    app_html = (tmp_path / "public" / "app.html").read_text(encoding="utf-8")
    assert '/static/js/app.js?v=abc123sha"' in app_html
    assert '/static/css/app.css?v=abc123sha"' in app_html
    assert app_html.count("?v=abc123sha") == 3
    assert (tmp_path / "public" / "static" / "js" / "app.js").exists()
    assert (tmp_path / "public" / "index.html").exists()


def test_vercel_static_cache_rules_match_asset_kind():
    rules = {
        entry["source"]: {h["key"]: h["value"] for h in entry["headers"]}
        for entry in _vercel_cfg()["headers"]
    }
    # JS/CSS filenames are unhashed and referenced without a version query,
    # so a plain max-age serves stale bundles after deploys (PR-005).
    # Revalidate instead; images keep the longer cache they had before.
    for src in ("/static/js/(.*)", "/static/css/(.*)"):
        assert rules[src]["Cache-Control"] == "public, max-age=0, must-revalidate"
    assert rules["/static/img/(.*)"]["Cache-Control"] == (
        "public, max-age=3600, stale-while-revalidate=86400")
    assert "/static/(.*)" not in rules  # no blanket rule reintroducing staleness


def test_vercelignore_protects_secrets_and_keeps_runtime_inputs():
    from pathlib import Path

    lines = [
        ln.strip() for ln in
        (Path(__file__).parent.parent / ".vercelignore").read_text().splitlines()
        if ln.strip() and not ln.strip().startswith("#")
    ]
    # .vercelignore replaces .gitignore for CLI uploads: secrets must be
    # excluded here explicitly or a `vercel deploy` would upload them.
    for secret_pattern in (".env", ".env.*", ".aegis_secret", "*.db"):
        assert secret_pattern in lines
    for needed in ("aegis", "api", "samples", "requirements.txt"):
        assert needed not in lines
    # scripts/vercel_build.sh IS the build command — it must never be ignored
    assert "scripts" not in lines
    assert "scripts/vercel_build.sh" not in lines


# --------------------------------------------------------------------------- #
# Supabase storage policies (migration regression)
# --------------------------------------------------------------------------- #
def test_storage_policy_fix_migration_uses_bucket_literals():
    """Regression: migration 20261225135334 built storage policies with
    format(... '%1$s' ..., 'aegis_<bucket>_owner'), so live predicates were
    bucket_id = '<policy name>' and never matched. The fix migration must
    pass the bucket as %L literals — one format argument per placeholder."""
    from pathlib import Path

    mig = (Path(__file__).parent.parent / "supabase" / "migrations"
           / "20261227080227_aegis_storage_policy_fix.sql").read_text(encoding="utf-8")
    assert "bucket_id = '%1$s'" not in mig
    # USING + WITH CHECK placeholders (comments also mention %L — count only
    # the executable predicates)
    assert mig.count("bucket_id = %L") == 2
    assert "'aegis_' || b || '_owner', b, b)" in mig  # bucket arg per placeholder
    for bucket in ("project-uploads", "security-reports",
                   "chat-attachments", "profile-avatars"):
        assert bucket in mig


# --------------------------------------------------------------------------- #
# RLS on all public tables (Supabase advisor lint 0013 regression)
# --------------------------------------------------------------------------- #
def test_rls_enable_all_migration_covers_every_public_table():
    """The fix migration must enable RLS dynamically on ALL public tables
    (pg_class relkind r/p — no hardcoded list to drift), with one format()
    argument per placeholder (the storage-policy bug class), and revoke
    REST-role privileges now and by default for future tables."""
    from pathlib import Path

    matches = list((Path(__file__).parent.parent / "supabase" / "migrations")
                   .glob("*_aegis_rls_enable_all_public_tables.sql"))
    assert len(matches) == 1
    mig = matches[0].read_text(encoding="utf-8")
    assert "c.relkind IN ('r', 'p')" in mig
    assert "n.nspname = 'public'" in mig
    assert ("format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', "
            "r.table_name)") in mig
    assert "REVOKE ALL ON ALL TABLES IN SCHEMA public FROM anon, authenticated;" in mig
    assert ("ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES "
            "FROM anon, authenticated;") in mig


def test_developer_permissions_migration_tables_and_rls():
    """The developer-permission migration must create the override + audit
    tables with FKs/unique constraint, add requested_permissions, and enable
    RLS with no REST-role grants (deny-by-default posture)."""
    from pathlib import Path

    matches = list((Path(__file__).parent.parent / "supabase" / "migrations")
                   .glob("*_aegis_developer_permissions_review.sql"))
    assert len(matches) == 1
    mig = matches[0].read_text(encoding="utf-8")
    assert "ADD COLUMN IF NOT EXISTS requested_permissions TEXT" in mig
    assert "CREATE TABLE IF NOT EXISTS public.user_permissions" in mig
    assert "REFERENCES public.users(id) ON DELETE CASCADE" in mig
    assert "CONSTRAINT uq_user_permission UNIQUE (user_id, permission)" in mig
    assert "CREATE TABLE IF NOT EXISTS public.developer_approval_events" in mig
    assert "REFERENCES public.developer_requests(id) ON DELETE CASCADE" in mig
    assert "ALTER TABLE public.user_permissions ENABLE ROW LEVEL SECURITY;" in mig
    assert "ALTER TABLE public.developer_approval_events ENABLE ROW LEVEL SECURITY;" in mig
    assert ("REVOKE ALL ON public.user_permissions, "
            "public.developer_approval_events FROM anon, authenticated;") in mig


def test_enable_rls_helper_wired_into_init_db_and_noop_on_sqlite():
    """init_db must call the RLS helper (tables created by create_all on a
    fresh database get RLS too); on SQLite the helper is a no-op."""
    from pathlib import Path

    from sqlalchemy import create_engine

    from aegis.db import _enable_rls_on_public_tables

    src = (Path(__file__).parent.parent / "aegis" / "db.py").read_text(encoding="utf-8")
    assert "_enable_rls_on_public_tables(conn)" in src
    eng = create_engine("sqlite://")
    with eng.begin() as conn:
        assert _enable_rls_on_public_tables(conn) == 0


def test_openapi_operation_ids_are_unique(client):
    r = client.get("/openapi.json")
    assert r.status_code == 200
    op_ids = [
        op["operationId"]
        for methods in r.json()["paths"].values()
        for op in methods.values()
        if isinstance(op, dict) and "operationId" in op
    ]
    assert all(op_ids)
    assert len(op_ids) == len(set(op_ids)), "duplicate OpenAPI operationId(s)"
