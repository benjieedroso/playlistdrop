"""Thread-based job runner with cancellation and restart reconciliation."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

from django.conf import settings
from django.db import close_old_connections, transaction
from django.db.models import Count, Q
from django.utils import timezone

from downloader.models import (
    ACTIVE_JOB_STATUSES,
    ACTIVE_TRACK_STATUSES,
    Job,
    JobStatus,
    Track,
    TrackStatus,
)
from downloader.services.pipeline import mark_job_crashed, process_job
from downloader.services.retention import cleanup_retained_jobs

logger = logging.getLogger(__name__)

INTERRUPTED_TRACK_MESSAGE = (
    "The server restarted before this track finished. Retry to continue."
)
INTERRUPTED_JOB_MESSAGE = (
    "This job was interrupted when the server restarted. Retry the unfinished tracks to continue."
)


class JobRunner:
    """Runs jobs on a small thread pool, since this is a single-process app."""

    def __init__(self, max_jobs: int = 2) -> None:
        self.run_id = uuid.uuid4().hex
        self._executor = ThreadPoolExecutor(
            max_workers=max(1, max_jobs), thread_name_prefix="playlistdrop-job"
        )
        self._events: dict[str, threading.Event] = {}
        self._lock = threading.Lock()
        self._cleanup_stop = threading.Event()
        self._cleanup_thread: threading.Thread | None = None

    def start_retention_cleanup(self) -> None:
        """Start one lightweight cleanup loop for the process-wide runner."""
        if self._cleanup_thread is not None or settings.TESTING:
            return
        self._cleanup_thread = threading.Thread(
            target=self._retention_cleanup_loop,
            name="playlistdrop-retention",
            daemon=True,
        )
        self._cleanup_thread.start()

    def _retention_cleanup_loop(self) -> None:
        interval = max(5, int(settings.JOB_CLEANUP_INTERVAL_SECONDS))
        while not self._cleanup_stop.is_set():
            close_old_connections()
            try:
                cleanup_retained_jobs()
            except Exception:  # noqa: BLE001
                logger.exception("Automatic drop cleanup failed")
            finally:
                close_old_connections()
            self._cleanup_stop.wait(interval)

    # -- submission / cancellation ------------------------------------------------

    def submit(self, job_id, wait_seconds: float = 0.0) -> bool:
        """Queue a job. Optionally wait briefly for a just-finished worker to exit."""
        key = str(job_id)
        deadline = time.monotonic() + max(0.0, wait_seconds)
        while True:
            with self._lock:
                if key not in self._events:
                    event = threading.Event()
                    self._events[key] = event
                    break
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.05)
        try:
            self._executor.submit(self._run_job, key, event)
        except RuntimeError:
            with self._lock:
                self._events.pop(key, None)
            raise
        return True

    def cancel(self, job_id) -> bool:
        key = str(job_id)
        with self._lock:
            event = self._events.get(key)
        if event is None:
            return False
        event.set()
        return True

    def is_active(self, job_id) -> bool:
        with self._lock:
            return str(job_id) in self._events

    def _run_job(self, key: str, event: threading.Event) -> None:
        job_id = UUID(key)
        close_old_connections()
        try:
            process_job(job_id, event)
        except Exception:  # noqa: BLE001 - last line of defence for worker threads
            logger.exception("Job %s crashed unexpectedly", job_id)
            try:
                mark_job_crashed(
                    job_id,
                    "The download job stopped unexpectedly. Retry the unfinished tracks.",
                )
            except Exception:  # noqa: BLE001
                logger.exception("Could not mark crashed job %s as failed", job_id)
        finally:
            with self._lock:
                self._events.pop(key, None)
            close_old_connections()

    def cancel_orphan(self, job_id) -> None:
        """Cancel an active job that has no worker in this process."""
        now = timezone.now()
        with transaction.atomic():
            Track.objects.filter(
                job_id=job_id,
                status__in=[TrackStatus.QUEUED, *ACTIVE_TRACK_STATUSES],
            ).update(
                status=TrackStatus.CANCELLED,
                stage="Stopped",
                progress=0.0,
                updated_at=now,
            )
            counts = Track.objects.filter(job_id=job_id).aggregate(
                completed=Count("id", filter=Q(status=TrackStatus.COMPLETED)),
                failed=Count("id", filter=Q(status=TrackStatus.FAILED)),
            )
            completed = int(counts["completed"] or 0)
            failed = int(counts["failed"] or 0)
            job_row = Job.objects.filter(pk=job_id).values("total_tracks").first()
            if job_row is None:
                return
            total = int(job_row["total_tracks"] or 0)
            status = (
                JobStatus.COMPLETED
                if total > 0 and completed >= total
                else JobStatus.CANCELLED
            )
            Job.objects.filter(pk=job_id).update(
                status=status,
                completed_tracks=completed,
                failed_tracks=failed,
                cancel_requested=True,
                error="",
                finished_at=now,
                updated_at=now,
            )

    # -- stale/in-flight reconciliation ------------------------------------------

    def reconcile_job(self, job: Job) -> Job:
        """Repair jobs left behind by a restart and submit orphaned queued jobs."""
        job.refresh_from_db()
        if job.status not in ACTIVE_JOB_STATUSES:
            return job

        if job.run_id != self.run_id:
            self._mark_interrupted(job)
            return job

        if not self.is_active(job.id):
            if job.status == JobStatus.QUEUED:
                try:
                    self.submit(job.id)
                except RuntimeError:
                    logger.exception("Could not resubmit orphaned job %s", job.id)
                    self._mark_interrupted(job)
            elif job.status == JobStatus.PROCESSING:
                # Refresh once more: the worker may have finished between our
                # first read and the active check.
                job.refresh_from_db()
                if job.status in ACTIVE_JOB_STATUSES and not self.is_active(job.id):
                    logger.warning("Recovering orphaned processing job %s", job.id)
                    self._mark_interrupted(job)
        return job

    def _mark_interrupted(self, job: Job) -> None:
        now = timezone.now()
        with transaction.atomic():
            Track.objects.filter(
                job_id=job.id,
                status__in=[TrackStatus.QUEUED, *ACTIVE_TRACK_STATUSES],
            ).update(
                status=TrackStatus.FAILED,
                stage="Interrupted",
                progress=0.0,
                error=INTERRUPTED_TRACK_MESSAGE,
                updated_at=now,
            )
            counts = Track.objects.filter(job_id=job.id).aggregate(
                completed=Count("id", filter=Q(status=TrackStatus.COMPLETED)),
                failed=Count("id", filter=Q(status=TrackStatus.FAILED)),
            )
            completed = int(counts["completed"] or 0)
            failed = int(counts["failed"] or 0)
            if job.total_tracks > 0 and completed >= job.total_tracks:
                status = JobStatus.COMPLETED
                error = ""
            elif completed > 0:
                status = JobStatus.PARTIAL
                error = INTERRUPTED_JOB_MESSAGE
            else:
                status = JobStatus.FAILED
                error = INTERRUPTED_JOB_MESSAGE
            Job.objects.filter(pk=job.id).update(
                status=status,
                completed_tracks=completed,
                failed_tracks=failed,
                error=error,
                finished_at=now,
                updated_at=now,
            )
        job.refresh_from_db()


_RUNNER: JobRunner | None = None
_RUNNER_LOCK = threading.Lock()


def get_runner() -> JobRunner:
    """Lazily create the process-wide runner (after Django settings load)."""
    global _RUNNER
    if _RUNNER is None:
        with _RUNNER_LOCK:
            if _RUNNER is None:
                _RUNNER = JobRunner(settings.MAX_ACTIVE_JOBS)
                _RUNNER.start_retention_cleanup()
    return _RUNNER
