from __future__ import annotations

import io
import tempfile
import zipfile
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from downloader.models import Job, JobStatus, Track, TrackStatus
from downloader.services.spotify import clear_spotify_cache

SAMPLE_PLAYLIST = {
    "id": "2fmN4rtpoFpmpvYMnq9v9g",
    "url": "https://open.spotify.com/playlist/2fmN4rtpoFpmpvYMnq9v9g",
    "name": "Sample Three",
    "owner": "tester",
    "description": "",
    "cover_url": "https://i.scdn.co/image/example",
    "track_count": 3,
    "total_duration_ms": 769612,
    "source": "embed",
    "possibly_truncated": False,
    "tracks": [
        {
            "position": 1,
            "spotify_id": "4uLU6hMCjMI75M1A2tKUQC",
            "title": "No Surprises",
            "artists": ["Radiohead"],
            "album": "",
            "duration_ms": 229120,
            "is_explicit": False,
            "cover_url": "",
        },
        {
            "position": 2,
            "spotify_id": "1Qrg8KqiBpW07V7PNxwwwL",
            "title": "Karma Police",
            "artists": ["Radiohead"],
            "album": "",
            "duration_ms": 264066,
            "is_explicit": False,
            "cover_url": "",
        },
        {
            "position": 3,
            "spotify_id": "7Bq03E1g1n5mS3r2bW1c9X",
            "title": "My Iron Lung",
            "artists": ["Radiohead"],
            "album": "",
            "duration_ms": 276426,
            "is_explicit": True,
            "cover_url": "",
        },
    ],
}


class FakeRunner:
    def __init__(self) -> None:
        self.run_id = "test-run-id"
        self.submitted: list = []
        self.cancelled: list = []
        self.cancel_result = True
        self.submit_error: Exception | None = None

    def submit(self, job_id, wait_seconds: float = 0.0) -> bool:
        if self.submit_error is not None:
            raise self.submit_error
        self.submitted.append(str(job_id))
        return True

    def cancel(self, job_id) -> bool:
        self.cancelled.append(str(job_id))
        return self.cancel_result

    def reconcile_job(self, job):
        return job

    def is_active(self, job_id) -> bool:
        return True

    def cancel_orphan(self, job_id) -> None:
        from downloader.services.runner import JobRunner

        JobRunner.cancel_orphan(self, job_id)


def response_bytes(response) -> bytes:
    if getattr(response, "streaming", False):
        return b"".join(response.streaming_content)
    return response.content


