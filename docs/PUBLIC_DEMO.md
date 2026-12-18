# Public landing page and isolated live demo

EduNexa has two audiences. Actual school users choose **Sign In** and use the
accounts their administrator issued. Visitors choose **Explore Live Demo**, select
a role, and browse fictional school records without a username or password.

The public home page is `/`. Signed-in users visiting `/` are redirected to
`/dashboard/`. Existing dashboard links use the same Django URL name, `dashboard`.
School login, password recovery, password changes, throttling and permissions
remain in the accounts application. There is no public account registration.

## What was reused

The application already had seven roles, domain permissions, branch scoping,
role-specific dashboards, a deterministic `seed_demo` command, a database marker,
`initialize_demo`, `reset_demo`, an email safeguard and sandbox payments.
The old `DEMO_MODE` login could grant shared writable accounts. It is now disabled
unless **PUBLIC_DEMO_ENABLED=1** is selected on a dedicated demo instance.
`DEMO_MODE=1` alone still supports private synthetic-data rehearsals; it never
grants public login. Existing production deployment scripts retain their behavior.

## Where the data lives

```mermaid
flowchart TD
  Visitor[Visitor] --> School[School domain: public landing page]
  School -->|Sign In| ERP[Real ERP application]
  ERP --> SchoolDB[(School PostgreSQL)]
  School -->|Explore Live Demo: ordinary HTTPS link| Demo[Dedicated demo subdomain]
  Demo --> DemoDB[(Separate demo PostgreSQL)]
  Demo --> DemoRedis[Separate demo Redis]
  Demo --> DemoMedia[Separate demo media volume]
```

These are separate application instances. A link does not copy records or share
authentication. The demo has its own Compose project, private internal network,
database container, database user, volumes, Redis and randomly generated secrets.
Never combine `compose.demo.yaml` with another Compose file, join its network to a
school network, reuse school credentials, or restore a school backup into it.

The database and user must both be named `edunexa_demo`. The random
`DEMO_INSTANCE_ID` must match the marker created inside that empty database.
This detects an accidental connection to an uninitialized or differently seeded
database. The containers and separate credentials enforce the actual separation;
a marker is not a substitute for operating separate infrastructure. An operator
with database/server administrator access can bypass application safeguards.

## Local Windows startup

Prerequisites: Docker Desktop running Linux containers and Python 3.12. Run in
PowerShell from `C:\ERP\ERP`. These commands do not use or change the school `.env`
or its database. The initializer refuses to overwrite an existing demo environment.

```powershell
cd C:\ERP\ERP
.\.venv\Scripts\python.exe scripts/demo.py init --local
docker compose --env-file .env.demo -f compose.demo.yaml config --quiet
docker compose --env-file .env.demo -f compose.demo.yaml up -d --build --wait --wait-timeout 240
```

Open **http://127.0.0.1:8003/**, choose Explore Live Demo, then a role. Port 8003
keeps the demo separate from a local school app on 8000. Use Docker Desktop's
`edunexa-demo` project to see its web, PostgreSQL, Redis and gateway containers. The
`initialize` container is expected to exit successfully after migrations and seeding.
On Windows the PostgreSQL volume lives in Docker Desktop's Linux storage, not a
SQLite file. PostgreSQL is the only runtime database.

If the virtual environment is absent, `py -3.12 scripts/demo.py init --local` also
works: the generator uses only Python's standard library. No Python worker runs on
Windows; all application processes in this workflow run in Linux containers.

```powershell
# Inspect service status and application logs.
docker compose --env-file .env.demo -f compose.demo.yaml ps
docker compose --env-file .env.demo -f compose.demo.yaml logs --tail 80 web
# List the demo's database tables. Database commands here run inside its container.
docker compose --env-file .env.demo -f compose.demo.yaml exec db psql -U edunexa_demo -d edunexa_demo -c '\dt'
# Stop containers while retaining sample data and volumes.
docker compose --env-file .env.demo -f compose.demo.yaml down
# Start again; initialization preserves the existing demo.
docker compose --env-file .env.demo -f compose.demo.yaml up -d --wait --wait-timeout 240
```

Do not add `-v` to `down` when you want to retain data. Do not point the normal
local `.env` at the demo as a way to migrate data. No existing local records are
copied into this showcase.

### Connect the local school's demo button

The app at `http://127.0.0.1:8000/` is the regular school app. Starting it does not
start the separate demo. After the demo above is running, add this one setting to
the school's local `.env` and restart `python manage.py runserver`:

```dotenv
PUBLIC_DEMO_URL=http://127.0.0.1:8003
```

Now **Explore Live Demo** on port 8000 redirects to the working role chooser on
port 8003. Keep `PUBLIC_DEMO_ENABLED` off on the school app. HTTP demo links are
accepted only for loopback addresses under `config.settings.dev`; production
continues to require HTTPS and a separate hostname. If the link is not configured,
visitors see a short unavailable message instead of inactive role cards.

