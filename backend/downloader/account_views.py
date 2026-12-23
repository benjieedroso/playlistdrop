from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
from datetime import datetime
from email.utils import parseaddr

from django.conf import settings
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.db import IntegrityError
from django.http import JsonResponse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt, csrf_protect, ensure_csrf_cookie
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from downloader.models import Subscription

logger = logging.getLogger(__name__)
User = get_user_model()


def _account_payload(user) -> dict:
    subscription = Subscription.objects.filter(user=user).first()
    is_pro = bool(subscription and subscription.is_pro)
    plan_code = subscription.plan_code if is_pro else "free"
    max_tracks = (
        subscription.max_tracks
        if is_pro
        else min(settings.FREE_MAX_PLAYLIST_TRACKS, settings.MAX_PLAYLIST_TRACKS)
    )
    timestamp = str(int(time.time()))
    custom_signature = hmac.new(
        settings.SECRET_KEY.encode(),
        f"paddle-user:{user.pk}:{timestamp}".encode(),
        hashlib.sha256,
    ).hexdigest()
    return {
        "id": user.pk,
        "email": user.email,
        "is_pro": is_pro,
        "plan_code": plan_code,
        "max_tracks": max_tracks,
        "subscription_status": subscription.status if subscription else "inactive",
        "subscription_period_end": (
            subscription.current_period_end.isoformat()
            if subscription and subscription.current_period_end
            else None
        ),
        "cancel_url": subscription.cancel_url if subscription else "",
        "free_max_tracks": min(settings.FREE_MAX_PLAYLIST_TRACKS, settings.MAX_PLAYLIST_TRACKS),
        "starter_max_tracks": min(settings.STARTER_MAX_PLAYLIST_TRACKS, settings.MAX_PLAYLIST_TRACKS),
        "pro_max_tracks": min(settings.PRO_MAX_PLAYLIST_TRACKS, settings.MAX_PLAYLIST_TRACKS),
        "advanced_max_tracks": min(settings.ADVANCED_MAX_PLAYLIST_TRACKS, settings.MAX_PLAYLIST_TRACKS),
        "free_retention_seconds": settings.FREE_JOB_RETENTION_SECONDS,
        "pro_retention_seconds": settings.PRO_JOB_RETENTION_SECONDS,
        "pro_keep_recent_jobs": settings.PRO_KEEP_RECENT_JOBS,
        "paddle": {
            "enabled": bool(
                settings.PADDLE_ENVIRONMENT in {"sandbox", "production"}
                and settings.PADDLE_CLIENT_TOKEN
                and settings.PADDLE_WEBHOOK_SECRET
                and (
                    all(
                        settings.PADDLE_PRICE_IDS[plan]["month"]
                        for plan in settings.PADDLE_PRICE_IDS
                    )
                    or settings.PADDLE_PRICE_ID
                )
            ),
            "environment": settings.PADDLE_ENVIRONMENT,
            "client_token": settings.PADDLE_CLIENT_TOKEN,
            "price_id": settings.PADDLE_PRICE_ID,
            "custom_data": {
                "user_id": str(user.pk),
                "timestamp": timestamp,
                "signature": custom_signature,
            },
        },
    }


@method_decorator(ensure_csrf_cookie, name="get")
class CsrfView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"detail": "CSRF cookie set."})


@method_decorator(csrf_protect, name="dispatch")
class RegisterView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        email = str(request.data.get("email") or "").strip().lower()
        password = str(request.data.get("password") or "")
        if not email or parseaddr(email)[1] != email or "@" not in email:
            return Response({"detail": "Enter a valid email address."}, status=400)
        if len(password) < 10:
            return Response({"detail": "Use a password with at least 10 characters."}, status=400)
        if User.objects.filter(username__iexact=email).exists():
            return Response({"detail": "An account with this email already exists."}, status=409)
        try:
            user = User.objects.create_user(username=email, email=email, password=password)
        except IntegrityError:
            return Response({"detail": "An account with this email already exists."}, status=409)
        login(request, user)
        return Response(_account_payload(user), status=201)


@method_decorator(csrf_protect, name="dispatch")
class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        email = str(request.data.get("email") or "").strip().lower()
        password = str(request.data.get("password") or "")
        user = authenticate(request, username=email, password=password)
        if user is None:
            return Response({"detail": "Email or password is incorrect."}, status=400)
        login(request, user)
        return Response(_account_payload(user))


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        logout(request)
        return Response(status=204)


class AccountView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(_account_payload(request.user))


