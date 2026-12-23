"""Background download pipeline: YouTube search -> audio -> MP3 -> ID3 tags."""

from __future__ import annotations

import logging
import re
import shutil
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime
from pathlib import Path
from typing import Any

import yt_dlp
from django.conf import settings
from django.db import close_old_connections, connection, transaction
from django.db.models import Count, Q
from django.utils import timezone
from yt_dlp.utils import DownloadCancelled

from downloader.models import (
    ACTIVE_TRACK_STATUSES,
    Job,
    JobStatus,
    Track,
    TrackStatus,
)
from downloader.services.files import (
    build_track_filename,
    convert_to_mp3,
    fetch_cover,
    get_ffmpeg_exe,
    move_into_place,
    tag_mp3,
)
from downloader.services.matcher import (
    build_search_query,
    parse_search_results,
    rank_candidates,
    search_youtube_api,
    search_youtube_hybrid,
)

logger = logging.getLogger(__name__)

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


class TrackCancelled(Exception):
    """The user cancelled the job while this track was in flight."""


class TrackFailed(Exception):
    """A track could not be matched, downloaded, or converted."""


class _YtDlpLogger:
    """Route yt-dlp output into our logger instead of stdout."""

    def __init__(self, prefix: str) -> None:
        self.prefix = prefix

    def debug(self, msg: str) -> None:
        if msg:
            logger.debug("%s %s", self.prefix, msg)

    def warning(self, msg: str) -> None:
        if msg:
            logger.debug("%s yt-dlp warning: %s", self.prefix, msg)

    def error(self, msg: str) -> None:
        if msg:
            logger.info("%s yt-dlp error: %s", self.prefix, msg)


def _ytdlp_runtime_options() -> dict[str, Any]:
    """Pick an installed JavaScript runtime for yt-dlp's YouTube challenges."""
    options: dict[str, Any] = {}
    configured = (settings.YTDLP_JS_RUNTIME or "auto").lower()
    if configured != "auto":
        options["js_runtimes"] = {configured: {}}
    else:
        # Ordered by yt-dlp's own preference.
        for runtime, binary in (
            ("deno", "deno"),
            ("node", "node"),
            ("quickjs", "qjs"),
            ("bun", "bun"),
        ):
            if shutil.which(binary):
                options["js_runtimes"] = {runtime: {}}
                break
    if settings.YTDLP_REMOTE_COMPONENTS:
        options["remote_components"] = list(settings.YTDLP_REMOTE_COMPONENTS)
    return options


def _base_ytdlp_options(prefix: str) -> dict[str, Any]:
    cache_dir = Path(settings.DATA_DIR) / "cache" / "yt-dlp"
    cache_dir.mkdir(parents=True, exist_ok=True)
    options: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "noplaylist": True,
        "logger": _YtDlpLogger(prefix),
        "socket_timeout": 25,
        "retries": 3,
        "fragment_retries": 3,
        "extractor_retries": 2,
        "ffmpeg_location": get_ffmpeg_exe(),
        "cachedir": str(cache_dir),
    }
    options.update(_ytdlp_runtime_options())
    return options


def _friendly_error(exc: BaseException | str | None) -> str:
    if exc is None:
        return "The download failed for an unknown reason."
    raw = _ANSI_RE.sub("", str(exc)).strip()
    raw = re.sub(r"^ERROR:\s*", "", raw)
    lowered = raw.lower()

    if any(marker in lowered for marker in ("cancelled", "canceled")):
        return "The download was stopped."
    if "sign in to confirm" in lowered or "not a bot" in lowered:
        return "YouTube asked for verification. Wait a moment, then retry this track."
    if "requested format is not available" in lowered:
        return "No downloadable audio format was available for the matching video."
    if any(
        marker in lowered
        for marker in (
            "video unavailable",
            "private video",
            "not available in your country",
            "has been removed",
            "this video is unavailable",
            "account associated with this video has been terminated",
        )
    ):
        return "The matching YouTube video is unavailable."
    if "http error 403" in lowered or "forbidden" in lowered:
        return "YouTube refused the download (HTTP 403). Retry in a moment."
    if "timed out" in lowered or "timeout" in lowered:
        return "The connection to YouTube timed out. Retry this track."
    if "ffmpeg" in lowered:
        return raw.splitlines()[0][:240]
    if "no playable youtube match" in lowered:
        return "No playable YouTube match was found for this track."
    if "youtube search failed" in lowered:
        first_line = raw.splitlines()[0][:200]
        return first_line

    first_line = raw.splitlines()[0] if raw else "The download failed for an unknown reason."
    return first_line[:240]


