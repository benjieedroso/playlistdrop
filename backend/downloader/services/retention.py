"""Automatic retention for completed playlist drops."""

from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from downloader.models import Job, Subscription, TERMINAL_JOB_STATUSES
from downloader.services.files import safe_rmtree

logger = logging.getLogger(__name__)


def cleanup_retained_jobs() -> int:
    """Delete finished drops based on the owner's plan retention policy."""
    now = timezone.now()
    pro_user_ids = set(
        Subscription.objects.filter(status__in=["active", "trialing"])
        .filter(Q(current_period_end__isnull=True) | Q(current_period_end__gt=now))
        .values_list("user_id", flat=True)
    )
    jobs = Job.objects.filter(status__in=TERMINAL_JOB_STATUSES).order_by(
        "-created_at", "-finished_at"
    )

    deleted = 0
    positions: dict[int | None, int] = {}
    for job in jobs.iterator():
        is_pro = job.owner_id in pro_user_ids
        keep_recent = (
            settings.PRO_KEEP_RECENT_JOBS if is_pro else settings.FREE_KEEP_RECENT_JOBS
        )
        retention_seconds = (
            settings.PRO_JOB_RETENTION_SECONDS
            if is_pro
            else settings.FREE_JOB_RETENTION_SECONDS
        )
        cutoff = now - timedelta(seconds=max(0, int(retention_seconds)))
        index = positions.get(job.owner_id, 0)
        positions[job.owner_id] = index + 1
        terminal_at = job.finished_at or job.updated_at
        if index < keep_recent and terminal_at >= cutoff:
            continue

        safe_rmtree(job.job_dir)
        job.delete()
        deleted += 1
        logger.info("Removed expired drop %s (%s)", job.id, job.playlist_name)

    return deleted
