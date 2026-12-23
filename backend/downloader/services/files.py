"""File, FFmpeg, cover-art, and ID3 helpers for the download pipeline."""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

import requests
from mutagen.id3 import APIC, ID3, TALB, TIT2, TPE1, TRCK
from mutagen.mp3 import MP3

if TYPE_CHECKING:  # pragma: no cover
    from downloader.models import Job, Track

logger = logging.getLogger(__name__)

_INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_MAX_STEM_LENGTH = 170
_MAX_COVER_BYTES = 10 * 1024 * 1024

COVER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
    "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
}


@lru_cache(maxsize=1)
def get_ffmpeg_exe() -> str:
    """Path to FFmpeg, preferring a system install then the bundled binary."""
    path = shutil.which("ffmpeg")
    if path:
        return path

    try:
        import imageio_ffmpeg

        path = imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError, RuntimeError) as exc:
        raise RuntimeError(
            "ffmpeg not found. Install ffmpeg in PATH or install the imageio-ffmpeg package."
        ) from exc
    if not Path(path).is_file():
        raise RuntimeError(f"Bundled ffmpeg binary does not exist: {path}")
    return path


def detect_image_mime(data: bytes) -> str:
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    return "application/octet-stream"


def sanitize_filename_part(value: Any, max_length: int = 90, fallback: str = "") -> str:
    text = str(value or "").replace("\xa0", " ")
    text = _INVALID_FILENAME_CHARS.sub("", text)
    text = re.sub(r"\s+", " ", text).strip(" .")
    if len(text) > max_length:
        text = text[:max_length].rstrip(" .")
    return text or fallback


def build_track_filename(position: int, artists: list[str] | str, title: str) -> str:
    if isinstance(artists, str):
        artist_text = artists
    else:
        artist_text = ", ".join(str(a).strip() for a in artists if str(a).strip())
    artist_part = sanitize_filename_part(artist_text, 60, fallback="Unknown artist")
    title_part = sanitize_filename_part(title, 100, fallback="Unknown title")
    stem = f"{position:02d} - {artist_part} - {title_part}".strip(" .-")
    if len(stem) > _MAX_STEM_LENGTH:
        stem = stem[:_MAX_STEM_LENGTH].rstrip(" .-")
    return f"{stem}.mp3"


def build_zip_filename(playlist_name: str) -> str:
    name = sanitize_filename_part(playlist_name, 70, fallback="Spotify playlist")
    return f"{name} - PlaylistDrop.zip"


def fetch_cover(job: "Job") -> bytes | None:
    """Download and cache the playlist cover; returns JPEG/PNG bytes if possible."""
    dest = Path(job.cover_path)
    dest.parent.mkdir(parents=True, exist_ok=True)

    if dest.is_file():
        try:
            existing = dest.read_bytes()
            if existing and detect_image_mime(existing) in {"image/jpeg", "image/png"}:
                return existing
        except OSError:
            pass

    url = (job.cover_url or "").strip()
    if not url:
        return None

    try:
        response = requests.get(url, headers=COVER_HEADERS, timeout=(5, 15))
        if response.status_code != 200:
            logger.info("Cover download returned HTTP %s for job %s", response.status_code, job.id)
            return None
        content = response.content
        if not content or len(content) > _MAX_COVER_BYTES:
            return None
    except requests.RequestException as exc:
        logger.info("Cover download failed for job %s: %s", job.id, exc)
        return None

    mime = detect_image_mime(content)
    if mime in {"image/jpeg", "image/png"}:
        try:
            dest.write_bytes(content)
            return content
        except OSError as exc:
            logger.info("Could not cache cover for job %s: %s", job.id, exc)
            return content if mime in {"image/jpeg", "image/png"} else None

    # Unusual format (e.g. WebP): let FFmpeg transcode it to JPEG.
    try:
        raw_dest = dest.with_name("cover-source.bin")
        raw_dest.write_bytes(content)
        result = subprocess.run(
            [
                get_ffmpeg_exe(),
                "-hide_banner",
                "-loglevel",
                "error",
                "-nostdin",
                "-y",
                "-i",
                str(raw_dest),
                "-frames:v",
                "1",
                "-q:v",
                "2",
                str(dest),
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        raw_dest.unlink(missing_ok=True)
        if result.returncode == 0 and dest.is_file():
            data = dest.read_bytes()
            if detect_image_mime(data) == "image/jpeg":
                return data
    except (OSError, subprocess.SubprocessError) as exc:
        logger.info("Could not transcode cover for job %s: %s", job.id, exc)
    return None


def convert_to_mp3(raw_path: Path, output_path: Path) -> None:
    """Transcode any audio container to a clean MP3 using bundled FFmpeg.
    Uses VBR or CBR based on settings.MP3_BITRATE_MODE.
    """
    from django.conf import settings

    output_path.parent.mkdir(parents=True, exist_ok=True)

    command = [
        get_ffmpeg_exe(),
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-y",
        "-i",
        str(raw_path),
        "-vn",
        "-map_metadata",
        "-1",
        "-acodec",
        "libmp3lame",
        "-ar",
        "44100",
        "-id3v2_version",
        "3",
    ]

    if settings.MP3_BITRATE_MODE == "vbr":
        # VBR quality: 0=best (~245k), 2=transparent (~190k), 4=good (~165k), 9=worst (~65k)
        # VBR is 2-3x faster than CBR at equivalent quality
        command += ["-q:a", str(settings.MP3_VBR_QUALITY)]
    else:
        # CBR mode
        command += ["-b:a", settings.MP3_BITRATE]

    command.append(str(output_path))

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    if result.returncode != 0 or not output_path.is_file() or output_path.stat().st_size < 1024:
        detail = (result.stderr or "").strip().splitlines()[-1:] or ["unknown FFmpeg error"]
        raise RuntimeError(f"FFmpeg could not convert the audio: {detail[0][:300]}")


def tag_mp3(
    mp3_path: Path,
    *,
    title: str,
    artists: list[str],
    album: str,
    track_number: int,
    total_tracks: int,
    cover_bytes: bytes | None = None,
) -> None:
    """Write ID3v2.3 tags plus optional cover art with mutagen."""
    audio = MP3(str(mp3_path))
    if audio.tags is None:
        audio.add_tags()
    tags: ID3 = audio.tags  # type: ignore[assignment]

    artist_list = [str(a).strip() for a in artists if str(a).strip()] or ["Unknown artist"]
    tags.add(TIT2(encoding=1, text=[title.strip() or "Unknown title"]))
    tags.add(TPE1(encoding=1, text=artist_list))
    tags.add(TALB(encoding=1, text=[album.strip() or "PlaylistDrop"]))
    tags.add(TRCK(encoding=1, text=[f"{track_number}/{max(total_tracks, track_number)}"]))

    if cover_bytes:
        mime = detect_image_mime(cover_bytes)
        if mime in {"image/jpeg", "image/png"}:
            tags.add(
                APIC(
                    encoding=3,
                    mime=mime,
                    type=3,  # Cover (front)
                    desc="Cover",
                    data=cover_bytes,
                )
            )

    audio.save(v2_version=3)


def safe_rmtree(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)


def move_into_place(source: Path, destination: Path) -> None:
    """Atomically replace the destination (source and destination share a volume)."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    os.replace(source, destination)
