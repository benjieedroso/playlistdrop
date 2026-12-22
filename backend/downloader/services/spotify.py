"""Read public Spotify playlist metadata.

Two strategies are supported:

1. Optional Spotify Web API (when SPOTIFY_CLIENT_ID / SPOTIFY_CLIENT_SECRET are
   configured). This returns exact artist/album metadata and every track of
   playlists longer than 100 tracks.
2. The public Spotify embed widget, which needs no credentials and covers
   playlists up to 100 tracks. It is the zero-configuration default.
"""

from __future__ import annotations

import base64
import html
import json
import logging
import re
import threading
import time
from typing import Any
from urllib.parse import unquote, urlparse

import requests
from django.conf import settings
from django.core.cache import cache

from downloader.exceptions import PlaylistError

logger = logging.getLogger(__name__)

SPOTIFY_ID_RE = re.compile(r"^[A-Za-z0-9]{22}$")
SPOTIFY_URI_RE = re.compile(r"spotify:(?:user:[^:]+:)?playlist:([A-Za-z0-9]{22})")
SPOTIFY_PATH_RE = re.compile(r"/playlist/([A-Za-z0-9]{22})(?:/|$)")
NEXT_DATA_RE = re.compile(
    r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.IGNORECASE | re.DOTALL
)

SPOTIFY_HOSTS = {
    "open.spotify.com",
    "play.spotify.com",
    "spotify.com",
    "www.spotify.com",
    "embed.spotify.com",
}
EMBED_URL = "https://open.spotify.com/embed/playlist/{playlist_id}"
WEB_API_BASE = "https://api.spotify.com/v1"
TOKEN_URL = "https://accounts.spotify.com/api/token"
EMBED_TRACK_LIMIT = 100
CACHE_TIMEOUT = 600

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

_SESSION = requests.Session()
_TOKEN_LOCK = threading.Lock()
_TOKEN: dict[str, Any] = {"access_token": None, "expires_at": 0.0}

# Error messages are intentionally user-facing.
MSG_NOT_FOUND = (
    "We couldn't open that playlist. It may be private, deleted, or "
    "region-restricted. Make sure it's public and try again."
)
MSG_EMPTY = "This playlist is empty, or its tracks aren't available to read."
MSG_UNREACHABLE = (
    "Couldn't reach Spotify right now. Check your internet connection and try again."
)


class _SpotifyApiUnavailable(Exception):
    """Internal signal: fall back to the embed widget."""


class _SpotifyApiNotFound(Exception):
    """Internal signal: the Web API says the playlist does not exist."""


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    return " ".join(str(value).replace("\xa0", " ").split()).strip()


def split_artists(value: str) -> list[str]:
    """Split the embed widget's combined artist subtitle into a list."""
    value = clean_text(value)
    if not value:
        return []
    parts = [clean_text(part) for part in re.split(r",\s*", value)]
    return [part for part in parts if part]


def extract_playlist_id(raw_url: str | None) -> str:
    """Extract a 22-character playlist ID from a URL, URI, or bare ID."""
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise PlaylistError(
            "Paste a Spotify playlist link to get started.", code="invalid_url"
        )

    value = raw_url.strip().strip("<>").strip()
    if len(value) > 1200:
        raise PlaylistError(
            "That link is too long to be a Spotify playlist link.", code="invalid_url"
        )

    if SPOTIFY_ID_RE.match(value):
        return value

    uri_match = SPOTIFY_URI_RE.search(value)
    if uri_match:
        return uri_match.group(1)

    candidate = value if re.match(r"^[a-z][a-z0-9+.-]*://", value, re.I) else f"https://{value}"
    try:
        parsed = urlparse(candidate)
        host = (parsed.hostname or "").lower().rstrip(".")
        path = unquote(parsed.path)
    except ValueError as exc:
        raise PlaylistError(
            "That doesn't look like a valid Spotify playlist link.", code="invalid_url"
        ) from exc

    if host not in SPOTIFY_HOSTS:
        raise PlaylistError(
            "That doesn't look like a Spotify playlist link. It should start with "
            "open.spotify.com/playlist/…",
            code="invalid_url",
        )

    path_match = SPOTIFY_PATH_RE.search(path)
    if path_match:
        return path_match.group(1)

    if any(segment in path for segment in ("/album/", "/track/", "/artist/", "/show/", "/episode/")):
        raise PlaylistError(
            "That link points to a single track, album, or artist. Paste a playlist "
            "link instead.",
            code="not_a_playlist",
        )

    raise PlaylistError(
        "That link doesn't contain a playlist. In Spotify, open the playlist, click "
        "Share → Copy link to playlist, and paste it here.",
        code="invalid_url",
    )


