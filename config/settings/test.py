"""Automated tests: deterministic, fast, and independent of a developer's local services."""

from .base import *  # noqa: F403

DEBUG = False
SECRET_KEY = SECRET_KEY or "test-only-secret-key-never-used-by-a-real-environment"
# PostgreSQL only, as everywhere else. TEST_DATABASE_URL (or else DATABASE_URL) names the server;
# Django's test runner then creates and drops its own "test_<name>" database there, so the named
# database itself is never written to. The server must be this machine, or a Docker or CI service
# name: tests never connect to a remote (production) server.
TEST_DATABASE_HOSTS = {"localhost", "127.0.0.1", "::1", "db", "postgres"}
_test_database_url = os.getenv("TEST_DATABASE_URL") or DATABASE_URL
DATABASES = {"default": database_config(_test_database_url, default_sslmode="prefer")}
if DATABASES["default"]["HOST"] not in TEST_DATABASE_HOSTS:
    raise ImproperlyConfigured(
        f"Tests refuse the database server {DATABASES['default']['HOST']!r}: use a local or "
        "Docker PostgreSQL (TEST_DATABASE_URL), never a shared or production server."
    )

SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
SECURE_SSL_REDIRECT = False
SECURE_HSTS_SECONDS = 0

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
# Serve static files without requiring collectstatic first.
WHITENOISE_AUTOREFRESH = True
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
# Jobs run inside the test, after the (captured) commit, and their errors fail the test.
# A developer's REDIS_URL never matters here.
CELERY_BROKER_URL = "memory://"
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
# Tests never call Gemini: the assistant's tests switch it on with a fake model.
GEMINI_API_KEY = ""
# The API accepts JSON only, so DRF's test client sends JSON unless told otherwise.
REST_FRAMEWORK = {**REST_FRAMEWORK, "TEST_REQUEST_DEFAULT_FORMAT": "json"}
# A fast hash for test accounts only. Real environments keep Django's default PBKDF2.
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
