"""Django settings for PlaylistDrop."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BASE_DIR.parent

# Load .env from the project root, then backend/.env (later calls win).
load_dotenv(PROJECT_ROOT / ".env")
load_dotenv(BASE_DIR / ".env", override=True)


def env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_int(name: str, default: int, minimum: int = 1, maximum: int | None = None) -> int:
    try:
        val = int(os.getenv(name, str(default)))
        val = max(minimum, val)
        if maximum is not None:
            val = min(maximum, val)
        return val
    except (TypeError, ValueError):
        return default


def env_list(name: str, default: list[str]) -> list[str]:
    value = os.getenv(name)
    if not value:
        return default
    return [item.strip() for item in value.split(",") if item.strip()]


SECRET_KEY = os.getenv(
    "DJANGO_SECRET_KEY",
    "django-insecure-playlistdrop-local-development-key-change-me",
)

DEBUG = env_bool("DJANGO_DEBUG", True)

ALLOWED_HOSTS = env_list(
    "DJANGO_ALLOWED_HOSTS",
    ["localhost", "127.0.0.1", "[::1]", "testserver"],
)

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "downloader.apps.DownloaderConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # Must sit above CommonMiddleware and the optional Basic auth middleware so
    # CORS preflight requests are answered before authentication is checked.
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
]

# Optional shared-password protection for public deployments. When both values
# are set, the whole site except /api/health/ requires HTTP Basic auth.
PLAYLISTDROP_USERNAME = os.getenv("PLAYLISTDROP_USERNAME", "").strip()
PLAYLISTDROP_PASSWORD = os.getenv("PLAYLISTDROP_PASSWORD", "")
if PLAYLISTDROP_USERNAME and PLAYLISTDROP_PASSWORD:
    MIDDLEWARE.append("downloader.middleware.BasicAuthMiddleware")

# Cross-origin browser access for split deployments (for example a Vercel
# frontend calling an API hosted on a container platform). Exact origins are
# comma-separated, without a trailing slash. Credentials are allowed so HTTP
# Basic auth works across origins.
CORS_ALLOWED_ORIGINS = env_list("DJANGO_CORS_ALLOWED_ORIGINS", [])
CORS_ALLOWED_ORIGIN_REGEXES = env_list("DJANGO_CORS_ALLOWED_ORIGIN_REGEXES", [])
CORS_ALLOW_CREDENTIALS = True
CORS_URLS_REGEX = r"^/api/.*$"
CORS_EXPOSE_HEADERS = ["Content-Disposition"]

# Behind Caddy/Nginx, treat X-Forwarded-Proto as authoritative for is_secure().
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": []},
    }
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATA_DIR = Path(os.getenv("PLAYLISTDROP_DATA_DIR", str(BASE_DIR / "data")))
DATA_DIR.mkdir(parents=True, exist_ok=True)

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": str(DATA_DIR / "db.sqlite3"),
        "OPTIONS": {"timeout": 30},
    }
}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "playlistdrop-cache",
        "TIMEOUT": 600,
    }
}

AUTH_PASSWORD_VALIDATORS = []

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"

MEDIA_URL = "/media/"
MEDIA_ROOT = DATA_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

FRONTEND_DIST = Path(
    os.getenv("FRONTEND_DIST", str(PROJECT_ROOT / "frontend" / "dist"))
)

# Static files
STATIC_ROOT = BASE_DIR / "staticfiles"
# Only add FRONTEND_DIST if it exists (avoids warnings in build environments)
_static_dirs = []
if not DEBUG and FRONTEND_DIST.exists():
    _static_dirs.append(FRONTEND_DIST)
STATICFILES_DIRS = _static_dirs

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
    "UNAUTHENTICATED_USER": "django.contrib.auth.models.AnonymousUser",
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "EXCEPTION_HANDLER": "downloader.exceptions.api_exception_handler",
    "COERCE_DECIMAL_TO_STRING": False,
}

# ---------------------------------------------------------------------------
# PlaylistDrop application settings
# ---------------------------------------------------------------------------

# Maximum number of tracks accepted for one job.
MAX_PLAYLIST_TRACKS = env_int("MAX_PLAYLIST_TRACKS", 200)

# Search uses TRACK_CONCURRENCY within each active job. Keep download and job
# concurrency modest so YouTube does not rate-limit the app.
MAX_ACTIVE_JOBS = env_int("MAX_ACTIVE_JOBS", 2)
TRACK_CONCURRENCY = env_int("TRACK_CONCURRENCY", 5, minimum=1)
DOWNLOAD_CONCURRENCY = env_int("DOWNLOAD_CONCURRENCY", 10, minimum=1)
CONVERSION_CONCURRENCY = env_int("CONVERSION_CONCURRENCY", 10, minimum=1)
JOB_RETENTION_SECONDS = env_int("JOB_RETENTION_SECONDS", 180, minimum=0)
KEEP_RECENT_JOBS = env_int("KEEP_RECENT_JOBS", 2, minimum=0)
JOB_CLEANUP_INTERVAL_SECONDS = env_int("JOB_CLEANUP_INTERVAL_SECONDS", 30, minimum=5)
FREE_JOB_RETENTION_SECONDS = env_int(
    "FREE_JOB_RETENTION_SECONDS", env_int("JOB_RETENTION_SECONDS", 180, minimum=0), minimum=0
)
FREE_KEEP_RECENT_JOBS = env_int(
    "FREE_KEEP_RECENT_JOBS", env_int("KEEP_RECENT_JOBS", 2, minimum=0), minimum=0
)
PRO_JOB_RETENTION_SECONDS = env_int("PRO_JOB_RETENTION_SECONDS", 30 * 24 * 60 * 60, minimum=0)
PRO_KEEP_RECENT_JOBS = env_int("PRO_KEEP_RECENT_JOBS", 100, minimum=1)
FREE_MAX_PLAYLIST_TRACKS = env_int("FREE_MAX_PLAYLIST_TRACKS", 10, minimum=1)
STARTER_MAX_PLAYLIST_TRACKS = env_int("STARTER_MAX_PLAYLIST_TRACKS", 50, minimum=1)
PRO_MAX_PLAYLIST_TRACKS = env_int("PRO_MAX_PLAYLIST_TRACKS", 100, minimum=1)
ADVANCED_MAX_PLAYLIST_TRACKS = env_int(
    "ADVANCED_MAX_PLAYLIST_TRACKS", MAX_PLAYLIST_TRACKS, minimum=1
)

PADDLE_ENVIRONMENT = os.getenv("PADDLE_ENVIRONMENT", "").strip().lower()
PADDLE_CLIENT_TOKEN = os.getenv(
    "PADDLE_CLIENT_TOKEN", os.getenv("PADDLE_CLIENT_SIDE_TOKEN", "")
).strip()
PADDLE_PRICE_ID = os.getenv("PADDLE_PRICE_ID", "").strip()
PADDLE_WEBHOOK_SECRET = os.getenv("PADDLE_WEBHOOK_SECRET", "").strip()
PADDLE_PRICE_IDS = {
    "starter": {"month": os.getenv("PADDLE_PRICE_STARTER_MONTH", "").strip()},
    "pro": {"month": os.getenv("PADDLE_PRICE_PRO_MONTH", "").strip()},
    "advanced": {"month": os.getenv("PADDLE_PRICE_ADVANCED_MONTH", "").strip()},
}
PADDLE_PRICE_PLAN_MAP = {
    price_id: plan
    for plan, intervals in PADDLE_PRICE_IDS.items()
    for price_id in intervals.values()
    if price_id
}

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = not DEBUG

# MP3 encoding mode: "cbr" (constant bitrate) or "vbr" (variable bitrate).
# VBR is 2-3x faster and gives better quality per bitrate.
# For VBR, set MP3_VBR_QUALITY (0-9, where 0=best, 9=worst).
#   q=0 ~ 245k, q=2 ~ 190k, q=4 ~ 165k, q=6 ~ 130k, q=9 ~ 65k
# For CBR, set MP3_BITRATE (128k, 160k, 192k, 256k, 320k).
MP3_BITRATE_MODE = os.getenv("MP3_BITRATE_MODE", "vbr").strip().lower()
if MP3_BITRATE_MODE not in {"cbr", "vbr"}:
    MP3_BITRATE_MODE = "vbr"

MP3_VBR_QUALITY = env_int("MP3_VBR_QUALITY", 2, minimum=0, maximum=9)

# MP3 constant bitrate (used only when MP3_BITRATE_MODE=cbr).
_MP3_BITRATE = os.getenv("MP3_BITRATE", "320k").strip().lower()
MP3_BITRATE = (
    _MP3_BITRATE
    if _MP3_BITRATE in {"128k", "160k", "192k", "256k", "320k"}
    else "320k"
)

# Optional Spotify Web API credentials. When both are present, playlists of any
# length can be read with exact artist names and album metadata. Without them
# the public Spotify embed widget is used (up to 100 tracks per playlist).
SPOTIFY_CLIENT_ID = os.getenv("SPOTIFY_CLIENT_ID", "").strip()
SPOTIFY_CLIENT_SECRET = os.getenv("SPOTIFY_CLIENT_SECRET", "").strip()

# yt-dlp uses a JavaScript runtime and the official EJS challenge solver for
# the most reliable YouTube downloads. Node is auto-detected if installed.
YTDLP_JS_RUNTIME = os.getenv("YTDLP_JS_RUNTIME", "auto").strip().lower()
YTDLP_REMOTE_COMPONENTS = env_list("YTDLP_REMOTE_COMPONENTS", ["ejs:github"])

# How many search results are considered for each track.
YTDLP_SEARCH_RESULTS = env_int("YTDLP_SEARCH_RESULTS", 2, minimum=1)

# YouTube Data API v3 key (optional). If set, used for faster structured search.
# Get from: https://console.cloud.google.com/apis/credentials
# The default quota is 100 search.list calls/day; one 50-track playlist can use 50.
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY", "").strip()

# Keep test runs out of the real rotating log file.
TESTING = sys.argv[1:2] == ["test"]

LOG_DIR = DATA_DIR / "logs"
if not TESTING:
    LOG_DIR.mkdir(parents=True, exist_ok=True)

LOG_HANDLERS = ["console"] if TESTING else ["console", "file"]

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "format": "{asctime} {levelname} {name}: {message}",
            "style": "{",
        }
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "verbose",
        },
        "file": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": str(LOG_DIR / "playlistdrop.log"),
            "maxBytes": 2_000_000,
            "backupCount": 3,
            "encoding": "utf-8",
            "formatter": "verbose",
        },
    },
    "root": {"handlers": LOG_HANDLERS, "level": "INFO"},
    "loggers": {
        "django": {"handlers": LOG_HANDLERS, "level": "INFO", "propagate": False},
        "downloader": {
            "handlers": LOG_HANDLERS,
            "level": os.getenv("PLAYLISTDROP_LOG_LEVEL", "INFO").upper(),
            "propagate": False,
        },
        "yt_dlp": {"handlers": LOG_HANDLERS, "level": "WARNING", "propagate": False},
    },
}
