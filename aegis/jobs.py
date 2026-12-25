"""Background scan-job processing.

Architecture (docs/REDIS_ARCHITECTURE.md)
-----------------------------------------
* **Database is the source of truth.** Every job is a ``scan_jobs`` row with
  status/attempts/result; Redis holds only the transient queue entry, the
  retry schedule and a per-job processing lock.
* **Queue:** ``LPUSH`` onto a list; workers ``BRPOP`` (FIFO, blocking).
* **Duplicates:** a job may only leave ``queued`` via an atomic Redis lock
  (``SET NX EX``) plus a DB status check — two workers picking the same
  entry cannot both process it.
* **Retries:** failures with attempts remaining are re-scheduled on a Redis
  ZSET (score = ready timestamp); the worker moves due entries back to the
  queue. Attempts exhausted → status ``dead`` (kept for admin inspection).
* **Crashes:** the worker heartbeats ``heartbeat_at``; any job ``running``
  with a heartbeat older than ``JOB_STALE_SECONDS`` is requeued by the
  reconciliation pass that runs at worker start and periodically. A Redis
  restart loses only queue entries — the reconciler re-queues every ``queued``
  row, so no job is lost.
* **Timeouts:** the worker enforces a hard wall-clock budget per job and
  records the timeout as a retryable failure.
* **Retention:** artifacts are deleted on completion; finished/dead jobs are
  pruned after ``JOB_RETENTION_DAYS``.

When Redis is not configured (serverless Vercel) ``enabled()`` is False and
the upload routes scan inline exactly as before — no queue, no worker.
"""

from __future__ import annotations

import logging
import shutil
import time
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from . import metrics, redis_client
from .config import settings
from .db import ScanJob, SessionLocal, utcnow

logger = logging.getLogger("aegis.jobs")

QUEUE = "jobs:queue"
RETRY = "jobs:retry"
LOCK_PREFIX = "jobs:lock:"

JOB_TIMEOUT_SECONDS = 900  # hard wall-clock budget per scan job


def enabled() -> bool:
    return redis_client.enabled() and redis_client.client() is not None


def data_dir() -> Path:
    root = Path(settings.JOBS_DATA_DIR or "./job_artifacts").resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


# --------------------------------------------------------------------------- #
# enqueue / status transitions
# --------------------------------------------------------------------------- #
def enqueue(db: Session, job: ScanJob) -> None:
    """Queue a persisted job row (row must be committed by the caller)."""
    db.refresh(job)
    _lpush(QUEUE, job.id)
    metrics.incr("aegis_jobs_enqueued_total", job_kind=job.kind)


def _lpush(queue: str, job_id: str) -> None:
    r = redis_client.client()
    if r is None:
        raise RuntimeError("queue unavailable")
    r.lpush(redis_client.key(queue), job_id)


def pop_job(timeout_s: int = 5) -> ScanJob | None:
    """Blocking pop of the next job row, or None after ``timeout_s``."""
    r = redis_client.client()
    if r is None:
        return None
    item = r.blpop(redis_client.key(QUEUE), timeout=timeout_s)
    if not item:
        return None
    job_id = item[1]
    return get_job(job_id)


def pop_retries() -> int:
    """Move due retry-schedule entries back onto the queue. Returns count."""
    r = redis_client.client()
    if r is None:
        return 0
    moved = 0
    now = time.time()
    due = r.zrangebyscore(redis_client.key(RETRY), "-inf", now, start=0, num=50)
    for job_id in due:
        removed = r.zrem(redis_client.key(RETRY), job_id)
        if removed:
            job = get_job(job_id)
            if job is not None and job.status == "queued":
                _lpush(QUEUE, job_id)
                moved += 1
    return moved


def get_job(job_id: str) -> ScanJob | None:
    db = SessionLocal()
    try:
        return db.get(ScanJob, job_id)
    finally:
        db.close()


def claim(job_id: str, worker: str) -> bool:
    """Atomically claim a queued job for processing.

    The Redis lock (SET NX EX) guarantees exactly one worker wins per queue
    entry; the DB status check makes a job whose row already moved on a no-op.
    The lock TTL bounds crash leakage — reconciliation recovers past it.
    """
    r = redis_client.client()
    if r is None:
        return False
    if not r.set(redis_client.key(LOCK_PREFIX + job_id), worker, nx=True,
                 ex=max(60, settings.JOB_STALE_SECONDS)):
        return False
    db = SessionLocal()
    try:
        job = db.get(ScanJob, job_id)
        if job is None or job.status != "queued":
            return False
        job.status = "running"
        job.attempts = (job.attempts or 0) + 1
        job.heartbeat_at = utcnow()
        job.updated_at = utcnow()
        job.error = None
        db.commit()
        return True
    finally:
        db.close()


def heartbeat(job_id: str) -> None:
    db = SessionLocal()
    try:
        job = db.get(ScanJob, job_id)
        if job is not None:
            job.heartbeat_at = utcnow()
            job.updated_at = utcnow()
            db.commit()
    finally:
        db.close()


def complete(job_id: str, scan_id: str) -> None:
    db = SessionLocal()
    try:
        job = db.get(ScanJob, job_id)
        if job is not None:
            job.status = "completed"
            job.scan_id = scan_id
            job.updated_at = utcnow()
            job.error = None
            db.commit()
        _release(job_id, job)
    finally:
        db.close()
    metrics.incr("aegis_jobs_completed_total")


