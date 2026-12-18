"""Seed identity, public role accounts and guarded maintenance (docs/PUBLIC_DEMO.md)."""

import io
import logging

from django.conf import settings
from django.core.management import call_command
from django.db import connection, transaction

from apps.accounts.models import User

from .models import DemoMarker

# The account each one-click login signs in as, from the seeded Madhapur branch.
DEMO_LOGINS = {
    "superadmin": ("Super admin", "superadmin"),
    "admin": ("Branch admin", "admin.madhapur"),
    "principal": ("Principal", "principal.madhapur"),
    "teacher": ("Teacher", "teacher.madhapur"),
    "accountant": ("Accountant", "accountant.madhapur"),
    "student": ("Student", "student1.madhapur"),
    "parent": ("Parent", "parent1.madhapur"),
}


def is_demo_database():
    """Demo mode is on and this database was filled by seed_demo (it holds the marker)."""
    return settings.DEMO_MODE and DemoMarker.objects.exists()


DEMO_LOCK = 733190421


def public_marker():
    if not settings.PUBLIC_DEMO_ENABLED or not settings.DEMO_MODE or not settings.DEMO_INSTANCE_ID:
        return None
    return DemoMarker.objects.filter(public_instance=settings.DEMO_INSTANCE_ID).first()


def maintenance_lock():
    """Called inside a transaction; fails promptly if a visitor/reset holds the lock."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_xact_lock(%s)", [DEMO_LOCK])
        if not cursor.fetchone()[0]:
            raise NotADemoDatabase("Demo busy; retry maintenance after active requests finish.")


def demo_account(role):
    """The seeded account for a one-click login, or None (unknown role, or not the demo)."""
    if role not in DEMO_LOGINS or not public_marker():
        return None
    return User.objects.filter(username=DEMO_LOGINS[role][1], role=role, is_active=True).first()


class NotADemoDatabase(Exception):
    pass


def reset_demo(size=None, stdout=None):
    """Replace synthetic data transactionally. Public mode also checks database identity.

    Advisory locks exclude overlapping resets and active public requests. During a reset,
    new public requests receive 503; the new generation revokes old visitor sessions.
    """
    if not settings.DEMO_MODE:
        raise NotADemoDatabase("The demo reset runs only with DEMO_MODE=1.")
    with transaction.atomic():
        maintenance_lock()
        if settings.PUBLIC_DEMO_ENABLED and (
            connection.settings_dict["NAME"] != "edunexa_demo" or not public_marker()
        ):
            raise NotADemoDatabase("Public demo database identity mismatch; reset refused.")
        if not DemoMarker.objects.select_for_update().exists():
            raise NotADemoDatabase(
                "This database was not created by seed_demo; the demo reset will not touch it."
            )
        # PostgreSQL won't TRUNCATE tables with foreign-key checks still pending in this
        # transaction (rows written earlier in it); run those checks now.
        with connection.cursor() as cursor:
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        call_command("flush", interactive=False, verbosity=0)
        call_command("seed_demo", size=size or settings.DEMO_SIZE, stdout=io.StringIO())
    logging.getLogger(__name__).info("Synthetic demo reset completed; existing sessions revoked.")
    if stdout:
        stdout.write("Synthetic demo reset completed. No credentials logged.")
