from __future__ import annotations

import uuid
from pathlib import Path

from django.conf import settings
from django.utils import timezone
from django.db import models


class JobStatus(models.TextChoices):
    QUEUED = "queued", "Queued"
    PROCESSING = "processing", "Processing"
    COMPLETED = "completed", "Completed"
    PARTIAL = "partial", "Partially completed"
    FAILED = "failed", "Failed"
    CANCELLED = "cancelled", "Cancelled"


ACTIVE_JOB_STATUSES = {
    JobStatus.QUEUED,
    JobStatus.PROCESSING,
}
TERMINAL_JOB_STATUSES = {
    JobStatus.COMPLETED,
    JobStatus.PARTIAL,
    JobStatus.FAILED,
    JobStatus.CANCELLED,
}


class TrackStatus(models.TextChoices):
    QUEUED = "queued", "Waiting"
    SEARCHING = "searching", "Finding match"
    DOWNLOADING = "downloading", "Downloading"
    CONVERTING = "converting", "Converting"
    COMPLETED = "completed", "Ready"
    FAILED = "failed", "Failed"
    CANCELLED = "cancelled", "Stopped"


ACTIVE_TRACK_STATUSES = {
    TrackStatus.SEARCHING,
    TrackStatus.DOWNLOADING,
    TrackStatus.CONVERTING,
}
RETRYABLE_TRACK_STATUSES = {
    TrackStatus.QUEUED,
    TrackStatus.FAILED,
    TrackStatus.CANCELLED,
}


class Job(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="playlist_jobs",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
    )
    playlist_url = models.URLField(max_length=1000)
    playlist_id = models.CharField(max_length=64, blank=True, db_index=True)
    playlist_name = models.CharField(max_length=300)
    playlist_owner = models.CharField(max_length=300, blank=True)
    cover_url = models.URLField(max_length=1000, blank=True)

    # "spotify_api" when optional credentials were used, otherwise "embed".
    source = models.CharField(max_length=20, blank=True)

    status = models.CharField(
        max_length=20, choices=JobStatus.choices, default=JobStatus.QUEUED, db_index=True
    )
    error = models.TextField(blank=True)
    cancel_requested = models.BooleanField(default=False)

    # Identifies the server process that owns this job. If the process restarts,
    # in-flight jobs are detected as stale when they are next read.
    run_id = models.CharField(max_length=64, blank=True)

    total_tracks = models.PositiveIntegerField(default=0)
    completed_tracks = models.PositiveIntegerField(default=0)
    failed_tracks = models.PositiveIntegerField(default=0)
    total_duration_ms = models.PositiveBigIntegerField(default=0)
    mp3_bitrate_mode = models.CharField(max_length=10, default="vbr")
    mp3_vbr_quality = models.PositiveSmallIntegerField(default=2)
    mp3_cbr_bitrate = models.CharField(max_length=10, default="320k")

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.playlist_name} ({self.id})"

    @property
    def job_dir(self) -> Path:
        return Path(settings.MEDIA_ROOT) / "jobs" / str(self.id)

    @property
    def tracks_dir(self) -> Path:
        return self.job_dir / "tracks"

    @property
    def cover_path(self) -> Path:
        return self.job_dir / "cover.jpg"

    def track_file_path(self, filename: str) -> Path:
        """Resolve a stored basename inside this job's tracks directory."""
        safe_name = Path(filename).name
        return self.tracks_dir / safe_name


class Track(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    job = models.ForeignKey(Job, related_name="tracks", on_delete=models.CASCADE)
    position = models.PositiveIntegerField()
    spotify_id = models.CharField(max_length=64, blank=True)
    title = models.CharField(max_length=500)
    artists = models.JSONField(default=list)
    album = models.CharField(max_length=300, blank=True)
    duration_ms = models.PositiveIntegerField(default=0)
    is_explicit = models.BooleanField(default=False)
    cover_url = models.URLField(max_length=1000, blank=True)

    status = models.CharField(
        max_length=20, choices=TrackStatus.choices, default=TrackStatus.QUEUED
    )
    stage = models.CharField(max_length=160, blank=True)
    progress = models.FloatField(default=0.0)
    error = models.TextField(blank=True)

    youtube_id = models.CharField(max_length=32, blank=True)
    youtube_title = models.CharField(max_length=500, blank=True)
    youtube_url = models.URLField(max_length=500, blank=True)

    filename = models.CharField(max_length=255, blank=True)
    file_size = models.PositiveBigIntegerField(default=0)
    attempts = models.PositiveIntegerField(default=0)

    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(
                fields=["job", "position"], name="unique_track_position_per_job"
            )
        ]
        indexes = [
            models.Index(fields=["job", "status"], name="track_job_status_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.position}. {self.artist_line} - {self.title}"

    @property
    def artist_line(self) -> str:
        artists = [str(a).strip() for a in (self.artists or []) if str(a).strip()]
        return ", ".join(artists) if artists else "Unknown artist"

    @property
    def file_path(self) -> Path:
        return self.job.track_file_path(self.filename)


class Subscription(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        related_name="subscription",
        on_delete=models.CASCADE,
    )
    provider = models.CharField(max_length=32, default="paddle")
    provider_customer_id = models.CharField(max_length=128, blank=True)
    provider_subscription_id = models.CharField(max_length=128, unique=True)
    provider_price_id = models.CharField(max_length=128, blank=True)
    plan_code = models.CharField(max_length=16, default="starter")
    status = models.CharField(max_length=32, default="inactive", db_index=True)
    cancel_url = models.URLField(max_length=1000, blank=True)
    current_period_end = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def is_pro(self) -> bool:
        return self.status in {"active", "trialing"} and (
            self.current_period_end is None or self.current_period_end > timezone.now()
        )

    @property
    def max_tracks(self) -> int:
        plan_limits = {
            "starter": settings.STARTER_MAX_PLAYLIST_TRACKS,
            "pro": settings.PRO_MAX_PLAYLIST_TRACKS,
            "advanced": min(settings.ADVANCED_MAX_PLAYLIST_TRACKS, settings.MAX_PLAYLIST_TRACKS),
        }
        plan_limit = plan_limits.get(self.plan_code, plan_limits["starter"])
        return min(plan_limit, settings.MAX_PLAYLIST_TRACKS)
