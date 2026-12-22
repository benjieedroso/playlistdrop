from __future__ import annotations

import json
from unittest import mock

import requests
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from downloader.exceptions import PlaylistError
from downloader.services import spotify
from downloader.services.spotify import (
    clear_spotify_cache,
    extract_playlist_id,
    get_playlist,
    split_artists,
)

PLAYLIST_ID = "37i9dQZF1DXcBWIGoYBM5M"


def _embed_html(entity: dict | None, status: int | None = None) -> str:
    page_props: dict = {}
    if status is not None:
        page_props["status"] = status
    if entity is not None:
        page_props["state"] = {"data": {"entity": entity}}
    payload = {"props": {"pageProps": page_props}}
    return (
        "<html><body><script id=\"__NEXT_DATA__\" type=\"application/json\">"
        + json.dumps(payload)
        + "</script></body></html>"
    )


def _entity(track_count: int = 2) -> dict:
    return {
        "type": "playlist",
        "name": "  Test   Playlist ",
        "subtitle": "Test Owner",
        "coverArt": {
            "sources": [
                {"url": "https://i.scdn.co/small.jpg"},
                {"url": "https://i.scdn.co/large.jpg"},
            ]
        },
        "trackList": [
            {
                "uri": f"spotify:track:trackid{index:015d}",
                "title": f"Song {index}",
                "subtitle": "Artist One, Artist Two",
                "duration": 180000 + index,
                "isExplicit": index == 2,
            }
            for index in range(1, track_count + 1)
        ]
        + [
            {"uri": "spotify:local:abc", "title": "Local File", "subtitle": "Someone"},
            {"uri": "spotify:track:empty", "title": "   ", "subtitle": "Nobody"},
        ],
    }


class ExtractPlaylistIdTests(SimpleTestCase):
    def test_accepts_share_urls_variants(self):
        cases = [
            f"https://open.spotify.com/playlist/{PLAYLIST_ID}",
            f"https://open.spotify.com/playlist/{PLAYLIST_ID}?si=abc123&nd=1",
            f"https://open.spotify.com/intl-de/playlist/{PLAYLIST_ID}",
            f"open.spotify.com/playlist/{PLAYLIST_ID}",
            f"  <https://open.spotify.com/playlist/{PLAYLIST_ID}>  ",
            f"spotify:playlist:{PLAYLIST_ID}",
            f"spotify:user:spotify:playlist:{PLAYLIST_ID}",
            PLAYLIST_ID,
            f"https://play.spotify.com/playlist/{PLAYLIST_ID}",
        ]
        for value in cases:
            with self.subTest(value=value):
                self.assertEqual(extract_playlist_id(value), PLAYLIST_ID)

    def test_rejects_invalid_inputs_with_friendly_messages(self):
        cases = {
            "": "invalid_url",
            None: "invalid_url",
            "hello world": "invalid_url",
            "https://example.com/playlist/" + PLAYLIST_ID: "invalid_url",
            "https://open.spotify.com/track/3zOYmiNOuyDL0ClxJcEJ0T": "not_a_playlist",
            "https://open.spotify.com/album/3zOYmiNOuyDL0ClxJcEJ0T": "not_a_playlist",
            "https://open.spotify.com/artist/3zOYmiNOuyDL0ClxJcEJ0T": "not_a_playlist",
            "https://open.spotify.com/playlist/too-short": "invalid_url",
            "https://open.spotify.com/playlist/" + "a" * 23: "invalid_url",
            "https://open.spotify.com/playlist/" + PLAYLIST_ID + "?x=" + "y" * 1300: "invalid_url",
        }
        for value, code in cases.items():
            with self.subTest(value=value):
                with self.assertRaises(PlaylistError) as ctx:
                    extract_playlist_id(value)  # type: ignore[arg-type]
                self.assertEqual(ctx.exception.code, code)
                self.assertTrue(ctx.exception.message)


class SplitArtistsTests(SimpleTestCase):
    def test_splits_commas_and_cleans_space(self):
        self.assertEqual(split_artists("Artist One, Artist Two"), ["Artist One", "Artist Two"])
        self.assertEqual(split_artists("  A\u00a0  B ,, C "), ["A B", "C"])
        self.assertEqual(split_artists(""), [])
        self.assertEqual(split_artists(None), [])  # type: ignore[arg-type]


class EmbedParserTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        clear_spotify_cache()

    def _response(self, text: str, status_code: int = 200):
        response = mock.Mock()
        response.status_code = status_code
        response.text = text
        return response

    @override_settings(SPOTIFY_CLIENT_ID="", SPOTIFY_CLIENT_SECRET="")
    def test_parses_embed_payload_and_skips_local_tracks(self):
        html = _embed_html(_entity(3))
        with mock.patch.object(spotify._SESSION, "get", return_value=self._response(html)) as get:
            playlist = get_playlist(PLAYLIST_ID, use_cache=False)

        get.assert_called_once()
        self.assertEqual(playlist["name"], "Test Playlist")
        self.assertEqual(playlist["owner"], "Test Owner")
        self.assertEqual(playlist["source"], "embed")
        self.assertEqual(playlist["cover_url"], "https://i.scdn.co/large.jpg")
        self.assertEqual(playlist["track_count"], 3)
        self.assertFalse(playlist["possibly_truncated"])
        self.assertEqual(playlist["total_duration_ms"], 180001 + 180002 + 180003)
        first = playlist["tracks"][0]
        self.assertEqual(first["position"], 1)
        self.assertEqual(first["title"], "Song 1")
        self.assertEqual(first["artists"], ["Artist One", "Artist Two"])
        self.assertEqual(first["spotify_id"], "trackid" + "0" * 14 + "1")
        self.assertFalse(first["is_explicit"])
        self.assertTrue(playlist["tracks"][1]["is_explicit"])

    @override_settings(SPOTIFY_CLIENT_ID="", SPOTIFY_CLIENT_SECRET="")
    def test_marks_truncated_at_embed_limit(self):
        html = _embed_html(_entity(100))
        with mock.patch.object(spotify._SESSION, "get", return_value=self._response(html)):
            playlist = get_playlist(PLAYLIST_ID, use_cache=False)
        self.assertEqual(playlist["track_count"], 100)
        self.assertTrue(playlist["possibly_truncated"])

    @override_settings(SPOTIFY_CLIENT_ID="", SPOTIFY_CLIENT_SECRET="")
    def test_not_found_and_empty_and_unreachable(self):
        not_found_html = _embed_html(None, status=404)
        with mock.patch.object(
            spotify._SESSION, "get", return_value=self._response(not_found_html)
        ):
            with self.assertRaises(PlaylistError) as ctx:
                get_playlist(PLAYLIST_ID, use_cache=False)
        self.assertEqual(ctx.exception.status_code, 404)
        self.assertEqual(ctx.exception.code, "playlist_not_found")

        empty_entity = {"type": "playlist", "name": "Empty", "subtitle": "x", "trackList": []}
        with mock.patch.object(
            spotify._SESSION, "get", return_value=self._response(_embed_html(empty_entity))
        ):
            with self.assertRaises(PlaylistError) as ctx:
                get_playlist(PLAYLIST_ID, use_cache=False)
        self.assertEqual(ctx.exception.status_code, 422)
        self.assertEqual(ctx.exception.code, "playlist_empty")

        with mock.patch.object(
            spotify._SESSION, "get", side_effect=requests.ConnectionError("offline")
        ), mock.patch.object(spotify.time, "sleep"):
            with self.assertRaises(PlaylistError) as ctx:
                get_playlist(PLAYLIST_ID, use_cache=False)
        self.assertEqual(ctx.exception.status_code, 503)
        self.assertEqual(ctx.exception.code, "spotify_unreachable")

    @override_settings(SPOTIFY_CLIENT_ID="", SPOTIFY_CLIENT_SECRET="")
    def test_server_error_response_is_unreachable(self):
        with mock.patch.object(
            spotify._SESSION, "get", return_value=self._response("oops", status_code=500)
        ), mock.patch.object(spotify.time, "sleep"):
            with self.assertRaises(PlaylistError) as ctx:
                get_playlist(PLAYLIST_ID, use_cache=False)
        self.assertEqual(ctx.exception.code, "spotify_unreachable")

    @override_settings(SPOTIFY_CLIENT_ID="", SPOTIFY_CLIENT_SECRET="")
    def test_caches_successful_lookup(self):
        html = _embed_html(_entity(2))
        with mock.patch.object(
            spotify._SESSION, "get", return_value=self._response(html)
        ) as get:
            first = get_playlist(PLAYLIST_ID)
            second = get_playlist(PLAYLIST_ID)
        self.assertEqual(get.call_count, 1)
        self.assertEqual(first["name"], second["name"])

    @override_settings(MAX_PLAYLIST_TRACKS=2)
    def test_respects_max_playlist_tracks(self):
        with mock.patch.object(
            spotify._SESSION, "get", return_value=self._response(_embed_html(_entity(3)))
        ):
            with self.assertRaises(PlaylistError) as ctx:
                get_playlist(PLAYLIST_ID, use_cache=False)
        self.assertEqual(ctx.exception.code, "playlist_too_large")
        self.assertEqual(ctx.exception.status_code, 422)

    @override_settings(SPOTIFY_CLIENT_ID="id", SPOTIFY_CLIENT_SECRET="secret")
    def test_falls_back_to_embed_when_web_api_unavailable(self):
        html = _embed_html(_entity(2))
        with mock.patch.object(
            spotify, "_fetch_via_api", side_effect=spotify._SpotifyApiUnavailable("nope")
        ), mock.patch.object(spotify._SESSION, "get", return_value=self._response(html)):
            playlist = get_playlist(PLAYLIST_ID, use_cache=False)
        self.assertEqual(playlist["source"], "embed")
        self.assertEqual(playlist["track_count"], 2)

    @override_settings(SPOTIFY_CLIENT_ID="id", SPOTIFY_CLIENT_SECRET="secret")
    def test_web_api_not_found_does_not_fall_back(self):
        with mock.patch.object(
            spotify, "_fetch_via_api", side_effect=PlaylistError("missing", code="playlist_not_found", status_code=404)
        ), mock.patch.object(spotify._SESSION, "get") as get:
            with self.assertRaises(PlaylistError) as ctx:
                get_playlist(PLAYLIST_ID, use_cache=False)
        get.assert_not_called()
        self.assertEqual(ctx.exception.status_code, 404)


class WebApiParserTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        clear_spotify_cache()

    @override_settings(SPOTIFY_CLIENT_ID="id", SPOTIFY_CLIENT_SECRET="secret", MAX_PLAYLIST_TRACKS=200)
    def test_builds_playlist_from_api_pages(self):
        meta = {
            "name": "API Playlist",
            "description": "Hello &amp; <b>welcome</b>",
            "images": [
                {"url": "https://img/small.jpg", "width": 64},
                {"url": "https://img/big.jpg", "width": 640},
            ],
            "owner": {"display_name": "Curator"},
            "tracks": {"total": 2},
        }
        page = {
            "total": 2,
            "items": [
                {
                    "item": {
                        "type": "track",
                        "id": "abc123",
                        "name": "First Song",
                        "duration_ms": 200000,
                        "explicit": True,
                        "artists": [{"name": "Singer A"}, {"name": "Singer B"}],
                        "album": {"name": "Album X", "images": [{"url": "https://img/cover.jpg", "width": 300}]},
                    }
                },
                {
                    "item": {
                        "type": "track",
                        "id": "local1",
                        "name": "Local Track",
                        "is_local": True,
                        "artists": [],
                    }
                },
            ],
        }

        def fake_api_get(path, params=None):
            if path == f"/playlists/{PLAYLIST_ID}":
                return meta
            return page

        with mock.patch.object(spotify, "_api_get", side_effect=fake_api_get):
            playlist = spotify._fetch_via_api(PLAYLIST_ID)

        self.assertEqual(playlist["name"], "API Playlist")
        self.assertEqual(playlist["owner"], "Curator")
        self.assertEqual(playlist["description"], "Hello & welcome")
        self.assertEqual(playlist["cover_url"], "https://img/big.jpg")
        self.assertEqual(playlist["source"], "spotify_api")
        self.assertEqual(playlist["track_count"], 1)
        self.assertFalse(playlist["possibly_truncated"])
        track = playlist["tracks"][0]
        self.assertEqual(track["title"], "First Song")
        self.assertEqual(track["artists"], ["Singer A", "Singer B"])
        self.assertEqual(track["album"], "Album X")
        self.assertEqual(track["cover_url"], "https://img/cover.jpg")
        self.assertTrue(track["is_explicit"])

    @override_settings(SPOTIFY_CLIENT_ID="id", SPOTIFY_CLIENT_SECRET="secret", MAX_PLAYLIST_TRACKS=5)
    def test_rejects_too_large_api_playlist_early(self):
        with mock.patch.object(
            spotify, "_api_get", return_value={"tracks": {"total": 6}}
        ):
            with self.assertRaises(PlaylistError) as ctx:
                spotify._fetch_via_api(PLAYLIST_ID)
        self.assertEqual(ctx.exception.code, "playlist_too_large")

    @override_settings(SPOTIFY_CLIENT_ID="id", SPOTIFY_CLIENT_SECRET="secret")
    def test_api_not_found_maps_to_playlist_not_found(self):
        with mock.patch.object(spotify, "_api_get", side_effect=spotify._SpotifyApiNotFound()):
            with self.assertRaises(PlaylistError) as ctx:
                spotify._fetch_via_api(PLAYLIST_ID)
        self.assertEqual(ctx.exception.status_code, 404)
