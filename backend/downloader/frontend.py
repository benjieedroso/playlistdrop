"""Serve the built React single-page app from Django in production."""

from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.http import FileResponse, HttpResponse, HttpResponseNotAllowed

_MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".ttf": "font/ttf",
    ".map": "application/json; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
}

_NOT_BUILT_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>PlaylistDrop — frontend not built yet</title>
  <style>
    body { margin: 0; min-height: 100vh; display: grid; place-items: center;
           background: #090b0a; color: #f4f6ef; font: 16px/1.6 system-ui, sans-serif; }
    main { max-width: 620px; padding: 40px 28px; }
    h1 { font-size: 34px; line-height: 1.1; margin: 0 0 16px; }
    code, pre { background: #161b17; color: #c9f75a; border-radius: 8px; }
    code { padding: 2px 6px; }
    pre { padding: 16px; overflow: auto; }
    a { color: #c9f75a; }
  </style>
</head>
<body>
<main>
  <h1>Backend is running — the frontend needs a build.</h1>
  <p>The API is available under <code>/api/</code>. Build the React app once, then
     reload this page:</p>
  <pre>cd frontend
npm install
npm run build</pre>
  <p>For development with hot reload, run <code>npm run dev</code> in
     <code>frontend/</code> and open <a href="http://localhost:5173">http://localhost:5173</a>.</p>
</main>
</body>
</html>
"""


def spa_view(request, path: str = ""):
    """Serve static build files, falling back to index.html for client routes."""
    if request.method not in ("GET", "HEAD"):
        return HttpResponseNotAllowed(["GET", "HEAD"])

    dist = Path(settings.FRONTEND_DIST).resolve()
    index = dist / "index.html"
    if not index.is_file():
        return HttpResponse(
            _NOT_BUILT_HTML,
            status=503,
            content_type="text/html; charset=utf-8",
        )

    relative = path.lstrip("/")
    if relative:
        try:
            candidate = (dist / relative).resolve()
            if candidate.is_relative_to(dist) and candidate.is_file():
                suffix = candidate.suffix.lower()
                response = FileResponse(
                    candidate.open("rb"),
                    content_type=_MIME_TYPES.get(suffix, "application/octet-stream"),
                )
                if relative.startswith("assets/"):
                    response["Cache-Control"] = "public, max-age=31536000, immutable"
                else:
                    response["Cache-Control"] = "public, max-age=3600"
                return response
        except (OSError, ValueError):
            pass

        # Missing files with an extension should be a real 404, not the SPA shell.
        if Path(relative).suffix:
            return HttpResponse("Not found", status=404, content_type="text/plain")

    try:
        handle = index.open("rb")
    except OSError:
        return HttpResponse("Frontend build is not readable.", status=503, content_type="text/plain")
    response = FileResponse(handle, content_type="text/html; charset=utf-8")
    response["Cache-Control"] = "no-cache"
    return response
