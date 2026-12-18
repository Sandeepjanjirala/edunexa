import uuid

from django.db import models


class DemoMarker(models.Model):
    """Identity written atomically with the synthetic seed into an empty database.

    Reset requires this marker. Public instances additionally match their own UUID and
    database name; deployments must never repurpose a synthetic database for real records.
    """

    created_at = models.DateTimeField(auto_now_add=True)
    public_instance = models.CharField(max_length=36, blank=True)
    generation = models.UUIDField(default=uuid.uuid4, editable=False)

    def __str__(self):
        return f"Demo database, seeded {self.created_at:%Y-%m-%d %H:%M}"
