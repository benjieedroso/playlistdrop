"""DRF API views for PlaylistDrop."""

from __future__ import annotations

import logging
import zipfile
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q
from django.http import FileResponse, JsonResponse, StreamingHttpResponse
from django.utils import timezone
from django.utils.http import content_disposition_header
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from zipstream import ZipStream

from downloader.exceptions import ApiError, PlaylistError
from downloader.models import (
    ACTIVE_JOB_STATUSES,
    RETRYABLE_TRACK_STATUSES,
    Job,
    JobStatus,
    Track,
    TrackStatus,
)
from downloader.serializers import JobDetailSerializer, JobListSerializer
from downloader.services.files import build_zip_filename, get_ffmpeg_exe, safe_rmtree
from downloader.services.pipeline import mark_job_crashed
from downloader.services.runner import get_runner
from downloader.services.spotify import extract_playlist_id, get_playlist

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _playlist_id_from_request(request) -> str:
    if not isinstance(request.data, dict):
        raise ApiError(
            "Send a JSON body with a 'url' field.", code="invalid_request", status_code=400
        )
    raw_url = request.data.get("url")
    try:
        return extract_playlist_id(raw_url if isinstance(raw_url, str) else None)
    except PlaylistError as exc:
        raise ApiError(exc.message, code=exc.code, status_code=exc.status_code) from exc


def _load_playlist(playlist_id: str) -> dict:
    try:
        return get_playlist(playlist_id)
    except PlaylistError as exc:
        raise ApiError(exc.message, code=exc.code, status_code=exc.status_code) from exc


def _job_not_found() -> ApiError:
    return ApiError(
        "We couldn't find that job. It may have been deleted from your library.",
        code="job_not_found",
        status_code=status.HTTP_404_NOT_FOUND,
    )


def _track_not_found() -> ApiError:
    return ApiError(
        "We couldn't find that track. Its job may have been deleted.",
        code="track_not_found",
        status_code=status.HTTP_404_NOT_FOUND,
    )


def _job_detail(job_id) -> Job:
    try:
        return Job.objects.prefetch_related("tracks").get(pk=job_id)
    except Job.DoesNotExist as exc:
        raise _job_not_found() from exc


def _get_job(job_id, owner=None) -> Job:
    jobs = Job.objects.filter(pk=job_id)
    if owner is not None:
        jobs = jobs.filter(owner=owner)
    job = jobs.first()
    if job is None:
        raise _job_not_found()
    return job


def _reconcile(job: Job) -> Job:
    get_runner().reconcile_job(job)
    return job


def _open_job(job_id, owner=None) -> Job:
    job = _get_job(job_id, owner=owner)
    _reconcile(job)
    return _job_detail(job.pk)


def _refresh_counts(job_id) -> tuple[int, int]:
    counts = Track.objects.filter(job_id=job_id).aggregate(
        completed=Count("id", filter=Q(status=TrackStatus.COMPLETED)),
        failed=Count("id", filter=Q(status=TrackStatus.FAILED)),
    )
    completed = int(counts["completed"] or 0)
    failed = int(counts["failed"] or 0)
    Job.objects.filter(pk=job_id).update(
        completed_tracks=completed,
        failed_tracks=failed,
        updated_at=timezone.now(),
    )
    return completed, failed


# ---------------------------------------------------------------------------
# Health / index / playlist resolution
# ---------------------------------------------------------------------------


class ApiIndexView(APIView):
    def get(self, request):
        return Response(
            {
                "app": "PlaylistDrop",
                "version": "1.0.0",
                "endpoints": {
                    "health": "/api/health/",
                    "resolve": "/api/resolve/",
                    "jobs": "/api/jobs/",
                    "job_detail": "/api/jobs/{job_id}/",
                    "job_download": "/api/jobs/{job_id}/download/",
                    "job_cancel": "/api/jobs/{job_id}/cancel/",
                    "job_retry": "/api/jobs/{job_id}/retry/",
                    "track_download": "/api/tracks/{track_id}/download/",
                    "track_retry": "/api/tracks/{track_id}/retry/",
                },
            }
        )


