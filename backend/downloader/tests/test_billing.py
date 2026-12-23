from __future__ import annotations

import hashlib
import hmac
import json
import time
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from downloader.models import Subscription

User = get_user_model()

PRICE_IDS = {
    "starter": {"month": "pri_starter_123"},
    "pro": {"month": "pri_pro_456"},
    "advanced": {"month": "pri_adv_789"},
}
PRICE_PLAN_MAP = {
    "pri_starter_123": "starter",
    "pri_pro_456": "pro",
    "pri_adv_789": "advanced",
}


class PaddlePricingContextTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    @override_settings(
        PADDLE_ENVIRONMENT="production",
        PADDLE_CLIENT_TOKEN="live_abc123",
        PADDLE_PRICE_IDS=PRICE_IDS,
    )
    def test_production_accepts_live_token(self):
        response = self.client.get("/api/billing/pricing-context/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["environment"], "production")
        self.assertEqual(data["client_token"], "live_abc123")
        self.assertEqual(data["price_ids"], PRICE_IDS)

    @override_settings(
        PADDLE_ENVIRONMENT="production",
        PADDLE_CLIENT_TOKEN="test_wrong123",
        PADDLE_PRICE_IDS=PRICE_IDS,
    )
    def test_production_rejects_test_token(self):
        response = self.client.get("/api/billing/pricing-context/")
        self.assertEqual(response.status_code, 503)
        self.assertIn("live_", response.json()["detail"])

    @override_settings(
        PADDLE_ENVIRONMENT="sandbox",
        PADDLE_CLIENT_TOKEN="test_abc123",
        PADDLE_PRICE_IDS=PRICE_IDS,
    )
    def test_sandbox_accepts_test_token(self):
        response = self.client.get("/api/billing/pricing-context/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["environment"], "sandbox")

    @override_settings(
        PADDLE_ENVIRONMENT="sandbox",
        PADDLE_CLIENT_TOKEN="live_wrong123",
        PADDLE_PRICE_IDS=PRICE_IDS,
    )
    def test_sandbox_rejects_live_token(self):
        response = self.client.get("/api/billing/pricing-context/")
        self.assertEqual(response.status_code, 503)
        self.assertIn("test_", response.json()["detail"])

    @override_settings(
        PADDLE_ENVIRONMENT="",
        PADDLE_CLIENT_TOKEN="live_abc123",
        PADDLE_PRICE_IDS=PRICE_IDS,
    )
    def test_missing_environment_rejected(self):
        response = self.client.get("/api/billing/pricing-context/")
        self.assertEqual(response.status_code, 503)


@override_settings(
    PADDLE_ENVIRONMENT="production",
    PADDLE_CLIENT_TOKEN="live_abc123",
    PADDLE_WEBHOOK_SECRET="whsec_test_secret",
    PADDLE_PRICE_IDS=PRICE_IDS,
    PADDLE_PRICE_PLAN_MAP=PRICE_PLAN_MAP,
    PADDLE_PRICE_ID="",
)
class AccountPlanTrackingTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="listener@example.com",
            email="listener@example.com",
            password="strong-password-123",
        )
        self.client.force_authenticate(user=self.user)

    def test_free_account_payload_reports_limits_and_paddle_enabled(self):
        response = self.client.get("/api/account/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertFalse(data["is_pro"])
        self.assertEqual(data["plan_code"], "free")
        self.assertEqual(data["max_tracks"], 10)
        self.assertEqual(data["free_max_tracks"], 10)
        self.assertEqual(data["starter_max_tracks"], 50)
        self.assertEqual(data["pro_max_tracks"], 100)
        self.assertEqual(data["advanced_max_tracks"], 200)
        self.assertTrue(data["paddle"]["enabled"])
        self.assertEqual(data["paddle"]["environment"], "production")

    def test_active_subscription_tracks_plan_code_and_limit(self):
        Subscription.objects.create(
            user=self.user,
            provider_subscription_id="sub_123",
            provider_price_id="pri_pro_456",
            plan_code="pro",
            status="active",
            current_period_end=timezone.now() + timedelta(days=30),
        )
        response = self.client.get("/api/account/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["is_pro"])
        self.assertEqual(data["plan_code"], "pro")
        self.assertEqual(data["max_tracks"], 100)

    def test_expired_subscription_reverts_to_free(self):
        Subscription.objects.create(
            user=self.user,
            provider_subscription_id="sub_expired",
            provider_price_id="pri_adv_789",
            plan_code="advanced",
            status="active",
            current_period_end=timezone.now() - timedelta(days=1),
        )
        response = self.client.get("/api/account/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertFalse(data["is_pro"])
        self.assertEqual(data["plan_code"], "free")
        self.assertEqual(data["max_tracks"], 10)

    def _sign_webhook(self, body: bytes) -> str:
        ts = str(int(time.time()))
        digest = hmac.new(
            b"whsec_test_secret",
            ts.encode() + b":" + body,
            hashlib.sha256,
        ).hexdigest()
        return f"ts={ts};h1={digest}"

    def test_webhook_activates_and_cancels_subscription(self):
        custom_data = self.client.get("/api/account/").json()["paddle"]["custom_data"]
        period_end = (timezone.now() + timedelta(days=30)).isoformat()

        activate_payload = json.dumps(
            {
                "event_type": "subscription.activated",
                "data": {
                    "id": "sub_webhook_1",
                    "customer_id": "ctm_1",
                    "status": "active",
                    "items": [{"price": {"id": "pri_starter_123"}}],
                    "custom_data": custom_data,
                    "current_billing_period": {"ends_at": period_end},
                    "management_urls": {"cancel": "https://customer-portal.paddle.com/cancel"},
                },
            }
        ).encode()

        res = self.client.post(
            "/api/billing/paddle/webhook/",
            data=activate_payload,
            content_type="application/json",
            HTTP_PADDLE_SIGNATURE=self._sign_webhook(activate_payload),
        )
        self.assertEqual(res.status_code, 200)
        account = self.client.get("/api/account/").json()
        self.assertTrue(account["is_pro"])
        self.assertEqual(account["plan_code"], "starter")
        self.assertEqual(account["max_tracks"], 50)
        self.assertEqual(account["cancel_url"], "https://customer-portal.paddle.com/cancel")

        cancel_payload = json.dumps(
            {
                "event_type": "subscription.canceled",
                "data": {
                    "id": "sub_webhook_1",
                    "customer_id": "ctm_1",
                    "status": "canceled",
                    "items": [{"price": {"id": "pri_starter_123"}}],
                    "current_billing_period": {"ends_at": period_end},
                },
            }
        ).encode()
        res2 = self.client.post(
            "/api/billing/paddle/webhook/",
            data=cancel_payload,
            content_type="application/json",
            HTTP_PADDLE_SIGNATURE=self._sign_webhook(cancel_payload),
        )
        self.assertEqual(res2.status_code, 200)
        account_after = self.client.get("/api/account/").json()
        self.assertFalse(account_after["is_pro"])
        self.assertEqual(account_after["plan_code"], "free")
        self.assertEqual(account_after["max_tracks"], 10)
