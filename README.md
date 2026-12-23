# PlaylistDrop

**Your playlist, offline in a click.** Paste a public Spotify playlist link and get every track back as a tagged 320 kbps MP3 — individually or bundled in one tidy ZIP.

- **Backend:** Django + Django REST Framework, a small thread-pool job runner, yt-dlp, bundled FFmpeg (via `imageio-ffmpeg`), and mutagen for ID3 tags.
- **Frontend:** React + TypeScript + Vite, served by Django in production.
- **Zero configuration:** no Spotify account, API key, or browser extension needed for public playlists up to 100 tracks.

---

## Quick start

**Requirements:** Python 3.12+ and Node.js 20+ (npm). Node is also recommended at runtime because yt-dlp uses it to solve YouTube challenges.

### Windows (PowerShell)

```powershell
cd playlistdrop
.\start.ps1
```

If script execution is blocked, run `powershell -ExecutionPolicy Bypass -File .\start.ps1` or use the manual steps below.

### macOS / Linux / Git Bash / MSYS2 (UCRT64)

```bash
cd playlistdrop
chmod +x start.sh
./start.sh
```

Then open **http://127.0.0.1:8000**.

`start.ps1` / `start.sh` create `.venv` and install Python packages if needed, build the frontend when `frontend/dist/index.html` is missing, apply migrations, and start the server. Pass `-Port 8080` (PowerShell) or `8080` (bash) to change the port; pass `-Rebuild` (PowerShell) or `REBUILD=1` (bash) to force a fresh frontend build. If an instance is already serving the chosen port, the scripts point you at it instead of failing with a port error.

### Manual setup

```bash
# 1. Backend
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r backend/requirements.txt
python backend/manage.py migrate

# 2. Frontend (production build, served by Django)
cd frontend
npm install
npm run build
cd ..

# 3. Run
cd backend
python manage.py runserver 127.0.0.1:8000 --noreload
```

> Run Django as a **single process** (`--noreload`, or one WSGI worker). Jobs live in an in-process thread pool; with multiple worker processes a job submitted in one worker cannot be cancelled from another.

### Frontend development (hot reload)

Run the backend on port 8000 and Vite on port 5173 in two terminals:

```bash
# terminal 1
cd backend && python manage.py runserver 127.0.0.1:8000

# terminal 2
cd frontend && npm run dev
```

Open http://localhost:5173 — Vite proxies `/api` requests to Django.

---

## Deploy

PlaylistDrop is a single-process app: download jobs run in an in-process thread
pool and state lives in SQLite on local disk. A production deployment needs:

- **One application process.** One Gunicorn worker with several threads is
  enough. Do not add workers, replicas, or autoscaling — a job started in one
  process cannot be cancelled from another, and other processes may mark it
  interrupted.
- **A persistent disk** for `PLAYLISTDROP_DATA_DIR` (SQLite DB, MP3s, logs,
  yt-dlp cache). Ephemeral filesystems lose the library and finished downloads.
- **Node.js 20+** at runtime (the Docker image includes Node 22) so yt-dlp can
  solve YouTube challenges. FFmpeg is bundled via `imageio-ffmpeg`.
- **HTTPS and a password.** The app has no user accounts. Set
  `PLAYLISTDROP_USERNAME` and `PLAYLISTDROP_PASSWORD` in `.env` to protect the
  whole site with HTTP Basic auth (`/api/health/` stays public for health
  checks), or put basic auth in Caddy/Nginx instead.
- **A proxy with long timeouts.** ZIP archives are streamed for minutes on big
  playlists; allow up to ~15 minutes and disable proxy buffering (examples
  below).

### Option A — Docker Compose (recommended)

Works on any Linux VPS with Docker Engine and the Compose plugin.

```bash
cp .env.example .env
# Edit .env:
#   DJANGO_SECRET_KEY=<long random string>
#   DJANGO_ALLOWED_HOSTS=playlistdrop.example.com
#   PLAYLISTDROP_USERNAME / PLAYLISTDROP_PASSWORD
docker compose up -d --build
docker compose ps                      # wait for "healthy"
curl http://127.0.0.1:8000/api/health/
```

