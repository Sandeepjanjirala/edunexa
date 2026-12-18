from copy import deepcopy
from unittest import mock

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

from config.demo import configure

from .test_public_demo import INSTANCE


class PublicSettingsTests(SimpleTestCase):
    def values(self):
        return {
            "PUBLIC_DEMO_ENABLED": True,
            "DEMO_MODE": True,
            "SECRET_KEY": "test-only-" * 8,
            "DATABASES": {"default": {"NAME": "edunexa_demo", "USER": "edunexa_demo"}},
            "DEMO_INSTANCE_ID": INSTANCE,
            "REDIS_URL": "redis://redis:6379/0",
            "GEMINI_API_KEY": "",
            "RAZORPAY_KEY_ID": "",
            "RAZORPAY_KEY_SECRET": "",
            "RAZORPAY_WEBHOOK_SECRET": "",
            "EMAIL_HOST": "",
            "EMAIL_HOST_USER": "",
            "EMAIL_HOST_PASSWORD": "",
            "DEMO_SESSION_SECONDS": 1800,
            "DEMO_RESET_HOURS": 0,
            "SITE_URL": "https://demo.example.com",
            "ALLOWED_HOSTS": ["demo.example.com"],
        }

    def test_secure_defaults_and_dummy_email(self):
        values = self.values()
        configure(values)
        self.assertEqual(values["SESSION_COOKIE_NAME"], "__Host-edunexa_demo_session")
        self.assertIsNone(values["SESSION_COOKIE_DOMAIN"])
        self.assertEqual(values["EMAIL_BACKEND"], "django.core.mail.backends.dummy.EmailBackend")
        self.assertEqual(values["DATA_UPLOAD_MAX_NUMBER_FILES"], 0)
        from django.core.mail import send_mail
        from django.test import override_settings

        with override_settings(EMAIL_BACKEND=values["EMAIL_BACKEND"]):
            with mock.patch("smtplib.SMTP") as smtp:
                send_mail("sample", "sample", "from@example.invalid", ["to@example.invalid"])
                smtp.assert_not_called()

    def test_invalid_configuration_refused(self):
        cases = {
            "PUBLIC_DEMO_ENABLED": False,
            "DEMO_MODE": False,
            "SECRET_KEY": "short",
            "DATABASES": {"default": {"NAME": "edunexa", "USER": "edunexa"}},
            "DEMO_INSTANCE_ID": "not-a-uuid",
            "REDIS_URL": "",
            "GEMINI_API_KEY": "key",
            "RAZORPAY_KEY_SECRET": "key",
            "EMAIL_HOST": "smtp.example.com",
            "DEMO_SESSION_SECONDS": 7200,
            "DEMO_RESET_HOURS": -1,
            "SITE_URL": "https://demo.example.com/path",
        }
        for key, value in cases.items():
            with self.subTest(key=key):
                values = deepcopy(self.values())
                values[key] = value
                with self.assertRaises(ImproperlyConfigured):
                    configure(values)

    def test_local_cannot_be_exposed_as_production(self):
        values = self.values()
        with self.assertRaises(ImproperlyConfigured):
            configure(values, local=True)
        values.update(SITE_URL="http://127.0.0.1:8003", ALLOWED_HOSTS=["127.0.0.1"])
        configure(values, local=True)
        self.assertEqual(values["SESSION_COOKIE_NAME"], "edunexa_demo_session")
        values["ALLOWED_HOSTS"] = ["*"]
        with self.assertRaises(ImproperlyConfigured):
            configure(values, local=True)
