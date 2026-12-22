# Quick Deploy Commands

## 1. Backend → Wasmer.io

```bash
# Install Wasmer CLI
curl https://get.wasmer.io -sSfL | sh
source ~/.bashrc  # or restart terminal

# Login
wasmer login

# Deploy from project root (uses Dockerfile)
wasmer deploy --name=playlistdrop-backend

# Or if you have the image in a registry:
# wasmer deploy --name=playlistdrop-backend --image=ghcr.io/youruser/playlistdrop:latest
```

**After first deploy**, go to Wasmer Dashboard → Your App → **Environment Variables** and add:

| Key | Value |
|-----|-------|
| `DJANGO_SECRET_KEY` | `openssl rand -base64 48` |
| `DJANGO_DEBUG` | `false` |
| `DJANGO_ALLOWED_HOSTS` | `your-app.wasmer.app` |
| `DJANGO_CORS_ALLOWED_ORIGINS` | `https://your-frontend.vercel.app` |
| `PLAYLISTDROP_DATA_DIR` | `/data` |

Then **create a Volume** in Wasmer Dashboard:
- Name: `playlistdrop-data`
- Mount path: `/data`
- Attach to app

**Redeploy** to pick up env vars and volume:
```bash
wasmer deploy --name=playlistdrop-backend
```

**Verify:**
```bash
curl https://your-app.wasmer.app/api/health/
```

---

## 2. Frontend → Vercel

```bash
cd frontend

# Install Vercel CLI
npm i -g vercel

# Deploy
vercel

# Follow prompts:
#   Set up and deploy? Yes
#   Scope: your account
#   Link to existing project? No
#   Project name: playlistdrop-frontend
#   Directory: ./
#   Build command: npm run build
#   Output directory: dist
```

**After first deploy**, go to Vercel Dashboard → Project → Settings → **Environment Variables**:

| Key | Value | Environment |
|-----|-------|-------------|
| `VITE_API_BASE` | `https://your-backend.wasmer.app/api` | Production, Preview, Development |

**Redeploy:**
```bash
vercel --prod
```

---

## 3. Connect Them

### Option A: Vercel Rewrites (no CORS, recommended)
Edit `frontend/vercel.json` and replace the destination URL:

```json
{
  "rewrites": [
    {
      "source": "/api/(.*)",
      "destination": "https://YOUR-ACTUAL-BACKEND.wasmer.app/api/$1"
    }
  ]
}
```

Then redeploy frontend:
```bash
cd frontend && vercel --prod
```

### Option B: Direct CORS (simpler config)
1. Wasmer env var: `DJANGO_CORS_ALLOWED_ORIGINS=https://your-frontend.vercel.app`
2. Vercel env var: `VITE_API_BASE=https://your-backend.wasmer.app/api`
3. Redeploy both

---

## 4. Test Full Flow

1. Open `https://your-frontend.vercel.app`
2. Paste a Spotify playlist URL (e.g. `https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M`)
3. Click **Preview** → verify tracks load
4. Click **Download Playlist** → job created
5. Watch progress → when done, click **Download ZIP**

---

## 5. Optional: Spotify API Credentials

1. Go to https://developer.spotify.com/dashboard
2. Create App → get Client ID & Secret
3. Add to Wasmer env vars:
   - `SPOTIFY_CLIENT_ID=xxx`
   - `SPOTIFY_CLIENT_SECRET=xxx`
4. `wasmer deploy --name=playlistdrop-backend`

---

## 6. Useful Wasmer Commands

```bash
# View logs
wasmer logs playlistdrop-backend

# View env vars
wasmer env get playlistdrop-backend

# Scale (not needed - single worker by design)
# wasmer scale playlistdrop-backend --replicas=1

# Delete
wasmer app delete playlistdrop-backend
```

---

## 7. Common Issues

| Issue | Fix |
|-------|-----|
| "Network error" in UI | Check `vercel.json` destination URL matches Wasmer domain exactly |
| Jobs stuck "queued" | Wasmer cold start - wait 10s, click Retry in UI |
| CORS error | Use Vercel rewrites (Option A) or set `DJANGO_CORS_ALLOWED_ORIGINS` |
| "Disk full" | Increase Wasmer volume size or reduce `MAX_PLAYLIST_TRACKS` |
| yt-dlp "Sign in to confirm" | Ensure `YTDLP_JS_RUNTIME=node` and Node.js in container (Dockerfile has it) |

---

## 8. Local Test Before Deploy

```bash
# Build Docker image locally
docker build -t playlistdrop .

# Run with test env
docker run --rm -p 8000:8000 \
  -e DJANGO_DEBUG=false \
  -e DJANGO_SECRET_KEY=test-key \
  -e DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1 \
  -e DJANGO_CORS_ALLOWED_ORIGINS=http://localhost:5173 \
  -v $(pwd)/data:/data \
  playlistdrop

# In another terminal, test frontend
cd frontend && npm run dev
# Open http://localhost:5173
```