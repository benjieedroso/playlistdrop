"""Optional HTTP Basic authentication for public deployments."""

from __future__ import annotations

import base64
import binascii
import secrets

from django.conf import settings
from django.http import HttpResponse, JsonResponse


class BasicAuthMiddleware:
    """Require one shared username/password when both env vars are set.

    PlaylistDrop has no user accounts, so a shared credential in front of the
    whole site is the simplest way to keep a public deployment private. The
    health endpoint stays open so container and platform health checks work.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        username = getattr(settings, "PLAYLISTDROP_USERNAME", "")
        password = getattr(settings, "PLAYLISTDROP_PASSWORD", "")
        if not username or not password:
            return self.get_response(request)

        if request.path.rstrip("/") == "/api/health":
            return self.get_response(request)

        if self._credentials_match(request, username, password):
            return self.get_response(request)
        return self._challenge(request)

    @staticmethod
    def _credentials_match(request, username: str, password: str) -> bool:
        header = request.META.get("HTTP_AUTHORIZATION", "")
        scheme, _, payload = header.partition(" ")
        if scheme.lower() != "basic" or not payload.strip():
            return False
        try:
            decoded = base64.b64decode(payload.strip(), validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError, ValueError):
            return False
        supplied_user, separator, supplied_password = decoded.partition(":")
        if not separator:
            return False
        return secrets.compare_digest(
            supplied_user.encode("utf-8"), username.encode("utf-8")
        ) and secrets.compare_digest(
            supplied_password.encode("utf-8"), password.encode("utf-8")
        )

    @staticmethod
    def _challenge(request):
        if request.path.startswith("/api/"):
            response = JsonResponse(
                {
                    "detail": "Authentication required.",
                    "code": "authentication_required",
                },
                status=401,
            )
        else:
            response = HttpResponse(
                "Authentication required.",
                status=401,
                content_type="text/plain; charset=utf-8",
            )
        response["WWW-Authenticate"] = 'Basic realm="PlaylistDrop", charset="UTF-8"'
        return response