class ApiTestBase(TestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        clear_spotify_cache()
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.media_override = override_settings(MEDIA_ROOT=str(self.tmp / "media"))
        self.media_override.enable()
        self.addCleanup(self.media_override.disable)
        self.client = APIClient()
        self.runner = FakeRunner()
        runner_patch = mock.patch("downloader.views.get_runner", return_value=self.runner)
        self.get_runner_mock = runner_patch.start()
        self.addCleanup(runner_patch.stop)

    # -- factories ---------------------------------------------------------

    def make_job(self, tracks: list[dict] | None = None, **overrides) -> Job:
        tracks = tracks or [
            {
                "position": 1,
                "title": "One",
                "artists": ["Artist A"],
                "status": TrackStatus.COMPLETED,
                "filename": "01 - Artist A - One.mp3",
            },
            {"position": 2, "title": "Two", "artists": ["Artist B"], "status": TrackStatus.FAILED, "error": "No match"},
        ]
        defaults = {
            "playlist_url": SAMPLE_PLAYLIST["url"],
            "playlist_id": SAMPLE_PLAYLIST["id"],
            "playlist_name": "Sample Three",
            "playlist_owner": "tester",
            "cover_url": SAMPLE_PLAYLIST["cover_url"],
            "source": "embed",
            "status": JobStatus.PARTIAL,
            "run_id": self.runner.run_id,
            "total_tracks": len(tracks),
            "mp3_bitrate": "320k",
        }
        defaults.update(overrides)
        job = Job.objects.create(**defaults)
        for item in tracks:
            Track.objects.create(
                job=job,
                position=item.get("position", 1),
                title=item.get("title", "Song"),
                artists=item.get("artists", ["Artist"]),
                duration_ms=item.get("duration_ms", 180000),
                status=item.get("status", TrackStatus.QUEUED),
                error=item.get("error", ""),
                filename=item.get("filename", ""),
                file_size=item.get("file_size", 0),
            )
        return job

    def write_track_file(self, job: Job, track: Track, filename: str, data: bytes = b"ID3-test-audio") -> Path:
        tracks_dir = job.tracks_dir
        tracks_dir.mkdir(parents=True, exist_ok=True)
        path = tracks_dir / filename
        path.write_bytes(data)
        track.filename = filename
        track.file_size = len(data)
        track.status = TrackStatus.COMPLETED
        track.save(update_fields=["filename", "file_size", "status"])
        return path


class HealthAndIndexTests(ApiTestBase):
    def test_health(self):
        response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "ok")
        self.assertTrue(data["ffmpeg"])
        self.assertEqual(data["mp3_bitrate"], "320k")
        self.assertFalse(data["spotify_web_api"])

    def test_api_index_lists_endpoints(self):
        response = self.client.get("/api/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("jobs", response.json()["endpoints"])

    def test_unknown_api_path_returns_json_404(self):
        for path in ("/api/nope/", "/api", "/api/jobs/not-a-uuid/", "/api/tracks/123/download/"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.json()["code"], "not_found")

    def test_method_not_allowed_is_json(self):
        response = self.client.delete("/api/health/")
        self.assertEqual(response.status_code, 405)
        self.assertIn("detail", response.json())


class ResolveViewTests(ApiTestBase):
    def test_rejects_bad_input_without_calling_spotify(self):
        with mock.patch("downloader.views.get_playlist") as get_playlist:
            response = self.client.post("/api/resolve/", {"url": "not a link"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "invalid_url")
        get_playlist.assert_not_called()

    def test_rejects_non_playlist_link(self):
        response = self.client.post(
            "/api/resolve/",
            {"url": "https://open.spotify.com/track/3zOYmiNOuyDL0ClxJcEJ0T"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "not_a_playlist")

    def test_resolves_playlist_preview(self):
        with mock.patch("downloader.views.get_playlist", return_value=SAMPLE_PLAYLIST) as get_playlist:
            response = self.client.post("/api/resolve/", {"url": SAMPLE_PLAYLIST["url"]}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["name"], "Sample Three")
        self.assertEqual(len(response.json()["tracks"]), 3)
        get_playlist.assert_called_once_with(SAMPLE_PLAYLIST["id"])

    def test_maps_playlist_service_errors(self):
        from downloader.exceptions import PlaylistError

        with mock.patch(
            "downloader.views.get_playlist",
            side_effect=PlaylistError("Nope.", code="playlist_not_found", status_code=404),
        ):
            response = self.client.post("/api/resolve/", {"url": SAMPLE_PLAYLIST["url"]}, format="json")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), {"detail": "Nope.", "code": "playlist_not_found"})

    def test_requires_json_body(self):
        response = self.client.post("/api/resolve/", data="url=x", content_type="text/plain")
        self.assertEqual(response.status_code, 415)


class JobCreateTests(ApiTestBase):
    def test_lists_recent_jobs(self):
        newer = self.make_job(playlist_name="Newer")
        older = self.make_job(playlist_name="Older")
        Job.objects.filter(pk=older.pk).update(created_at=timezone.now() - timedelta(hours=2))
        response = self.client.get("/api/jobs/")
        self.assertEqual(response.status_code, 200)
        names = [item["playlist_name"] for item in response.json()]
        self.assertEqual(names[:2], ["Newer", "Older"])

    def test_create_job_builds_tracks_and_submits(self):
        with mock.patch("downloader.views.get_playlist", return_value=SAMPLE_PLAYLIST):
            response = self.client.post("/api/jobs/", {"url": SAMPLE_PLAYLIST["url"]}, format="json")
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data["playlist_name"], "Sample Three")
        self.assertEqual(data["status"], "queued")
        self.assertEqual(data["total_tracks"], 3)
        self.assertEqual(data["mp3_bitrate"], "320k")
        self.assertEqual(len(data["tracks"]), 3)
        self.assertEqual(
            [(t["position"], t["title"], t["artists"], t["status"]) for t in data["tracks"]],
            [
                (1, "No Surprises", ["Radiohead"], "queued"),
                (2, "Karma Police", ["Radiohead"], "queued"),
                (3, "My Iron Lung", ["Radiohead"], "queued"),
            ],
        )
        self.assertTrue(data["tracks"][2]["is_explicit"])
        self.assertEqual(self.runner.submitted, [data["id"]])
        job = Job.objects.get(pk=data["id"])
        self.assertEqual(job.run_id, self.runner.run_id)
        self.assertEqual(job.total_duration_ms, 769612)

    def test_create_job_rejects_empty_playlist(self):
        empty = dict(SAMPLE_PLAYLIST, tracks=[], track_count=0)
        with mock.patch("downloader.views.get_playlist", return_value=empty):
            response = self.client.post("/api/jobs/", {"url": SAMPLE_PLAYLIST["url"]}, format="json")
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["code"], "playlist_empty")
        self.assertFalse(Job.objects.exists())

    def test_create_job_enforces_track_limit(self):
        with mock.patch("downloader.views.get_playlist", return_value=SAMPLE_PLAYLIST):
            with override_settings(MAX_PLAYLIST_TRACKS=1):
                response = self.client.post("/api/jobs/", {"url": SAMPLE_PLAYLIST["url"]}, format="json")
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["code"], "playlist_too_large")
        self.assertFalse(Job.objects.exists())

    def test_create_job_reports_runner_failure(self):
        self.runner.submit_error = RuntimeError("executor shut down")
        with mock.patch("downloader.views.get_playlist", return_value=SAMPLE_PLAYLIST), mock.patch(
            "downloader.views.mark_job_crashed"
        ) as mark:
            response = self.client.post("/api/jobs/", {"url": SAMPLE_PLAYLIST["url"]}, format="json")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "runner_unavailable")
        mark.assert_called_once()