def _update_track(track_id, **fields: Any) -> None:
    fields["updated_at"] = timezone.now()
    Track.objects.filter(pk=track_id).update(**fields)


def _refresh_job_counts(job_id) -> tuple[int, int]:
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


def _finalize_job(job_id, cancel_event: threading.Event) -> None:
    now = timezone.now()
    completed, failed = _refresh_job_counts(job_id)
    job_row = (
        Job.objects.filter(pk=job_id)
        .values("total_tracks", "cancel_requested")
        .first()
    )
    if job_row is None:
        return

    total = int(job_row["total_tracks"] or 0)
    cancel_requested = bool(cancel_event.is_set() or job_row["cancel_requested"])

    if total > 0 and completed >= total:
        status = JobStatus.COMPLETED
        error = ""
    elif cancel_requested:
        status = JobStatus.CANCELLED
        error = ""
    elif completed > 0:
        status = JobStatus.PARTIAL
        unfinished = max(total - completed, failed)
        error = (
            f"{unfinished} of {total} tracks didn't finish. "
            "Retry the unfinished tracks to try again."
        )
    elif total == 0:
        status = JobStatus.COMPLETED
        error = ""
    else:
        status = JobStatus.FAILED
        error = "None of the tracks could be downloaded. Check the errors and retry."

    Job.objects.filter(pk=job_id).update(
        status=status,
        completed_tracks=completed,
        failed_tracks=failed,
        error=error,
        finished_at=now,
        updated_at=now,
    )


def mark_job_crashed(job_id, error_message: str) -> None:
    """Mark any unfinished tracks as failed after an unexpected worker crash."""
    now = timezone.now()
    with transaction.atomic():
        Job.objects.filter(pk=job_id).update(
            status=JobStatus.PROCESSING, updated_at=now
        )
        Track.objects.filter(
            job_id=job_id,
            status__in=[
                TrackStatus.QUEUED,
                TrackStatus.SEARCHING,
                TrackStatus.DOWNLOADING,
                TrackStatus.CONVERTING,
            ],
        ).update(
            status=TrackStatus.FAILED,
            stage="Interrupted",
            error=error_message[:500],
            updated_at=now,
        )
        completed, failed = _refresh_job_counts(job_id)
        job_row = (
            Job.objects.filter(pk=job_id)
            .values("total_tracks", "cancel_requested")
            .first()
        )
        if job_row is None:
            return
        total = int(job_row["total_tracks"] or 0)
        if total > 0 and completed >= total:
            status = JobStatus.COMPLETED
            error = ""
        elif job_row["cancel_requested"]:
            status = JobStatus.CANCELLED
            error = ""
        elif completed > 0:
            status = JobStatus.PARTIAL
            error = "The job stopped unexpectedly. Retry the failed tracks to continue."
        else:
            status = JobStatus.FAILED
            error = error_message[:500] or "The job stopped unexpectedly."

        Job.objects.filter(pk=job_id).update(
            status=status,
            completed_tracks=completed,
            failed_tracks=failed,
            error=error,
            finished_at=now,
            updated_at=now,
        )


