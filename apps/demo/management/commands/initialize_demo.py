"""Deployment-only, repeatable initialization without reset or password output."""

import io

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import User
from apps.demo.models import DemoMarker
from apps.demo.services import NotADemoDatabase, maintenance_lock, public_marker
from apps.organization.models import Organization


class Command(BaseCommand):
    help = "Initialize an empty demo database, or leave an existing demo untouched."

    @transaction.atomic
    def handle(self, **options):
        if not settings.DEMO_MODE:
            raise CommandError("Requires DEMO_MODE=1; never seed a real production database.")
        try:
            maintenance_lock()
        except NotADemoDatabase as exc:
            raise CommandError(str(exc)) from exc
        if DemoMarker.objects.exists():
            if settings.PUBLIC_DEMO_ENABLED and not public_marker():
                raise CommandError(
                    "Public demo identity mismatch. Create a separate empty database."
                )
            self.stdout.write("Existing demo retained; no reset performed.")
            return
        if User.objects.exists() or Organization.objects.exists():
            raise CommandError("Existing school data detected; initialization refused.")
        call_command("seed_demo", size=settings.DEMO_SIZE, stdout=io.StringIO())
        self.stdout.write("Demo initialized. Use the demo role-login page; no passwords logged.")