class JobDetailAndDeleteTests(ApiTestBase):
    def test_detail_returns_tracks_and_progress(self):
        job = self.make_job()
        response = self.client.get(f"/api/jobs/{job.id}/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["processed_tracks"], 2)
        self.assertEqual(data["completed_tracks"], 1)
        self.assertEqual(data["failed_tracks"], 1)
        self.assertEqual(data["progress_percent"], 100.0)
        self.assertEqual([t["position"] for t in data["tracks"]], [1, 2])
        self.assertEqual(data["tracks"][0]["download_url"], f"/api/tracks/{data['tracks'][0]['id']}/download/")
        self.assertIsNone(data["tracks"][1]["download_url"])
        self.assertTrue(data["zip_url"])

    def test_missing_job_returns_friendly_404(self):
        missing = "00000000-0000-0000-0000-000000000000"
        for method, path in (
            ("get", f"/api/jobs/{missing}/"),
            ("delete", f"/api/jobs/{missing}/"),
            ("get", f"/api/jobs/{missing}/download/"),
            ("post", f"/api/jobs/{missing}/cancel/"),
            ("post", f"/api/jobs/{missing}/retry/"),
        ):
            with self.subTest(method=method, path=path):
                response = getattr(self.client, method)(path)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.json()["code"], "job_not_found")
                self.assertIn("couldn't find that job", response.json()["detail"])

    def test_delete_terminal_job_removes_files(self):
        job = self.make_job()
        job.tracks_dir.mkdir(parents=True, exist_ok=True)
        (job.tracks_dir / "song.mp3").write_bytes(b"data")
        response = self.client.delete(f"/api/jobs/{job.id}/")
        self.assertEqual(response.status_code, 204)
        self.assertFalse(Job.objects.filter(pk=job.pk).exists())
        self.assertFalse(job.job_dir.exists())

    def test_delete_active_job_is_conflict(self):
        job = self.make_job(status=JobStatus.PROCESSING)
        response = self.client.delete(f"/api/jobs/{job.id}/")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "job_active")
        self.assertTrue(Job.objects.filter(pk=job.pk).exists())