def search_candidates(
    track: Track, cancel_event: threading.Event
) -> list[dict[str, Any]]:
    if cancel_event.is_set():
        raise TrackCancelled()

    logger.info(
        "Searching track %02d: %s - %s",
        track.position,
        track.artist_line,
        track.title,
    )
    query = build_search_query(
        {"title": track.title, "artists": track.artists or []}
    )

    # Phase 1: Try YouTube Data API v3 (fast, structured, quota-limited)
    api_candidates = search_youtube_api(query, settings.YTDLP_SEARCH_RESULTS)
    if api_candidates:
        # API doesn't return duration; we'll score without it
        ranked = rank_candidates(
            {"title": track.title, "artists": track.artists or [], "duration_ms": track.duration_ms},
            api_candidates,
            top_n=3,
        )
        if ranked:
            logger.info(
                "Matched %r to %r (score %.2f) for track %s [via YouTube API]",
                f"{track.artist_line} - {track.title}",
                ranked[0]["title"],
                ranked[0]["score"],
                track.id,
            )
            return ranked

    # Phase 2: Fall back to yt-dlp search (slower, no quota)
    if cancel_event.is_set():
        raise TrackCancelled()

    prefix = f"[search {track.position:02d}]"
    options = _base_ytdlp_options(prefix)
    options.update({"skip_download": True, "extract_flat": True})

    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(
                f"ytsearch{settings.YTDLP_SEARCH_RESULTS}:{query}", download=False
            )
    except DownloadCancelled as exc:
        raise TrackCancelled() from exc
    except Exception as exc:  # noqa: BLE001 - yt-dlp raises many error types
        if cancel_event.is_set():
            raise TrackCancelled() from exc
        raise TrackFailed(f"YouTube search failed: {_friendly_error(exc)}") from exc

    if cancel_event.is_set():
        raise TrackCancelled()

    candidates = parse_search_results(info)
    if not candidates:
        raise TrackFailed("No playable YouTube match was found for this track.")

    ranked = rank_candidates(
        {"title": track.title, "artists": track.artists or [], "duration_ms": track.duration_ms},
        candidates,
        top_n=3,
    )
    if not ranked:
        raise TrackFailed("No playable YouTube match was found for this track.")
    logger.info(
        "Matched %r to %r (score %.2f) for track %s [via yt-dlp]",
        f"{track.artist_line} - {track.title}",
        ranked[0]["title"],
        ranked[0]["score"],
        track.id,
    )
    return ranked


