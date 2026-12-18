"""Fail-closed configuration shared by the two dedicated public demo entry points."""

from urllib.parse import urlparse
from uuid import UUID

from django.core.exceptions import ImproperlyConfigured


def configure(namespace, *, local=False):
    def require(condition, message):
        if not condition:
            raise ImproperlyConfigured("Public demo: " + message)

    require(
        namespace["PUBLIC_DEMO_ENABLED"] and namespace["DEMO_MODE"],
        "set PUBLIC_DEMO_ENABLED=1 and DEMO_MODE=1.",
    )
    require(
        len(namespace["SECRET_KEY"]) >= 50, "generate a separate secret of at least 50 characters."
    )
    db = namespace["DATABASES"]["default"]
    require(
        db["NAME"] == "edunexa_demo" and db["USER"] == "edunexa_demo",
        "use the dedicated edunexa_demo database and user.",
    )
    try:
        UUID(namespace["DEMO_INSTANCE_ID"])
    except (ValueError, TypeError, AttributeError) as exc:
        raise ImproperlyConfigured("Public demo: DEMO_INSTANCE_ID must be a fresh UUID.") from exc
    require(
        namespace["REDIS_URL"], "a separate Redis instance is required for shared abuse limits."
    )
    require(
        not any(
            namespace[k]
            for k in (
                "GEMINI_API_KEY",
                "RAZORPAY_KEY_ID",
                "RAZORPAY_KEY_SECRET",
                "RAZORPAY_WEBHOOK_SECRET",
                "EMAIL_HOST",
                "EMAIL_HOST_USER",
                "EMAIL_HOST_PASSWORD",
            )
        ),
        "remove external API, payment and SMTP credentials.",
    )
    require(
        60 <= namespace["DEMO_SESSION_SECONDS"] <= 3600, "session lifetime must be 60–3600 seconds."
    )
    require(
        0 <= namespace["DEMO_RESET_HOURS"] <= 168,
        "reset interval must be 0–168 hours (0 disables it).",
    )
    site = urlparse(namespace["SITE_URL"])
    require(
        site.hostname
        and not site.username
        and not site.path
        and not site.query
        and not site.fragment,
        "SITE_URL must be an origin.",
    )
    if local:
        require(
            site.scheme == "http" and site.hostname in {"localhost", "127.0.0.1"},
            "demo_local only accepts loopback HTTP.",
        )
        require(
            set(namespace["ALLOWED_HOSTS"]) <= {"localhost", "127.0.0.1", "[::1]"},
            "demo_local hosts must be loopback only.",
        )
    namespace.update(
        DEBUG=False,
        EMAIL_BACKEND="django.core.mail.backends.dummy.EmailBackend",
        SESSION_COOKIE_NAME="edunexa_demo_session" if local else "__Host-edunexa_demo_session",
        CSRF_COOKIE_NAME="edunexa_demo_csrf" if local else "__Host-edunexa_demo_csrf",
        SESSION_COOKIE_DOMAIN=None,
        CSRF_COOKIE_DOMAIN=None,
        SESSION_COOKIE_AGE=namespace["DEMO_SESSION_SECONDS"],
        DATA_UPLOAD_MAX_MEMORY_SIZE=16384,
        DATA_UPLOAD_MAX_NUMBER_FIELDS=100,
        DATA_UPLOAD_MAX_NUMBER_FILES=0,
        FILE_UPLOAD_MAX_MEMORY_SIZE=0,
        CELERY_TASK_DEFAULT_QUEUE="demo-maintenance",
    )
