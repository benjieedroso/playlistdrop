"""Score YouTube search candidates against Spotify track metadata.

The goal is to pick the official/original recording rather than a cover,
karaoke version, sped-up edit, or unrelated video with a similar title.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from typing import Any

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

# Words that add little to matching and mostly appear in YouTube boilerplate
# ("Official Video", "Lyrics", "Remastered 2011", "feat. X", ...).
_STOPWORDS = {
    "a",
    "an",
    "and",
    "the",
    "of",
    "to",
    "in",
    "on",
    "for",
    "with",
    "by",
    "from",
    "at",
    "or",
    "is",
    "it",
    "this",
    "that",
    "feat",
    "ft",
    "featuring",
    "official",
    "video",
    "audio",
    "lyric",
    "lyrics",
    "visualizer",
    "visualiser",
    "music",
    "hd",
    "hq",
    "4k",
    "explicit",
    "clean",
    "remaster",
    "remastered",
    "anniversary",
    "deluxe",
    "edition",
    "bonus",
    "prod",
    "prodby",
}

# Extra/alternate versions to avoid when the Spotify title does not mention them.
_PENALTY_PHRASES: list[tuple[str, float]] = [
    ("karaoke", -12.0),
    ("reaction", -10.0),
    ("tutorial", -10.0),
    ("parody", -10.0),
    ("tribute", -8.0),
    ("nightcore", -9.0),
    ("sped up", -9.0),
    ("speed up", -9.0),
    ("8d audio", -9.0),
    ("mashup", -8.0),
    ("acapella", -8.0),
    ("a cappella", -8.0),
    ("cover", -6.5),
    ("slowed", -6.0),
    ("reverb", -5.0),
    ("instrumental", -6.0),
    ("remix", -4.5),
    ("bootleg", -5.0),
    ("live", -2.5),
    ("acoustic", -2.5),
    ("piano version", -3.0),
    ("guitar version", -3.0),
    ("demo", -3.0),
]


def normalize_text(value: Any) -> str:
    """Lowercase, strip accents, and collapse everything to space-separated words."""
    if value is None:
        return ""
    text = unicodedata.normalize("NFKD", str(value))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower().replace("&", " and ").replace("’", "'")
    text = re.sub(r"['`]", "", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def tokenize(value: Any) -> list[str]:
    normalized = normalize_text(value)
    return normalized.split() if normalized else []


def content_tokens(value: Any) -> set[str]:
    return {token for token in tokenize(value) if token not in _STOPWORDS}


def _has_phrase(normalized_text: str, phrase: str) -> bool:
    return f" {phrase} " in f" {normalized_text} "


def score_candidate(track: dict[str, Any], candidate: dict[str, Any]) -> float:
    """Return a relevance score; higher is better."""
    title_tokens = content_tokens(track.get("title"))
    artist_tokens: set[str] = set()
    for artist in track.get("artists") or []:
        artist_tokens |= content_tokens(artist)

    candidate_title_raw = str(candidate.get("title") or "")
    candidate_title_norm = normalize_text(candidate_title_raw)
    candidate_title_tokens = content_tokens(candidate_title_raw)
    channel_raw = str(
        candidate.get("channel") or candidate.get("uploader") or candidate.get("creator") or ""
    )
    channel_norm = normalize_text(channel_raw)
    channel_tokens = content_tokens(channel_raw)

    score = 0.0

    # --- Title similarity -------------------------------------------------
    if title_tokens:
        overlap = len(title_tokens & candidate_title_tokens) / len(title_tokens)
        score += 7.0 * overlap
        if overlap >= 0.999:
            score += 2.0

    # --- Artist similarity (in title or channel name) ---------------------
    if artist_tokens:
        haystack = candidate_title_tokens | channel_tokens
        overlap = len(artist_tokens & haystack) / len(artist_tokens)
        score += 4.5 * overlap
        if overlap >= 0.999:
            score += 1.0

    # --- Duration similarity ---------------------------------------------
    track_duration = float(track.get("duration_ms") or 0) / 1000.0
    candidate_duration_raw = candidate.get("duration")
    try:
        candidate_duration = float(candidate_duration_raw) if candidate_duration_raw else 0.0
    except (TypeError, ValueError):
        candidate_duration = 0.0

    if track_duration > 0 and candidate_duration > 0:
        diff = abs(candidate_duration - track_duration)
        tolerance = max(4.0, min(12.0, track_duration * 0.03))
        if diff <= tolerance:
            score += 5.5
        elif diff <= 15:
            score += 2.5
        elif diff <= 30:
            score += 0.0
        elif diff <= 60:
            score -= 3.0
        else:
            score -= 9.0

    # --- Helpful signals --------------------------------------------------
    if "topic" in channel_norm:
        score += 1.3
    if "official audio" in candidate_title_norm or "audio oficial" in candidate_title_norm:
        score += 0.8
    if "official video" in candidate_title_norm or "music video" in candidate_title_norm:
        score += 0.4
    if "lyrics" in candidate_title_norm or "lyric video" in candidate_title_norm:
        score += 0.15
    artists = [str(artist) for artist in (track.get("artists") or []) if str(artist).strip()]
    primary_artist_norm = normalize_text(artists[0]) if artists else ""
    if candidate_title_norm and channel_norm and primary_artist_norm and primary_artist_norm in channel_norm:
        score += 0.8

    # --- Penalize alternate versions not present in the Spotify title -----
    spotify_title_norm = normalize_text(track.get("title"))
    for phrase, penalty in _PENALTY_PHRASES:
        if _has_phrase(candidate_title_norm, phrase) and not _has_phrase(spotify_title_norm, phrase):
            score += penalty

    return round(score, 3)


def candidate_from_search_entry(entry: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(entry, dict):
        return None
    video_id = str(entry.get("id") or "").strip()
    title = " ".join(str(entry.get("title") or "").split()).strip()
    if not video_id or not title:
        return None
    channel = (
        entry.get("channel")
        or entry.get("uploader")
        or entry.get("creator")
        or entry.get("channel_name")
        or ""
    )
    duration = entry.get("duration")
    if duration is None and entry.get("duration_string"):
        duration = _parse_duration_string(str(entry["duration_string"]))
    return {
        "id": video_id,
        "title": title,
        "duration": duration,
        "channel": " ".join(str(channel).split()).strip(),
        "url": f"https://www.youtube.com/watch?v={video_id}",
        "thumbnail": entry.get("thumbnail") or "",
    }


def _parse_duration_string(value: str) -> float | None:
    try:
        parts = [int(part) for part in value.split(":")]
    except ValueError:
        return None
    seconds = 0
    for part in parts:
        seconds = seconds * 60 + part
    return float(seconds)


def parse_search_results(info: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not isinstance(info, dict):
        return []
    candidates: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in info.get("entries") or []:
        candidate = candidate_from_search_entry(entry)
        if candidate and candidate["id"] not in seen:
            seen.add(candidate["id"])
            candidates.append(candidate)
    return candidates


def rank_candidates(
    track: dict[str, Any], candidates: list[dict[str, Any]], top_n: int = 3
) -> list[dict[str, Any]]:
    """Attach scores and return the best candidates to attempt in order."""
    scored: list[dict[str, Any]] = []
    for candidate in candidates:
        enriched = dict(candidate)
        enriched["score"] = score_candidate(track, candidate)
        scored.append(enriched)
    scored.sort(key=lambda item: item["score"], reverse=True)
    if not scored:
        return []
    # Keep the best result even if everything scored poorly, then include only
    # plausible alternatives for retries.
    return [scored[0]] + [item for item in scored[1:top_n] if item["score"] >= -1.5]


def build_search_query(track: dict[str, Any]) -> str:
    title = " ".join(str(track.get("title") or "").split()).strip()
    artists = track.get("artists") or []
    artist_line = ", ".join(str(a).strip() for a in artists if str(a).strip())
    if artist_line:
        return f"{artist_line} - {title} audio"
    return f"{title} audio"


# ---------------------------------------------------------------------------
# Optional YouTube Data API v3 search (faster, structured, quota-limited)
# ---------------------------------------------------------------------------

YOUTUBE_API_URL = "https://www.googleapis.com/youtube/v3/search"


def search_youtube_api(query: str, max_results: int = 4) -> list[dict[str, Any]]:
    """Search YouTube using Data API v3. Returns empty list if unavailable."""
    api_key = getattr(settings, "YOUTUBE_API_KEY", "").strip()
    if not api_key:
        return []

    try:
        response = requests.get(
            YOUTUBE_API_URL,
            params={
                "part": "snippet",
                "q": query,
                "type": "video",
                "maxResults": max_results,
                "videoCategoryId": "10",  # Music category
                "key": api_key,
            },
            timeout=(5, 15),
        )
        if response.status_code == 403:
            logger.warning("YouTube API quota exceeded or key invalid; falling back to yt-dlp")
            return []
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as exc:
        logger.warning("YouTube API request failed: %s; falling back to yt-dlp", exc)
        return []
    except Exception as exc:  # noqa: BLE001
        logger.warning("YouTube API unexpected error: %s; falling back to yt-dlp", exc)
        return []

    candidates: list[dict[str, Any]] = []
    for item in data.get("items", []):
        snippet = item.get("snippet", {})
        video_id = item.get("id", {}).get("videoId")
        if not video_id:
            continue
        candidates.append(
            {
                "id": video_id,
                "title": snippet.get("title", ""),
                "duration": None,  # API doesn't return duration in search; would need videos.list
                "channel": snippet.get("channelTitle", ""),
                "url": f"https://www.youtube.com/watch?v={video_id}",
                "thumbnail": (snippet.get("thumbnails", {}).get("high") or {}).get("url", ""),
            }
        )
    return candidates


def search_youtube_hybrid(query: str, max_results: int = 4) -> list[dict[str, Any]]:
    """
    Try YouTube Data API first, fall back to yt-dlp search.
    Returns candidates compatible with rank_candidates().
    """
    # Try API first (fast, structured)
    api_candidates = search_youtube_api(query, max_results)
    if api_candidates:
        logger.debug("YouTube API returned %d candidates", len(api_candidates))
        return api_candidates

    # Fall back to yt-dlp (slower, but no quota)
    logger.debug("Falling back to yt-dlp search")
    return []  # Caller will use yt-dlp