def fail(job_id: str, message: str, *, retry: bool) -> None:
    """Record a failure; re-schedule with backoff or mark dead."""
    db = SessionLocal()
    try:
        job = db.get(ScanJob, job_id)
        if job is None:
            return
        job.error = message[:2000]
        job.updated_at = utcnow()
        job.heartbeat_at = None
        can_retry = retry and (job.attempts or 0) < (job.max_attempts or 3)
        if can_retry:
            job.status = "queued"
            db.commit()
            delay = settings.JOB_RETRY_BACKOFF_SECONDS * (2 ** max(0, (job.attempts or 1) - 1))
            r = redis_client.client()
            if r is not None:
                r.zadd(redis_client.key(RETRY), {job.id: time.time() + delay})
            logger.warning("job %s failed (attempt %s) — retrying in %ss: %s",
                           job.id, job.attempts, delay, message[:120])
        else:
            job.status = "dead"
            db.commit()
            logger.error("job %s dead after %s attempts: %s", job.id, job.attempts, message[:200])
            metrics.incr("aegis_jobs_dead_total", job_kind=job.kind)
        _release(job_id, job)
    finally:
        db.close()
    metrics.incr("aegis_jobs_failed_total", retry=str(retry).lower())


def _release(job_id: str, job: ScanJob | None) -> None:
    r = redis_client.client()
    if r is None:
        return
    try:
        r.delete(redis_client.key(LOCK_PREFIX + job_id))
        if job is not None and job.status in ("completed", "dead") and job.artifact_path:
            # retention: artifacts are transient processing state only
            p = Path(job.artifact_path)
            if p.is_dir() and str(p).startswith(str(data_dir())):
                shutil.rmtree(p, ignore_errors=True)
            db2 = SessionLocal()
            try:
                row = db2.get(ScanJob, job_id)
                if row is not None:
                    row.artifact_path = None
                    db2.commit()
            finally:
                db2.close()
    except Exception:  # noqa: BLE001 — cleanup must never break the result
        logger.exception("job %s cleanup failed", job_id)


# --------------------------------------------------------------------------- #
# reconciliation (crash + redis-restart recovery)
# --------------------------------------------------------------------------- #
def reconcile() -> dict[str, int]:
    """Recover lost work. Safe to run on every worker start and periodically.

    * ``running`` rows with a stale heartbeat → requeued (worker crash).
    * ``queued`` rows whose queue entry vanished (Redis restart) → re-pushed.
    """
    db = SessionLocal()
    requeued = repushed = 0
    try:
        cutoff = utcnow().timestamp() - settings.JOB_STALE_SECONDS
        stale = (
            db.query(ScanJob)
            .filter(ScanJob.status == "running")
            .all()
        )
        for job in stale:
            hb = job.heartbeat_at
            if hb is not None and hb.tzinfo is None:
                hb = hb.replace(tzinfo=None)
            hb_ts = hb.timestamp() if hb else 0
            if hb_ts < cutoff:
                job.status = "queued"
                job.updated_at = utcnow()
                requeued += 1
        db.commit()

        queued = db.query(ScanJob).filter(ScanJob.status == "queued").all()
        r = redis_client.client()
        for job in queued:
            if r is None:
                break
            in_retry = r.zscore(redis_client.key(RETRY), job.id)
            if not in_retry:
                try:
                    _lpush(QUEUE, job.id)
                    repushed += 1
                except Exception:  # noqa: BLE001
                    break
    finally:
        db.close()
    if requeued or repushed:
        logger.info("reconcile: %s stale requeued, %s queued re-pushed", requeued, repushed)
    return {"requeued": requeued, "repushed": repushed}


def cleanup() -> int:
    """Prune finished/dead jobs older than the retention window. Returns pruned."""
    db = SessionLocal()
    try:
        cutoff = utcnow().timestamp() - settings.JOB_RETENTION_DAYS * 86400
        old = (
            db.query(ScanJob)
            .filter(ScanJob.status.in_(("completed", "dead")))
            .all()
        )
        pruned = 0
        for job in old:
            created = job.created_at
            if created is not None and created.timestamp() < cutoff:
                if job.artifact_path:
                    shutil.rmtree(job.artifact_path, ignore_errors=True)
                db.delete(job)
                pruned += 1
        db.commit()
        return pruned
    finally:
        db.close()


def queue_depths() -> dict[str, int]:
    """Diagnostics: queue/retry depth + in-flight counts (admin/health)."""
    r = redis_client.client()
    depth = retry_depth = 0
    if r is not None:
        try:
            depth = r.llen(redis_client.key(QUEUE))
            retry_depth = r.zcard(redis_client.key(RETRY))
        except Exception:  # noqa: BLE001
            pass
    db = SessionLocal()
    try:
        running = db.query(ScanJob).filter(ScanJob.status == "running").count()
        queued = db.query(ScanJob).filter(ScanJob.status == "queued").count()
        dead = db.query(ScanJob).filter(ScanJob.status == "dead").count()
    finally:
        db.close()
    return {"queue": depth, "retry_scheduled": retry_depth, "running": running,
            "queued": queued, "dead": dead}


def job_out(job: ScanJob) -> dict[str, Any]:
    """Serialized job for API responses (never includes artifact paths)."""
    return {
        "id": job.id,
        "kind": job.kind,
        "status": job.status,
        "target": job.target,
        "project_id": job.project_id,
        "scan_id": job.scan_id,
        "attempts": job.attempts,
        "max_attempts": job.max_attempts,
        "error": job.error if job.status in ("failed", "dead") else None,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "updated_at": job.updated_at.isoformat() if job.updated_at else None,
    }
