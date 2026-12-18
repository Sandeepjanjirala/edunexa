"""Prepare local development: settings, a PostgreSQL database in Docker, and the schema.

Run it inside your virtual environment, as often as you like (run_server.bat runs it first):

    .\\.venv\\Scripts\\python.exe setup_local.py

1. Creates .env with fresh secrets if it does not exist, and adds DATABASE_URL to an existing
   .env that has none. Values already in .env are never changed.
2. Starts the `db` service of compose.yaml (PostgreSQL in Docker, on 127.0.0.1 only) and waits
   until it accepts connections.
3. Checks that Django can connect, then applies migrations.

EduNexa runs on PostgreSQL only: if PostgreSQL cannot be started, this stops with what to do. It
never falls back to SQLite. See docs/DATABASE.md.
"""

import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".env"
DEFAULT_PORT = "5434"  # 5432 is often taken by a PostgreSQL installed on Windows itself


def fail(message):
    print(f"\nCannot continue: {message}\nSee docs/DATABASE.md (Troubleshooting).", file=sys.stderr)
    sys.exit(1)


def read_env():
    values = {}
    if ENV.exists():
        for line in ENV.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def prepare_env():
    if not ENV.exists():
        ENV.write_text(
            f"DJANGO_SECRET_KEY={secrets.token_urlsafe(60)}\n"
            f"POSTGRES_PASSWORD={secrets.token_urlsafe(36)}\n"
            "ALLOWED_HOSTS=localhost,127.0.0.1,[::1]\n",
            encoding="utf-8",
        )
        print("Created .env with fresh local secrets.")
    values = read_env()
    additions = []
    if not values.get("POSTGRES_PASSWORD"):
        values["POSTGRES_PASSWORD"] = secrets.token_urlsafe(36)
        additions.append(f"POSTGRES_PASSWORD={values['POSTGRES_PASSWORD']}")
    port = values.get("POSTGRES_HOST_PORT") or DEFAULT_PORT
    if not values.get("POSTGRES_HOST_PORT"):
        additions.append(f"POSTGRES_HOST_PORT={port}")
    if not values.get("DATABASE_URL"):
        # token_urlsafe passwords need no escaping in a URL.
        additions.append(
            "# Django on Windows reaches the Docker database through this computer's port;\n"
            "# containers use the service name `db` instead (compose.yaml sets that).\n"
            f"DATABASE_URL=postgresql://edunexa:{values['POSTGRES_PASSWORD']}"
            f"@127.0.0.1:{port}/edunexa?sslmode=disable"
        )
    if additions:
        with ENV.open("a", encoding="utf-8") as env:
            env.write("\n" + "\n".join(additions) + "\n")
        print("Added the local database settings to .env (existing values unchanged).")
    return read_env()


def start_postgres():
    if not shutil.which("docker"):
        fail("Docker is not installed. Install Docker Desktop, start it, and run this again.")
    if subprocess.run(["docker", "info"], capture_output=True).returncode != 0:
        fail("Docker is installed but not running. Start Docker Desktop, wait for it, retry.")
    print("Starting PostgreSQL in Docker (compose service `db`)...")
    started = subprocess.run(
        ["docker", "compose", "up", "--detach", "--wait", "db"],
        cwd=ROOT,
        text=True,
        capture_output=True,
    )
    if started.returncode != 0:
        fail(
            "the PostgreSQL container did not become healthy.\n"
            + (started.stderr or started.stdout).strip()[-800:]
            + "\nIf the port is in use, set another POSTGRES_HOST_PORT in .env and update the "
            "port in DATABASE_URL to match."
        )


def check_connection():
    probe = (
        "from django.db import connection; connection.ensure_connection(); "
        "print(connection.vendor, connection.pg_version)"
    )
    for _attempt in range(10):
        result = subprocess.run(
            [sys.executable, "manage.py", "shell", "--no-imports", "-c", probe],
            cwd=ROOT,
            text=True,
            capture_output=True,
        )
        if result.returncode == 0 and result.stdout.split()[:1] == ["postgresql"]:
            print("Connected to PostgreSQL.")
            return
        time.sleep(2)
    fail("Django could not connect to PostgreSQL.\n" + result.stderr.strip()[-800:])


prepare_env()
start_postgres()
check_connection()
subprocess.run([sys.executable, "manage.py", "migrate"], cwd=ROOT, check=True)
if "--quiet" not in sys.argv:
    print("\nReady. Next:")
    print("  python manage.py seed_demo         (synthetic demo data, on an empty database)")
    print("  python manage.py createsuperuser   (or start an empty real pilot)")
    print("  run_server.bat                     (or: python manage.py runserver)")