class PaddlePricingContextView(APIView):
    """Expose a trusted proxy's country header for client-side price previews."""

    permission_classes = [AllowAny]

    COUNTRY_HEADERS = (
        "x-vercel-ip-country",
        "cf-ipcountry",
        "cloudfront-viewer-country",
        "x-appengine-country",
        "x-country-code",
    )

    def get(self, request):
        env = settings.PADDLE_ENVIRONMENT
        if env not in {"sandbox", "production"}:
            return Response(
                {"detail": "PADDLE_ENVIRONMENT must be set to production or sandbox for pricing."},
                status=503,
            )
        expected_prefix = "live_" if env == "production" else "test_"
        if not settings.PADDLE_CLIENT_TOKEN.startswith(expected_prefix):
            env_label = "live" if env == "production" else "Sandbox"
            return Response(
                {"detail": f"Set a Paddle {env_label} client-side token starting with {expected_prefix}."},
                status=503,
            )
        if any(
            not settings.PADDLE_PRICE_IDS[plan]["month"]
            for plan in settings.PADDLE_PRICE_IDS
        ):
            env_label = "live" if env == "production" else "Sandbox"
            return Response(
                {"detail": f"Set the three monthly Paddle {env_label} price IDs."},
                status=503,
            )

        context = {
            "environment": settings.PADDLE_ENVIRONMENT,
            "client_token": settings.PADDLE_CLIENT_TOKEN,
            "price_ids": settings.PADDLE_PRICE_IDS,
        }
        for header in self.COUNTRY_HEADERS:
            country = request.headers.get(header, "").strip().upper()
            if len(country) == 2 and country.isalpha():
                context["country"] = country
                break
        # Omit the field entirely when no trusted country header is present so
        # Paddle.js can estimate the visitor's location from their IP address.
        return Response(context)


def _valid_webhook_signature(raw_body: bytes, header: str) -> bool:
    secret = settings.PADDLE_WEBHOOK_SECRET
    if not secret:
        return False
    values: dict[str, list[str]] = {}
    for item in header.split(";"):
        key, separator, value = item.strip().partition("=")
        if separator:
            values.setdefault(key, []).append(value)
    timestamps = values.get("ts", [])
    signatures = values.get("h1", [])
    if not timestamps or not signatures:
        return False
    timestamp = timestamps[0]
    try:
        # Keep a small delivery window to prevent a captured signed event from
        # being replayed later. Paddle recommends checking timestamp freshness.
        if abs(int(time.time()) - int(timestamp)) > 5 * 60:
            return False
    except ValueError:
        return False
    signed_payload = timestamp.encode() + b":" + raw_body
    expected = hmac.new(secret.encode(), signed_payload, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, candidate) for candidate in signatures)


def _parse_datetime(value: str | None):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return timezone.make_aware(parsed) if timezone.is_naive(parsed) else parsed


@method_decorator(csrf_exempt, name="dispatch")
class PaddleWebhookView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        signature = request.headers.get("Paddle-Signature", "")
        if not _valid_webhook_signature(request.body, signature):
            return JsonResponse({"detail": "Invalid webhook signature."}, status=401)
        try:
            event = json.loads(request.body)
        except (UnicodeDecodeError, json.JSONDecodeError):
            return JsonResponse({"detail": "Invalid webhook payload."}, status=400)

        event_type = str(event.get("event_type") or "")
        data = event.get("data") or {}
        if not event_type.startswith("subscription."):
            return JsonResponse({"received": True})

        custom_data = data.get("custom_data") or {}
        user_id = custom_data.get("user_id")
        timestamp = str(custom_data.get("timestamp") or "")
        supplied_signature = str(custom_data.get("signature") or "")
        valid_user_signature = False
        if user_id and timestamp.isdigit():
            expected = hmac.new(
                settings.SECRET_KEY.encode(),
                f"paddle-user:{user_id}:{timestamp}".encode(),
                hashlib.sha256,
            ).hexdigest()
            valid_user_signature = hmac.compare_digest(expected, supplied_signature)

        existing = Subscription.objects.filter(
            provider_subscription_id=str(data.get("id") or "")
        ).first()
        if valid_user_signature:
            user = User.objects.filter(pk=user_id).first()
        else:
            user = existing.user if existing else None
        if user is None:
            logger.warning("Ignoring Paddle event %s with no valid user mapping", event_type)
            return JsonResponse({"received": True})

        provider_id = str(data.get("id") or "")
        if not provider_id:
            return JsonResponse({"detail": "Subscription ID is missing."}, status=400)
        price_id = ""
        for item in data.get("items") or []:
            price = item.get("price") or {}
            price_id = str(price.get("id") or item.get("price_id") or "")
            if price_id:
                break
        mapped_plan = settings.PADDLE_PRICE_PLAN_MAP.get(price_id)
        if not mapped_plan:
            mapped_plan = existing.plan_code if existing else "starter"
            logger.warning("No plan mapping for Paddle price %s; using %s", price_id, mapped_plan)
        try:
            Subscription.objects.update_or_create(
                user=user,
                defaults={
                    "provider": "paddle",
                    "provider_customer_id": str(data.get("customer_id") or ""),
                    "provider_subscription_id": provider_id,
                    "provider_price_id": price_id,
                    "plan_code": mapped_plan,
                    "status": str(data.get("status") or "inactive"),
                    "cancel_url": str((data.get("management_urls") or {}).get("cancel") or ""),
                    "current_period_end": _parse_datetime(
                        (data.get("current_billing_period") or {}).get("ends_at")
                    ),
                },
            )
        except IntegrityError:
            logger.exception("Could not store Paddle subscription %s", provider_id)
            return JsonResponse({"detail": "Subscription could not be saved."}, status=409)
        return JsonResponse({"received": True})
