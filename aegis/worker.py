"""Background scan worker — ``python -m aegis.worker``.

A single-purpose worker process: reconcile lost work, move due retries back
onto the queue, then pop jobs and process them in a loop. Multiple workers
are safe (per-job Redis lock + DB status check make claims atomic); SIGTERM
drains gracefully between jobs.

Runs on self-hosted infrastructure (Docker Compose, Kubernetes) — the Vercel
serverless deployment does not run workers; it scans inline when Redis is
not configured.
"""

from __future__ import annotations

import json
import logging
import os
import signal
import sys
import time
from pathlib import Path

from . import jobs, metrics, redis_client
from .config import settings
from .db import SessionLocal, User
from .engine.analyzer import scan_path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(name)s %(levelname)s %(message)s",
)
logger = logging.getLogger("aegis.worker")

_running = True


def _stop(signum, _frame):
    global _running
    logger.info("signal %s — draining after current job", signum)
    _running = False


signal.signal(signal.SIGTERM, _stop)
signal.signal(signal.SIGINT, _stop)


def process_job(job) -> None:
    """Execute one claimed job: scan the artifact, persist, complete."""
    db = SessionLocal()
    try:
        started = time.time()
        artifact = Path(job.artifact_path or "")
        if not artifact.is_dir():
            jobs.fail(job.id, "scan artifact is missing (expired or cleaned up)", retry=False)
            return
        opts = json.loads(job.payload or "{}")
        result = scan_path(
            artifact,
            include_tests=bool(opts.get("include_tests", False)),
            include_docs=False,
        )
        owner = db.get(User, job.owner_id)
        if owner is None:
            jobs.fail(job.id, "owner no longer exists", retry=False)
            return

        # persist in a fresh session to keep the job session short
        from .api.app import persist_scan  # local import: app is heavy

        db2 = SessionLocal()
        try:
            scan = persist_scan(
                db2, result,
                target=job.target or artifact.name,
                kind="zip" if job.kind == "upload_zip" else job.kind,
                owner=owner, project_id=job.project_id,
            )
            db2.commit()
            scan_id = scan.id
        finally:
            db2.close()

        jobs.complete(job.id, scan_id)
        metrics.observe_latency("aegis_job_duration_seconds", time.time() - started,
                                job_kind=job.kind)
        logger.info("job %s → scan %s in %.1fs", job.id, scan_id, time.time() - started)
    except Exception as exc:  # noqa: BLE001 — a failed job is data, not a crash
        logger.exception("job %s failed", job.id)
        jobs.fail(job.id, f"{exc.__class__.__name__}: {exc}", retry=True)
    finally:
        db.close()


def main() -> int:
    logger.info("worker starting (redis=%s, stale=%ss, max_attempts=%s)",
                "yes" if redis_client.enabled() else "no",
                settings.JOB_STALE_SECONDS, settings.JOB_MAX_ATTEMPTS)
    if redis_client.client() is None:
        logger.error("Redis is not available — the worker cannot run without it. "
                     "Set REDIS_URL and ensure Redis is reachable.")
        return 1

    jobs.reconcile()
    jobs.cleanup()
    last_housekeeping = 0.0

    while _running:
        try:
            now = time.time()
            if now - last_housekeeping > 60:
                jobs.pop_retries()
                jobs.reconcile()
                jobs.cleanup()
                last_housekeeping = now

            job = jobs.pop_job(timeout_s=5)
            if job is None:
                continue
            worker_id = f"worker-{os.getpid()}"
            if not jobs.claim(job.id, worker_id):
                continue  # another worker won it, or the job moved on
            process_job(job)
        except KeyboardInterrupt:
            break
        except Exception:  # noqa: BLE001 — keep the loop alive
            logger.exception("worker loop error")
            time.sleep(2)

    logger.info("worker stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
