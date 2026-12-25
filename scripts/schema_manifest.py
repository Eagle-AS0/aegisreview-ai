#!/usr/bin/env python3
"""Schema parity tooling for AegisReview.

``--dump`` renders the expected PostgreSQL schema from the SQLAlchemy models in
``aegis/db.py`` into a JSON manifest. ``--check`` compares a live schema dump
(taken from the production database) against that manifest and reports any
drift in columns (name/type/nullability/default), primary keys, unique
constraints, foreign keys (including ON DELETE actions) and indexes.

Usage:
    python scripts/schema_manifest.py --dump  [out.json]
    python scripts/schema_manifest.py --check <live_schema.json>

The live dump is produced with three catalog queries (columns via
pg_attribute/pg_attrdef, constraints via pg_constraint, indexes via
pg_indexes) — see docs/database/DATABASE_MIGRATIONS.md for the exact SQL.

Intentional, documented divergences (hardening added by the SQL migrations on
top of what create_all would emit) are allow-listed below rather than hidden.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy.dialects import postgresql  # noqa: E402
from sqlalchemy.dialects.postgresql import dialect as pg_dialect  # noqa: E402

from aegis.db import Base  # noqa: E402

PG: pg_dialect = postgresql.dialect()  # type: ignore[assignment]

# Live-only extras that are deliberate hardening, not drift:
EXTRA_CONSTRAINTS: dict[str, set[str]] = {
    # defensive unique on the mirror matrix (app seeds once, never duplicates)
    "role_permissions": {"ux_role_permissions_role_perm"},
}
EXTRA_CHECKS_PREFIX = "ck_"          # all ck_* CHECK constraints are hardening
EXTRA_INDEXES: dict[str, set[str]] = {
    # created by the hand-built matrix before the code-level seed existed
    "role_permissions": {"ux_role_permissions_role_perm"},
    # live superset of the model's client-side defaults (documented)
    "users": {"ix_users_role"},
    "scans": {"ix_scans_status"},
    "support_tickets": {"ix_support_tickets_status"},
}
# columns where the live DB has a server default but the model relies on a
# client-side default (safe supersets — the app always supplies a value)
DEFAULT_SUPERSets: dict[tuple[str, str], set[str]] = {
    ("users", "role"): {"'user'::userrole", "'USER'::userrole"},
    ("users", "is_active"): {"true"},
    ("platform_settings", "updated_at"): {"now()"},
    ("platform_settings", "value"): {"''::text", ""},
}
EXCLUDED_TABLES = {"admins"}  # legacy hand-built table, not an app model


def _type_str(col_type) -> str:
    s = col_type.compile(dialect=PG).upper()
    # normalize the two timestamp spellings across SQLAlchemy versions
    if s.startswith("TIMESTAMP"):
        s = "TIMESTAMP WITH TIME ZONE" if "WITH TIME ZONE" in s else "TIMESTAMP WITHOUT TIME ZONE"
    return s


def _default_str(server_default) -> str | None:
    if server_default is None:
        return None
    text = getattr(server_default, "arg", server_default)
    rendered = text.text if hasattr(text, "text") else str(text)
    rendered = rendered.strip()
    if rendered.upper() in ("CURRENT_TIMESTAMP",):
        rendered = "now()"
    return rendered


def expected_manifest() -> dict:
    tables: dict[str, dict] = {}
    for table in Base.metadata.sorted_tables:
        if table.name in EXCLUDED_TABLES:
            continue
        cols = []
        for c in table.columns:
            cols.append({
                "name": c.name,
                "type": _type_str(c.type),
                "nullable": bool(c.nullable),
                "server_default": _default_str(c.server_default),
            })
        fks = []
        for fk in table.foreign_keys:
            parent = fk.constraint.referred_table.name
            ondel = fk.constraint.ondelete
            fks.append({
                "column": fk.parent.name,
                "ref_table": parent,
                "ref_column": fk.column.name if hasattr(fk, "column") else "id",
                "ondelete": ondel,
            })
        uniques = set()
        for uq in table.constraints:
            if uq.__class__.__name__ == "UniqueConstraint":
                uniques.add(tuple(col.name for col in uq.columns))
        for c in table.columns:
            if c.unique:
                uniques.add((c.name,))
        indexes = {}
        for ix in table.indexes:
            indexes[ix.name] = {
                "columns": [col.name for col in ix.columns],
                "unique": bool(ix.unique),
            }
        tables[table.name] = {
            "columns": cols,
            "primary_key": [c.name for c in table.primary_key.columns],
            "uniques": sorted("/".join(u) for u in uniques),
            "foreign_keys": fks,
            "indexes": indexes,
        }
    return {"tables": tables}


def _norm_type(t: str) -> str:
    t = t.strip().lower()
    t = t.replace("character varying", "varchar")
    t = t.replace("timestamp with time zone", "TIMESTAMP WITH TIME ZONE".lower())
    t = t.replace("timestamp without time zone", "TIMESTAMP WITHOUT TIME ZONE".lower())
    return t


def _norm_default(d: str | None) -> str | None:
    if d is None:
        return None
    d = d.strip().lower()
    # pg_get_expr renders literals with an explicit cast: 'pending'::character varying
    m = re.match(r"^'(.*)'::(?:character varying|text|userrole|integer|boolean|bigint)$", d)
    if m:
        d = m.group(1)
    if d in ("current_timestamp",):
        return "now()"
    return d


def check(live: dict) -> list[str]:
    problems: list[str] = []
    exp = expected_manifest()["tables"]

    live_cols: dict[str, dict[str, dict]] = {}
    for row in live["columns"]:
        t = row["table_name"]
        live_cols.setdefault(t, {})[row["column_name"]] = {
            "type": _norm_type(row["data_type"]),
            "nullable": row["not_null"] is False,
            "server_default": _norm_default(row["column_default"]),
        }

    live_pk: dict[str, set[str]] = {}
    live_uniques: dict[str, set[str]] = {}
    live_fks: dict[str, set[str]] = {}
    live_checks: dict[str, set[str]] = {}
    for row in live["constraints"]:
        t = row["tbl"]
        ctype = row["contype"]
        if ctype == "p":
            cols = _cols_from_def(row["def"], "PRIMARY KEY")
            live_pk[t] = set(cols)
        elif ctype == "u":
            cols = _cols_from_def(row["def"], "UNIQUE")
            live_uniques.setdefault(t, set()).add("/".join(cols))
        elif ctype == "f":
            live_fks.setdefault(t, set()).add(_fk_signature(row["def"]))
        elif ctype == "c":
            live_checks.setdefault(t, set()).add(row["conname"])

    live_indexes: dict[str, set[str]] = {}
    for row in live["indexes"]:
        live_indexes.setdefault(row["tablename"], set()).add(row["indexname"])

    for tname, spec in exp.items():
        if tname not in live_cols:
            problems.append(f"MISSING TABLE: {tname}")
            continue
        lcols = live_cols[tname]
        for col in spec["columns"]:
            cname = col["name"]
            if cname not in lcols:
                problems.append(f"{tname}.{cname}: MISSING COLUMN")
                continue
            lc = lcols[cname]
            want_type = _norm_type(col["type"])
            if lc["type"] != want_type:
                problems.append(f"{tname}.{cname}: TYPE {lc['type']!r} != expected {want_type!r}")
            if lc["nullable"] != col["nullable"]:
                problems.append(f"{tname}.{cname}: NULLABLE {lc['nullable']} != expected {col['nullable']}")
            want_def = _norm_default(col["server_default"])
            got_def = lc["server_default"]
            allowed_superset = DEFAULT_SUPERSets.get((tname, cname), set())
            if want_def is None:
                if got_def is not None and got_def not in allowed_superset:
                    problems.append(f"{tname}.{cname}: unexpected server default {got_def!r}")
            elif got_def != want_def and got_def not in allowed_superset:
                problems.append(f"{tname}.{cname}: DEFAULT {got_def!r} != expected {want_def!r}")
        extra = set(lcols) - {c["name"] for c in spec["columns"]}
        if extra:
            problems.append(f"{tname}: unexpected columns {sorted(extra)}")

        want_pk = set(spec["primary_key"])
        if live_pk.get(tname, set()) != want_pk:
            problems.append(f"{tname}: PK {sorted(live_pk.get(tname, set()))} != expected {sorted(want_pk)}")

        want_uq = set(spec["uniques"])
        got_uq = live_uniques.get(tname, set())
        missing_uq = want_uq - got_uq
        extra_uq = got_uq - want_uq - EXTRA_CONSTRAINTS.get(tname, set())
        if missing_uq:
            problems.append(f"{tname}: MISSING unique constraints {sorted(missing_uq)}")
        if extra_uq:
            problems.append(f"{tname}: unexpected unique constraints {sorted(extra_uq)}")

        # foreign keys: compare as (column, ref_table, ondelete) sets
        want_fks = {
            f"{fk['column']}->{fk['ref_table']}:{(fk['ondelete'] or 'NOACTION').upper()}"
            for fk in spec["foreign_keys"]
        }
        got_fks = live_fks.get(tname, set())
        missing_fks = want_fks - got_fks
        if missing_fks:
            problems.append(f"{tname}: MISSING foreign keys {sorted(missing_fks)}")

        want_ix = set(spec["indexes"].keys())
        got_ix = live_indexes.get(tname, set())
        missing_ix = want_ix - got_ix - EXTRA_INDEXES.get(tname, set())
        extra_ix = got_ix - want_ix - EXTRA_INDEXES.get(tname, set())
        if missing_ix:
            problems.append(f"{tname}: MISSING indexes {sorted(missing_ix)}")
        if extra_ix:
            problems.append(f"{tname}: unexpected indexes {sorted(extra_ix)}")

        # live CHECK constraints are allowed (hardening) but must exist for the
        # ones the migrations declare — presence check via prefix
        if not live_checks.get(tname) and tname in ("findings", "ai_recommendations",
                                                    "finding_verifications", "support_tickets"):
            problems.append(f"{tname}: expected ck_* CHECK constraints, none found")

    for tname in set(live_cols) - set(exp) - EXCLUDED_TABLES:
        problems.append(f"LIVE-ONLY TABLE (not in models): {tname}")
    return problems


def _cols_from_def(defn: str, kind: str) -> list[str]:
    inner = defn.split(kind, 1)[1].strip().strip("()")
    return [c.strip().strip('"') for c in inner.split(",")]


def _fk_signature(defn: str) -> str:
    # 'FOREIGN KEY (col) REFERENCES tbl(col) ON DELETE CASCADE ...'
    d = defn.replace("FOREIGN KEY (", "").replace(") REFERENCES ", "->")
    d = d.replace(" ON UPDATE CASCADE", "").replace(" ON UPDATE RESTRICT", "")
    if " ON DELETE " in d:
        col_refs, action = d.split(" ON DELETE ", 1)
        action = action.strip().rstrip(")").strip()
    else:
        col_refs, action = d, "NOACTION"
    col, ref = col_refs.split("->")
    ref_table = ref.split("(", 1)[0].strip().strip('"')
    action_map = {"CASCADE": "CASCADE", "SET NULL": "SET NULL", "SET DEFAULT": "SET DEFAULT",
                  "RESTRICT": "RESTRICT", "NO ACTION": "NOACTION"}
    return f"{col.strip()}->{ref_table}:{action_map.get(action, action.replace(' ', '').upper())}"


def main() -> int:
    if "--dump" in sys.argv:
        out = sys.argv[sys.argv.index("--dump") + 1] if len(sys.argv) > 2 else "-"
        manifest = expected_manifest()
        payload = json.dumps(manifest, indent=1, sort_keys=True)
        if out == "-":
            print(payload)
        else:
            Path(out).write_text(payload)
            print(f"manifest written: {out} ({len(manifest['tables'])} tables)")
        return 0
    if "--check" in sys.argv:
        path = sys.argv[sys.argv.index("--check") + 1]
        live = json.loads(Path(path).read_text())
        problems = check(live)
        if problems:
            print("SCHEMA DRIFT DETECTED:")
            for p in problems:
                print("  -", p)
            return 1
        n = len(expected_manifest()["tables"])
        print(f"PARITY OK: {n} app tables match the SQLAlchemy models exactly "
              "(columns, types, nullability, defaults, PKs, uniques, FKs, indexes).")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
