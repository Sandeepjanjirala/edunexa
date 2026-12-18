"""Copy the data of an old EduNexa SQLite database into an empty PostgreSQL database.

    .\\.venv\\Scripts\\python.exe scripts\\sqlite_to_postgres.py db.sqlite3

The PostgreSQL database is the one in DATABASE_URL (from .env), or --database-url. Steps:

1. Copy the SQLite file to a temporary folder. The original file is only ever read.
2. Bring the copy's schema up to date with this code's migrations.
3. Export every row (primary keys and password hashes included) except Django's rebuildable
   bookkeeping: content types, permissions and sessions.
4. Refuse to continue if the PostgreSQL database already holds business data: nothing is ever
   overwritten. Then migrate it and load the rows in one transaction; PostgreSQL checks every
   foreign key as it commits.
5. Reset PostgreSQL's ID sequences so new rows get IDs after the imported ones.
6. Compare the row count of every table in the copy and in PostgreSQL.

Exit status 0 only if every count matches. See docs/DATABASE.md, "Moving SQLite data".
"""

import argparse
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXCLUDE = ["contenttypes", "auth.permission", "sessions"]


def run(args, env, capture=False):
    result = subprocess.run(
        [sys.executable, "manage.py", *args], cwd=ROOT, env=env, text=True, capture_output=capture
    )
    if result.returncode != 0:
        sys.exit(f"Failed: manage.py {' '.join(args)}\n{result.stderr if capture else ''}")
    return result.stdout


def django_env(**overrides):
    env = {k: v for k, v in os.environ.items() if k not in ("DJANGO_SETTINGS_MODULE",)}
    # UTF-8 files on Windows too (the default code page cannot hold every character).
    env.update(REDIS_URL="", DEMO_MODE="0", PYTHONUTF8="1", **overrides)
    return env


COUNT_TABLES = (
    "from django.apps import apps; from django.db import connection; import json; "
    "tables = sorted({m._meta.db_table for m in apps.get_models()} "
    "| {f.remote_field.through._meta.db_table for m in apps.get_models() "
    "for f in m._meta.local_many_to_many}); "
    "c = connection.cursor(); existing = set(connection.introspection.table_names()); "
    "print(json.dumps({t: c.execute(f'SELECT COUNT(*) FROM \"{t}\"').fetchone()[0] "
    "for t in tables if t in existing}))"
)
BUSINESS_ROWS = (
    "from django.db import connection; "
    "names = set(connection.introspection.table_names()); "
    "c = connection.cursor(); "
    "print(sum(c.execute(f'SELECT COUNT(*) FROM \"{t}\"').fetchone()[0] "
    "for t in ('accounts_user', 'organization_branch', 'students_student') if t in names))"
)


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("sqlite", help="the old SQLite database file (only read)")
    parser.add_argument("--database-url", help="target PostgreSQL (default: DATABASE_URL)")
    args = parser.parse_args()
    import json

    source = Path(args.sqlite).resolve()
    if not source.is_file():
        sys.exit(f"No such file: {source}")
    with sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True) as check:
        if check.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            sys.exit("The SQLite file fails its integrity check; nothing was changed.")

    folder = Path(tempfile.mkdtemp(prefix="edunexa-sqlite-export-"))
    try:
        copy = folder / "copy.sqlite3"
        with sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True) as src:
            with sqlite3.connect(copy) as dst:
                src.backup(dst)
        export_env = django_env(
            DJANGO_SETTINGS_MODULE="scripts.sqlite_export_settings", SQLITE_EXPORT_COPY=str(copy)
        )
        print("1/5 Bringing a copy of the SQLite schema up to date...")
        run(["migrate", "--noinput"], export_env, capture=True)
        print("2/5 Exporting the rows...")
        data = folder / "data.json"
        excludes = [arg for app in EXCLUDE for arg in ("--exclude", app)]
        run(["dumpdata", "--natural-foreign", *excludes, "-o", str(data)], export_env, True)
        expected = json.loads(
            run(["shell", "--no-imports", "-c", COUNT_TABLES], export_env, capture=True)
        )

        target = {"DJANGO_SETTINGS_MODULE": "config.settings.dev"}
        if args.database_url:
            target["DATABASE_URL"] = args.database_url
        target_env = django_env(**target)
        print("3/5 Checking that the PostgreSQL database holds no business data...")
        existing = int(
            run(["shell", "--no-imports", "-c", BUSINESS_ROWS], target_env, capture=True).strip()
        )
        if existing:
            sys.exit(
                f"Stopped: the PostgreSQL database already has {existing} users, branches or "
                "students. Nothing was changed. Use an empty database."
            )
        print("4/5 Building the schema and loading the rows (one transaction)...")
        run(["migrate", "--noinput"], target_env, capture=True)
        run(["loaddata", str(data)], target_env, capture=True)
        apps = (
            "from django.apps import apps; "
            "print(' '.join(a.label for a in apps.get_app_configs() if a.get_models()))"
        )
        labels = run(["shell", "--no-imports", "-c", apps], target_env, capture=True).split()
        reset_sql = run(["sqlsequencereset", *labels], target_env, capture=True)
        reset = (
            "import sys; from django.db import connection; "
            "connection.cursor().execute(sys.stdin.read())"
        )
        subprocess.run(
            [sys.executable, "manage.py", "shell", "--no-imports", "-c", reset],
            cwd=ROOT,
            env=target_env,
            input=reset_sql,
            text=True,
            check=True,
        )
        print("5/5 Comparing row counts...")
        actual = json.loads(
            run(["shell", "--no-imports", "-c", COUNT_TABLES], target_env, capture=True)
        )
        skipped = {"django_content_type", "auth_permission", "django_session"}
        compared = {t: n for t, n in expected.items() if t not in skipped}
        different = {t: (n, actual.get(t)) for t, n in compared.items() if actual.get(t) != n}
        rows = sum(compared.values())
        if different:
            for table, (want, got) in sorted(different.items()):
                print(f"  MISMATCH {table}: SQLite {want}, PostgreSQL {got}")
            sys.exit("Row counts differ; see above. The SQLite file is unchanged.")
        print(f"Done: {rows} rows in {len(compared)} tables match. Sequences were reset.")
        print(f"The original file was only read: {source}")
    finally:
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    main()