class HealthView(APIView):
    def get(self, request):
        try:
            ffmpeg_available = Path(get_ffmpeg_exe()).is_file()
        except Exception:  # noqa: BLE001
            ffmpeg_available = False
        return Response(
            {
                "status": "ok" if ffmpeg_available else "degraded",
                "app": "PlaylistDrop",
                "ffmpeg": ffmpeg_available,
                "spotify_web_api": bool(
                    settings.SPOTIFY_CLIENT_ID and settings.SPOTIFY_CLIENT_SECRET
                ),
                "mp3_bitrate_mode": settings.MP3_BITRATE_MODE,
                "mp3_vbr_quality": settings.MP3_VBR_QUALITY,
                "mp3_cbr_bitrate": settings.MP3_BITRATE,
                "max_playlist_tracks": settings.MAX_PLAYLIST_TRACKS,
            }
        )


class ResolvePlaylistView(APIView):
    """Preview a public Spotify playlist without creating a job."""

    def post(self, request):
        playlist_id = _playlist_id_from_request(request)
        playlist = _load_playlist(playlist_id)
        return Response(playlist)


# ---------------------------------------------------------------------------
# Jobs
# ---------------------------------------------------------------------------


class JobListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        runner = get_runner()
        jobs = list(Job.objects.filter(owner=request.user).order_by("-created_at")[:100])
        for job in jobs:
            if job.status in ACTIVE_JOB_STATUSES:
                try:
                    runner.reconcile_job(job)
                except Exception:  # noqa: BLE001 - a bad row must not break history
                    logger.exception("Could not reconcile job %s while listing", job.id)
        return Response(JobListSerializer(jobs, many=True).data)

    def post(self, request):
        playlist = _load_playlist(_playlist_id_from_request(request))
        tracks_data = playlist.get("tracks") or []
        if not tracks_data:
            raise ApiError(
                "This playlist has no tracks to download.",
                code="playlist_empty",
                status_code=422,
            )
        subscription = getattr(request.user, "subscription", None)
        is_pro = bool(subscription and subscription.is_pro)
        track_limit = (
            subscription.max_tracks
            if is_pro
            else min(settings.FREE_MAX_PLAYLIST_TRACKS, settings.MAX_PLAYLIST_TRACKS)
        )
        if len(tracks_data) > track_limit:
            raise ApiError(
                f"This playlist has {len(tracks_data)} tracks, but PlaylistDrop is limited "
                f"to {track_limit} tracks per job on your current plan.",
                code="playlist_too_large",
                status_code=422,
            )

        runner = get_runner()
        with transaction.atomic():
            job = Job.objects.create(
                owner=request.user,
                playlist_url=playlist["url"],
                playlist_id=playlist["id"],
                playlist_name=playlist["name"],
                playlist_owner=playlist.get("owner") or "",
                cover_url=playlist.get("cover_url") or "",
                source=playlist.get("source") or "",
                status=JobStatus.QUEUED,
                run_id=runner.run_id,
                total_tracks=len(tracks_data),
                total_duration_ms=int(playlist.get("total_duration_ms") or 0),
                mp3_bitrate_mode=settings.MP3_BITRATE_MODE,
                mp3_vbr_quality=settings.MP3_VBR_QUALITY,
                mp3_cbr_bitrate=settings.MP3_BITRATE,
            )
            Track.objects.bulk_create(
                [
                    Track(
                        job=job,
                        position=int(track.get("position") or index + 1),
                        spotify_id=str(track.get("spotify_id") or "")[:64],
                        title=str(track.get("title") or "Unknown title")[:500],
                        artists=[str(a)[:200] for a in (track.get("artists") or [])][:20]
                        or ["Unknown artist"],
                        album=str(track.get("album") or "")[:300],
                        duration_ms=max(0, int(track.get("duration_ms") or 0)),
                        is_explicit=bool(track.get("is_explicit")),
                        cover_url=str(track.get("cover_url") or "")[:1000],
                    )
                    for index, track in enumerate(tracks_data)
                ]
            )

        try:
            runner.submit(job.pk)
        except Exception:  # noqa: BLE001
            logger.exception("Could not submit job %s", job.pk)
            mark_job_crashed(job.pk, "The download workers are unavailable. Restart the app.")
            raise ApiError(
                "The download workers are unavailable. Restart the app and try again.",
                code="runner_unavailable",
                status_code=503,
            )

        return Response(
            JobDetailSerializer(_job_detail(job.pk)).data,
            status=status.HTTP_201_CREATED,
        )


class JobDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, job_id):
        job = _open_job(job_id, owner=request.user)
        return Response(JobDetailSerializer(job).data)

    def delete(self, request, job_id):
        job = _open_job(job_id, owner=request.user)
        if job.status in ACTIVE_JOB_STATUSES:
            raise ApiError(
                "Stop the job before deleting it.",
                code="job_active",
                status_code=status.HTTP_409_CONFLICT,
            )
        safe_rmtree(job.job_dir)
        job.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class JobCancelView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, job_id):
        job = _open_job(job_id, owner=request.user)
        if job.status not in ACTIVE_JOB_STATUSES:
            raise ApiError(
                "This job has already finished.",
                code="job_not_active",
                status_code=status.HTTP_409_CONFLICT,
            )

        if not job.cancel_requested:
            Job.objects.filter(pk=job.pk).update(
                cancel_requested=True, updated_at=timezone.now()
            )
        runner = get_runner()
        cancelled = runner.cancel(job.pk)
        if not cancelled:
            # No worker owns this job in the current process (e.g. it was still
            # queued). Stop it directly so it cannot start later.
            runner.cancel_orphan(job.pk)

        job = _job_detail(job.pk)
        return Response(JobDetailSerializer(job).data, status=status.HTTP_202_ACCEPTED)