The container publishes only on `127.0.0.1:8000`; its data lives in the
`playlistdrop-data` volume mounted at `/data`. Put Caddy on the host for
automatic HTTPS (point your domain's DNS at the server first):

```bash
sudo apt install caddy
sudo cp deploy/Caddyfile.example /etc/caddy/Caddyfile   # set your domain
sudo systemctl reload caddy
```

Caddy terminates TLS and proxies to `http://127.0.0.1:8000` with streaming
enabled. For Nginx instead, use `deploy/nginx.conf.example`.

For a quick LAN test without a proxy, change the port mapping in
`docker-compose.yml` to `"8000:8000"` and add the server's IP/hostname to
`DJANGO_ALLOWED_HOSTS`.

For AWS EC2 with an EBS data volume and Caddy HTTPS, follow
[AWS_DEPLOYMENT.md](AWS_DEPLOYMENT.md). It uses the same Docker Compose service
with an AWS override that binds `/srv/playlistdrop` to the container's `/data`.

### Option B — Linux VPS without Docker (systemd + Gunicorn)

**Requirements:** Python 3.12+ (Ubuntu 24.04 has it; older distros need a newer
Python), Node.js 20+ and a reverse proxy such as Caddy.

```bash
# Packages (Ubuntu 24.04 example)
sudo apt install python3 python3-venv curl caddy
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
sudo apt install -y nodejs

# Service account and directories
sudo useradd --system --create-home --home-dir /opt/playlistdrop playlistdrop
sudo mkdir -p /opt/playlistdrop /var/lib/playlistdrop
sudo chown -R playlistdrop:playlistdrop /opt/playlistdrop /var/lib/playlistdrop
```

Copy or clone the project into `/opt/playlistdrop`, then build it as the service
user:

```bash
sudo -iu playlistdrop
cd /opt/playlistdrop
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements-prod.txt   # includes Gunicorn
(cd frontend && npm ci && npm run build)
cp .env.example .env    # set secret key, domain, auth
exit
```

`deploy/gunicorn.conf.py` is already set to **one worker with 8 threads**.
Install the service and proxy:

```bash
sudo cp deploy/playlistdrop.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now playlistdrop
sudo systemctl status playlistdrop
curl http://127.0.0.1:8000/api/health/

sudo cp deploy/Caddyfile.example /etc/caddy/Caddyfile   # set your domain
sudo systemctl reload caddy
```

The unit reads `/opt/playlistdrop/.env`, stores data in `/var/lib/playlistdrop`,
and restarts automatically. Logs: `journalctl -u playlistdrop -f` and
`/var/lib/playlistdrop/logs/playlistdrop.log`.

### Option C — Managed container platforms

Deploy the repo with the included `Dockerfile` on Render, Railway, Fly.io, or a
similar platform, then:

- attach a **persistent volume** mounted at `/data` (the image already sets
  `PLAYLISTDROP_DATA_DIR=/data`);
- keep the service at **one instance** and disable autoscaling / multi-instance
  rollouts;
- set `DJANGO_ALLOWED_HOSTS` to the platform hostname and any custom domain;
- set `DJANGO_SECRET_KEY`, plus `PLAYLISTDROP_USERNAME`/`PLAYLISTDROP_PASSWORD`
  (or use the platform's auth / private networking);
- use `/api/health/` as the health check path;
- confirm the plan allows long-lived streaming responses for ZIP downloads.

Static/serverless hosts such as Vercel, Netlify, or Cloudflare Pages are **not**
suitable: PlaylistDrop needs a long-running process and a writable disk.

### Updating, backups, and housekeeping

```bash
# Update (Docker): rebuilds the frontend and backend, keeps the data volume
git pull && docker compose up -d --build

# Update (systemd)
git pull
.venv/bin/pip install -r backend/requirements-prod.txt
(cd frontend && npm ci && npm run build)
sudo systemctl restart playlistdrop

# Delete jobs finished more than 7 days ago (Docker)
docker compose exec -T playlistdrop python manage.py cleanup_jobs --days 7
```

- **Back up** the data directory or volume (`db.sqlite3` and `media/`).
  Restoring both keeps the library and its MP3s intact.
- **Restarts interrupt running jobs, not finished work.** On the next page load
  the job is marked interrupted, and its unfinished tracks can be retried.
- **Automatic retention:** finished drops and their files are deleted after
  `JOB_RETENTION_SECONDS` (default 180 seconds), with up to
  `KEEP_RECENT_JOBS` (default 2) recent finished drops kept until they expire.
- **Cloud IPs may be challenged by YouTube.** If tracks fail with bot-check
  errors from a datacenter host, try a residential connection or lower
  `MAX_ACTIVE_JOBS` / `DOWNLOAD_CONCURRENCY`.

### Production checklist

- [ ] `DJANGO_DEBUG=false` and a unique `DJANGO_SECRET_KEY`
- [ ] `DJANGO_ALLOWED_HOSTS` contains the real domain
- [ ] `PLAYLISTDROP_USERNAME` / `PLAYLISTDROP_PASSWORD` set (or proxy auth)
- [ ] HTTPS via Caddy, Nginx, or the platform
- [ ] Persistent disk mounted at `PLAYLISTDROP_DATA_DIR`
- [ ] Exactly one app process (one Gunicorn worker, one replica)
- [ ] Health check hits `/api/health/`
- [ ] `JOB_RETENTION_SECONDS` and `KEEP_RECENT_JOBS` set to the desired policy

---

## How it works

1. **Resolve** — `POST /api/resolve/` extracts the playlist ID from a Spotify URL/URI and reads its metadata from `https://open.spotify.com/embed/playlist/{id}` (the page's `__NEXT_DATA__` JSON). If `SPOTIFY_CLIENT_ID` / `SPOTIFY_CLIENT_SECRET` are set, the Spotify Web API is tried first for exact artist/album data and playlists longer than 100 tracks, falling back to the embed widget if the API is unavailable.
2. **Create a job** — `POST /api/jobs/` stores the playlist and its tracks in SQLite (WAL mode) and queues a background job.
3. **Download** — for each track, the pipeline searches YouTube (`ytsearchN:`), scores candidates on title/artist/duration and penalties for karaoke, covers, remixes, sped-up edits, etc., downloads the best audio stream, transcodes it with bundled FFmpeg to CBR MP3, and writes ID3v2.3 tags (title, artist, album, track number, embedded cover art) with mutagen. If the top match fails, the next plausible candidate is tried.
4. **Deliver** — progress is polled every second on the job page. Finished tracks can be downloaded individually (`GET /api/tracks/{id}/download/`) or streamed as a ZIP with no temporary archive on disk (`GET /api/jobs/{id}/download/`, via `zipstream-ng`).

Jobs interrupted by a server restart are detected on the next API read and marked as interrupted so they can be retried. Cancelling stops in-flight yt-dlp downloads promptly; finished tracks stay downloadable.

---

## Features

- Paste, clipboard-paste, or try the built-in 3-track sample playlist; live playlist preview with cover art and first tracks.
- Live job progress: overall percentage, per-track stage and progress bar (searching → downloading → converting → tagging), rough ETA, counts.
- Filter tracks by All / Pending / Ready / Issues; retry individual failed or stopped tracks; retry all unfinished tracks of a job.
- Cancel a running job; finished tracks remain available. Delete a job to remove its database row and files.
- Recent library on the home page with live-refreshing status, ZIP shortcut, and delete confirmation.
- Responsive dark UI with reduced-motion support, keyboard focus styles, toasts, and accessible dialogs.

---

## Configuration

Copy `.env.example` to `.env` in the project root (or `backend/.env`) and edit as needed. All values are optional.

| Variable | Default | Purpose |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | dev key | Set to a long random string before sharing the app. |
| `DJANGO_DEBUG` | `true` (`false` in start scripts) | Debug mode. Keep `false` for normal use. |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1,[::1],testserver` | Comma-separated allowed host names. |
| `PLAYLISTDROP_USERNAME`, `PLAYLISTDROP_PASSWORD` | empty | Set both to require HTTP Basic auth for the whole site. `/api/health/` stays public. |
| `SPOTIFY_CLIENT_ID`, `SPOTIFY_CLIENT_SECRET` | empty | Optional Spotify Web API credentials (free from the Spotify Developer Dashboard). Enables exact album metadata and full playlists over 100 tracks. |
| `MP3_BITRATE` | `320k` | One of `128k`, `160k`, `192k`, `256k`, `320k`. |
| `MAX_PLAYLIST_TRACKS` | `200` | Maximum tracks accepted in one job. |
| `MAX_ACTIVE_JOBS` | `2` | Jobs processed concurrently. |
| `TRACK_CONCURRENCY` | `5` | Search worker multiplier; actual search workers are twice this value. |
| `DOWNLOAD_CONCURRENCY` | `10` | Tracks downloading at once inside each job. |
| `CONVERSION_CONCURRENCY` | `10` | Tracks converting to MP3 at once inside each job. |
| `JOB_RETENTION_SECONDS` | `180` | Delete finished drops and their files after this many seconds. |
| `KEEP_RECENT_JOBS` | `2` | Keep at most this many recent finished drops until their retention time expires. |
| `JOB_CLEANUP_INTERVAL_SECONDS` | `30` | How often the app checks for expired drops. |
| `FREE_MAX_PLAYLIST_TRACKS` | `10` | Maximum tracks in one Free playlist job. |
| `STARTER_MAX_PLAYLIST_TRACKS`, `PRO_MAX_PLAYLIST_TRACKS`, `ADVANCED_MAX_PLAYLIST_TRACKS` | `50`, `100`, `200` | Paid per-job song caps; Advanced is also capped by `MAX_PLAYLIST_TRACKS`. |
| `FREE_JOB_RETENTION_SECONDS` | `180` | Free drop file retention. |
| `FREE_KEEP_RECENT_JOBS` | `2` | Maximum recent Free drops while they remain within retention. |
| `PRO_JOB_RETENTION_SECONDS` | `2592000` | Pro drop retention (30 days). |
| `PRO_KEEP_RECENT_JOBS` | `100` | Maximum recent Pro drops during retention. |
| `PADDLE_ENVIRONMENT` | set explicitly | Set to `production` for live Paddle billing or `sandbox` for testing. |
| `PADDLE_CLIENT_TOKEN`, `PADDLE_PRICE_ID`, `PADDLE_WEBHOOK_SECRET` | empty | Legacy single-price account checkout settings. |
| `PADDLE_CLIENT_SIDE_TOKEN` | empty | Public client-side token (`live_` for production, `test_` for sandbox) returned by the pricing-context API; the server API key is never bundled or returned. |
| `PADDLE_PRICE_STARTER_MONTH`, `PADDLE_PRICE_PRO_MONTH`, `PADDLE_PRICE_ADVANCED_MONTH` | empty | Monthly Paddle price IDs for Starter, Pro, and Advanced. |
| `YOUTUBE_API_KEY` | empty | Optional YouTube Data API v3 key for faster structured search; yt-dlp is used as fallback. |
| `YTDLP_SEARCH_RESULTS` | `6` | YouTube results scored per track. |
| `YTDLP_JS_RUNTIME` | `auto` | JS runtime for yt-dlp: `auto`, `node`, `deno`, `quickjs`, or `bun`. |
| `YTDLP_REMOTE_COMPONENTS` | `ejs:github` | Remote solver components passed to yt-dlp (set empty to disable). |
| `PLAYLISTDROP_DATA_DIR` | `backend/data` | Where SQLite, logs, caches, and MP3s live. |
| `FRONTEND_DIST` | `frontend/dist` | Location of the built React app. |
| `PORT` | `8000` | Port Gunicorn binds to in production (Docker/systemd). |
| `GUNICORN_THREADS` | `8` | Worker threads in `deploy/gunicorn.conf.py`. Workers stay at 1. |
| `GUNICORN_TIMEOUT` | `900` | Gunicorn request timeout in seconds. |

### Paddle subscriptions and pricing

The pricing page is at `/pricing`. It uses Paddle.js `PricePreview` to show
localized Paddle totals and opens one-page overlay checkout for the selected
monthly price. Set `PADDLE_ENVIRONMENT=production` (or `sandbox` for testing),
the three matching monthly price IDs, and a matching client-side token (`live_`
for production, `test_` for sandbox) as `PADDLE_CLIENT_SIDE_TOKEN` in the
environment. The backend server API key is never sent to the frontend. The signed
subscription webhook is `https://your-domain/api/billing/paddle/webhook/`. Set the
same three price IDs in the backend environment so webhooks map subscriptions to
the correct plan. The `/welcome` route is the checkout success destination.

Paddle's default payment link should point to `https://your-domain/pricing`,
not localhost. On Fly, keep the live token, price IDs, and webhook secret in Fly
secrets. Sandbox checkout and catalog data are separate from production.

Runtime files (SQLite DB, `media/jobs/<job-id>/tracks/*.mp3`, logs in `data/logs/`) are stored under `PLAYLISTDROP_DATA_DIR`.

---

## API reference

All endpoints live under `/api/` and speak JSON. Errors use `{ "detail": "human readable message", "code": "machine_code" }`.

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/health/` | Status, FFmpeg availability, whether Spotify API credentials are set. |
| `GET` | `/api/billing/pricing-context/` | Returns a proxy-provided country code when available; otherwise omits it for Paddle IP detection. |
| `POST` | `/api/resolve/` | Body `{ "url": "..." }`. Returns a normalized playlist preview. |
| `GET` | `/api/jobs/` | Signed-in user's recent jobs (up to 100), newest first. |
| `POST` | `/api/jobs/` | Signed-in users only. Free, Starter, Pro, and Advanced use their configured per-plan track limits. |
| `GET` | `/api/jobs/{job_id}/` | Job detail with tracks, counts, progress, and action flags. |
| `DELETE` | `/api/jobs/{job_id}/` | Delete a finished job and its files. Active jobs return `409 job_active`. |
| `POST` | `/api/jobs/{job_id}/cancel/` | Request cancellation (`202`); finished jobs return `409 job_not_active`. |
| `POST` | `/api/jobs/{job_id}/retry/` | Reset every failed/stopped/unfinished track and rerun the job (`202`). |
| `POST` | `/api/tracks/{track_id}/retry/` | Retry one failed/stopped track in a finished job (`202`). |
| `GET` | `/api/tracks/{track_id}/download/` | Download one finished track as `audio/mpeg`. |
| `GET` | `/api/jobs/{job_id}/download/` | Stream all finished tracks as `<playlist> - PlaylistDrop.zip`. |

Track statuses: `queued`, `searching`, `downloading`, `converting`, `completed`, `failed`, `cancelled`.
Job statuses: `queued`, `processing`, `completed`, `partial`, `failed`, `cancelled`.

---

## Maintenance

Free finished drops are automatically deleted after three minutes, keeping up to
the two newest finished drops until they reach that age. Pro retention uses
`PRO_JOB_RETENTION_SECONDS` and `PRO_KEEP_RECENT_JOBS`. To manually remove
terminal jobs older than a chosen number of days (run from `backend/`):

```bash
python manage.py cleanup_jobs --days 7            # actually delete
python manage.py cleanup_jobs --days 7 --dry-run  # preview only
```

Run the backend test suite (83 tests: URL parsing, embed/Web API parsing, matcher scoring, real FFmpeg transcode + mutagen tags, API endpoints, ZIP streaming, cleanup command, Basic auth, SPA serving):

```bash
cd backend
python manage.py test downloader
```

Type-check and rebuild the frontend:

```bash
cd frontend
npm run typecheck
npm run build
```

---

## Project structure

```
playlistdrop/
├─ start.ps1 / start.sh        One-command launchers
├─ Dockerfile                  Multi-stage image: builds the SPA, runs Gunicorn
├─ docker-compose.yml          Single-service stack with a persistent volume
├─ deploy/
│  ├─ gunicorn.conf.py         One worker + threads (required by the job runner)
│  ├─ playlistdrop.service     systemd unit for bare-VPS installs
│  ├─ Caddyfile.example        HTTPS reverse proxy with streaming
│  └─ nginx.conf.example       Nginx equivalent
├─ .env.example                Documented configuration template
├─ backend/
│  ├─ config/                  Django settings, URLs, WSGI/ASGI
│  ├─ requirements.txt         Runtime dependencies
│  ├─ requirements-prod.txt    Adds Gunicorn for Docker/Linux servers
│  └─ downloader/
│     ├─ models.py             Job and Track models
│     ├─ serializers.py        API output shapes
│     ├─ views.py              DRF views (resolve, jobs, retry, cancel, downloads)
│     ├─ middleware.py         Optional HTTP Basic auth for public deployments
│     ├─ urls.py               /api/ routes
│     ├─ frontend.py           Serves the built SPA from Django
│     ├─ services/
│     │  ├─ spotify.py         Playlist ID parsing, embed + optional Web API
│     │  ├─ matcher.py         YouTube candidate scoring
│     │  ├─ pipeline.py        Search → download → MP3 → tags
│     │  ├─ files.py           FFmpeg, cover art, ID3, filename helpers
│     │  └─ runner.py          Thread-pool job runner, cancellation, recovery
│     ├─ management/commands/cleanup_jobs.py
│     └─ tests/                Backend test suite
└─ frontend/
   ├─ src/
   │  ├─ pages/                HomePage, JobPage, NotFoundPage
   │  ├─ components/           UrlForm, HeroArt, PlaylistPreview, LibrarySection, …
   │  ├─ api.ts, types.ts, utils.ts, styles.css
   │  └─ main.tsx, App.tsx
   └─ dist/                    Production build served by Django
```

---

## Limitations & troubleshooting

- **Public playlists only.** Private playlists, local files, and region-restricted tracks cannot be read. Embed-based reading returns at most 100 tracks; configure Spotify API credentials to lift that limit, or raise `MAX_PLAYLIST_TRACKS` to allow bigger jobs.
- **Matching is heuristic.** Tracks are matched to YouTube audio, not Spotify's own streams. Rare songs, live-only versions, or uploads missing from YouTube may fail or match an alternate version — each failed track has its own error message and retry button.
- **YouTube verification / rate limits.** If YouTube asks for a bot check, wait a moment and retry the failed tracks. Lower `MAX_ACTIVE_JOBS` / `DOWNLOAD_CONCURRENCY` if you hit rate limits, and keep Node.js installed so yt-dlp can solve challenges.
- **Audio quality is limited by the source.** Audio is transcoded to CBR MP3 at `MP3_BITRATE` (default 320 kbps), but the source is whatever YouTube serves for the matched video.
- **Accounts and plans.** PlaylistDrop uses accounts for private libraries. Free is limited to 10 tracks per job; Pro is limited by `MAX_PLAYLIST_TRACKS` (200 by default). Paddle checkout must be configured before upgrades are available.
- **"Frontend not built" page.** If the root URL shows a 503 help page, run `cd frontend && npm install && npm run build` (or use the start script).
- **MP3 files missing.** Jobs store files under `backend/data/media/jobs/<job-id>/`. Deleting that folder or changing `PLAYLISTDROP_DATA_DIR` makes old jobs unable to serve files; retry or delete those jobs.
- **Long playlists take time.** Roughly 10–30 seconds per track depending on connection and concurrency. Progress and ETA are shown live on the job page.

---

## Legal note

PlaylistDrop is built for personal use and for downloading audio you are legally entitled to use (for example, your own content or public-domain material). Downloading copyrighted music may violate YouTube's Terms of Service and copyright law where you live. You are responsible for how you use it. Spotify is a trademark of Spotify AB; PlaylistDrop is not affiliated with Spotify or YouTube.
