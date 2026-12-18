import logging
import os
import secrets
import subprocess
import sys

from django.conf import settings
from django.test import SimpleTestCase

# Never inherited from the shell running the tests.
PRODUCTION_VARIABLES = (
    "DJANGO_SETTINGS_MODULE",
    "DJANGO_SECRET_KEY",
    "DATABASE_URL",
    "ALLOWED_HOSTS",
    "SITE_URL",
    "CSRF_TRUSTED_ORIGINS",
    "REDIS_URL",
    "EMAIL_HOST",
    "DEMO_MODE",
    "RAZORPAY_KEY_ID",
    "PUBLIC_DEMO_ENABLED",
    "PUBLIC_DEMO_URL",
)


class ProductionSettingsTests(SimpleTestCase):
    """Production settings fail fast instead of starting with unsafe defaults."""

    def manage(self, *args, **env):
        environment = {
            key: value for key, value in os.environ.items() if key not in PRODUCTION_VARIABLES
        }
        environment.update(
            DJANGO_SETTINGS_MODULE="config.settings.prod",
            DJANGO_ENV_FILE=str(settings.BASE_DIR / "no-such-file.env"),  # ignore the local .env
        )
        environment.update(env)
        return subprocess.run(
            [sys.executable, "manage.py", *args],
            cwd=settings.BASE_DIR,
            env=environment,
            capture_output=True,
            text=True,
            timeout=120,
        )

    def production(self, **overrides):
        """A complete production environment (values for a check only), with changes."""
        env = {
            "DJANGO_SECRET_KEY": secrets.token_urlsafe(60),
            "DATABASE_URL": "postgresql://app:pw@db.example.com/edunexa",
            "ALLOWED_HOSTS": "edunexa.example.com",
            "SITE_URL": "https://edunexa.example.com",
            "CSRF_TRUSTED_ORIGINS": "https://edunexa.example.com",
            "REDIS_URL": "redis://redis.example.com:6379/0",
            "EMAIL_HOST": "smtp.example.com",
        }
        env.update(overrides)
        return {key: value for key, value in env.items() if value is not None}

    def test_refuses_to_start_without_what_production_needs(self):
        cases = [
            ({"DJANGO_SECRET_KEY": None}, "Production requires DJANGO_SECRET_KEY"),
            ({"DJANGO_SECRET_KEY": "too-short"}, "at least 50 characters"),
            ({"DATABASE_URL": None}, "Production requires DATABASE_URL"),
            ({"ALLOWED_HOSTS": None}, "ALLOWED_HOSTS"),
            ({"SITE_URL": None}, "SITE_URL: the https:// address"),
            ({"SITE_URL": "http://edunexa.example.com"}, "SITE_URL: the https:// address"),
            ({"SITE_URL": "https://other.example.com"}, "(other.example.com) in ALLOWED_HOSTS"),
            ({"CSRF_TRUSTED_ORIGINS": None}, "CSRF_TRUSTED_ORIGINS to include"),
            ({"REDIS_URL": None}, "REDIS_URL"),
            ({"EMAIL_HOST": None}, "EMAIL_HOST"),
        ]
        for overrides, message in cases:
            with self.subTest(overrides=overrides):
                result = self.manage("check", **self.production(**overrides))
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)

    def test_passes_django_deployment_checklist(self):
        result = self.manage("check", "--deploy", "--fail-level", "WARNING", **self.production())
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_public_authentication_is_rejected_on_a_school_instance(self):
        result = self.manage("check", **self.production(PUBLIC_DEMO_ENABLED="1", DEMO_MODE="1"))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("dedicated config.settings.demo", result.stderr)
        result = self.manage(
            "check", **self.production(PUBLIC_DEMO_URL="https://edunexa.example.com")
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("separate hostname", result.stderr)

    def test_local_demo_link_is_limited_to_development_and_loopback(self):
        cases = [
            ("dev", "http://127.0.0.1:8003", True),
            ("dev", "http://localhost:8003", True),
            ("dev", "http://demo.example.com", False),
            ("dev", "http://127.0.0.1:8003/demo/", False),
            ("dev", "http://user:password@127.0.0.1:8003", False),
            ("prod", "http://127.0.0.1:8003", False),
            ("prod", "https://demo.example.com", True),
        ]
        for module, url, allowed in cases:
            with self.subTest(module=module, url=url):
                result = self.manage(
                    "check",
                    **self.production(
                        DJANGO_SETTINGS_MODULE=f"config.settings.{module}", PUBLIC_DEMO_URL=url
                    ),
                )
                self.assertEqual(result.returncode == 0, allowed, result.stderr)
                if not allowed:
                    self.assertIn("PUBLIC_DEMO_URL", result.stderr)

    def test_demo_mode_never_sends_email_and_takes_sandbox_payments_only(self):
        show = (
            "from django.conf import settings; "
            "print(settings.EMAIL_BACKEND, settings.PAYMENT_GATEWAY, "
            "'reset-demo' in settings.CELERY_BEAT_SCHEDULE)"
        )
        demo = self.manage("shell", "-c", show, **self.production(EMAIL_HOST=None, DEMO_MODE="1"))
        self.assertEqual(demo.returncode, 0, demo.stderr)
        self.assertEqual(
            demo.stdout.split()[-3:],
            ["django.core.mail.backends.console.EmailBackend", "sandbox", "True"],
        )
        school = self.manage("shell", "-c", show, **self.production())
        self.assertEqual(school.stdout.split()[-1], "False")  # no reset scheduled
        refused = self.manage(
            "check", **self.production(DEMO_MODE="1", RAZORPAY_KEY_ID="rzp_test_x")
        )
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("Sandbox only", refused.stderr)

    def test_the_image_build_settings_collect_static_files(self):
        """The Dockerfile runs collectstatic with config.settings.build: no secrets needed."""
        result = self.manage("check", DJANGO_SETTINGS_MODULE="config.settings.build")
        self.assertEqual(result.returncode, 0, result.stderr)


class LoggingTests(SimpleTestCase):
    def test_log_lines_carry_the_request_id(self):
        from apps.core.request_id import RequestIDLogFilter, _current

        record = logging.LogRecord("x", logging.INFO, __file__, 1, "hello", None, None)
        RequestIDLogFilter().filter(record)
        self.assertEqual(record.request_id, "-")
        token = _current.set("abc123")
        try:
            RequestIDLogFilter().filter(record)
        finally:
            _current.reset(token)
        self.assertEqual(record.request_id, "abc123")
        self.assertIn("[%(request_id)s]", settings.LOGGING["formatters"]["line"]["format"])


class DatabaseSettingsTests(SimpleTestCase):
    """PostgreSQL is the only database: there is no fallback to SQLite anywhere."""

    def config(self, url, sslmode="prefer"):
        from config.settings.base import database_config

        return database_config(url, default_sslmode=sslmode)

    def test_a_missing_database_url_says_what_to_do(self):
        from django.core.exceptions import ImproperlyConfigured

        with self.assertRaisesMessage(ImproperlyConfigured, "DATABASE_URL is not set"):
            self.config("")

    def test_sqlite_urls_are_refused(self):
        from django.core.exceptions import ImproperlyConfigured

        for url in ("sqlite:///db.sqlite3", "sqlite3:///tmp/x.sqlite3"):
            with (
                self.subTest(url=url),
                self.assertRaisesMessage(ImproperlyConfigured, "scripts/sqlite_to_postgres.py"),
            ):
                self.config(url)

    def test_other_engines_and_incomplete_urls_are_refused(self):
        from django.core.exceptions import ImproperlyConfigured

        for url, message in (
            ("mysql://u:p@localhost/edunexa", "must use PostgreSQL"),
            ("postgresql://u:p@localhost/", "needs a host and a database name"),
            ("postgresql:///edunexa", "needs a host and a database name"),
        ):
            with self.subTest(url=url), self.assertRaisesMessage(ImproperlyConfigured, message):
                self.config(url)

    def test_a_postgresql_url_becomes_django_settings(self):
        db = self.config("postgresql://edu:p%40ss%2Fw@127.0.0.1:5434/edunexa?sslmode=disable")
        self.assertEqual(db["ENGINE"], "django.db.backends.postgresql")
        self.assertEqual(
            (db["USER"], db["PASSWORD"], db["HOST"], db["PORT"], db["NAME"]),
            ("edu", "p@ss/w", "127.0.0.1", 5434, "edunexa"),
        )
        self.assertEqual(db["OPTIONS"]["sslmode"], "disable")
        self.assertEqual(self.config("postgres://u:p@db/edunexa")["PORT"], 5432)

    def test_each_environment_keeps_its_own_ssl_default(self):
        url = "postgresql://u:p@db.example.com/edunexa"
        self.assertEqual(self.config(url, "require")["OPTIONS"]["sslmode"], "require")  # prod
        self.assertEqual(self.config(url, "prefer")["OPTIONS"]["sslmode"], "prefer")  # dev, tests

    def test_these_tests_run_on_postgresql(self):
        from django.db import connection

        self.assertEqual(connection.vendor, "postgresql")
        self.assertTrue(connection.settings_dict["NAME"].startswith("test_"))

    def run_settings(self, module, **env):
        environment = {
            key: value
            for key, value in os.environ.items()
            if key not in (*PRODUCTION_VARIABLES, "TEST_DATABASE_URL")
        }
        environment.update(
            DJANGO_SETTINGS_MODULE=module,
            DJANGO_ENV_FILE=str(settings.BASE_DIR / "no-such-file.env"),
            DJANGO_SECRET_KEY=secrets.token_urlsafe(60),
            **env,
        )
        return subprocess.run(
            [sys.executable, "-c", "import django; django.setup()"],
            cwd=settings.BASE_DIR,
            env=environment,
            capture_output=True,
            text=True,
            timeout=120,
        )

    def test_development_and_test_settings_refuse_to_start_without_postgresql(self):
        for module in ("config.settings.dev", "config.settings.test"):
            with self.subTest(module=module):
                missing = self.run_settings(module)
                self.assertNotEqual(missing.returncode, 0)
                self.assertIn("DATABASE_URL is not set", missing.stderr)
                sqlite = self.run_settings(module, DATABASE_URL="sqlite:///db.sqlite3")
                self.assertNotEqual(sqlite.returncode, 0)
                self.assertIn("no longer supports", sqlite.stderr)

    def test_tests_never_use_a_remote_database_server(self):
        remote = self.run_settings(
            "config.settings.test", TEST_DATABASE_URL="postgresql://u:p@db.example.com/edunexa"
        )
        self.assertNotEqual(remote.returncode, 0)
        self.assertIn("Tests refuse the database server 'db.example.com'", remote.stderr)
        local = self.run_settings(
            "config.settings.test", TEST_DATABASE_URL="postgresql://u:p@127.0.0.1:5434/edunexa"
        )
        self.assertEqual(local.returncode, 0, local.stderr)