class CancelTests(ApiTestBase):
    def test_cancel_active_job_requests_cancel(self):
        job = self.make_job(status=JobStatus.PROCESSING)
        response = self.client.post(f"/api/jobs/{job.id}/cancel/")
        self.assertEqual(response.status_code, 202)
        self.assertTrue(response.json()["cancel_requested"])
        self.assertEqual(self.runner.cancelled, [str(job.id)])
        job.refresh_from_db()
        self.assertTrue(job.cancel_requested)

    def test_cancel_orphan_job_without_worker(self):
        self.runner.cancel_result = False
        job = self.make_job(
            status=JobStatus.QUEUED,
            tracks=[
                {"position": 1, "title": "Done", "status": TrackStatus.COMPLETED},
                {"position": 2, "title": "Waiting", "status": TrackStatus.QUEUED},
                {"position": 3, "title": "Active", "status": TrackStatus.DOWNLOADING, "progress": 40},
            ],
        )
        response = self.client.post(f"/api/jobs/{job.id}/cancel/")
        self.assertEqual(response.status_code, 202)
        data = response.json()
        self.assertEqual(data["status"], "cancelled")
        statuses = {t["title"]: t["status"] for t in data["tracks"]}
        self.assertEqual(statuses, {"Done": "completed", "Waiting": "cancelled", "Active": "cancelled"})
        self.assertEqual(data["status_counts"]["cancelled"], 2)

    def test_cancel_finished_job_is_conflict(self):
        job = self.make_job(status=JobStatus.COMPLETED)
        response = self.client.post(f"/api/jobs/{job.id}/cancel/")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "job_not_active")


class RetryTests(ApiTestBase):
    def _retry_job(self):
        return self.make_job(
            status=JobStatus.PARTIAL,
            error="2 of 4 tracks didn't finish.",
            tracks=[
                {"position": 1, "title": "Ready", "status": TrackStatus.COMPLETED, "filename": "01 - A - Ready.mp3"},
                {"position": 2, "title": "Broke", "status": TrackStatus.FAILED, "error": "Boom"},
                {"position": 3, "title": "Stopped", "status": TrackStatus.CANCELLED},
                {"position": 4, "title": "Waiting", "status": TrackStatus.QUEUED},
            ],
        )

    def test_retry_resets_only_unfinished_tracks(self):
        job = self._retry_job()
        response = self.client.post(f"/api/jobs/{job.id}/retry/")
        self.assertEqual(response.status_code, 202)
        data = response.json()
        self.assertEqual(data["status"], "queued")
        self.assertEqual(data["error"], "")
        self.assertFalse(data["cancel_requested"])
        self.assertEqual(data["completed_tracks"], 1)
        self.assertEqual(data["failed_tracks"], 0)
        by_title = {t["title"]: t for t in data["tracks"]}
        self.assertEqual(by_title["Ready"]["status"], "completed")
        self.assertEqual(by_title["Ready"]["filename"], "01 - A - Ready.mp3")
        for title in ("Broke", "Stopped", "Waiting"):
            self.assertEqual(by_title[title]["status"], "queued")
            self.assertEqual(by_title[title]["error"], "")
        self.assertEqual(self.runner.submitted, [str(job.id)])
        job.refresh_from_db()
        self.assertEqual(job.status, JobStatus.QUEUED)
        self.assertIsNone(job.finished_at)

    def test_retry_active_job_is_conflict(self):
        job = self.make_job(status=JobStatus.PROCESSING)
        response = self.client.post(f"/api/jobs/{job.id}/retry/")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "job_active")

    def test_retry_with_nothing_to_retry_is_bad_request(self):
        job = self.make_job(
            status=JobStatus.COMPLETED,
            tracks=[{"position": 1, "title": "Done", "status": TrackStatus.COMPLETED}],
        )
        response = self.client.post(f"/api/jobs/{job.id}/retry/")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "nothing_to_retry")

    def test_retry_single_track_resets_job(self):
        job = self.make_job(
            status=JobStatus.FAILED,
            error="All failed",
            tracks=[
                {"position": 1, "title": "Broke", "status": TrackStatus.FAILED, "error": "No match"},
                {"position": 2, "title": "Meh", "status": TrackStatus.FAILED, "error": "Timeout"},
            ],
        )
        target = job.tracks.get(position=1)
        response = self.client.post(f"/api/tracks/{target.id}/retry/")
        self.assertEqual(response.status_code, 202)
        data = response.json()
        self.assertEqual(data["status"], "queued")
        by_title = {t["title"]: t for t in data["tracks"]}
        self.assertEqual(by_title["Broke"]["status"], "queued")
        self.assertEqual(by_title["Broke"]["error"], "")
        self.assertEqual(by_title["Meh"]["status"], "failed")
        self.assertEqual(self.runner.submitted, [str(job.id)])

    def test_retry_track_in_active_job_is_conflict(self):
        job = self.make_job(
            status=JobStatus.PROCESSING,
            tracks=[{"position": 1, "title": "Broke", "status": TrackStatus.FAILED, "error": "x"}],
        )
        target = job.tracks.first()
        response = self.client.post(f"/api/tracks/{target.id}/retry/")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "job_active")

    def test_retry_completed_track_is_bad_request(self):
        job = self.make_job(
            status=JobStatus.COMPLETED,
            tracks=[{"position": 1, "title": "Done", "status": TrackStatus.COMPLETED, "filename": "a.mp3"}],
        )
        target = job.tracks.first()
        response = self.client.post(f"/api/tracks/{target.id}/retry/")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "nothing_to_retry")

    def test_retry_unknown_track_is_404(self):
        response = self.client.post("/api/tracks/00000000-0000-0000-0000-000000000000/retry/")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["code"], "track_not_found")


