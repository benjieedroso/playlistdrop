from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from django.test import SimpleTestCase, override_settings
from mutagen.id3 import APIC
from mutagen.mp3 import MP3

from downloader.services.files import (
    build_track_filename,
    build_zip_filename,
    convert_to_mp3,
    detect_image_mime,
    get_ffmpeg_exe,
    safe_rmtree,
    sanitize_filename_part,
    tag_mp3,
)

# Smallest valid 1x1 JPEG (enough for MIME sniffing and APIC embedding).
TINY_JPEG = bytes.fromhex(
    "ffd8ffe000104a46494600010100000100010000ffdb00430008060607060508070707"
    "0909080a0c140d0c0b0b0c1912130f141d1a1f1e1d1a1c1c20242e2720222c231c1c"
    "2837292c30313434341f27393d38323c2e333432ffc0000b080001000101011100ff"
    "c40014000100000000000000000000000000000009ffc4001410010000000000000000"
    "0000000000000000ffda0008010100003f00d2cf20ffd9"
)


class FilenameTests(SimpleTestCase):
    def test_sanitize_filename_part(self):
        self.assertEqual(sanitize_filename_part('A/B:C*D?"E<F>G|H'), "ABCDEFGH")
        self.assertEqual(sanitize_filename_part("  ..  "), "")
        self.assertEqual(sanitize_filename_part("", fallback="Fallback"), "Fallback")
        self.assertEqual(len(sanitize_filename_part("x" * 300, max_length=50)), 50)

    def test_build_track_filename(self):
        self.assertEqual(
            build_track_filename(1, ["Phoebe Bridgers"], "Kill Me"),
            "01 - Phoebe Bridgers - Kill Me.mp3",
        )
        self.assertEqual(
            build_track_filename(12, ["A", "B"], "Song: Part 1?"),
            "12 - A, B - Song Part 1.mp3",
        )
        self.assertEqual(
            build_track_filename(3, [], "???"),
            "03 - Unknown artist - Unknown title.mp3",
        )
        long_name = build_track_filename(5, ["A" * 80], "B" * 200)
        self.assertLessEqual(len(long_name), 175)
        self.assertTrue(long_name.endswith(".mp3"))

    def test_build_zip_filename(self):
        self.assertEqual(build_zip_filename("My / Playlist"), "My Playlist - PlaylistDrop.zip")
        self.assertEqual(build_zip_filename(""), "Spotify playlist - PlaylistDrop.zip")

    def test_detect_image_mime(self):
        self.assertEqual(detect_image_mime(TINY_JPEG), "image/jpeg")
        self.assertEqual(detect_image_mime(b"\x89PNG\r\n\x1a\nrest"), "image/png")
        self.assertEqual(detect_image_mime(b"RIFF1234WEBPrest"), "image/webp")
        self.assertEqual(detect_image_mime(b"GIF89a...."), "image/gif")
        self.assertEqual(detect_image_mime(b"plain"), "application/octet-stream")


class AudioConversionTests(SimpleTestCase):
    """Exercises the real bundled FFmpeg binary and mutagen tagging."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _make_silence(self, seconds: float = 1.0) -> Path:
        raw = self.tmp / "silence.m4a"
        result = subprocess.run(
            [
                get_ffmpeg_exe(),
                "-hide_banner",
                "-loglevel",
                "error",
                "-nostdin",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=44100:cl=stereo",
                "-t",
                str(seconds),
                "-c:a",
                "aac",
                str(raw),
            ],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(raw.is_file())
        return raw

    def test_ffmpeg_binary_exists(self):
        self.assertTrue(Path(get_ffmpeg_exe()).is_file())

    def test_convert_and_tag(self):
        raw = self._make_silence(1.2)
        out = self.tmp / "out.mp3"
        with override_settings(MP3_BITRATE_MODE="cbr", MP3_BITRATE="192k"):
            convert_to_mp3(raw, out)

        audio = MP3(str(out))
        self.assertAlmostEqual(audio.info.bitrate, 192000, delta=2)
        self.assertGreater(audio.info.length, 0.8)

        tag_mp3(
            out,
            title="Kill Me",
            artists=["Phoebe Bridgers", "Guest"],
            album="it gets dark at 5pm",
            track_number=2,
            total_tracks=4,
            cover_bytes=TINY_JPEG,
        )
        tagged = MP3(str(out))
        tags = tagged.tags
        self.assertEqual(tags["TIT2"].text, ["Kill Me"])
        # ID3v2.3 stores multiple values slash-separated.
        self.assertEqual(tags["TPE1"].text, ["Phoebe Bridgers/Guest"])
        self.assertEqual(tags["TALB"].text, ["it gets dark at 5pm"])
        self.assertEqual(tags["TRCK"].text, ["2/4"])
        pictures = [frame for frame in tags.values() if isinstance(frame, APIC)]
        self.assertEqual(len(pictures), 1)
        self.assertEqual(pictures[0].mime, "image/jpeg")
        self.assertEqual(bytes(pictures[0].data), TINY_JPEG)
        self.assertAlmostEqual(tagged.info.bitrate, 192000, delta=2)

    def test_convert_to_mp3_rejects_missing_input(self):
        with self.assertRaises(RuntimeError):
            convert_to_mp3(self.tmp / "nope.m4a", self.tmp / "out.mp3")

    def test_safe_rmtree_ignores_missing(self):
        target = self.tmp / "folder"
        (target / "nested").mkdir(parents=True)
        (target / "nested" / "file.txt").write_text("x")
        safe_rmtree(target)
        self.assertFalse(target.exists())
        safe_rmtree(target)  # no error the second time
