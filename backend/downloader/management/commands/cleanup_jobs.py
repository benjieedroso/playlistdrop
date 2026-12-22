from __future__ import annotations

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from downloader.models import Job, JobStatus
from downloader.services.files import safe_rmtree


class Command(BaseCommand):
    help = "Delete finished jobs and their MP3 files older than N days."

    def add_arguments(self, parser):
        parser.add_argument(
            "--days",
            type=int,
            default=7,
            help="Only delete jobs finished more than this many days ago (default: 7).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="List what would be deleted without deleting anything.",
        )

    def handle(self, *args, **options):
        days = max(0, int(options["days"]))
        dry_run = bool(options["dry_run"])
        cutoff = timezone.now() - timedelta(days=days)
        jobs = Job.objects.filter(
            status__in=[
                JobStatus.COMPLETED,
                JobStatus.PARTIAL,
                JobStatus.FAILED,
                JobStatus.CANCELLED,
            ]
        ).filter(finished_at__lt=cutoff)

        count = jobs.count()
        if dry_run:
            for job in jobs:
                self.stdout.write(f"Would delete {job.id} — {job.playlist_name}")
            self.stdout.write(self.style.SUCCESS(f"{count} job(s) would be deleted."))
            return

        for job in jobs:
            safe_rmtree(job.job_dir)
            job.delete()
        self.stdout.write(self.style.SUCCESS(f"Deleted {count} job(s) finished before {cutoff:%Y-%m-%d %H:%M} UTC."))
