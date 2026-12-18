"""Public-demo boundary: deny writes before views, then make reads SQL read-only."""

import time

from django.conf import settings
from django.contrib.auth import logout
from django.core.cache import cache
from django.db import DatabaseError, connection, transaction
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils.crypto import salted_hmac

from .services import DEMO_LOCK, public_marker


def within_limit(request, namespace, limit):
    # The loopback-bound deployment's proxy overwrites X-Real-IP.
    address = request.META.get("REMOTE_ADDR", "unknown")
    if getattr(settings, "SECURE_PROXY_SSL_HEADER", None):
        address = request.META.get("HTTP_X_REAL_IP", address)
    key = "demo:" + salted_hmac(namespace, address).hexdigest()
    try:
        if cache.add(key, 1, 60):
            return True
        return cache.incr(key) <= limit
    except Exception:
        return False  # Fail closed when the shared limiter is unavailable.


def rate_limited():
    response = HttpResponse("Please wait a minute before trying again.", status=429)
    response["Retry-After"] = "60"
    return response


class PublicDemoMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not settings.PUBLIC_DEMO_ENABLED:
            if request.session.get("demo_generation"):
                logout(request)
            return self.get_response(request)
        if request.path == "/health/":
            try:
                ready = public_marker() is not None
            except DatabaseError:
                ready = False
            if not ready:
                return HttpResponse("Demo not initialized.", status=503)
            return self.get_response(request)
        if request.path.startswith("/static/"):
            return self.get_response(request)
        if not within_limit(request, "requests", 120):
            return rate_limited()
        if (
            request.path.startswith(("/api/", "/assistant/", "/media/"))
            or request.path.endswith((".pdf", ".zip", ".csv"))
            or request.GET.get("format") == "csv"
        ):
            return self.blocked(request)
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_try_advisory_xact_lock_shared(%s)", [DEMO_LOCK])
                if not cursor.fetchone()[0]:
                    return HttpResponse(
                        "Demo maintenance in progress. Please return shortly.", status=503
                    )
            marker = public_marker()
            if not marker:
                return HttpResponse("This demo has not been safely initialized.", status=503)
            if request.user.is_authenticated and (
                request.session.get("demo_generation") != str(marker.generation)
                or request.session.get("demo_expires", 0) <= time.time()
            ):
                logout(request)
                return redirect("demo_select")
            response = self.get_response(request)
            response["Cache-Control"] = "no-store, private"
            return response

    def process_view(self, request, view_func, view_args, view_kwargs):
        if not settings.PUBLIC_DEMO_ENABLED:
            return None
        name = request.resolver_match.url_name
        if name == "health":
            return None
        if name in {
            "report_card",
            "student_records",
            "receipt_pdf",
            "pay_online",
            "checkout",
            "student_import",
            "student_import_preview",
            "student_import_confirm",
        }:
            return self.blocked(request)
        if name in {
            "login",
            "password_change",
            "password_change_done",
            "password_reset",
            "password_reset_done",
            "password_reset_confirm",
            "password_reset_complete",
        }:
            if request.method in {"GET", "HEAD"}:
                return redirect("demo_select")
            return self.blocked(request)
        if request.method not in {"GET", "HEAD", "OPTIONS"} and name not in {
            "demo_login",
            "demo_exit",
            "logout",
            "demo_simulate",
        }:
            return self.blocked(request)
        if name not in {"demo_login", "demo_exit", "logout"}:
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL transaction_read_only = on")
                cursor.execute("SET LOCAL statement_timeout = '5000ms'")
        return None

    @staticmethod
    def blocked(request):
        return render(request, "demo/readonly.html", {"title": "Explore safely"}, status=403)
