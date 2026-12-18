"""Exercise the actual public middleware on PostgreSQL, outside TestCase's outer transaction."""

import time
from io import StringIO
from unittest import mock

from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.http import HttpResponse
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import include, path, reverse

from apps.accounts.models import User
from apps.core.testing import SchoolTestCase
from apps.demo.models import DemoMarker
from apps.demo.services import DEMO_LOGINS, NotADemoDatabase, reset_demo
from apps.organization.models import Organization

INSTANCE = "96b6aaae-6701-43ed-845c-2b7d0837737d"


def attempted_get_write(request):
    Organization.objects.update(name="unwanted write")
    return HttpResponse("written")


urlpatterns = [path("unsafe-get/", attempted_get_write), path("", include("config.urls"))]


class LandingTests(SchoolTestCase):
    def test_home_is_public_and_login_is_preserved(self):
        response = self.client.get("/")
        self.assertContains(response, "A clearer view.")
        self.assertContains(response, "Explore Live Demo")
        self.assertContains(response, 'href="#main"')
        self.assertContains(self.client.get(reverse("login")), "Back to Home")
        self.assertContains(self.client.get(reverse("login")), "Forgot your password?")
        self.assertRedirects(
            self.client.get(reverse("dashboard")), reverse("login") + "?next=/dashboard/"
        )
        self.sign_in(self.admin)
        self.assertRedirects(self.client.get("/"), reverse("dashboard"))

    def test_no_public_auth_on_school_instance_even_with_demo_marker(self):
        DemoMarker.objects.create(public_instance=INSTANCE)
        for role in DEMO_LOGINS:
            self.assertEqual(self.client.post(reverse("demo_login", args=[role])).status_code, 404)
        page = self.client.get(reverse("demo_select"))
        self.assertContains(page, "Demo is not available yet")
        self.assertNotContains(page, "Open dashboard")
        self.assertNotContains(page, 'class="demo-option"')

    @override_settings(PUBLIC_DEMO_URL="https://demo.example.com")
    def test_demo_link_goes_to_separate_origin(self):
        response = self.client.get(reverse("demo_select"))
        self.assertEqual(response.url, "https://demo.example.com/demo/")

    def test_demo_session_is_rejected_in_school_instance(self):
        self.sign_in(self.admin)
        session = self.client.session
        session["demo_generation"] = "not-a-school-session"
        session.save()
        self.client.get("/")
        self.assertNotIn("_auth_user_id", self.client.session)