class JobRetryView(APIView):
    """Retry every failed/cancelled track, or resume a cancelled job."""

    permission_classes = [IsAuthenticated]

    def post(self, request, job_id):
        job = _open_job(job_id, owner=request.user)
        if job.status in ACTIVE_JOB_STATUSES:
            raise ApiError(
                "This job is still running.",
                code="job_active",
                status_code=status.HTTP_409_CONFLICT,
            )

        retryable = job.tracks.filter(status__in=RETRYABLE_TRACK_STATUSES)
        if not retryable.exists():
            raise ApiError(
                "Every track in this job has already been downloaded.",
                code="nothing_to_retry",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        runner = get_runner()
        now = timezone.now()
        with transaction.atomic():
            retryable.update(
                status=TrackStatus.QUEUED,
                stage="Waiting in queue",
                progress=0.0,
                error="",
                youtube_id="",
                youtube_title="",
                youtube_url="",
                filename="",
                file_size=0,
                started_at=None,
                completed_at=None,
                updated_at=now,
            )
            Job.objects.filter(pk=job.pk).update(
                status=JobStatus.QUEUED,
                error="",
                cancel_requested=False,
                finished_at=None,
                run_id=runner.run_id,
                updated_at=now,
            )
            _refresh_counts(job.pk)

        runner.submit(job.pk, wait_seconds=2.5)
        return Response(
            JobDetailSerializer(_job_detail(job.pk)).data,
            status=status.HTTP_202_ACCEPTED,
        )


class TrackRetryView(APIView):
    """Retry a single failed/cancelled track inside a finished job."""

    permission_classes = [IsAuthenticated]

    def post(self, request, track_id):
        track = Track.objects.select_related("job").filter(
            pk=track_id, job__owner=request.user
        ).first()
        if track is None:
            raise _track_not_found()
        job = _reconcile(track.job)
        track.refresh_from_db()
        if job.status in ACTIVE_JOB_STATUSES:
            raise ApiError(
                "This job is still running. Wait for it to finish before retrying a track.",
                code="job_active",
                status_code=status.HTTP_409_CONFLICT,
            )
        if track.status not in RETRYABLE_TRACK_STATUSES:
            message = (
                "This track has already been downloaded."
                if track.status == TrackStatus.COMPLETED
                else "This track is not in a retryable state."
            )
            raise ApiError(message, code="nothing_to_retry", status_code=400)

        runner = get_runner()
        now = timezone.now()
        with transaction.atomic():
            Track.objects.filter(pk=track.pk).update(
                status=TrackStatus.QUEUED,
                stage="Waiting in queue",
                progress=0.0,
                error="",
                youtube_id="",
                youtube_title="",
                youtube_url="",
                filename="",
                file_size=0,
                started_at=None,
                completed_at=None,
                updated_at=now,
            )
            Job.objects.filter(pk=job.pk).update(
                status=JobStatus.QUEUED,
                error="",
                cancel_requested=False,
                finished_at=None,
                run_id=runner.run_id,
                updated_at=now,
            )
            _refresh_counts(job.pk)

        runner.submit(job.pk, wait_seconds=2.5)
        return Response(
            JobDetailSerializer(_job_detail(job.pk)).data,
            status=status.HTTP_202_ACCEPTED,
        )


# ---------------------------------------------------------------------------
# Downloads
# ---------------------------------------------------------------------------


class TrackDownloadView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, track_id):
        track = Track.objects.select_related("job").filter(
            pk=track_id, job__owner=request.user
        ).first()
        if track is None:
            raise _track_not_found()
        if track.status != TrackStatus.COMPLETED or not track.filename:
            raise ApiError(
                "This track isn't ready yet. Wait for it to finish downloading.",
                code="track_not_ready",
                status_code=status.HTTP_409_CONFLICT,
            )
        path = track.job.track_file_path(track.filename)
        if not path.is_file():
            raise ApiError(
                "The MP3 file is no longer on disk. Retry the track or delete this job.",
                code="file_missing",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        try:
            handle = path.open("rb")
        except OSError as exc:
            logger.exception("Could not open MP3 %s", path)
            raise ApiError(
                "The MP3 file could not be opened.", code="file_unreadable", status_code=500
            ) from exc
        return FileResponse(
            handle,
            as_attachment=True,
            filename=Path(track.filename).name,
            content_type="audio/mpeg",
        )


class JobDownloadView(APIView):
    """Stream a ZIP of every finished MP3 in the job (no temp archive needed)."""

    permission_classes = [IsAuthenticated]

    def get(self, request, job_id):
        job = _get_job(job_id, owner=request.user)
        tracks = list(
            Track.objects.filter(job=job, status=TrackStatus.COMPLETED).order_by("position")
        )
        entries: list[tuple[Track, Path]] = []
        for track in tracks:
            if not track.filename:
                continue
            path = job.track_file_path(track.filename)
            try:
                if path.is_file() and path.stat().st_size > 0:
                    entries.append((track, path))
            except OSError:
                continue

        if not entries:
            raise ApiError(
                "There are no finished tracks to download yet. Wait for at least one "
                "track to finish, then try again.",
                code="nothing_to_download",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        archive = ZipStream(compress_type=zipfile.ZIP_STORED)
        for track, path in entries:
            archive.add_path(str(path), arcname=track.filename)

        response = StreamingHttpResponse(archive, content_type="application/zip")
        response["Content-Disposition"] = content_disposition_header(
            True, build_zip_filename(job.playlist_name)
        )
        response["Cache-Control"] = "no-store"
        response["X-Accel-Buffering"] = "no"
        response["X-Content-Type-Options"] = "nosniff"
        return response


# ---------------------------------------------------------------------------
# API fallback
# ---------------------------------------------------------------------------


def api_not_found(request, path: str = ""):
    return JsonResponse(
        {"detail": "API endpoint not found.", "code": "not_found"}, status=404
    )
