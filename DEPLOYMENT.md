# PlaylistDrop Deployment Guide

## Architecture Overview

```
┌─────────────────┐         ┌──────────────────┐         ┌────────────────┐
│   Vercel        │         │    Wasmer.io     │         │  YouTube/Spotify │
│   (Frontend)    │────────▶│    (Backend)     │────────▶│    (External)    │
└─────────────────┘         └──────────────────┘         └────────────────┘
     Static React                   Django + DRF                  APIs
     (SPA)                          Gunicorn                      yt-dlp
```

---

## 1. Backend on Wasmer.io

Wasmer.io runs Docker containers with a serverless model. The app uses **one worker process with threads** — multiple workers would break job tracking because in-progress jobs live in memory.

### Prerequisites

- Wasmer account: https://wasmer.io
- Wasmer CLI: `curl https://get.wasmer.io -sSfL | sh`
- Docker installed locally for testing

### Step 1: Prepare the Docker Image

The included `Dockerfile` builds the frontend, installs Python deps, installs Node.js (required by yt-dlp for YouTube challenges), and runs Gunicorn.

```bash
# Test locally first
docker build -t playlistdrop .
docker run --rm -p 8000:8000 \
  -e DJANGO_DEBUG=false \
  -e PLAYLISTDROP_DATA_DIR=/data \
  -e DJANGO_SECRET_KEY=your-secret-here \
  -e DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1 \
  -e DJANGO_CORS_ALLOWED_ORIGINS=https://your-frontend.vercel.app \
  -v $(pwd)/data:/data \
  playlistdrop
```

### Step 2: Configure Wasmer Secrets

In the Wasmer dashboard (or via CLI), add these **Environment Variables**:

| Variable | Required | Description |
|----------|----------|-------------|
| `DJANGO_SECRET_KEY` | **Yes** | Generate with `openssl rand -base64 48` |
| `DJANGO_DEBUG` | No | `false` (production) |
| `DJANGO_ALLOWED_HOSTS` | **Yes** | Your Wasmer domain, e.g. `myapp.wasmer.app` |
| `DJANGO_CORS_ALLOWED_ORIGINS` | **Yes** | Your Vercel URL, e.g. `https://playlistdrop-frontend.vercel.app` |
| `PLAYLISTDROP_DATA_DIR` | No | `/data` (default) — must point to a persistent volume |
| `PLAYLISTDROP_USERNAME` | No | Optional: enable HTTP Basic Auth |
| `PLAYLISTDROP_PASSWORD` | No | Required if username set |
| `SPOTIFY_CLIENT_ID` | No | Optional: enables full playlist API (no 100-track limit) |
| `SPOTIFY_CLIENT_SECRET` | No | Required if client ID set |
| `MP3_BITRATE` | No | `320k` (default) — `128k`, `160k`, `192k`, `256k`, `320k` |
| `MAX_PLAYLIST_TRACKS` | No | `200` (default) |
| `MAX_ACTIVE_JOBS` | No | `2` (default) |
| `TRACK_CONCURRENCY` | No | `5` (default) |
| `DOWNLOAD_CONCURRENCY` | No | `10` (default) |
| `YOUTUBE_API_KEY` | No | Optional; enables YouTube Data API v3 search |
| `YTDLP_JS_RUNTIME` | No | `node` (default) — `auto`, `node`, `deno`, `bun`, `quickjs` |
| `YTDLP_REMOTE_COMPONENTS` | No | `ejs:github` (default) |
| `PORT` | **Yes** | Wasmer sets this automatically — **do not override** |

> **Critical**: The SQLite database (`/data/db.sqlite3`) and media files (`/data/media/`) **must persist** across deploys. Configure a **Wasmer Volume** mounted at `/data`.

### Step 3: Deploy to Wasmer

```bash
# Login
wasmer login

# Deploy (creates a new app or updates existing)
wasmer deploy --name=playlistdrop-backend

# Or use the dashboard: New App → Docker Image → paste your image or connect GitHub
```

