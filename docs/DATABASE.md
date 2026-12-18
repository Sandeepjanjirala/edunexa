# The database: PostgreSQL only

EduNexa uses **PostgreSQL**, and only PostgreSQL, everywhere: on your computer, in the tests, in CI, in Docker, and on every server. There is no SQLite fallback. If the database is missing or misconfigured, EduNexa stops at startup with a message saying what to do, instead of quietly using another database.

Why one database: the app relies on PostgreSQL's row locks for concurrent saves (two teachers saving one register), on its constraints, and on its transactions. Testing on the same database that production runs means a passing test means the same thing in both places. See [ADR 0016](adr/0016-postgresql-only.md).

## How the pieces connect

```mermaid
flowchart LR
    subgraph pc["Your computer"]
        django_win["Django on Windows<br/>(run_server.bat)"]
        subgraph docker["Docker"]
            db[("PostgreSQL<br/>service `db`")]
            web["Django in Docker<br/>(docker compose up)"]
        end
    end
    django_win -- "127.0.0.1:5434" --> db
    web -- "db:5432" --> db
```

One PostgreSQL database, two ways to reach it:

- **Django running directly on Windows** reaches it through a port on your own computer: `127.0.0.1:5434`. The port is published to this computer only (`127.0.0.1`), never to your network.
- **Django running inside Docker** reaches it by the service name `db` on Docker's internal network, port 5432. `compose.yaml` sets that address for the containers, so the same `.env` works for both.

Port 5434 is used because 5432 is often taken by a PostgreSQL installed directly on Windows. To use another port, change `POSTGRES_HOST_PORT` in `.env` and the port in `DATABASE_URL` to match.

## DATABASE_URL

One setting tells Django where the database is:

```
postgresql://edunexa:PASSWORD@127.0.0.1:5434/edunexa?sslmode=disable
             └─user─┘└password┘└──host──┘└port┘└database┘└──options──┘
```

- `setup_local.py` writes it into `.env` for you, using the `POSTGRES_PASSWORD` it generated.
- `sslmode`: `disable` on your computer (the traffic never leaves it). Production defaults to `require` unless the URL says otherwise; the Docker production stacks talk to their own `db` container on a private network.
- `.env` is never committed to Git. Never point your computer's `DATABASE_URL` at the production database.

## Start EduNexa every day

1. Start **Docker Desktop** and wait until it says it is running.
2. Double-click **`run_server.bat`** (or run `.\run_server.bat` in PowerShell).
3. Open <http://127.0.0.1:8000/>.

`run_server.bat` runs `setup_local.py` first, which:

1. creates `.env` the first time (and adds `DATABASE_URL` to an older `.env` that has none, without changing anything already in it);
2. starts the PostgreSQL container if it isn't running, and waits until it is healthy;
3. checks that Django can connect;
4. applies any new migrations;

then Django starts. If any step fails, it stops with the reason and points here.

The very first time, on an empty database, load demo data or create an administrator:

```powershell
.\.venv\Scripts\python.exe manage.py seed_demo          # synthetic demo school
.\.venv\Scripts\python.exe manage.py createsuperuser    # or an empty real pilot
```

## Everything in Docker

```powershell
docker compose up --build -d          # PostgreSQL, Redis, web, worker, scheduler, Mailpit
docker compose ps                     # every service should be "healthy"
docker compose stop                   # stop; your data stays
```

The web container applies migrations when it starts. **Never run `docker compose down -v`**: `-v` deletes the database volume and all data in it.

## Migrations

```powershell
.\.venv\Scripts\python.exe manage.py migrate            # apply new migrations
.\.venv\Scripts\python.exe manage.py showmigrations     # what is applied
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run   # models and migrations agree
```

`run_server.bat` applies migrations for you. In Docker: `docker compose exec web python manage.py migrate`.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

The tests use the same local PostgreSQL server, but in a separate database, `test_edunexa`, which Django creates for the run and removes afterwards. Your own data is never touched. `TEST_DATABASE_URL` points the tests at another server; the test settings refuse any server that is not on this computer or a Docker/CI service, so tests can never connect to production.

## See the tables in pgAdmin or DBeaver

You need the connection details from `.env`: the password is the value of `POSTGRES_PASSWORD`.

| Setting | Value |
|---|---|
| Host | `127.0.0.1` |
| Port | `5434` (or your `POSTGRES_HOST_PORT`) |
| Database | `edunexa` |
| Username | `edunexa` |
| Password | the `POSTGRES_PASSWORD` value from `.env` |
| SSL | off / disable |

