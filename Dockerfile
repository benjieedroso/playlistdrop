# syntax=docker/dockerfile:1

# ---------------------------------------------------------------------------
# Build the React frontend
# ---------------------------------------------------------------------------
FROM node:22-bookworm-slim AS frontend

WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---------------------------------------------------------------------------
# Python runtime
# ---------------------------------------------------------------------------
FROM python:3.13-slim-bookworm AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PLAYLISTDROP_DATA_DIR=/data \
    FRONTEND_DIST=/app/frontend/dist \
    YTDLP_JS_RUNTIME=node \
    PORT=8000

# Node.js is required at runtime so yt-dlp can solve YouTube challenges.
# FFmpeg is required for audio conversion (replaces imageio-ffmpeg).
# aria2c is used as external downloader for yt-dlp (multi-connection, faster).
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl gnupg ffmpeg aria2 \
    && curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY backend/requirements.txt backend/requirements-prod.txt /app/backend/
RUN pip install --no-cache-dir -r /app/backend/requirements-prod.txt

COPY backend/ /app/backend/
COPY deploy/ /app/deploy/
COPY --from=frontend /build/frontend/dist /app/frontend/dist

RUN useradd --create-home --uid 10001 playlistdrop \
    && mkdir -p /data \
    && chown -R playlistdrop:playlistdrop /data /app

USER playlistdrop
WORKDIR /app/backend
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health/', timeout=3)"

CMD ["gunicorn", "config.wsgi:application", "-c", "/app/deploy/gunicorn.conf.py"]