def _download_candidate(
    candidate: dict[str, Any],
    track_id,
    raw_dir: Path,
    cancel_event: threading.Event,
) -> tuple[Path, dict[str, Any]]:
    """Download the best audio stream for one candidate; returns (path, info)."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    prefix = f"[download {candidate['id']}]"
    options = _base_ytdlp_options(prefix)
    # Use fixed output name so aria2c knows where to write
    outtmpl = str(raw_dir / "audio")
    options.update(
        {
            # Prefer m4a/webm (no re-encode needed), fallback to best audio
            "format": "bestaudio[ext=m4a]/bestaudio[ext=webm]/bestaudio",
            "outtmpl": outtmpl,
            "overwrites": True,
            "continuedl": False,
            "concurrent_fragment_downloads": 1,
            # Use aria2c for multi-connection downloads (2-3x faster)
            "external_downloader": "aria2c",
            "external_downloader_args": [
                "-x", "16",           # 16 connections per file
                "-s", "16",           # 16 segments
                "-k", "1M",           # 1MB min split size
                "--min-split-size=1M",
                "--max-connection-per-server=16",
                "--split=16",
                "--console-log-level=error",
                "--summary-interval=0",
                "-o", outtmpl,        # Explicit output path for aria2c
            ],
        }
    )

    last_progress_write = {"time": 0.0}
    started = {"value": False}
    last_logged_progress = {"bucket": 0}

    def progress_hook(status: dict[str, Any]) -> None:
        if cancel_event.is_set():
            raise DownloadCancelled()

        state = status.get("status")
        now = time.monotonic()

        if state == "downloading":
            total = status.get("total_bytes") or status.get("total_bytes_estimate") or 0
            downloaded = status.get("downloaded_bytes") or 0
            try:
                ratio = min(max(float(downloaded) / float(total), 0.0), 1.0) if total else 0.0
            except (TypeError, ValueError, ZeroDivisionError):
                ratio = 0.0

            if total:
                percent = int(ratio * 100)
                bucket = percent // 25
                if bucket > last_logged_progress["bucket"]:
                    last_logged_progress["bucket"] = bucket
                    logger.info(
                        "Download progress for track %s (%s): %d%%",
                        track_id,
                        candidate.get("title", candidate["id"]),
                        percent,
                    )

            if not started["value"]:
                started["value"] = True
                logger.info(
                    "Audio transfer started for track %s (%s)",
                    track_id,
                    candidate.get("title", candidate["id"]),
                )
                _progress_update(
                    track_id,
                    status=TrackStatus.DOWNLOADING,
                    progress=round(8 + ratio * 78, 1),
                    stage=f"Downloading audio · {int(ratio * 100)}%",
                )
                last_progress_write["time"] = now
            elif now - last_progress_write["time"] >= 0.6:
                last_progress_write["time"] = now
                _progress_update(
                    track_id,
                    progress=round(8 + ratio * 78, 1),
                    stage=f"Downloading audio · {int(ratio * 100)}%",
                )
        elif state == "finished":
            logger.info(
                "Audio transfer finished for track %s (%s)",
                track_id,
                candidate.get("title", candidate["id"]),
            )
            _progress_update(
                track_id,
                progress=88.0,
                stage="Downloaded · preparing MP3",
            )

    options["progress_hooks"] = [progress_hook]

    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(candidate["url"], download=True)
    except DownloadCancelled as exc:
        raise TrackCancelled() from exc
    except Exception as exc:  # noqa: BLE001
        if cancel_event.is_set():
            raise TrackCancelled() from exc
        raise TrackFailed(_friendly_error(exc)) from exc

    if cancel_event.is_set():
        raise TrackCancelled()

    raw_path: Path | None = None
    requested = info.get("requested_downloads") if isinstance(info, dict) else None
    if requested and isinstance(requested, list):
        candidate_path = requested[0].get("filepath") if isinstance(requested[0], dict) else None
        if candidate_path:
            raw_path = Path(candidate_path)
    if raw_path is None and isinstance(info, dict) and info.get("filepath"):
        raw_path = Path(info["filepath"])
    if raw_path is None or not raw_path.is_file():
        matches = sorted(raw_dir.glob("audio.*"))
        raw_path = matches[0] if matches else None
    if raw_path is None or not raw_path.is_file():
        raise TrackFailed("YouTube returned no audio file for the matching video.")

    return raw_path, info if isinstance(info, dict) else {}


def _progress_update(track_id, **fields: Any) -> None:
    """Best-effort progress writes: a transient DB lock must not kill a download."""
    try:
        _update_track(track_id, **fields)
    except Exception:  # noqa: BLE001
        logger.exception("Could not persist progress for track %s", track_id)


def _mark_cancelled(track_id, *, refresh_counts: bool = True) -> None:
    try:
        _update_track(
            track_id,
            status=TrackStatus.CANCELLED,
            stage="Stopped",
            progress=0.0,
            error="",
        )
    except Exception:  # noqa: BLE001
        logger.exception("Could not mark track %s as cancelled", track_id)


def _search_candidates_safe(track: Track, cancel_event: threading.Event) -> list[dict[str, Any]]:
    """Wrapper for search_candidates that returns empty list on failure instead of raising."""
    try:
        return search_candidates(track, cancel_event)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Search failed for track %s: %s", track.id, exc)
        return []


def _search_candidates_safe(track: Track, cancel_event: threading.Event) -> list[dict[str, Any]]:
    """Wrapper for search_candidates that returns empty list on failure instead of raising."""
    try:
        return search_candidates(track, cancel_event)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Search failed for track %s: %s", track.id, exc)
        return []


def _cancel_remaining_tracks(job_id, cancel_event: threading.Event) -> None:
    """Mark all non-terminal tracks as cancelled."""
    Track.objects.filter(
        job_id=job_id,
        status__in=[
            TrackStatus.QUEUED,
            TrackStatus.SEARCHING,
            TrackStatus.DOWNLOADING,
            TrackStatus.CONVERTING,
        ],
    ).update(
        status=TrackStatus.CANCELLED,
        stage="Stopped",
        progress=0.0,
        updated_at=timezone.now(),
    )


def _download_track(
    track_id, cancel_event: threading.Event, pre_candidates: list[dict[str, Any]] | None = None
) -> tuple[Path, dict[str, Any], dict[str, Any]] | None:
    """Phase 2: Download audio for one track. Returns (raw_path, chosen_candidate, chosen_info)."""
    close_old_connections()
    raw_dir: Path | None = None
    job_id = None

    try:
        try:
            track = Track.objects.select_related("job").get(pk=track_id)
        except Track.DoesNotExist:
            return None
        job = track.job
        job_id = job.id

        if cancel_event.is_set():
            _mark_cancelled(track.id)
            return None

        job.tracks_dir.mkdir(parents=True, exist_ok=True)
        job.job_dir.mkdir(parents=True, exist_ok=True)
        now = timezone.now()

        has_pre_candidates = bool(pre_candidates)
        logger.info(
            "Starting download for track %02d/%02d: %s - %s",
            track.position,
            job.total_tracks,
            track.artist_line,
            track.title,
        )
        _update_track(
            track.id,
            status=(TrackStatus.DOWNLOADING if has_pre_candidates else TrackStatus.SEARCHING),
            stage=("Starting audio download" if has_pre_candidates else "Finding the best match"),
            progress=(5.0 if has_pre_candidates else 2.0),
            error="",
            # Keep the match shown during the parallel search phase. The
            # download worker should not make an already matched track look
            # like it has gone back to searching.
            youtube_id="" if not has_pre_candidates else track.youtube_id,
            youtube_title="" if not has_pre_candidates else track.youtube_title,
            youtube_url="" if not has_pre_candidates else track.youtube_url,
            filename="",
            file_size=0,
            attempts=track.attempts + 1,
            started_at=now,
            completed_at=None,
        )

        # Use pre-searched candidates if provided, otherwise search now
        if pre_candidates is not None:
            candidates = pre_candidates
            logger.debug("Using pre-searched candidates for track %s", track_id)
        else:
            candidates = search_candidates(track, cancel_event)

        raw_dir = job.job_dir / "raw" / str(track.id)
        raw_dir.mkdir(parents=True, exist_ok=True)

        chosen: dict[str, Any] | None = None
        chosen_info: dict[str, Any] | None = None
        raw_path: Path | None = None
        last_error: BaseException | None = None

        for attempt_number, candidate in enumerate(candidates, start=1):
            if cancel_event.is_set():
                raise TrackCancelled()
            attempt_dir = raw_dir / candidate["id"]
            try:
                logger.info(
                    "Trying match %d/%d for track %02d: %s",
                    attempt_number,
                    len(candidates),
                    track.position,
                    candidate.get("title", candidate["id"]),
                )
                raw_path, info = _download_candidate(
                    candidate, track.id, attempt_dir, cancel_event
                )
                chosen = candidate
                chosen_info = info
                break
            except TrackCancelled:
                raise
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                logger.info(
                    "Candidate %s failed for track %s: %s",
                    candidate["id"],
                    track.id,
                    exc,
                )
                shutil.rmtree(attempt_dir, ignore_errors=True)
                continue

        if chosen is None or raw_path is None:
            raise TrackFailed(_friendly_error(last_error))

        if cancel_event.is_set():
            raise TrackCancelled()

        youtube_title = " ".join(
            str(chosen_info.get("title") or chosen.get("title") or "").split()
        )
        _update_track(
            track.id,
            status=TrackStatus.DOWNLOADING,
            stage="Downloaded preparing MP3",
            progress=88.0,
            youtube_id=chosen["id"],
            youtube_title=youtube_title[:500],
            youtube_url=chosen["url"],
        )

        logger.info("Track %s downloaded: %s", track.id, raw_path)
        return raw_path, chosen, chosen_info
    except TrackCancelled:
        _mark_cancelled(track_id)
        return None
    except TrackFailed as exc:
        _update_track(
            track_id,
            status=TrackStatus.FAILED,
            stage="Failed",
            progress=0.0,
            error=str(exc)[:500],
        )
        logger.info("Track %s failed: %s", track_id, exc)
        return None
    except Exception as exc:  # noqa: BLE001
        logger.exception("Unexpected error while downloading track %s", track_id)
        try:
            _update_track(
                track_id,
                status=TrackStatus.FAILED,
                stage="Failed",
                progress=0.0,
                error=_friendly_error(exc),
            )
        except Exception:  # noqa: BLE001
            logger.exception("Could not record failure for track %s", track_id)
        return None
    finally:
        if raw_dir is not None:
            # Don't delete raw_dir here - convert phase needs it
            pass
        if job_id is not None:
            try:
                _refresh_job_counts(job_id)
            except Exception:  # noqa: BLE001
                logger.exception("Could not refresh counts for job %s", job_id)
        close_old_connections()


def _convert_and_tag_track(
    track_id,
    cancel_event: threading.Event,
    raw_path: Path,
    chosen: dict[str, Any],
    chosen_info: dict[str, Any],
) -> None:
    """Convert one downloaded track to MP3, tag it, and move it into place."""
    close_old_connections()
    tmp_mp3: Path | None = None
    job_id = None

    try:
        try:
            track = Track.objects.select_related("job").get(pk=track_id)
        except Track.DoesNotExist:
            return
        job = track.job
        job_id = job.id

        if cancel_event.is_set():
            _mark_cancelled(track.id)
            return

        youtube_title = " ".join(
            str(chosen_info.get("title") or chosen.get("title") or "").split()
        )
        _update_track(
            track.id,
            status=TrackStatus.CONVERTING,
            stage="Converting to MP3",
            progress=91.0,
            youtube_id=chosen["id"],
            youtube_title=youtube_title[:500],
            youtube_url=chosen["url"],
        )

        logger.info(
            "Converting track %02d/%02d: %s - %s",
            track.position,
            job.total_tracks,
            track.artist_line,
            track.title,
        )

        filename = build_track_filename(track.position, track.artists or [], track.title)
        tmp_mp3 = job.tracks_dir / f".{track.id}.tmp.mp3"
        convert_to_mp3(raw_path, tmp_mp3)

        if cancel_event.is_set():
            raise TrackCancelled()

        cover_bytes: bytes | None = None
        try:
            if job.cover_path.is_file():
                cover_bytes = job.cover_path.read_bytes()
        except OSError:
            cover_bytes = None

        album_name = track.album or job.playlist_name or "PlaylistDrop"
        try:
            tag_mp3(
                tmp_mp3,
                title=track.title,
                artists=track.artists or [],
                album=album_name,
                track_number=track.position,
                total_tracks=max(job.total_tracks, track.position),
                cover_bytes=cover_bytes,
            )
        except Exception:  # noqa: BLE001 - tagging must never lose a converted MP3
            logger.exception("ID3 tagging failed for track %s; retrying without cover", track.id)
            try:
                cover_bytes = None
                tag_mp3(
                    tmp_mp3,
                    title=track.title,
                    artists=track.artists or [],
                    album=album_name,
                    track_number=track.position,
                    total_tracks=max(job.total_tracks, track.position),
                    cover_bytes=cover_bytes,
                )
            except Exception:  # noqa: BLE001
                logger.exception("ID3 tagging failed completely for track %s", track.id)

        if cancel_event.is_set():
            raise TrackCancelled()

        _update_track(
            track.id,
            status=TrackStatus.COMPLETED,
            stage="Completed",
            progress=100.0,
            filename=filename,
            file_size=tmp_mp3.stat().st_size if tmp_mp3.is_file() else 0,
            completed_at=timezone.now(),
        )

        final_path = job.tracks_dir / filename
        move_into_place(tmp_mp3, final_path)
        tmp_mp3 = None  # Prevent cleanup

        logger.info("Track %s completed: %s (%s bytes)", track.id, filename, final_path.stat().st_size)
    except TrackCancelled:
        _mark_cancelled(track_id)
        return
    except TrackFailed as exc:
        _update_track(
            track_id,
            status=TrackStatus.FAILED,
            stage="Failed",
            progress=0.0,
            error=str(exc)[:500],
        )
        logger.info("Track %s failed: %s", track_id, exc)
    except Exception as exc:  # noqa: BLE001
        if tmp_mp3 is not None:
            tmp_mp3.unlink(missing_ok=True)
        logger.exception("Unexpected error while converting/tagging track %s", track_id)
        try:
            _update_track(
                track_id,
                status=TrackStatus.FAILED,
                stage="Failed",
                progress=0.0,
                error=_friendly_error(exc),
            )
        except Exception:  # noqa: BLE001
            logger.exception("Could not record failure for track %s", track_id)
        return None
    finally:
        if tmp_mp3 is not None:
            tmp_mp3.unlink(missing_ok=True)
        # Clean up raw_dir after successful convert
        if raw_path and raw_path.parent.exists():
            try:
                shutil.rmtree(raw_path.parent, ignore_errors=True)
            except Exception:  # noqa: BLE001
                pass
        if job_id is not None:
            try:
                _refresh_job_counts(job_id)
            except Exception:  # noqa: BLE001
                logger.exception("Could not refresh counts for job %s", job_id)
        close_old_connections()


def process_job(job_id, cancel_event: threading.Event) -> None:
    """Run every unfinished track of a job, then compute the final job status."""
    close_old_connections()
    try:
        job = Job.objects.filter(pk=job_id).first()
        if job is None:
            return

        now = timezone.now()
        job.job_dir.mkdir(parents=True, exist_ok=True)
        job.tracks_dir.mkdir(parents=True, exist_ok=True)

        Job.objects.filter(pk=job_id).update(
            status=JobStatus.PROCESSING,
            started_at=now,
            finished_at=None,
            error="",
            updated_at=now,
        )

        if cancel_event.is_set():
            Track.objects.filter(
                job_id=job_id,
                status__in=[TrackStatus.QUEUED, *ACTIVE_TRACK_STATUSES],
            ).update(
                status=TrackStatus.CANCELLED,
                stage="Stopped",
                progress=0.0,
                updated_at=timezone.now(),
            )
            _finalize_job(job_id, cancel_event)
            return

        # Fetch the cover once; worker threads reuse the cached file for ID3 tags.
        fetch_cover(job)

        # Get all tracks that need processing
        tracks_qs = Track.objects.filter(
            job_id=job_id,
            status__in=[
                TrackStatus.QUEUED,
                TrackStatus.SEARCHING,
                TrackStatus.DOWNLOADING,
                TrackStatus.CONVERTING,
            ],
        ).order_by("position")

        track_list = list(tracks_qs)
        track_ids = [t.id for t in track_list]

        if not track_ids:
            _finalize_job(job_id, cancel_event)
            return

        # ============================================================
        # Phase 1: Parallel search for ALL tracks (network-bound, can use more workers)
        # ============================================================
        search_results: dict[str, list[dict[str, Any]]] = {}
        search_workers = max(1, min(settings.TRACK_CONCURRENCY * 2, len(track_list)))
        search_started = time.monotonic()
        
        logger.info("Starting parallel search phase for %d tracks (workers=%d)", len(track_list), search_workers)
        logger.info(
            "YouTube search provider: %s",
            "Data API v3 with yt-dlp fallback"
            if settings.YOUTUBE_API_KEY
            else "yt-dlp (YOUTUBE_API_KEY is not configured)",
        )
        
        # ============================================================
        # Search all tracks concurrently. As each search completes, start its
        # download immediately instead of waiting at a full-playlist barrier.
        # A single conversion worker handles completed downloads in the background.
        # ============================================================
        download_workers = max(1, min(settings.DOWNLOAD_CONCURRENCY, len(track_ids)))
        conversion_workers = max(1, min(settings.CONVERSION_CONCURRENCY, len(track_ids)))
        logger.info(
            "Starting search/download pipeline for %d tracks (search workers=%d, download workers=%d, conversion workers=%d)",
            len(track_ids),
            search_workers,
            download_workers,
            conversion_workers,
        )

        def download_and_log(track_id, candidates):
            started = time.monotonic()
            result = _download_track(
                track_id,
                cancel_event,
                candidates,
            )
            logger.info(
                "Download %s for track %s in %.1fs",
                "completed" if result else "did not complete",
                track_id,
                time.monotonic() - started,
            )
            return result

        def convert_and_log(track_id, raw_path, chosen, chosen_info) -> bool:
            started = time.monotonic()
            _convert_and_tag_track(track_id, cancel_event, raw_path, chosen, chosen_info)
            completed = Track.objects.filter(
                pk=track_id, status=TrackStatus.COMPLETED
            ).exists()
            logger.info(
                "Conversion %s for track %s in %.1fs",
                "completed" if completed else "did not complete",
                track_id,
                time.monotonic() - started,
            )
            return completed

        completed_in_run = 0
        conversion_futures = []
        search_complete_logged = False
        with ThreadPoolExecutor(
            max_workers=conversion_workers, thread_name_prefix=f"pd-convert-{str(job_id)[:8]}"
        ) as convert_pool:
            with ThreadPoolExecutor(
                max_workers=download_workers,
                thread_name_prefix=f"pd-download-{str(job_id)[:8]}",
            ) as download_pool:
                with ThreadPoolExecutor(
                    max_workers=search_workers,
                    thread_name_prefix=f"pd-search-{str(job_id)[:8]}",
                ) as search_pool:
                    search_futures = {
                        search_pool.submit(_search_candidates_safe, track, cancel_event): track.id
                        for track in track_list
                    }
                    pending_search = set(search_futures)
                    pending_download = set()
                    download_track_ids = {}

                    while pending_search or pending_download:
                        done, _ = wait(
                            pending_search | pending_download,
                            return_when=FIRST_COMPLETED,
                        )
                        for future in done:
                            if future in pending_search:
                                pending_search.remove(future)
                                track_id = search_futures[future]
                                try:
                                    candidates = future.result()
                                except Exception:  # noqa: BLE001
                                    logger.exception("Search failed for track %s", track_id)
                                    candidates = None

                                if not cancel_event.is_set():
                                    if candidates:
                                        search_results[track_id] = candidates
                                        first = candidates[0]
                                        Track.objects.filter(pk=track_id).update(
                                            youtube_id=first["id"],
                                            youtube_title=first.get("title", "")[:500],
                                            youtube_url=first.get("url", ""),
                                            status=TrackStatus.SEARCHING,
                                            stage="Found match, starting download",
                                            progress=5.0,
                                        )
                                    download_future = download_pool.submit(
                                        download_and_log,
                                        track_id,
                                        candidates if candidates else None,
                                    )
                                    pending_download.add(download_future)
                                    download_track_ids[download_future] = track_id
                            else:
                                pending_download.remove(future)
                                track_id = download_track_ids.pop(future)
                                try:
                                    result = future.result()
                                    if result and not cancel_event.is_set():
                                        raw_path, chosen, chosen_info = result
                                        conversion_futures.append(
                                            convert_pool.submit(
                                                convert_and_log,
                                                track_id,
                                                raw_path,
                                                chosen,
                                                chosen_info,
                                            )
                                        )
                                except Exception:  # noqa: BLE001
                                    logger.exception("Could not download track %s", track_id)

                        if not pending_search and not search_complete_logged:
                            search_complete_logged = True
                            logger.info(
                                "Search phase complete: %d/%d tracks have candidates in %.1fs",
                                len(search_results),
                                len(track_ids),
                                time.monotonic() - search_started,
                            )

            for future in conversion_futures:
                try:
                    completed_in_run += int(future.result())
                except Exception:  # noqa: BLE001
                    logger.exception("Conversion worker failed unexpectedly")

        logger.info(
            "Download/conversion phase complete: %d/%d tracks completed",
            completed_in_run,
            len(track_ids),
        )

        # Any queued/active track left after cancellation should not stay pending.
        if cancel_event.is_set():
            _cancel_remaining_tracks(job_id, cancel_event)

        _finalize_job(job_id, cancel_event)
        shutil.rmtree(job.job_dir / "raw", ignore_errors=True)
    finally:
        close_old_connections()
        try:
            connection.close()
        except Exception:  # noqa: BLE001
            pass
