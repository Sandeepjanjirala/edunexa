"""Settings shared by every environment.

Choose an environment with DJANGO_SETTINGS_MODULE:
    config.settings.dev   local development (default for manage.py)
    config.settings.prod  production (default for the WSGI server)
    config.settings.test  automated tests (used by pytest)

Values come from environment variables. A local .env file fills in any that are not set.
"""

import os
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from celery.schedules import crontab
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def load_env_file(path):
    """Read KEY=value lines from a .env file without overriding real environment variables."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def env_list(name, default=""):
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


DATABASE_HELP = (
    "EduNexa runs on PostgreSQL only. For local development, run `python setup_local.py` "
    "(it starts PostgreSQL in Docker and writes DATABASE_URL to .env); see docs/DATABASE.md."
)


def database_config(url, default_sslmode):
    """Django's database settings from a PostgreSQL DATABASE_URL. There is no fallback: a
    missing or non-PostgreSQL URL stops the app at startup with a message saying what to do."""
    if not url:
        raise ImproperlyConfigured(f"DATABASE_URL is not set. {DATABASE_HELP}")
    parsed = urlparse(url)
    if parsed.scheme.startswith("sqlite"):
        raise ImproperlyConfigured(
            "DATABASE_URL points at SQLite, which EduNexa no longer supports. To move an old "
            "SQLite database's data into PostgreSQL, use scripts/sqlite_to_postgres.py. "
            + DATABASE_HELP
        )
    if parsed.scheme not in ("postgres", "postgresql"):
        raise ImproperlyConfigured(f"DATABASE_URL must use PostgreSQL. {DATABASE_HELP}")
    if not parsed.hostname or not parsed.path.strip("/"):
        raise ImproperlyConfigured(
            "DATABASE_URL needs a host and a database name, as in "
            "postgresql://USER:PASSWORD@HOST:PORT/DATABASE. " + DATABASE_HELP
        )
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": unquote(parsed.path[1:]),
        "USER": unquote(parsed.username or ""),
        "PASSWORD": unquote(parsed.password or ""),
        "HOST": parsed.hostname,
        "PORT": parsed.port or 5432,
        "CONN_MAX_AGE": 60,
        "CONN_HEALTH_CHECKS": True,
        "OPTIONS": {"sslmode": parse_qs(parsed.query).get("sslmode", [default_sslmode])[0]},
    }


# DJANGO_ENV_FILE points at a different file; tests use it to ignore a developer's .env.
load_env_file(Path(os.getenv("DJANGO_ENV_FILE", BASE_DIR / ".env")))

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "")
DATABASE_URL = os.getenv("DATABASE_URL", "")
ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", "localhost,127.0.0.1,[::1]")
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")

# Product identity: the one name in page titles, navigation, emails and docs. A school's own
# name is data (the Organization record) and appears only where it belongs, such as reports.
BRAND = {"name": "EduNexa", "tagline": "School ERP"}
# The address people use to open EduNexa, for links in emails (no trailing slash).
SITE_URL = os.getenv("SITE_URL", "http://localhost:8000").rstrip("/")

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django_filters",
    "drf_spectacular",
    "drf_spectacular_sidecar",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    # Domain apps, lowest layer first. An app may import only from apps above it in this list.
    "apps.core",
    "apps.organization",
    "apps.audit",
    "apps.accounts",
    "apps.academics",
    "apps.students",
    "apps.communication",
    "apps.fees",
    "apps.attendance",
    "apps.exams",
    "apps.reports",
    "apps.assistant",
    "apps.demo",
]
MIDDLEWARE = [
    "apps.core.request_id.RequestIDMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.core.middleware.SecurityHeadersMiddleware",
    "apps.demo.middleware.PublicDemoMiddleware",
    "apps.accounts.middleware.ForcePasswordChangeMiddleware",
]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.core.context_processors.brand",
                "apps.organization.context_processors.workspace",
                "apps.communication.context_processors.notifications",
                "apps.reports.context_processors.search",
                "apps.assistant.context_processors.assistant",
                "apps.demo.context_processors.demo",
            ]
        },
    }
]

AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "login"
PASSWORD_RESET_TIMEOUT = 60 * 60

LANGUAGE_CODE = "en-in"
TIME_ZONE = "Asia/Kolkata"
USE_TZ = True
USE_I18N = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Background jobs (Celery) and the cache. With REDIS_URL (Docker, production), jobs go to a
# Celery worker and every process shares one cache. Without it (the quick local run on Windows,
# where Celery isn't supported), jobs run straight away inside the request, after the database
# commit, and each process keeps its own cache.
REDIS_URL = os.getenv("REDIS_URL", "")
CELERY_BROKER_URL = REDIS_URL or "memory://"
CELERY_TASK_ALWAYS_EAGER = not REDIS_URL
CELERY_TASK_IGNORE_RESULT = True
# A job is acknowledged only when it finishes, so a worker that crashes mid-job doesn't lose it.
# Jobs must therefore be safe to run twice.
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_TIME_LIMIT = 5 * 60
CELERY_TIMEZONE = TIME_ZONE
CELERY_BEAT_SCHEDULE = {
    "flush-expired-api-tokens": {
        "task": "apps.accounts.tasks.flush_expired_tokens",
        "schedule": crontab(hour=3, minute=15),
    },
    "remind-overdue-fees": {
        "task": "apps.fees.tasks.remind_overdue_invoices",
        "schedule": crontab(hour=9, minute=0),
    },
    "review-account-access": {
        "task": "apps.students.tasks.review_account_access",
        "schedule": crontab(hour=2, minute=30),
    },
}
# Days a parent can still sign in after their last child leaves, to download records, and the
# longer limit while fees are owed (to pay online). Students lose access the day after they leave.
# See docs/adr/0013-leaving-and-access.md.
LEAVER_GRACE_DAYS = int(os.getenv("LEAVER_GRACE_DAYS", "30"))
LEAVER_FEES_GRACE_DAYS = max(int(os.getenv("LEAVER_FEES_GRACE_DAYS", "90")), LEAVER_GRACE_DAYS)
# Online fee payments. Razorpay runs in test mode only; without its keys the built-in Sandbox
# gateway takes payments, so tests and the demo never depend on Razorpay or on real money.
RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID", "")
RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET", "")
RAZORPAY_WEBHOOK_SECRET = os.getenv("RAZORPAY_WEBHOOK_SECRET", "")
if RAZORPAY_KEY_ID and not RAZORPAY_KEY_ID.startswith("rzp_test_"):
    raise ImproperlyConfigured(
        "EduNexa runs Razorpay in test mode only: RAZORPAY_KEY_ID must start with rzp_test_."
    )
PAYMENT_GATEWAY = "razorpay" if RAZORPAY_KEY_ID else "sandbox"

# Private synthetic-data rehearsals retain the legacy demo safeguards. Public access
# additionally requires a dedicated instance (docs/PUBLIC_DEMO.md); its reset is opt-in.
DEMO_MODE = os.getenv("DEMO_MODE", "0") == "1"
DEMO_SIZE = os.getenv("DEMO_SIZE", "full")
PUBLIC_DEMO_ENABLED = os.getenv("PUBLIC_DEMO_ENABLED", "0") == "1"
PUBLIC_DEMO_URL = os.getenv("PUBLIC_DEMO_URL", "").rstrip("/")
DEMO_INSTANCE_ID = os.getenv("DEMO_INSTANCE_ID", "")
DEMO_SESSION_SECONDS = int(os.getenv("DEMO_SESSION_SECONDS", "1800"))
DEMO_RESET_HOURS = int(os.getenv("DEMO_RESET_HOURS", "0"))
if PUBLIC_DEMO_ENABLED and os.getenv("DJANGO_SETTINGS_MODULE") not in {
    "config.settings.demo",
    "config.settings.demo_local",
}:
    raise ImproperlyConfigured(
        "Public demo requires its dedicated config.settings.demo or demo_local instance."
    )
if PUBLIC_DEMO_URL:
    demo_url = urlparse(PUBLIC_DEMO_URL)
    local_demo_link = (
        os.getenv("DJANGO_SETTINGS_MODULE") == "config.settings.dev"
        and demo_url.scheme == "http"
        and demo_url.hostname in {"localhost", "127.0.0.1", "::1"}
    )
    if (
        (demo_url.scheme != "https" and not local_demo_link)
        or not demo_url.hostname
        or demo_url.username
        or demo_url.query
        or demo_url.fragment
        or demo_url.path
    ):
        raise ImproperlyConfigured(
            "PUBLIC_DEMO_URL must be an HTTPS origin, without credentials or a path. "
            "Development also accepts loopback HTTP for the separate local demo."
        )
if DEMO_MODE and RAZORPAY_KEY_ID:
    raise ImproperlyConfigured("Demo mode takes payments in the Sandbox only: remove RAZORPAY_*.")
if DEMO_MODE:
    CELERY_BEAT_SCHEDULE["reset-demo"] = {
        "task": "apps.demo.tasks.reset_demo_nightly",
        "schedule": crontab(hour=3, minute=45),
    }
if PUBLIC_DEMO_ENABLED:
    # No routine school jobs or automatic destructive reset in a public showcase.
    CELERY_BEAT_SCHEDULE = {}
    if DEMO_RESET_HOURS:
        CELERY_BEAT_SCHEDULE["reset-demo"] = {
            "task": "apps.demo.tasks.reset_demo_nightly",
            "schedule": timedelta(hours=DEMO_RESET_HOURS),
        }

# The AI assistant (docs/adr/0015-ai-assistant.md): a Gemini model answering questions from
# read-only tools over the user's own records. Without a key the assistant is switched off.
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
ASSISTANT_MODEL = os.getenv("ASSISTANT_MODEL", "gemini-3.5-flash-lite")
# Questions each person may ask per hour: every question is a paid call to the model.
ASSISTANT_HOURLY_LIMIT = int(os.getenv("ASSISTANT_HOURLY_LIMIT", "30"))

CACHES = {
    "default": (
        {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": REDIS_URL}
        if REDIS_URL
        else {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
    )
}

STATIC_URL = "/static/"
MEDIA_ROOT = BASE_DIR / "media"
MEDIA_URL = "/media/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# Secure by default. Only dev and test relax the HTTPS-only settings.
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 60 * 60 * 8
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
CSRF_COOKIE_HTTPONLY = True
SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
# Set only when the trusted reverse proxy overwrites this header.
if os.getenv("TRUST_PROXY", "0") == "1":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = os.getenv("EMAIL_HOST", "")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "1") == "1"
EMAIL_TIMEOUT = 15
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "EduNexa <noreply@example.com>")
if DEMO_MODE:
    # Demo emails are written to the log, never sent: the addresses are made up.
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

# REST API (/api/v1/). Apps and scripts send a JWT; the browsable API in development uses the
# normal sign-in session. Errors share one JSON shape (apps/core/api/exceptions.py).
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["apps.core.api.permissions.IsSignedIn"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_PAGINATION_CLASS": "apps.core.api.pagination.PageNumberPagination",
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "apps.core.api.filters.StableOrderingFilter",
    ],
    "DEFAULT_SCHEMA_CLASS": "apps.core.api.schema.EduNexaAutoSchema",
    "EXCEPTION_HANDLER": "apps.core.api.exceptions.exception_handler",
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {"anon": "60/minute", "user": "600/minute"},
}
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=1),
    # Each refresh returns a new refresh token and blacklists the old one, so a stolen refresh
    # token stops working as soon as the real app uses it.
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    # Tokens carry a fingerprint of the password hash: changing a password revokes them all.
    "CHECK_REVOKE_TOKEN": True,
    "UPDATE_LAST_LOGIN": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}
SPECTACULAR_SETTINGS = {
    "TITLE": f"{BRAND['name']} API",
    "DESCRIPTION": (
        "REST API for the EduNexa school ERP. Sign in with `POST /api/v1/auth/token/`, then send "
        "`Authorization: Bearer <access token>`. Every list is limited to the records the signed-in "
        "user may see; records outside that scope return 404."
    ),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SCHEMA_PATH_PREFIX": "/api/v1",
    "POSTPROCESSING_HOOKS": [
        "drf_spectacular.hooks.postprocess_schema_enums",
        "apps.core.api.schema.tag_display_names",
    ],
    "COMPONENT_SPLIT_REQUEST": True,
    "SWAGGER_UI_DIST": "SIDECAR",
    "SWAGGER_UI_FAVICON_HREF": "SIDECAR",
    "REDOC_DIST": "SIDECAR",
    # Two models have a "status" field; give each set of choices its own name in the docs.
    "ENUM_NAME_OVERRIDES": {
        "AttendanceStatusEnum": "apps.attendance.models.Attendance.Status",
        "ExamStatusEnum": "apps.exams.models.Exam.Status",
        "InvoiceStatusEnum": "apps.fees.models.Invoice.Status",
        "PaymentOrderStatusEnum": "apps.fees.models.PaymentOrder.Status",
    },
}

# Logs go to standard output (Docker and the host collect them), one line each, with the id of
# the web request that wrote them: the same id as the X-Request-ID header and the activity log.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "request_id": {"()": "apps.core.request_id.RequestIDLogFilter"},
        "require_debug_false": {"()": "django.utils.log.RequireDebugFalse"},
    },
    "formatters": {
        "line": {"format": "%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s"},
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "filters": ["request_id"],
            "formatter": "line",
        },
        # Optional error monitoring without another service: ERROR_EMAILS gets an email for
        # every server error (Django hides passwords and other sensitive values in it).
        "mail_admins": {
            "class": "django.utils.log.AdminEmailHandler",
            "level": "ERROR",
            "filters": ["require_debug_false"],
        },
    },
    "root": {"handlers": ["console"], "level": os.getenv("LOG_LEVEL", "INFO")},
    "loggers": {
        "django.request": {
            "handlers": ["console", "mail_admins"],
            "level": "ERROR",
            "propagate": False,
        },
    },
}
ADMINS = [(email, email) for email in env_list("ERROR_EMAILS")]
SERVER_EMAIL = DEFAULT_FROM_EMAIL

DATA_UPLOAD_MAX_NUMBER_FIELDS = 3000
DATA_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024
