"""Idempotency-Key replay protection for expensive create operations.

A retried POST (double-click, flaky network, gateway retry) must not create
a duplicate scan or job. Clients may send an ``Idempotency-Key`` header on
the supported endpoints; the first successful create records
``(user_id, kind, key) → object_id`` and any replay returns the ORIGINAL
object (response carries ``Idempotency-Replayed: true``).

Design notes
------------
* Keys are scoped per user and per operation kind — cross-user replay is
  impossible by construction and one user may reuse the same key across
  different operations.
* The lookup-then-insert race is resolved by the database unique constraint
  (``uq_idem_user_kind_key``): concurrent replays may both attempt the work,
  but only one row wins; the loser returns the winner's object.
* Records are pruned opportunistically (IDEMPOTENCY_TTL_DAYS) so the table
  stays small. No request payload is stored — only the created object id.
"""

from __future__ import annotations

import datetime as _dt

from sqlalchemy.orm import Session

from .db import IdempotencyRecord, utcnow

IDEMPOTENCY_TTL_DAYS = 30
MAX_KEY_LEN = 128


def find_replay(db: Session, user_id: str, kind: str, key: str) -> IdempotencyRecord | None:
    """Return the previous record for this (user, kind, key), pruning stale ones."""
    if not key:
        return None
    key = key[:MAX_KEY_LEN]
    cutoff = utcnow() - _dt.timedelta(days=IDEMPOTENCY_TTL_DAYS)
    db.query(IdempotencyRecord).filter(
        IdempotencyRecord.created_at < cutoff).delete()
    return (
        db.query(IdempotencyRecord)
        .filter(
            IdempotencyRecord.user_id == user_id,
            IdempotencyRecord.kind == kind,
            IdempotencyRecord.idem_key == key,
        )
        .one_or_none()
    )


def record(db: Session, user_id: str, kind: str, key: str, object_id: str) -> None:
    """Persist the mapping after a successful create (key truncated, capped)."""
    if not key:
        return
    db.add(IdempotencyRecord(
        user_id=user_id, kind=kind, idem_key=key[:MAX_KEY_LEN], object_id=object_id,
    ))
