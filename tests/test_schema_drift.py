"""Schema-drift regression tests for db._reconcile_columns.

Production incident (2026-12-26): a database provisioned by an earlier
version lacked findings.verification_state — create_all never alters an
existing table, so every scan insert failed with UndefinedColumn. These
tests pin the additive reconciler: missing model columns are added, scalar
defaults are backfilled, nothing else changes, and a second run is a no-op.
"""

import sqlalchemy as sa

import aegis.db as db


def _temp_engine(tmp_path):
    return sa.create_engine(f"sqlite:///{tmp_path}/drift.db")


def _legacy_findings_table(conn):
    # a table as an older app version would have created it: no
    # verification_state / verified_by_name / verified_at / review_notes
    conn.exec_driver_sql(
        'CREATE TABLE findings ('
        'id VARCHAR(32) PRIMARY KEY, '
        'scan_id VARCHAR(32), '
        'rule_id VARCHAR(32), '
        'title VARCHAR(255), '
        'severity VARCHAR(16), '
        'message TEXT)'
    )
    conn.exec_driver_sql(
        "INSERT INTO findings (id, scan_id, rule_id, title, severity, message) "
        "VALUES ('f1', 's1', 'R1', 't', 'high', 'm')"
    )


def test_reconcile_adds_missing_columns_and_backfills(tmp_path):
    eng = _temp_engine(tmp_path)
    with eng.begin() as conn:
        _legacy_findings_table(conn)

    applied = db._reconcile_columns(eng)
    assert "findings.verification_state" in applied

    insp = sa.inspect(eng)
    have = {c["name"] for c in insp.get_columns("findings")}
    model_cols = {c.name for c in db.Base.metadata.tables["findings"].columns}
    assert have == model_cols  # nothing missing, nothing extra invented

    # plain-scalar Python defaults were backfilled onto the legacy row
    with eng.connect() as conn:
        row = conn.execute(sa.text(
            "SELECT verification_state, status, tags_json "
            "FROM findings WHERE id = 'f1'")).one()
    assert row.verification_state == "automated"
    assert row.status == "open"
    assert row.tags_json == "[]"


def test_reconcile_is_idempotent(tmp_path):
    eng = _temp_engine(tmp_path)
    db.Base.metadata.create_all(bind=eng)
    first = db._reconcile_columns(eng)
    assert first == []  # fresh create_all already matches the models
    # ...and running it against the drifted table twice applies nothing more
    eng2 = sa.create_engine(f"sqlite:///{tmp_path}/drift2.db")
    with eng2.begin() as conn:
        _legacy_findings_table(conn)
    db._reconcile_columns(eng2)
    second = db._reconcile_columns(eng2)
    assert second == []


def test_reconcile_leaves_existing_tables_untouched_except_missing_columns(tmp_path):
    eng = _temp_engine(tmp_path)
    with eng.begin() as conn:
        _legacy_findings_table(conn)
        conn.exec_driver_sql(
            "INSERT INTO findings (id, scan_id, rule_id, title, severity, message) "
            "VALUES ('f2', 's1', 'R2', 't2', 'low', 'm2')"
        )
    db._reconcile_columns(eng)
    with eng.connect() as conn:
        n = conn.execute(sa.text("SELECT COUNT(*) FROM findings")).scalar()
    assert n == 2  # data preserved through the additive migration