@override_settings(
    PUBLIC_DEMO_ENABLED=True, DEMO_MODE=True, DEMO_INSTANCE_ID=INSTANCE, DEMO_SIZE="small"
)
class PublicDemoTests(TransactionTestCase):
    def setUp(self):
        cache.clear()
        self.seed_output = StringIO()
        call_command("initialize_demo", stdout=self.seed_output)

    def enter(self, role="teacher", client=None):
        return (client or self.client).post(reverse("demo_login", args=[role]))

    def test_all_roles_and_dashboard_banners(self):
        page = self.client.get(reverse("demo_select"))
        self.assertContains(page, ">Open dashboard ", count=7)
        for role, (label, _) in DEMO_LOGINS.items():
            with self.subTest(role=role):
                self.assertRedirects(self.enter(role), reverse("dashboard"))
                page = self.client.get(reverse("dashboard"))
                self.assertContains(page, "Demo Mode")
                self.assertContains(page, label)
                self.assertContains(page, "Switch Demo Role")
                self.assertContains(page, "Exit Demo")
        self.assertNotIn("Demo password", self.seed_output.getvalue())
        self.assertTrue(all(not u.has_usable_password() for u in User.objects.all()))

    def test_post_csrf_and_no_get_authentication(self):
        client = Client(enforce_csrf_checks=True)
        url = reverse("demo_login", args=["teacher"])
        self.assertEqual(client.get(url).status_code, 405)
        self.assertEqual(client.post(url).status_code, 403)
        client.get(reverse("demo_select"))
        token = client.cookies["csrftoken"].value
        self.assertEqual(client.post(url, {"csrfmiddlewaretoken": token}).status_code, 302)
        self.assertEqual(client.get(reverse("demo_exit")).status_code, 405)
        self.assertEqual(client.post(reverse("demo_exit")).status_code, 403)

    def test_expiry_switch_and_exit(self):
        self.enter()
        key = self.client.session.session_key
        self.enter("parent")
        self.assertNotEqual(key, self.client.session.session_key)
        session = self.client.session
        session["demo_expires"] = time.time() - 1
        session.save()
        self.assertRedirects(self.client.get(reverse("dashboard")), reverse("demo_select"))
        self.assertNotIn("_auth_user_id", self.client.session)
        self.enter()
        self.assertRedirects(self.client.post(reverse("demo_exit")), reverse("home"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_generation_change_revokes_old_session(self):
        import uuid

        self.enter()
        DemoMarker.objects.update(generation=uuid.uuid4())
        self.assertRedirects(self.client.get(reverse("dashboard")), reverse("demo_select"))

    def test_credentials_api_uploads_and_all_writes_are_blocked(self):
        self.enter("superadmin")
        before = list(User.objects.values("id", "password", "is_active"))
        for url in [
            "/users/new/",
            "/accounts/login/",
            "/accounts/password/change/",
            "/accounts/password/reset/",
            "/api/v1/auth/token/",
            "/students/import/",
            "/assistant/",
            "/fees/",
        ]:
            for method in ("post", "put", "patch", "delete"):
                with self.subTest(url=url, method=method):
                    self.assertEqual(getattr(self.client, method)(url).status_code, 403)
        self.assertEqual(before, list(User.objects.values("id", "password", "is_active")))
        self.assertEqual(self.client.get("/api/v1/students/").status_code, 403)
        self.assertEqual(self.client.get("/students/1/records.zip").status_code, 403)

    def test_sql_blocks_accidental_writes_in_get(self):
        from django.db import InternalError

        self.enter()
        before = Organization.objects.get().name
        with override_settings(ROOT_URLCONF=__name__):
            with self.assertRaises(InternalError):
                self.client.get("/unsafe-get/")
        self.assertEqual(Organization.objects.get().name, before)

    def test_role_permissions_still_apply(self):
        self.enter("student")
        self.assertEqual(self.client.get(reverse("users")).status_code, 403)
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 200)

    def test_browsing_does_not_trigger_accidental_writes(self):
        for role in DEMO_LOGINS:
            self.enter(role)
            for url in (
                "/students/",
                "/attendance/",
                "/exams/",
                "/reports/",
                "/fees/",
                "/setup/",
                "/users/",
            ):
                with self.subTest(role=role, path=url):
                    self.assertIn(self.client.get(url).status_code, (200, 403))
        self.assertEqual(self.client.get("/reports/?format=csv").status_code, 403)
        self.assertEqual(self.client.get("/fees/receipts/1/pdf/").status_code, 403)

    def test_role_mapping_and_disabled_accounts_cannot_be_bypassed(self):
        self.assertEqual(self.enter("unknown").status_code, 404)
        User.objects.filter(username="teacher.madhapur").update(is_active=False)
        self.assertEqual(self.enter("teacher").status_code, 404)
        User.objects.filter(username="teacher.madhapur").update(is_active=True, role="principal")
        self.assertEqual(self.enter("teacher").status_code, 404)

    def test_independent_visitors_and_unsaved_preview(self):
        other = Client()
        self.enter(client=other)
        self.enter()
        self.assertNotEqual(other.session.session_key, self.client.session.session_key)
        response = self.client.post(reverse("demo_simulate"), {"present": 9, "absent": 1})
        self.assertContains(response, "90.0% present")
        self.assertNotContains(other.get(reverse("demo_simulate")), "90.0% present")
        self.assertNotContains(self.client.get(reverse("demo_simulate")), "90.0% present")
        self.enter("parent")
        self.assertEqual(User.objects.get(pk=other.session["_auth_user_id"]).role, "teacher")
        self.client.post(reverse("demo_exit"))
        self.assertEqual(other.get(reverse("dashboard")).status_code, 200)

    def test_invalid_preview(self):
        self.enter()
        for data in ({"present": 0, "absent": 0}, {"present": 10000, "absent": 1}):
            response = self.client.post(reverse("demo_simulate"), data)
            self.assertTrue(response.context["form"].errors)

    def test_limits_and_limiter_outage_fail_closed(self):
        for _ in range(12):
            self.assertEqual(self.enter().status_code, 302)
        self.assertEqual(self.enter().status_code, 429)
        with mock.patch("apps.demo.middleware.cache.add", side_effect=ConnectionError):
            self.assertEqual(self.client.get("/").status_code, 429)

    def test_identity_is_required_for_requests_initialization_and_reset(self):
        DemoMarker.objects.update(public_instance="wrong-instance")
        self.assertEqual(self.client.get("/").status_code, 503)
        self.assertEqual(self.client.get("/health/").status_code, 503)
        with self.assertRaises(CommandError):
            call_command("initialize_demo")
        with self.assertRaises(NotADemoDatabase):
            reset_demo("small")
        self.assertTrue(User.objects.exists())

    def test_external_jobs_are_not_queued(self):
        from apps.core.jobs import run_after_commit

        task = mock.Mock()
        run_after_commit(task, 1)
        task.delay.assert_not_called()

    def test_overlapping_maintenance_refused(self):
        import psycopg

        from apps.demo.services import DEMO_LOCK

        params = connection.get_connection_params()
        with psycopg.connect(**params) as other:
            other.execute("SELECT pg_advisory_xact_lock(%s)", [DEMO_LOCK])
            self.assertEqual(self.client.get("/").status_code, 503)
            with self.assertRaisesMessage(NotADemoDatabase, "Demo busy"):
                reset_demo("small")


class DemoDefaultTests(TestCase):
    @override_settings(DEMO_MODE=True, PUBLIC_DEMO_ENABLED=True, DEMO_INSTANCE_ID=INSTANCE)
    def test_public_seed_refuses_existing_school_records_without_users(self):
        Organization.objects.create(name="Existing school")
        with self.assertRaisesMessage(CommandError, "empty database"):
            call_command("seed_demo", size="small", stdout=StringIO())
        self.assertFalse(DemoMarker.objects.exists())
        self.assertEqual(Organization.objects.get().name, "Existing school")

    @override_settings(DEMO_MODE=True)
    def test_demo_mode_alone_does_not_grant_public_login(self):
        DemoMarker.objects.create()
        self.assertEqual(
            self.client.post(reverse("demo_login", args=["superadmin"])).status_code, 404
        )
