"""Automatic retention for completed playlist drops."""

from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from downloader.models import Job, TERMINAL_JOB_STATUSES
from downloader.services.files import safe_rmtree

logger = logging.getLogger(__name__)


def cleanup_retained_jobs() -> int:
    """Delete finished drops once they fall outside the retention policy."""
    now = timezone.now()
    jobs = Job.objects.filter(status__in=TERMINAL_JOB_STATUSES).order_by(
        "-created_at", "-finished_at"
    )

    deleted = 0
    index = 0
    retention_seconds = max(0, int(settings.JOB_RETENTION_SECONDS))
    cutoff = now - timedelta(seconds=retention_seconds)
    for job in jobs.iterator():
        terminal_at = job.finished_at or job.updated_at
        is_recent = index < settings.KEEP_RECENT_JOBS
        index += 1
        if is_recent and terminal_at >= cutoff:
            continue

        safe_rmtree(job.job_dir)
        job.delete()
        deleted += 1
        logger.info("Removed expired drop %s (%s)", job.id, job.playlist_name)

    return deleted
