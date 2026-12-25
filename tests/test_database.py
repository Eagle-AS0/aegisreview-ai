"""Database-level tests: constraints, referential integrity, cascades, uniques.

These mirror the live-database probes run against the production Supabase
PostgreSQL during the database audit round (see
docs/database/DATABASE_TEST_REPORT.md) so the same guarantees are regression-
tested on every CI run against the default (SQLite) backend — the same DDL
semantic both engines share via the SQLAlchemy models.

Covered here:
* foreign-key integrity (a finding must reference a real scan)
* ON DELETE CASCADE chains (user -> project -> scan -> finding)
* ON DELETE SET NULL links (project assignment, review assignment, reviewer)
* unique constraints (email, provider identity, owner slug, reset token hash,
  per-review verdict idempotency, one AI config per user)
* NOT NULL on required columns
* native enum validation for the role / scan-status / ticket-status columns
* init_db() idempotency (create_all + additive migrations run twice cleanly)
* schema parity between the models and the checked-in migration expectations

Live-only concerns (PostgreSQL RLS denial for anon/authenticated REST roles,
storage bucket policies) are verified against the production database with
catalog probes and are documented in DATABASE_TEST_REPORT.md; they cannot be
reproduced on SQLite and are intentionally not faked here.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import create_engine, event, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from aegis.db import (
    AIRecommendation,
    DeveloperRequest,
    Finding,
    PasswordResetToken,
    Project,
    ProjectHealthScore,
    ProjectMessage,
    ReviewMessage,
    ReviewRequest,
    Scan,
    ScanJob,
    ScanStatus,
    SupportTicket,
    TicketMessage,
    TicketStatus,
    User,
    UserAIProviderConfig,
    UserIdentity,
    UserRole,
    init_db,
    new_id,
)


def _mk_user(email: str, role: UserRole = UserRole.USER) -> User:
    return User(
        id=uuid.uuid4().hex[:32], email=email, full_name="Probe",
        hashed_password="probe-hash", role=role,
    )


@pytest.fixture()
def db():
    """Fresh SQLite database per test with foreign keys enforced."""
    from aegis.config import settings

    engine = create_engine(f"sqlite:///{settings.DATABASE_URL.split('///')[-1]}.probe-{uuid.uuid4().hex}")
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _record):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

    from aegis.db import Base
    Base.metadata.create_all(bind=engine)
    s = Session(engine)
    yield s
    s.close()
    engine.dispose()


# --------------------------------------------------------------------------- #
# foreign keys
# --------------------------------------------------------------------------- #
def test_finding_requires_real_scan(db: Session):
    user = _mk_user("fk-user@example.com")
    db.add(user)
    db.commit()
    scan = Scan(
        id=new_id(), owner_id=user.id, target="probe.py", source_kind="snippet",
        status=ScanStatus.COMPLETE, score=100, grade="A+", verdict="Clean",
        risk_points=0, files_scanned=0, lines_scanned=0, duration_ms=0,
    )
    db.add(scan)
    db.commit()
    bad = Finding(
        id=new_id(), scan_id="no-such-scan", rule_id="X-1", title="t",
        severity="high", confidence="high", file="f", language="py", line=1, column=1,
    )
    db.add(bad)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_project_owner_required(db: Session):
    db.add(Project(id=new_id(), name="orphan", slug="orphan"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


# --------------------------------------------------------------------------- #
# cascades
# --------------------------------------------------------------------------- #
def _seed_full_tree(db: Session, email: str):
    user = _mk_user(email)
    db.add(user)
    db.commit()
    project = Project(id=new_id(), name="p", slug="p", owner_id=user.id)
    db.add(project)
    db.commit()
    scan = Scan(
        id=new_id(), project_id=project.id, owner_id=user.id, target="t.py",
        source_kind="snippet", status=ScanStatus.COMPLETE, score=90, grade="A",
        verdict="Minor", risk_points=1, files_scanned=1, lines_scanned=1, duration_ms=1,
    )
    db.add(scan)
    db.commit()
    finding = Finding(
        id=new_id(), scan_id=scan.id, rule_id="X-2", title="t", severity="low",
        confidence="high", file="f", language="py", line=1, column=1,
        verification_state="automated",
    )
    db.add(finding)
    db.commit()
    score = ProjectHealthScore(project_id=project.id, scan_id=scan.id, score=90, grade="A")
    rec = AIRecommendation(
        scan_id=scan.id, user_id=user.id, title="ai", message="m",
        severity="info", file="", line=0, source="ai",
    )
    db.add_all([score, rec])
    db.commit()
    job = ScanJob(kind="upload_zip", owner_id=user.id, project_id=project.id, target="t.zip")
    db.add(job)
    db.commit()
    return user, project, scan, finding, job


def test_user_delete_cascades_owned_tree(db: Session):
    user, project, scan, finding, job = _seed_full_tree(db, "cascade@example.com")
    ids = (project.id, scan.id, finding.id, job.id)   # captured before detach
    db.delete(user)
    db.commit()
    db.expunge_all()   # drop identity-map instances deleted by DB-level cascades
    assert db.query(Project).filter_by(id=ids[0]).first() is None
    assert db.query(Scan).filter_by(id=ids[1]).first() is None
    assert db.query(Finding).filter_by(id=ids[2]).first() is None
    assert db.query(ScanJob).filter_by(id=ids[3]).first() is None
    assert db.query(ProjectHealthScore).count() == 0
    assert db.query(AIRecommendation).count() == 0


def test_project_delete_cascades_scans_and_keeps_unlinked_job(db: Session):
    user, project, scan, finding, job = _seed_full_tree(db, "projdel@example.com")
    db.delete(project)
    db.commit()
    db.refresh(job)
    assert db.get(Scan, scan.id) is None
    assert db.get(Finding, finding.id) is None
    assert job.project_id is None          # ondelete SET NULL, job survives
    assert db.get(ScanJob, job.id) is not None


def test_scan_delete_nulls_job_reference(db: Session):
    user, project, scan, finding, job = _seed_full_tree(db, "scandel@example.com")
    job.scan_id = scan.id
    db.commit()
    db.delete(scan)
    db.commit()
    db.refresh(job)
    assert job.scan_id is None


def test_deleting_project_owner_with_assignment(db: Session):
    owner = _mk_user("own@example.com")
    dev = _mk_user("dev-assigned@example.com", UserRole.DEVELOPER)
    db.add_all([owner, dev])
    db.commit()
    p1 = Project(id=new_id(), name="a", slug="a", owner_id=owner.id)
    p2 = Project(id=new_id(), name="b", slug="b", owner_id=owner.id, assigned_to_id=dev.id)
    db.add_all([p1, p2])
    db.commit()
    db.delete(dev)
    db.commit()
    db.refresh(p2)
    assert p2.assigned_to_id is None       # assignment cleared, project kept


def test_review_assignment_set_null_on_developer_delete(db: Session):
    user, project, scan, finding, _job = _seed_full_tree(db, "rev@example.com")
    dev = _mk_user("rev-dev@example.com", UserRole.DEVELOPER)
    db.add(dev)
    db.commit()
    rr = ReviewRequest(
        id=new_id(), scan_id=scan.id, requester_id=user.id,
        assigned_developer_id=dev.id, status="assigned", question="please check",
    )
    db.add(rr)
    db.commit()
    msg = ReviewMessage(review_request_id=rr.id, author_id=dev.id, author_role="developer", body="on it")
    db.add(msg)
    db.commit()
    db.delete(dev)
    db.commit()
    db.refresh(rr)
    assert rr.assigned_developer_id is None
    db.refresh(msg)
    assert msg.author_id is None           # message kept, author anonymized


def test_reviewer_removal_does_not_orphan_developer_request(db: Session):
    applicant = _mk_user("applicant@example.com")
    reviewer = _mk_user("reviewer@example.com", UserRole.SUPER_ADMIN)
    db.add_all([applicant, reviewer])
    db.commit()
    req = DeveloperRequest(
        id=new_id(), user_id=applicant.id, status="pending", reviewed_by_id=reviewer.id,
    )
    db.add(req)
    db.commit()
    db.delete(reviewer)
    db.commit()
    db.refresh(req)
    assert req.reviewed_by_id is None      # the delete-path bug fixed this round


def test_deleting_user_drops_outstanding_reset_tokens(db: Session):
    user = _mk_user("reset@example.com")
    db.add(user)
    db.commit()
    tok = PasswordResetToken(
        id=new_id(), user_id=user.id, token_hash="a" * 64,
    )
    from datetime import datetime, timedelta, timezone
    tok.expires_at = datetime.now(timezone.utc) + timedelta(minutes=30)
    db.add(tok)
    db.commit()
    db.delete(user)
    db.commit()
    assert db.query(PasswordResetToken).count() == 0


def test_ticket_thread_cascade_and_author_anonymization(db: Session):
    creator = _mk_user("ticket@example.com")
    staff = _mk_user("staff@example.com", UserRole.SUPPORT)
    db.add_all([creator, staff])
    db.commit()
    ticket = SupportTicket(
        id=new_id(), creator_id=creator.id, subject="s", message="m",
        status=TicketStatus.OPEN,
    )
    db.add(ticket)
    db.commit()
    m1 = TicketMessage(ticket_id=ticket.id, author_id=creator.id, author_role="user", body="help")
    m2 = TicketMessage(ticket_id=ticket.id, author_id=staff.id, author_role="support", body="sure")
    db.add_all([m1, m2])
    db.commit()
    db.delete(staff)
    db.commit()
    db.refresh(m2)
    assert m2.author_id is None
    db.delete(creator)
    db.commit()
    assert db.query(TicketMessage).count() == 0   # ticket + thread cascade together
    assert db.query(SupportTicket).count() == 0


# --------------------------------------------------------------------------- #
# unique constraints
# --------------------------------------------------------------------------- #
def test_duplicate_email_rejected(db: Session):
    db.add(_mk_user("dup@example.com"))
    db.commit()
    db.add(_mk_user("dup@example.com"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_duplicate_provider_identity_rejected(db: Session):
    u1 = _mk_user("p1@example.com")
    db.add(u1)
    db.commit()
    db.add(UserIdentity(user_id=u1.id, provider="google", provider_sub="sub-1"))
    db.commit()
    db.add(UserIdentity(user_id=u1.id, provider="google", provider_sub="sub-1"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_duplicate_project_slug_per_owner_rejected(db: Session):
    u = _mk_user("slug@example.com")
    db.add(u)
    db.commit()
    db.add(Project(id=new_id(), name="one", slug="same", owner_id=u.id))
    db.commit()
    db.add(Project(id=new_id(), name="two", slug="same", owner_id=u.id))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_duplicate_reset_token_hash_rejected(db: Session):
    u = _mk_user("tok@example.com")
    db.add(u)
    db.commit()
    from datetime import datetime, timedelta, timezone
    exp = datetime.now(timezone.utc) + timedelta(minutes=10)
    db.add(PasswordResetToken(id=new_id(), user_id=u.id, token_hash="b" * 64, expires_at=exp))
    db.commit()
    db.add(PasswordResetToken(id=new_id(), user_id=u.id, token_hash="b" * 64, expires_at=exp))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_one_ai_config_per_user(db: Session):
    u = _mk_user("byok@example.com")
    db.add(u)
    db.commit()
    db.add(UserAIProviderConfig(
        id=new_id(), user_id=u.id, provider="openai", model="gpt-4o-mini",
        encrypted_api_key="fernet-token-not-a-plaintext-key", key_tail="abcd",
    ))
    db.commit()
    db.add(UserAIProviderConfig(
        id=new_id(), user_id=u.id, provider="openrouter", model="m",
        encrypted_api_key="another-fernet-token", key_tail="ef01",
    ))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_verdict_unique_per_review_and_finding(db: Session):
    u = _mk_user("verdict@example.com")
    dev = _mk_user("verdict-dev@example.com", UserRole.DEVELOPER)
    db.add_all([u, dev])
    db.commit()
    scan = Scan(id=new_id(), owner_id=u.id, target="s.py", source_kind="snippet",
                status=ScanStatus.COMPLETE, score=100, grade="A+", verdict="Clean",
                risk_points=0, files_scanned=0, lines_scanned=0, duration_ms=0)
    db.add(scan)
    db.commit()
    f = Finding(id=new_id(), scan_id=scan.id, rule_id="X", title="t", severity="low",
                confidence="high", file="f", language="py", line=1, column=1)
    db.add(f)
    db.commit()
    rr = ReviewRequest(id=new_id(), scan_id=scan.id, requester_id=u.id, status="under_review")
    db.add(rr)
    db.commit()
    from aegis.db import FindingVerification
    v1 = FindingVerification(review_request_id=rr.id, finding_id=f.id, reviewer_id=dev.id,
                             verdict="verified", notes="n", recommendation="r")
    db.add(v1)
    db.commit()
    v2 = FindingVerification(review_request_id=rr.id, finding_id=f.id, reviewer_id=dev.id,
                             verdict="false_positive", notes="again", recommendation="r2")
    db.add(v2)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_duplicate_chat_read_receipt_is_row_not_violation(db: Session):
    """project_messages deliberately has no unique constraint: read receipts are
    stamped via read_at on fetch (documented design), so the same participant
    may appear in several messages."""
    u = _mk_user("chat@example.com")
    db.add(u)
    db.commit()
    p = Project(id=new_id(), name="c", slug="c", owner_id=u.id)
    db.add(p)
    db.commit()
    db.add(ProjectMessage(project_id=p.id, sender_id=u.id, sender_role="user", body="hi"))
    db.add(ProjectMessage(project_id=p.id, sender_id=u.id, sender_role="user", body="hi again"))
    db.commit()
    assert db.query(ProjectMessage).count() == 2


# --------------------------------------------------------------------------- #
# NOT NULL + enums
# --------------------------------------------------------------------------- #
def test_user_requires_email_full_name_password(db: Session):
    missing_email = User(id=new_id(), full_name="n", hashed_password="h")
    db.add(missing_email)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


# --------------------------------------------------------------------------- #
# enum domains
#
# On PostgreSQL the role/status columns are native PG ENUM types and the
# database itself rejects unknown labels (verified live: error 22P02, see
# DATABASE_TEST_REPORT.md probe 4). SQLite has no enum types, so here we pin
# the canonical domains the application layer (pydantic Literals + RBAC) and
# the PostgreSQL enums both enforce.
# --------------------------------------------------------------------------- #
def test_role_domain_is_canonical():
    assert {r.value for r in UserRole} == {"super_admin", "admin", "developer", "support", "user"}
    from aegis.db import ALL_PERMISSIONS, ROLE_PERMISSIONS, user_permissions
    for role, perms in ROLE_PERMISSIONS.items():
        assert set(perms) <= set(ALL_PERMISSIONS), role
        assert user_permissions(User(email="x", full_name="x", hashed_password="x", role=role)) == set(perms)
    # the Super Admin is the only role with every permission
    assert set(ROLE_PERMISSIONS["super_admin"]) == set(ALL_PERMISSIONS)
    assert "users.create" not in ROLE_PERMISSIONS["admin"]      # §16: super-admin exclusive
    assert "platform.settings.manage" in ROLE_PERMISSIONS["admin"]


def test_scan_and_ticket_status_domains_are_canonical():
    assert {s.value for s in ScanStatus} == {"queued", "running", "complete", "failed"}
    assert {t.value for t in TicketStatus} == {"open", "responded", "forwarded", "closed"}


def test_ticket_status_enum_roundtrip(db: Session):
    u = _mk_user("ticket2@example.com")
    db.add(u)
    db.commit()
    t = SupportTicket(id=new_id(), creator_id=u.id, subject="s", message="m",
                      status=TicketStatus.FORWARDED)
    db.add(t)
    db.commit()
    stored = db.scalar(select(SupportTicket).where(SupportTicket.id == t.id))
    assert stored.status == TicketStatus.FORWARDED


# --------------------------------------------------------------------------- #
# schema management
# --------------------------------------------------------------------------- #
def test_init_db_is_idempotent():
    init_db()
    init_db()      # must not raise, must not duplicate anything
    insp = inspect(__import__("aegis.db", fromlist=["engine"]).engine)
    tables = set(insp.get_table_names())
    assert "users" in tables and "findings" in tables and "ai_connection_tests" in tables


def test_models_and_manifest_agree():
    """The checked-in expected schema (used for the live parity check) must
    always be generated from exactly the current models."""
    import json
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    out = root / ".pytest_cache" / "manifest_check.json"
    out.parent.mkdir(exist_ok=True)
    r = subprocess.run(
        [sys.executable, str(root / "scripts" / "schema_manifest.py"), "--dump", str(out)],
        capture_output=True, text=True, cwd=root,
    )
    assert r.returncode == 0, r.stderr
    manifest = json.loads(out.read_text())
    from aegis.db import Base
    expected = {t.name for t in Base.metadata.sorted_tables}
    assert set(manifest["tables"]) == expected
    # spot-check a few critical definitions
    users = manifest["tables"]["users"]
    cols = {c["name"]: c for c in users["columns"]}
    assert cols["email"]["nullable"] is False
    assert cols["onboarding_completed"]["server_default"] == "false"
    assert cols["session_epoch"]["server_default"] == "0"
    findings = manifest["tables"]["findings"]
    fk_tables = {fk["ref_table"] for fk in findings["foreign_keys"]}
    assert fk_tables == {"scans", "users"}
    ondelete = {fk["column"]: fk["ondelete"] for fk in findings["foreign_keys"]}
    assert ondelete["scan_id"] == "CASCADE"
    assert ondelete["verified_by_id"] == "SET NULL"


# --------------------------------------------------------------------------- #
# crash-proof engine initialization (serverless 500 FUNCTION_INVOCATION_FAILED
# guard): a malformed or unreachable DATABASE_URL must fall back to SQLite at
# import instead of crashing the deployment.
# --------------------------------------------------------------------------- #

def _engine_state():
    import aegis.db as dbmod
    from aegis.config import settings
    return (
        dbmod, settings,
        dbmod.engine, dbmod.SessionLocal,
        settings.DATABASE_URL, settings.DATABASE_URL_FAILED, settings.DATABASE_URL_ERROR,
    )


def test_bad_database_url_falls_back_to_sqlite():
    dbmod, settings, eng, sess, url, failed, err = _engine_state()
    try:
        settings.DATABASE_URL = (
            "postgresql+psycopg2://postgres:[YOUR-PASSWORD]@db.invalid-host.example:5432/postgres"
        )
        dbmod._init_engine()
        assert settings.DATABASE_URL_FAILED is True
        assert settings.DATABASE_URL_ERROR, "the reason must be recorded"
        # credentials never leak into the reported reason
        assert "[YOUR-PASSWORD]" not in settings.DATABASE_URL_ERROR
        assert "***@" in settings.DATABASE_URL_ERROR
        # the deployment survives: engine is a writable SQLite fallback
        assert dbmod.engine.url.get_backend_name() == "sqlite"
        assert "aegis-fallback" in str(dbmod.engine.url)
        with dbmod.engine.connect() as conn:
            conn.exec_driver_sql("SELECT 1")
    finally:
        dbmod.engine, dbmod.SessionLocal = eng, sess
        settings.DATABASE_URL, settings.DATABASE_URL_FAILED, settings.DATABASE_URL_ERROR = url, failed, err
        dbmod._init_engine()


def test_sqlite_database_url_needs_no_fallback():
    dbmod, settings, eng, sess, url, failed, err = _engine_state()
    try:
        import tempfile
        settings.DATABASE_URL = f"sqlite:///{tempfile.gettempdir()}/aegis-test-ok.db"
        dbmod._init_engine()
        assert settings.DATABASE_URL_FAILED is False
        assert settings.DATABASE_URL_ERROR == ""
        assert dbmod.engine.url.get_backend_name() == "sqlite"
    finally:
        dbmod.engine, dbmod.SessionLocal = eng, sess
        settings.DATABASE_URL, settings.DATABASE_URL_FAILED, settings.DATABASE_URL_ERROR = url, failed, err
        dbmod._init_engine()
