"""Gunicorn configuration for PlaylistDrop.

IMPORTANT: keep exactly one worker process.

Download jobs run in an in-process thread pool, so a second worker process
cannot see or cancel the first worker's jobs and may mark them as interrupted.
Concurrency comes from threads, not workers.
"""

from __future__ import annotations

import os

bind = f"0.0.0.0:{os.getenv('PORT', '8000')}"

# One process, several threads. Do not raise `workers`.
workers = 1
worker_class = "gthread"
threads = int(os.getenv("GUNICORN_THREADS", "8"))

# ZIP streaming and slow downloads can take a while on large playlists.
timeout = int(os.getenv("GUNICORN_TIMEOUT", "900"))
graceful_timeout = 60
keepalive = 5

# Never recycle workers on a request count: a restart interrupts active jobs.
max_requests = 0

# Do not preload the app: the job runner should be created inside the worker.
preload_app = False

# Trust proxy headers only from the local reverse proxy by default.
forwarded_allow_ips = os.getenv("FORWARDED_ALLOW_IPS", "127.0.0.1")

accesslog = "-"
errorlog = "-"
loglevel = os.getenv("GUNICORN_LOG_LEVEL", "info")