def _pick_embed_cover(entity: dict[str, Any]) -> str:
    sources = (entity.get("coverArt") or {}).get("sources") or []
    urls = [clean_text(item.get("url")) for item in sources if item.get("url")]
    if urls:
        return urls[-1]
    images = (entity.get("visualIdentity") or {}).get("image") or []
    sized = [
        (int(item.get("maxWidth") or item.get("maxHeight") or 0), clean_text(item.get("url")))
        for item in images
        if item.get("url")
    ]
    if sized:
        return max(sized, key=lambda pair: pair[0])[1]
    return ""


def _parse_embed_tracks(entity: dict[str, Any], playlist_id: str) -> list[dict[str, Any]]:
    tracks: list[dict[str, Any]] = []
    for raw in entity.get("trackList") or []:
        if not isinstance(raw, dict):
            continue
        if raw.get("entityType") not in (None, "track"):
            continue
        title = clean_text(raw.get("title"))
        if not title:
            continue
        uri = clean_text(raw.get("uri"))
        spotify_id = uri.rsplit(":", 1)[-1] if uri.startswith("spotify:track:") else ""
        if not spotify_id and uri.startswith("spotify:local:"):
            continue
        artists = split_artists(raw.get("subtitle") or "")
        duration_ms = raw.get("duration") or 0
        try:
            duration_ms = max(0, int(duration_ms))
        except (TypeError, ValueError):
            duration_ms = 0
        tracks.append(
            {
                "position": len(tracks) + 1,
                "spotify_id": spotify_id,
                "title": title[:500],
                "artists": [a[:200] for a in artists] or ["Unknown artist"],
                "album": "",
                "duration_ms": duration_ms,
                "is_explicit": bool(raw.get("isExplicit")),
                "cover_url": "",
            }
        )
    return tracks


def _fetch_via_embed(playlist_id: str) -> dict[str, Any]:
    url = EMBED_URL.format(playlist_id=playlist_id)
    response: requests.Response | None = None
    last_error: Exception | None = None

    for attempt in range(3):
        try:
            response = _SESSION.get(url, headers=BROWSER_HEADERS, timeout=(6, 18))
        except requests.RequestException as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(0.6 * (attempt + 1))
                continue
            break

        if response.status_code in (429, 500, 502, 503, 504):
            last_error = RuntimeError(f"Spotify responded with HTTP {response.status_code}")
            if attempt < 2:
                time.sleep(0.8 * (attempt + 1))
                continue
        break

    if response is None:
        logger.warning("Spotify embed request failed: %s", last_error)
        raise PlaylistError(MSG_UNREACHABLE, code="spotify_unreachable", status_code=503)

    if response.status_code == 404:
        raise PlaylistError(MSG_NOT_FOUND, code="playlist_not_found", status_code=404)
    if response.status_code != 200:
        logger.warning("Spotify embed returned HTTP %s for %s", response.status_code, playlist_id)
        raise PlaylistError(MSG_UNREACHABLE, code="spotify_unreachable", status_code=503)

    match = NEXT_DATA_RE.search(response.text)
    if not match:
        logger.warning("Spotify embed page had no __NEXT_DATA__ for %s", playlist_id)
        raise PlaylistError(MSG_NOT_FOUND, code="playlist_not_found", status_code=404)

    try:
        data = json.loads(match.group(1))
    except (ValueError, TypeError) as exc:
        logger.warning("Spotify embed JSON parse failed for %s: %s", playlist_id, exc)
        raise PlaylistError(MSG_UNREACHABLE, code="spotify_unreachable", status_code=503) from exc

    page_props = (data.get("props") or {}).get("pageProps") or {}
    state = page_props.get("state")
    entity = None
    if isinstance(state, dict):
        entity = ((state.get("data") or {}).get("entity")) or None

    if not isinstance(entity, dict) or entity.get("type") != "playlist":
        if page_props.get("status") == 404:
            raise PlaylistError(MSG_NOT_FOUND, code="playlist_not_found", status_code=404)
        raise PlaylistError(MSG_NOT_FOUND, code="playlist_not_found", status_code=404)

    tracks = _parse_embed_tracks(entity, playlist_id)
    if not tracks:
        raise PlaylistError(MSG_EMPTY, code="playlist_empty", status_code=422)

    name = clean_text(entity.get("name") or entity.get("title")) or "Untitled playlist"
    owner = clean_text(entity.get("subtitle")) or "Spotify"

    return {
        "id": playlist_id,
        "url": f"https://open.spotify.com/playlist/{playlist_id}",
        "name": name[:300],
        "owner": owner[:300],
        "description": "",
        "cover_url": _pick_embed_cover(entity),
        "track_count": len(tracks),
        "total_duration_ms": sum(track["duration_ms"] for track in tracks),
        "source": "embed",
        "possibly_truncated": len(tracks) >= EMBED_TRACK_LIMIT,
        "tracks": tracks,
    }