class DownloadTests(ApiTestBase):
    def test_track_download(self):
        job = self.make_job()
        track = job.tracks.get(position=1)
        self.write_track_file(job, track, "01 - Artist A - One.mp3", b"ID3fake-mp3-bytes")
        response = self.client.get(f"/api/tracks/{track.id}/download/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "audio/mpeg")
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertIn("One.mp3", response["Content-Disposition"])
        self.assertEqual(response_bytes(response), b"ID3fake-mp3-bytes")

    def test_track_download_not_ready_and_missing_file(self):
        job = self.make_job()
        failed = job.tracks.get(position=2)
        response = self.client.get(f"/api/tracks/{failed.id}/download/")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "track_not_ready")

        completed = job.tracks.get(position=1)
        completed.filename = "gone.mp3"
        completed.status = TrackStatus.COMPLETED
        completed.save(update_fields=["filename", "status"])
        response = self.client.get(f"/api/tracks/{completed.id}/download/")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["code"], "file_missing")

    def test_job_zip_download(self):
        job = self.make_job(
            playlist_name="Road / Trip",
            tracks=[
                {"position": 1, "title": "One", "status": TrackStatus.COMPLETED},
                {"position": 2, "title": "Two", "status": TrackStatus.FAILED},
                {"position": 3, "title": "Three", "status": TrackStatus.COMPLETED},
            ],
        )
        one = job.tracks.get(position=1)
        three = job.tracks.get(position=3)
        self.write_track_file(job, one, "01 - A - One.mp3", b"first-file-content")
        self.write_track_file(job, three, "03 - A - Three.mp3", b"third-file-content")

        response = self.client.get(f"/api/jobs/{job.id}/download/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/zip")
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertIn("Road Trip - PlaylistDrop.zip", response["Content-Disposition"])
        self.assertEqual(response["Cache-Control"], "no-store")

        payload = response_bytes(response)
        archive = zipfile.ZipFile(io.BytesIO(payload))
        self.assertIsNone(archive.testzip())
        self.assertEqual(archive.namelist(), ["01 - A - One.mp3", "03 - A - Three.mp3"])
        self.assertEqual(archive.read("01 - A - One.mp3"), b"first-file-content")
        self.assertEqual(archive.read("03 - A - Three.mp3"), b"third-file-content")

    def test_job_zip_download_without_ready_tracks_is_404(self):
        job = self.make_job(
            tracks=[{"position": 1, "title": "One", "status": TrackStatus.FAILED}],
        )
        response = self.client.get(f"/api/jobs/{job.id}/download/")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["code"], "nothing_to_download")

    def test_job_zip_skips_completed_tracks_missing_on_disk(self):
        job = self.make_job(
            tracks=[
                {"position": 1, "title": "One", "status": TrackStatus.COMPLETED, "filename": "missing.mp3"},
                {"position": 2, "title": "Two", "status": TrackStatus.COMPLETED},
            ],
        )
        two = job.tracks.get(position=2)
        self.write_track_file(job, two, "02 - A - Two.mp3", b"present")
        response = self.client.get(f"/api/jobs/{job.id}/download/")
        self.assertEqual(response.status_code, 200)
        archive = zipfile.ZipFile(io.BytesIO(response_bytes(response)))
        self.assertEqual(archive.namelist(), ["02 - A - Two.mp3"])