**pgAdmin** (free, <https://www.pgadmin.org/>):

1. Start Docker Desktop and EduNexa's database (`run_server.bat`, or `docker compose up -d db`).
2. In pgAdmin, right-click **Servers** → **Register** → **Server...**
3. **General** tab: Name `EduNexa local`.
4. **Connection** tab: fill in host, port, database, username and password from the table above. Tick **Save password** if you like.
5. **Save**. Then open **EduNexa local → Databases → edunexa → Schemas → public → Tables**.
6. To look at rows, right-click a table (for example `students_student`) → **View/Edit Data** → **First 100 Rows**.

**DBeaver** (free Community edition, <https://dbeaver.io/>):

1. Start the database as above.
2. **Database** menu → **New Database Connection** → **PostgreSQL** → **Next**.
3. Fill in host, port, database, username and password from the table. Let DBeaver download the driver if it asks.
4. **Test Connection**, then **Finish**.
5. In the left panel open **edunexa → Schemas → public → Tables**; double-click a table, then the **Data** tab.

Look, don't edit: change data through EduNexa, which checks the rules and records an audit trail. Editing rows by hand can break those rules.

Table names are `<app>_<model>`: `accounts_user`, `students_student`, `attendance_attendancesession`, `exams_mark`, `fees_invoice` and so on.

## Back up and restore your local database

Back up (a compressed archive, safe to copy anywhere):

```powershell
New-Item -ItemType Directory -Force backups | Out-Null
docker compose exec -T db pg_dump -U edunexa -d edunexa -Fc -f /tmp/edunexa.dump
docker compose cp db:/tmp/edunexa.dump backups\edunexa-$(Get-Date -Format yyyyMMdd-HHmm).dump
```

The dump is made inside the container and copied out, because PowerShell's `>` would damage a binary file. The `backups` folder and `*.dump` files are ignored by Git: they can contain personal data.

Restore (this **replaces** what is in the local database, so back it up first):

```powershell
docker compose cp backups\edunexa-YYYYMMDD-HHMM.dump db:/tmp/restore.dump
docker compose exec -T db pg_restore -U edunexa -d edunexa --clean --if-exists --no-owner /tmp/restore.dump
.\.venv\Scripts\python.exe manage.py migrate
```

On a server, use `deploy/backup.sh` and `deploy/restore.sh`, which verify each archive and keep the replaced database for rollback ([DEPLOYMENT.md](DEPLOYMENT.md#backups)).

## Production

Nothing changes for servers: production always used PostgreSQL, and still requires `DATABASE_URL` and refuses to start without it. Both production stacks ([DEPLOYMENT.md](DEPLOYMENT.md)) run PostgreSQL 17 in a `db` container with the volume `postgres_data`, on a private network with **no published port**. Names, volumes and backup scripts are unchanged.

## Troubleshooting

| What you see | What it means | What to do |
|---|---|---|
| `DATABASE_URL is not set` | `.env` has no database address | Run `.\.venv\Scripts\python.exe setup_local.py` |
| `DATABASE_URL points at SQLite` | An old `.env` line like `sqlite:///db.sqlite3` | Delete that line, run `setup_local.py`; move old data as below |
| `Docker is installed but not running` | Docker Desktop isn't started | Start Docker Desktop, wait until it's running, try again |
| `the PostgreSQL container did not become healthy` and "port is already allocated" | Something else uses port 5434 | Set `POSTGRES_HOST_PORT=5440` (any free port) in `.env`, change the port in `DATABASE_URL` to match, run `setup_local.py` |
| `password authentication failed` | `DATABASE_URL`'s password differs from the one the database was created with | Make the password in `DATABASE_URL` equal `POSTGRES_PASSWORD` in `.env`. The database keeps the password it was first created with |
| `connection refused` on 127.0.0.1 | The database container isn't running | `docker compose up -d db`, or run `run_server.bat` |
| `could not translate host name "db"` | Django on Windows is using the Docker address | Outside Docker the host is `127.0.0.1`, not `db` |
| Tests say `Tests refuse the database server` | `TEST_DATABASE_URL`/`DATABASE_URL` names a remote server | Point tests at your local Docker database |

## Moving data from an old SQLite database

Earlier versions could run on a `db.sqlite3` file. To bring its data into PostgreSQL:

1. Back up the file first, and keep the backup.
2. Run `setup_local.py`, so an **empty** PostgreSQL database exists (new installs start empty).
3. Run:

   ```powershell
   .\.venv\Scripts\python.exe scripts\sqlite_to_postgres.py db.sqlite3
   ```

The script only reads your SQLite file: it works on a temporary copy, brings that copy's schema up to date, and exports every row with its original IDs (so all relationships stay the same) and every password hash (so everyone keeps their password). It refuses to touch a PostgreSQL database that already holds users, branches or students. It loads everything in one transaction, in which PostgreSQL checks every relationship. It then resets PostgreSQL's ID counters, so new records get IDs after the imported ones, and compares the row count of every table. It reports `Done` only if they all match.

Django's rebuildable bookkeeping (content types, permissions and login sessions) is not copied: it is recreated by `migrate`, and everyone simply signs in again.