Wasmer will:
- Build the image (or pull from registry)
- Assign a domain like `https://playlistdrop-backend-username.wasmer.app`
- Provide HTTPS automatically
- Set `$PORT` environment variable (Gunicorn reads this via `gunicorn.conf.py`)

### Step 4: Verify Health Endpoint

```bash
curl https://your-app.wasmer.app/api/health/
# Should return: {"status":"ok","app":"PlaylistDrop","ffmpeg":true,"spotify_web_api":false,"mp3_bitrate":"320k","max_playlist_tracks":200}
```

---

## 2. Frontend on Vercel

Vercel hosts the static React build (`frontend/dist/`) and rewrites all routes to `index.html` for SPA routing.

### Prerequisites

- Vercel account: https://vercel.com
- Vercel CLI: `npm i -g vercel`

### Step 1: Configure API Base URL

The frontend calls `/api/` relative to its origin. For split deployments (Vercel + Wasmer), we need to proxy or rewrite.

**Option A: Vercel Rewrites (Recommended — no CORS issues)**

Create `frontend/vercel.json`:

```json
{
  "rewrites": [
    {
      "source": "/api/(.*)",
      "destination": "https://your-backend.wasmer.app/api/$1"
    }
  ],
  "headers": [
    {
      "source": "/api/(.*)",
      "headers": [
        { "key": "Access-Control-Allow-Credentials", "value": "true" },
        { "key": "Access-Control-Allow-Origin", "value": "https://your-frontend.vercel.app" }
      ]
    }
  ]
}
```

This proxies `/api/*` from Vercel to your Wasmer backend. The browser sees same-origin requests → no CORS needed.

**Option B: Direct CORS (Simpler config, requires CORS headers)**

Set `VITE_API_BASE=https://your-backend.wasmer.app/api` in Vercel Environment Variables.

Update `frontend/src/api.ts`:

```ts
const API_BASE = import.meta.env.VITE_API_BASE || "/api";
```

And in Django settings (`DJANGO_CORS_ALLOWED_ORIGINS`): add your Vercel URL.

### Step 2: Deploy to Vercel

```bash
cd frontend
vercel
# Follow prompts:
#   Set up and deploy? Yes
#   Which scope? Your account
#   Link to existing project? No (first time)
#   Project name: playlistdrop-frontend
#   Directory: ./ (root of frontend)
#   Override build command? npm run build
#   Override output directory? dist
```

Vercel detects Vite automatically. Subsequent deploys:

```bash
vercel --prod
```

### Step 3: Configure Environment Variables in Vercel Dashboard

| Variable | Value |
|----------|-------|
| `VITE_API_BASE` | `https://your-backend.wasmer.app/api` (if using Option B) |

If using Option A (rewrites), no env vars needed — the frontend calls `/api/` and Vercel rewrites to the backend.

---

## 3. Connect Frontend → Backend

### If Using Vercel Rewrites (Option A)

No code changes needed. The frontend already uses relative `/api/` paths.

### If Using Direct CORS (Option B)

1. Add to Wasmer env vars:
   ```
   DJANGO_CORS_ALLOWED_ORIGINS=https://your-frontend.vercel.app
   ```

2. Add to Vercel env vars:
   ```
   VITE_API_BASE=https://your-backend.wasmer.app/api
   ```

3. Redeploy both.

---

## 4. Persistent Storage on Wasmer

The app stores:
- SQLite database: `/data/db.sqlite3`
- Downloaded MP3s: `/data/media/jobs/<job-id>/tracks/`
- Playlist covers: `/data/media/jobs/<job-id>/cover.jpg`
- yt-dlp cache: `/data/cache/yt-dlp/`
- Logs: `/data/logs/`

**Create a Wasmer Volume:**

1. Dashboard → Volumes → Create Volume
2. Name: `playlistdrop-data`
3. Mount path: `/data`
4. Attach to your app

