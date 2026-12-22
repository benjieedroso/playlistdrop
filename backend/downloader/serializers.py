from __future__ import annotations

from typing import Any

from rest_framework import serializers

from downloader.models import (
    ACTIVE_JOB_STATUSES,
    ACTIVE_TRACK_STATUSES,
    RETRYABLE_TRACK_STATUSES,
    TERMINAL_JOB_STATUSES,
    Job,
    Track,
    TrackStatus,
)


def _round_progress(value: float) -> float:
    return round(min(max(float(value or 0.0), 0.0), 100.0), 1)


class TrackSerializer(serializers.ModelSerializer):
    artist_line = serializers.CharField(read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    progress = serializers.SerializerMethodField()
    spotify_url = serializers.SerializerMethodField()
    download_url = serializers.SerializerMethodField()

    class Meta:
        model = Track
        fields = [
            "id",
            "position",
            "spotify_id",
            "spotify_url",
            "title",
            "artists",
            "artist_line",
            "album",
            "duration_ms",
            "is_explicit",
            "status",
            "status_label",
            "stage",
            "progress",
            "error",
            "youtube_id",
            "youtube_title",
            "youtube_url",
            "filename",
            "file_size",
            "download_url",
            "attempts",
            "started_at",
            "completed_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_progress(self, obj: Track) -> float:
        return _round_progress(obj.progress)

    def get_spotify_url(self, obj: Track) -> str | None:
        if obj.spotify_id:
            return f"https://open.spotify.com/track/{obj.spotify_id}"
        return None

    def get_download_url(self, obj: Track) -> str | None:
        if obj.status == TrackStatus.COMPLETED and obj.filename:
            return f"/api/tracks/{obj.id}/download/"
        return None


class JobListSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    progress_percent = serializers.SerializerMethodField()
    zip_url = serializers.SerializerMethodField()

    class Meta:
        model = Job
        fields = [
            "id",
            "playlist_url",
            "playlist_id",
            "playlist_name",
            "playlist_owner",
            "cover_url",
            "source",
            "mp3_bitrate_mode",
            "mp3_vbr_quality",
            "mp3_cbr_bitrate",
            "status",
            "status_label",
            "error",
            "cancel_requested",
            "total_tracks",
            "completed_tracks",
            "failed_tracks",
            "total_duration_ms",
            "progress_percent",
            "zip_url",
            "created_at",
            "started_at",
            "finished_at",
        ]
        read_only_fields = fields

    def get_progress_percent(self, obj: Job) -> float:
        total = obj.total_tracks or 0
        if total <= 0:
            return 0.0
        done = (obj.completed_tracks or 0) + (obj.failed_tracks or 0)
        if obj.status == "cancelled":
            return min(100.0, round(done / total * 100, 1))
        if obj.status in ACTIVE_JOB_STATUSES and done >= total:
            return 99.0
        return min(100.0, round(done / total * 100, 1))

    def get_zip_url(self, obj: Job) -> str | None:
        if (obj.completed_tracks or 0) > 0:
            return f"/api/jobs/{obj.id}/download/"
        return None


class JobDetailSerializer(serializers.ModelSerializer):
    tracks = TrackSerializer(many=True, read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    completed_tracks = serializers.SerializerMethodField()
    failed_tracks = serializers.SerializerMethodField()
    processed_tracks = serializers.SerializerMethodField()
    progress_percent = serializers.SerializerMethodField()
    status_counts = serializers.SerializerMethodField()
    zip_url = serializers.SerializerMethodField()
    can_cancel = serializers.SerializerMethodField()
    can_retry = serializers.SerializerMethodField()

    class Meta:
        model = Job
        fields = [
            "id",
            "playlist_url",
            "playlist_id",
            "playlist_name",
            "playlist_owner",
            "cover_url",
            "source",
            "mp3_bitrate_mode",
            "mp3_vbr_quality",
            "mp3_cbr_bitrate",
            "status",
            "status_label",
            "error",
            "cancel_requested",
            "total_tracks",
            "completed_tracks",
            "failed_tracks",
            "processed_tracks",
            "total_duration_ms",
            "progress_percent",
            "status_counts",
            "zip_url",
            "can_cancel",
            "can_retry",
            "created_at",
            "started_at",
            "finished_at",
            "updated_at",
            "tracks",
        ]
        read_only_fields = fields

    def _tracks(self, obj: Job) -> list[Track]:
        # Uses the prefetch cache when the view prefetches tracks.
        return list(obj.tracks.all())

    def _stats(self, obj: Job) -> dict[str, Any]:
        tracks = self._tracks(obj)
        counts: dict[str, int] = {value: 0 for value in TrackStatus.values}
        completed = 0
        failed = 0
        for track in tracks:
            counts[track.status] = counts.get(track.status, 0) + 1
            if track.status == TrackStatus.COMPLETED:
                completed += 1
            elif track.status == TrackStatus.FAILED:
                failed += 1
        total = len(tracks) or obj.total_tracks or 0
        processed = completed + failed
        in_flight = sum(
            _round_progress(track.progress)
            for track in tracks
            if track.status in ACTIVE_TRACK_STATUSES
        ) / 100.0

        if total <= 0:
            percent = 0.0
        elif processed >= total:
            percent = 100.0
        else:
            percent = (processed + in_flight) / total * 100.0
            if obj.status in ACTIVE_JOB_STATUSES:
                percent = min(percent, 99.5)
            percent = min(percent, 100.0)

        return {
            "tracks": tracks,
            "counts": counts,
            "completed": completed,
            "failed": failed,
            "total": total,
            "processed": processed,
            "percent": round(percent, 1),
        }

    def get_completed_tracks(self, obj: Job) -> int:
        return self._stats(obj)["completed"]

    def get_failed_tracks(self, obj: Job) -> int:
        return self._stats(obj)["failed"]

    def get_processed_tracks(self, obj: Job) -> int:
        return self._stats(obj)["processed"]

    def get_progress_percent(self, obj: Job) -> float:
        return self._stats(obj)["percent"]

    def get_status_counts(self, obj: Job) -> dict[str, int]:
        return self._stats(obj)["counts"]

    def get_zip_url(self, obj: Job) -> str | None:
        if self._stats(obj)["completed"] > 0:
            return f"/api/jobs/{obj.id}/download/"
        return None

    def get_can_cancel(self, obj: Job) -> bool:
        return obj.status in ACTIVE_JOB_STATUSES and not obj.cancel_requested

    def get_can_retry(self, obj: Job) -> bool:
        if obj.status not in TERMINAL_JOB_STATUSES:
            return False
        return any(track.status in RETRYABLE_TRACK_STATUSES for track in self._tracks(obj))
