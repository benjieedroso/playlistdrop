from __future__ import annotations

import base64
import json

from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, override_settings

from downloader.middleware import BasicAuthMiddleware

USERNAME = "benji"
PASSWORD = "correct horse battery staple"


def basic_header(username: str, password: str) -> str:
    token = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
    return f"Basic {token}"


class BasicAuthMiddlewareTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.middleware = BasicAuthMiddleware(lambda request: HttpResponse("ok"))

    def call(self, path: str = "/", header: str | None = None):
        extra = {"HTTP_AUTHORIZATION": header} if header else {}
        return self.middleware(self.factory.get(path, **extra))

    @override_settings(PLAYLISTDROP_USERNAME="", PLAYLISTDROP_PASSWORD="")
    def test_disabled_when_no_credentials_configured(self):
        response = self.call()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"ok")

    @override_settings(PLAYLISTDROP_USERNAME=USERNAME, PLAYLISTDROP_PASSWORD="")
    def test_half_configured_auth_stays_disabled(self):
        response = self.call()
        self.assertEqual(response.status_code, 200)

    @override_settings(
        PLAYLISTDROP_USERNAME=USERNAME, PLAYLISTDROP_PASSWORD=PASSWORD
    )
    def test_missing_credentials_are_challenged(self):
        response = self.call()
        self.assertEqual(response.status_code, 401)
        self.assertTrue(response["WWW-Authenticate"].startswith("Basic "))
        self.assertEqual(response.content, b"Authentication required.")

    @override_settings(
        PLAYLISTDROP_USERNAME=USERNAME, PLAYLISTDROP_PASSWORD=PASSWORD
    )
    def test_correct_credentials_pass_through(self):
        response = self.call(header=basic_header(USERNAME, PASSWORD))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"ok")

    @override_settings(
        PLAYLISTDROP_USERNAME=USERNAME, PLAYLISTDROP_PASSWORD=PASSWORD
    )
    def test_lowercase_scheme_is_accepted(self):
        header = basic_header(USERNAME, PASSWORD)
        response = self.call(header="basic" + header[len("Basic") :])
        self.assertEqual(response.status_code, 200)

    @override_settings(
        PLAYLISTDROP_USERNAME=USERNAME, PLAYLISTDROP_PASSWORD=PASSWORD
    )
    def test_wrong_password_and_unknown_user_are_rejected(self):
        for header in (
            basic_header(USERNAME, "wrong"),
            basic_header("someone-else", PASSWORD),
        ):
            response = self.call(header=header)
            self.assertEqual(response.status_code, 401)

    @override_settings(
        PLAYLISTDROP_USERNAME=USERNAME, PLAYLISTDROP_PASSWORD=PASSWORD
    )
    def test_malformed_headers_are_rejected(self):
        for header in (
            "Basic",
            "Bearer abc",
            "Basic not-base64!!",
            "Basic " + base64.b64encode(b"no-colon").decode("ascii"),
        ):
            response = self.call(header=header)
            self.assertEqual(response.status_code, 401)

    @override_settings(
        PLAYLISTDROP_USERNAME=USERNAME, PLAYLISTDROP_PASSWORD=PASSWORD
    )
    def test_health_endpoint_stays_public(self):
        for path in ("/api/health/", "/api/health"):
            response = self.call(path)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.content, b"ok")

    @override_settings(
        PLAYLISTDROP_USERNAME=USERNAME, PLAYLISTDROP_PASSWORD=PASSWORD
    )
    def test_api_challenge_is_json(self):
        response = self.call("/api/jobs/")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response["Content-Type"], "application/json")
        self.assertEqual(
            json.loads(response.content),
            {
                "detail": "Authentication required.",
                "code": "authentication_required",
            },
        )