> Without a volume, every deploy loses the database and all downloaded files.

---

## 5. Optional: Spotify Web API Credentials

Without credentials, the app uses the public embed widget (max 100 tracks, limited metadata).

With credentials, it uses the official Web API (full playlists, exact artist/album data).

1. Create a Spotify App: https://developer.spotify.com/dashboard
2. Get Client ID & Client Secret
3. Add to Wasmer env vars:
   ```
   SPOTIFY_CLIENT_ID=your-client-id
   SPOTIFY_CLIENT_SECRET=your-client-secret
   ```
4. Redeploy backend.

---

## 6. Optional: Basic Auth Protection

Add a shared password for the entire site:

```bash
# Wasmer env vars
PLAYLISTDROP_USERNAME=benji
PLAYLISTDROP_PASSWORD=your-strong-password
```

This adds HTTP Basic Auth via Django middleware. Works with both Vercel rewrites and direct CORS.

---

## 7. Troubleshooting

### "Network error" from frontend
- Check Vercel rewrites syntax (trailing slashes matter)
- Verify backend health endpoint returns 200
- Check Wasmer logs for Django errors

### Jobs stuck in "queued" or "processing"
- Wasmer may have restarted the container mid-job (serverless cold starts)
- The app auto-recovers: on next request, it marks interrupted tracks as failed with "Retry to continue"
- User clicks "Retry" in the UI to resume

### yt-dlp fails with "Sign in to confirm you're not a bot"
- YouTube is challenging the request
- Ensure Node.js is installed in the container (Dockerfile does this)
- Try: `YTDLP_JS_RUNTIME=node` and `YTDLP_REMOTE_COMPONENTS=ejs:github`

### CORS errors
- If using rewrites: frontend calls `/api/` → no CORS
- If direct: ensure `DJANGO_CORS_ALLOWED_ORIGINS` matches Vercel URL exactly (no trailing slash)

### "Disk full" / "No space left"
- Wasmer free tier has limited disk
- Increase `MAX_PLAYLIST_TRACKS` cautiously
- Finished drops are automatically removed after `JOB_RETENTION_SECONDS`;
  `KEEP_RECENT_JOBS` controls how many recent finished drops remain visible.

---

## 8. Local Development vs Production

| Aspect | Local (`start.ps1`) | Production (Wasmer + Vercel) |
|--------|---------------------|------------------------------|
| Server | `manage.py runserver` | Gunicorn (1 worker, 8 threads) |
| Frontend | Vite dev server (port 5173) | Static files via Vercel |
| API | `http://127.0.0.1:8000/api` | `/api` (rewritten) or full URL |
| DB | `backend/data/db.sqlite3` | `/data/db.sqlite3` (volume) |
| Media | `backend/data/media/` | `/data/media/` (volume) |
| HTTPS | No | Yes (Wasmer + Vercel) |

---

## 9. Quick Deploy Checklist

- [ ] Generate `DJANGO_SECRET_KEY`
- [ ] Create Wasmer volume at `/data`
- [ ] Set all required Wasmer env vars
- [ ] Deploy backend to Wasmer
- [ ] Verify `/api/health/` returns 200
- [ ] Create `frontend/vercel.json` with rewrites
- [ ] Deploy frontend to Vercel
- [ ] Test full flow: paste playlist → create job → download ZIP
- [ ] (Optional) Add Spotify credentials
- [ ] (Optional) Enable Basic Auth

---

## 10. Cost Estimate (Free Tiers)

| Service | Free Tier Limits | Notes |
|---------|------------------|-------|
| Wasmer | 100 hrs/mo compute, 1 GB RAM, 1 GB disk | Enough for light usage; volume persists |
| Vercel | Unlimited personal projects, 100 GB bandwidth | Static hosting is free |
| Spotify API | Free | Rate limited but generous |

For heavier usage, Wasmer paid plans start ~$5/mo for more compute/disk.