# ---------------------------------------------------------------------------
# Optional Spotify Web API path
# ---------------------------------------------------------------------------


def _get_api_token() -> str:
    client_id = settings.SPOTIFY_CLIENT_ID
    client_secret = settings.SPOTIFY_CLIENT_SECRET
    if not client_id or not client_secret:
        raise _SpotifyApiUnavailable("missing credentials")

    with _TOKEN_LOCK:
        now = time.time()
        if _TOKEN["access_token"] and now < _TOKEN["expires_at"] - 60:
            return str(_TOKEN["access_token"])

        basic = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode("ascii")
        try:
            response = requests.post(
                TOKEN_URL,
                data={"grant_type": "client_credentials"},
                headers={"Authorization": f"Basic {basic}", "Accept": "application/json"},
                timeout=(6, 15),
            )
        except requests.RequestException as exc:
            raise _SpotifyApiUnavailable(f"token request failed: {exc}") from exc

        if response.status_code != 200:
            raise _SpotifyApiUnavailable(
                f"token endpoint returned HTTP {response.status_code}"
            )
        try:
            payload = response.json()
            token = payload["access_token"]
            expires_in = int(payload.get("expires_in", 3600))
        except (ValueError, KeyError, TypeError) as exc:
            raise _SpotifyApiUnavailable("malformed token response") from exc

        _TOKEN["access_token"] = token
        _TOKEN["expires_at"] = now + expires_in
        return str(token)


def _api_get(path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    url = f"{WEB_API_BASE}{path}"
    for attempt in range(2):
        token = _get_api_token()
        try:
            response = requests.get(
                url,
                params=params,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/json",
                    "User-Agent": BROWSER_HEADERS["User-Agent"],
                },
                timeout=(6, 20),
            )
        except requests.RequestException as exc:
            raise _SpotifyApiUnavailable(f"request failed: {exc}") from exc

        if response.status_code == 401 and attempt == 0:
            with _TOKEN_LOCK:
                _TOKEN["access_token"] = None
                _TOKEN["expires_at"] = 0.0
            continue
        if response.status_code == 404:
            raise _SpotifyApiNotFound()
        if response.status_code != 200:
            raise _SpotifyApiUnavailable(f"HTTP {response.status_code} for {path}")
        try:
            return response.json()
        except ValueError as exc:
            raise _SpotifyApiUnavailable("invalid JSON response") from exc

    raise _SpotifyApiUnavailable("unauthorized after token refresh")


def _clean_description(value: Any) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    return clean_text(html.unescape(text))[:500]