## Sessions and permitted interactions

All seven role cards use POST forms with CSRF tokens. No passwords are included
in HTML, JavaScript, URLs or public responses. All sample accounts in the public
demo have unusable passwords. Password login, password reset, password changes,
JWT/API access and account changes are blocked in this instance.

Every visitor receives a separate server-side session. A role switch flushes the
old session and creates a new one. Sessions have a fixed 30-minute lifetime by
default (`DEMO_SESSION_SECONDS`, allowed range 60–3600 seconds). Requests check the
absolute deadline and the current seed generation. A reset changes the generation
and removes existing sessions, so visitors must choose a role again.

HTTPS uses host-only `__Host-edunexa_demo_session` and `__Host-edunexa_demo_csrf`
cookies, Secure, HttpOnly and SameSite=Lax. Neither cookie has a parent-domain
Domain attribute. The real school instance uses a separate database and secret,
and also rejects any session carrying demo authentication metadata.

Visitors can use actual dashboards, lists, search, report filters, attendance
views, published marks, fee statements and branch views within the selected role's
permissions. The demo banner always offers role switching, exit and an attendance
preview. That preview calculates a hypothetical register using bounded inputs;
it never saves records, sends notifications or affects another visitor.

Shared school data is **read-only**, including for Super Admin. Mutating HTTP
requests are denied before the domain view runs. Browsing and preview rendering
also run in a PostgreSQL read-only transaction with a five-second SQL timeout.
Only session creation/logout and authentication metadata writes are allowed.
Session storage is outside the browsing transaction. PostgreSQL's transaction
behavior is documented in its [SET TRANSACTION reference](https://www.postgresql.org/docs/17/sql-set-transaction.html).

PDF/ZIP/CSV exports, payment checkout, imports, uploads, AI assistant and all API
routes are unavailable in the public demo. An attempted save shows an explanatory
page. The application does not pretend a blocked save succeeded. Read-only access
does not demonstrate every production write workflow.

SMTP and payment/AI credentials make demo startup fail. The demo uses Django's
dummy mail backend, suppresses application notification jobs and has no paid
integration keys. The application Docker network is internal, with no external default
gateway. Only the small proxy container joins a separate ingress network; PostgreSQL and Redis have no published ports. See [Docker's internal
network documentation](https://docs.docker.com/reference/compose-file/networks/).

Redis enforces 120 requests per minute per source IP and 12 demo logins/role
switches per minute. A Redis failure denies access instead of removing the limit.
The Nginx example adds connection/request limits and a 16 KiB request-body limit.
Multiple visitors sharing an IP also share these limits. These are modest abuse
controls, not protection against a large distributed denial-of-service attack.
The proxy must overwrite X-Real-IP; never expose the application port publicly.

## Synthetic school data

The existing seed creates two fictional branches with classes, academic years,
teachers, students, guardian relationships, daily attendance, leave, exams, marks,
published results, fee plans, invoices, payments and receipts. Emails use
`example.invalid`; phone numbers are blank. Names and marks use a fixed random
seed; dates are relative to the current school year.

`DEMO_SIZE=small` is the default for a small server: 16 students across four
classrooms and a shorter history. `full` creates 250 students and a longer
history. Public seeding checks every application table for existing records,
apart from Django's generated content types and permissions, before writing the
identity marker. It refuses an occupied database. Seed credentials are disabled
and not printed in public-demo mode.

## Reset and maintenance

Normal restarts preserve data. Because visitors cannot change shared records,
scheduled resets are **off by default** (`DEMO_RESET_HOURS=0`). A manual reset is
enough to refresh dates or switch sample size. Run this only against the separate
demo project:

```sh
docker compose --env-file .env.demo -f compose.demo.yaml exec -T web python manage.py reset_demo --size small
docker compose --env-file .env.demo -f compose.demo.yaml exec -T web python manage.py clearsessions
```

The reset requires DEMO_MODE, the synthetic-data marker, the exact public database
name and matching instance identity. PostgreSQL advisory locks prevent concurrent
reset/initialization and protect active requests. If the database is busy, the
command refuses; retry during a quiet period. Flush and reseed are one transaction:
failure rolls back. Visitors receive a maintenance response during the reset,
then choose a role again. Logs report outcomes without credentials.

For an optional periodic refresh, set `DEMO_RESET_HOURS=24` in `.env.demo`, then:

```sh
docker compose --env-file .env.demo -f compose.demo.yaml --profile maintenance up -d --wait --wait-timeout 240
```

This adds a dedicated worker and one Beat scheduler using the demo's Redis and
`demo-maintenance` queue. It runs no school notification schedules. Do not scale
Beat above one. Budget for these additional processes before enabling them.

## VPS and AWS EC2 deployment

No DNS records or remote servers are changed by this feature. The following are
manual deployment steps for a host you administer. Start with the existing
[VPS guide](VPS_DEPLOYMENT.md) or [EC2 guide](AWS_EC2_DEPLOYMENT.md) for Docker and
host Nginx. A separate demo host is the simplest isolation and capacity option.

1. Choose a distinct hostname such as `demo.example.com`. Keep real school users
   on their existing hostname. Point the demo DNS record at the chosen demo host.
2. Check out the reviewed commit in a separate directory. Generate a **new**
   environment; never copy the school `.env`:

   ```sh
   python3 scripts/demo.py init --domain demo.example.com
   chmod 600 .env.demo
   docker compose --env-file .env.demo -f compose.demo.yaml config --quiet
   docker compose --env-file .env.demo -f compose.demo.yaml up -d --build --wait --wait-timeout 240
   docker compose --env-file .env.demo -f compose.demo.yaml exec -T web python manage.py check --deploy --fail-level WARNING
   ```

3. Obtain a TLS certificate for the demo hostname through your existing ACME
   workflow. For a new host with Certbot and Nginx installed, an HTTP-only server
   block serving `/.well-known/acme-challenge/` from `/var/www/certbot` lets you use:

   ```sh
   sudo mkdir -p /var/www/certbot
   sudo certbot certonly --webroot -w /var/www/certbot -d demo.example.com
   ```

4. Adapt `deploy/nginx/demo.conf.example`: replace hostname/certificate paths and,
   if necessary, port 8003. Install it separately from the school configuration,
   run `sudo nginx -t`, then `sudo systemctl reload nginx`. Keep 8003, PostgreSQL
   and Redis private; expose only HTTPS/HTTP and your restricted SSH access.
   Verify certificate renewal using your existing Certbot timer/workflow. With
   Cloudflare, use Full (strict) and a valid origin certificate.
5. Visit `https://demo.example.com/`, test each role, switching and exit. Confirm
   the sample data notice and that saves are blocked. Check the host-only Secure
   cookies in browser developer tools. Use `docker compose ... logs` for errors.
6. On the **real school's** environment, add only
   `PUBLIC_DEMO_URL=https://demo.example.com`, then use its normal deployment/update
   process to restart the application. Leave PUBLIC_DEMO_ENABLED off there. The
   school landing page's demo button now links to the separate hostname.

The local `demo_local` settings accept only loopback HTTP hosts. Never use them on
a public server. The HTTPS `demo` settings inherit the production checks and refuse
incompatible configuration. The ordinary `prod` and `dev` settings refuse public
demo authentication entirely.

## Capacity and limitations

The default demo has one Gunicorn worker with two threads, PostgreSQL, Redis and a small Nginx gateway.
Runtime memory ceilings total **544 MiB** (web 256, database 192, Redis 64, gateway 32).
Initialization can additionally use up to 384 MiB, and Docker/OS memory and builds
need separate headroom. Limits are ceilings, not reservations or proof of safety.
The optional worker/Beat add 448 MiB of configured ceilings.

Measurements from the disposable rehearsal are recorded in
[PUBLIC_DEMO_VERIFICATION.md](PUBLIC_DEMO_VERIFICATION.md). They describe a small
synthetic dataset and a short browsing exercise, not production load capacity.

Do not assume a 2 GiB EC2 instance can run two full ERP stacks plus another app.
Prefer a separate small demo host, or measure the existing workload's peak and
leave OS/build/recovery headroom before adding this four-service demo. Build the
image in CI or on another machine if the shared host lacks build memory. Keep
scheduled resets off and use the small seed for the lightest supported option.

## Disable public demo access

Remove `PUBLIC_DEMO_URL` from the school's environment and restart that app through
its normal process. Stop the separate demo (including optional maintenance):

```sh
docker compose --env-file .env.demo -f compose.demo.yaml --profile maintenance down
```

The volumes remain. Remove or disable the demo's Nginx site separately if desired.
Setting PUBLIC_DEMO_ENABLED=0 in a dedicated demo configuration makes startup fail
closed; it does not turn the demo instance into a real-school application.

## Verification commands

Use a disposable local PostgreSQL server for TEST_DATABASE_URL; the runner creates
its own test database. Never supply a production connection. On Windows replace
`python` with `.\.venv\Scripts\python.exe` and `ruff` with its virtualenv executable.

```sh
ruff check .
ruff format --check .
python manage.py check
python manage.py makemigrations --check --dry-run
pytest --cov --cov-report=term-missing:skip-covered --cov-fail-under=85
python -m pip_audit -r requirements/prod.txt -r requirements/dev.txt
docker build -t edunexa:demo .
python e2e/rehearse_public_demo.py
```

The public rehearsal never reads the school's `.env`. It generates a random project,
checks private networks/volumes, performs HTTP/CSRF/session/reset checks, records
memory usage and removes only its own containers. Artifacts and retained test
volumes are identified in its output. Browser regression tests save screenshots
under `.deploy/public-showcase/screenshots` unless EDUNEXA_SCREENSHOT_DIR is set.