class CleanupCommandTests(ApiTestBase):
    def test_cleanup_deletes_only_old_terminal_jobs(self):
        old = self.make_job(status=JobStatus.COMPLETED)
        old_dir = old.tracks_dir
        old_dir.mkdir(parents=True, exist_ok=True)
        (old_dir / "old.mp3").write_bytes(b"old")
        Job.objects.filter(pk=old.pk).update(finished_at=timezone.now() - timedelta(days=10))

        old_active = self.make_job(status=JobStatus.PROCESSING)
        Job.objects.filter(pk=old_active.pk).update(updated_at=timezone.now() - timedelta(days=30))

        recent = self.make_job(status=JobStatus.COMPLETED)
        Job.objects.filter(pk=recent.pk).update(finished_at=timezone.now() - timedelta(hours=2))

        out = io.StringIO()
        call_command("cleanup_jobs", "--days", "7", "--dry-run", stdout=out)
        self.assertIn("would be deleted", out.getvalue())
        self.assertTrue(Job.objects.filter(pk=old.pk).exists())

        out = io.StringIO()
        call_command("cleanup_jobs", "--days", "7", stdout=out)
        self.assertFalse(Job.objects.filter(pk=old.pk).exists())
        self.assertFalse(old.job_dir.exists())
        self.assertTrue(Job.objects.filter(pk=old_active.pk).exists())
        self.assertTrue(Job.objects.filter(pk=recent.pk).exists())


class SpaServingTests(SimpleTestCase):
    def setUp(self):
        super().setUp()
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.dist = self.tmp / "dist"
        (self.dist / "assets").mkdir(parents=True)
        (self.dist / "index.html").write_text("<!doctype html><title>PlaylistDrop SPA</title>", encoding="utf-8")
        (self.dist / "assets" / "app-abc.js").write_text("console.log('hi')", encoding="utf-8")
        (self.dist / "assets" / "app-abc.css").write_text("body{}", encoding="utf-8")
        (self.dist / "favicon.svg").write_text("<svg></svg>", encoding="utf-8")
        override = override_settings(FRONTEND_DIST=str(self.dist))
        override.enable()
        self.addCleanup(override.disable)
        self.client = Client()

    def test_root_and_client_routes_serve_index(self):
        for path in ("/", "/job/abc-123", "/some/deep/route", "/index.html"):
            with self.subTest(path=path):
                response = self.client.get(path)
                try:
                    self.assertEqual(response.status_code, 200)
                    self.assertIn("PlaylistDrop SPA", b"".join(response.streaming_content).decode())
                finally:
                    response.close()

    def test_static_assets_are_served_with_mime(self):
        response = self.client.get("/assets/app-abc.js")
        try:
            self.assertEqual(response.status_code, 200)
            self.assertIn("javascript", response["Content-Type"])
            self.assertIn("immutable", response["Cache-Control"])
            self.assertEqual(b"".join(response.streaming_content), b"console.log('hi')")
        finally:
            response.close()

        response = self.client.get("/favicon.svg")
        try:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], "image/svg+xml")
            self.assertEqual(b"".join(response.streaming_content), b"<svg></svg>")
        finally:
            response.close()

    def test_missing_asset_is_404_not_spa(self):
        response = self.client.get("/assets/missing.js")
        self.assertEqual(response.status_code, 404)

    def test_path_traversal_is_not_served(self):
        secret = self.tmp / "secret.txt"
        secret.write_text("top secret", encoding="utf-8")
        response = self.client.get("/..%2fsecret.txt")
        try:
            body = response.content if response.status_code != 200 else b"".join(response.streaming_content)
            self.assertNotIn(b"top secret", body)
        finally:
            response.close()

    def test_api_404_is_json_not_spa(self):
        response = self.client.get("/api/does-not-exist/")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["code"], "not_found")

    def test_post_to_spa_route_not_allowed(self):
        response = self.client.post("/")
        self.assertEqual(response.status_code, 405)

    @override_settings(FRONTEND_DIST="Z:\\definitely-missing-playlistdrop-dist")
    def test_missing_build_returns_helpful_503(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 503)
        self.assertIn(b"npm run build", response.content)
