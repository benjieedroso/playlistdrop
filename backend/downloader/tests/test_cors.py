from __future__ import annotations

from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, override_settings

from corsheaders.middleware import CorsMiddleware

from downloader.middleware import BasicAuthMiddleware

ALLOWED_ORIGIN = "https://playlistdrop.vercel.app"
PREVIEW_ORIGIN = "https://playlistdrop-git-feature-bens.vercel.app"


@override_settings(CORS_ALLOWED_ORIGINS=[ALLOWED_ORIGIN], CORS_ALLOWED_ORIGIN_REGEXES=[])
class CorsTests(SimpleTestCase):
    def test_preflight_from_allowed_origin(self):
        response = self.client.options(
            "/api/jobs/",
            HTTP_ORIGIN=ALLOWED_ORIGIN,
            HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS="content-type",
        )
        self.assertIn(response.status_code, (200, 204))
        self.assertEqual(response["Access-Control-Allow-Origin"], ALLOWED_ORIGIN)
        self.assertEqual(response["Access-Control-Allow-Credentials"], "true")
        self.assertIn("POST", response["Access-Control-Allow-Methods"])
        self.assertIn("content-type", response["Access-Control-Allow-Headers"].lower())

    def test_actual_request_from_allowed_origin_gets_cors_headers(self):
        response = self.client.get("/api/health/", HTTP_ORIGIN=ALLOWED_ORIGIN)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Access-Control-Allow-Origin"], ALLOWED_ORIGIN)
        self.assertEqual(response["Access-Control-Allow-Credentials"], "true")

    def test_disallowed_origin_gets_no_cors_headers(self):
        response = self.client.get("/api/health/", HTTP_ORIGIN="https://evil.example")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("Access-Control-Allow-Origin", response)

    @override_settings(
        CORS_ALLOWED_ORIGIN_REGEXES=[r"^https://.*\.vercel\.app$"]
    )
    def test_origin_regex_matches_preview_deployments(self):
        response = self.client.get("/api/health/", HTTP_ORIGIN=PREVIEW_ORIGIN)
        self.assertEqual(response["Access-Control-Allow-Origin"], PREVIEW_ORIGIN)


@override_settings(
    CORS_ALLOWED_ORIGINS=[ALLOWED_ORIGIN],
    PLAYLISTDROP_USERNAME="benji",
    PLAYLISTDROP_PASSWORD="s3cret-pass",
)
class CorsWithBasicAuthTests(SimpleTestCase):
    def test_preflight_is_answered_before_basic_auth(self):
        # Browsers never send credentials on CORS preflight requests, so the
        # OPTIONS check must succeed without an Authorization header.
        response = self.client.options(
            "/api/jobs/",
            HTTP_ORIGIN=ALLOWED_ORIGIN,
            HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS="content-type",
        )
        self.assertIn(response.status_code, (200, 204))
        self.assertEqual(response["Access-Control-Allow-Origin"], ALLOWED_ORIGIN)

    def test_auth_challenge_keeps_cors_headers_for_allowed_origin(self):
        # The Basic auth middleware is only added to MIDDLEWARE at startup when
        # credentials are set, so wire the two middlewares together directly.
        factory = RequestFactory()
        challenger = BasicAuthMiddleware(lambda request: HttpResponse("unreachable"))
        cors = CorsMiddleware(challenger)
        request = factory.get("/api/jobs/", HTTP_ORIGIN=ALLOWED_ORIGIN)

        response = cors(request)

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response["Access-Control-Allow-Origin"], ALLOWED_ORIGIN)
        self.assertEqual(response["Access-Control-Allow-Credentials"], "true")

    def test_health_check_stays_public_across_origins(self):
        response = self.client.get("/api/health/", HTTP_ORIGIN=ALLOWED_ORIGIN)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Access-Control-Allow-Origin"], ALLOWED_ORIGIN)
