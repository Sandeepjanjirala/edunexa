"""Settings for scripts/sqlite_to_postgres.py only: read a *copy* of an old SQLite database so
its data can be exported to PostgreSQL. EduNexa itself runs on PostgreSQL only; these settings
refuse to load unless that script sets SQLITE_EXPORT_COPY to the temporary copy it made."""

import os
from pathlib import Path

from config.settings.base import *  # noqa: F403

copy = os.getenv("SQLITE_EXPORT_COPY", "")
if not copy or not Path(copy).is_file():
    raise ImproperlyConfigured(  # noqa: F405
        "scripts/sqlite_export_settings.py is only for scripts/sqlite_to_postgres.py."
    )

DEBUG = False
SECRET_KEY = "sqlite-export-only-never-serves-requests"
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": copy}}
CELERY_BROKER_URL = "memory://"
CELERY_TASK_ALWAYS_EAGER = True