def _fetch_via_api(playlist_id: str) -> dict[str, Any]:
    try:
        meta = _api_get(f"/playlists/{playlist_id}")
    except _SpotifyApiNotFound as exc:
        raise PlaylistError(MSG_NOT_FOUND, code="playlist_not_found", status_code=404) from exc

    total_reported = int(((meta.get("tracks") or {}).get("total")) or 0)
    if total_reported > settings.MAX_PLAYLIST_TRACKS:
        raise PlaylistError(
            f"This playlist has {total_reported} tracks, but PlaylistDrop is limited to "
            f"{settings.MAX_PLAYLIST_TRACKS} tracks per job. Raise MAX_PLAYLIST_TRACKS "
            "in your .env file to allow more.",
            code="playlist_too_large",
            status_code=422,
        )

    raw_items: list[dict[str, Any]] = []
    offset = 0
    while True:
        try:
            page = _api_get(
                f"/playlists/{playlist_id}/tracks", {"limit": 100, "offset": offset}
            )
        except _SpotifyApiNotFound as exc:
            raise PlaylistError(MSG_NOT_FOUND, code="playlist_not_found", status_code=404) from exc

        items = page.get("items") or []
        raw_items.extend(items)
        offset += len(items)
        page_total = int(page.get("total") or total_reported or 0)
        if not items or len(items) < 100 or offset >= page_total:
            break
        if offset >= settings.MAX_PLAYLIST_TRACKS:
            break

    tracks: list[dict[str, Any]] = []
    for wrapper in raw_items:
        item = wrapper.get("item") if isinstance(wrapper, dict) and "item" in wrapper else wrapper
        if not isinstance(item, dict):
            continue
        if item.get("type") not in (None, "track") or item.get("is_local"):
            continue
        title = clean_text(item.get("name"))
        if not title:
            continue
        artists = [
            clean_text(artist.get("name"))
            for artist in (item.get("artists") or [])
            if isinstance(artist, dict) and clean_text(artist.get("name"))
        ]
        album = item.get("album") or {}
        images = album.get("images") or []
        cover = ""
        sized = [
            (int(img.get("width") or 0), clean_text(img.get("url")))
            for img in images
            if isinstance(img, dict) and img.get("url")
        ]
        if sized:
            cover = max(sized, key=lambda pair: pair[0])[1]

        tracks.append(
            {
                "position": len(tracks) + 1,
                "spotify_id": clean_text(item.get("id")),
                "title": title[:500],
                "artists": [a[:200] for a in artists] or ["Unknown artist"],
                "album": clean_text(album.get("name"))[:300],
                "duration_ms": max(0, int(item.get("duration_ms") or 0)),
                "is_explicit": bool(item.get("explicit")),
                "cover_url": cover,
            }
        )

    if len(tracks) > settings.MAX_PLAYLIST_TRACKS:
        raise PlaylistError(
            f"This playlist has more than {settings.MAX_PLAYLIST_TRACKS} readable tracks. "
            "Raise MAX_PLAYLIST_TRACKS in your .env file to allow more.",
            code="playlist_too_large",
            status_code=422,
        )
    if not tracks:
        raise PlaylistError(MSG_EMPTY, code="playlist_empty", status_code=422)

    images = meta.get("images") or []
    sized_covers = [
        (int(img.get("width") or 0), clean_text(img.get("url")))
        for img in images
        if isinstance(img, dict) and img.get("url")
    ]
    cover_url = max(sized_covers, key=lambda pair: pair[0])[1] if sized_covers else ""
    owner = clean_text((meta.get("owner") or {}).get("display_name")) or "Spotify"
    name = clean_text(meta.get("name")) or "Untitled playlist"

    return {
        "id": playlist_id,
        "url": f"https://open.spotify.com/playlist/{playlist_id}",
        "name": name[:300],
        "owner": owner[:300],
        "description": _clean_description(meta.get("description")),
        "cover_url": cover_url,
        "track_count": len(tracks),
        "total_duration_ms": sum(track["duration_ms"] for track in tracks),
        "source": "spotify_api",
        "possibly_truncated": False,
        "tracks": tracks,
    }


def get_playlist(playlist_id: str, *, use_cache: bool = True) -> dict[str, Any]:
    """Return normalized playlist metadata, caching successful lookups briefly."""
    cache_key = f"playlistdrop:playlist:{playlist_id}"
    if use_cache:
        cached = cache.get(cache_key)
        if cached:
            return cached

    playlist: dict[str, Any] | None = None
    if settings.SPOTIFY_CLIENT_ID and settings.SPOTIFY_CLIENT_SECRET:
        try:
            playlist = _fetch_via_api(playlist_id)
        except PlaylistError:
            raise
        except _SpotifyApiUnavailable as exc:
            logger.warning(
                "Spotify Web API unavailable (%s); falling back to public embed.", exc
            )
        except Exception:  # noqa: BLE001 - never fail because the optional API broke
            logger.exception("Unexpected Spotify Web API error; falling back to embed.")

    if playlist is None:
        playlist = _fetch_via_embed(playlist_id)

    if playlist["track_count"] > settings.MAX_PLAYLIST_TRACKS:
        raise PlaylistError(
            f"This playlist has {playlist['track_count']} tracks, but PlaylistDrop is "
            f"limited to {settings.MAX_PLAYLIST_TRACKS} tracks per job. Raise "
            "MAX_PLAYLIST_TRACKS in your .env file to allow more.",
            code="playlist_too_large",
            status_code=422,
        )

    if use_cache:
        cache.set(cache_key, playlist, CACHE_TIMEOUT)
    return playlist


def clear_spotify_cache() -> None:
    """Testing helper."""
    with _TOKEN_LOCK:
        _TOKEN["access_token"] = None
        _TOKEN["expires_at"] = 0.0
