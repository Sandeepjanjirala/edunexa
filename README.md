# EduNexa

**School ERP for school groups with many branches, built with Django.**

[![CI](https://github.com/Sandeepjanjirala/edunexa/actions/workflows/ci.yml/badge.svg)](https://github.com/Sandeepjanjirala/edunexa/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![Django 5.2 LTS](https://img.shields.io/badge/django-5.2%20LTS-0C4B33)
![PostgreSQL 17](https://img.shields.io/badge/postgresql-17-336791)

EduNexa runs the daily work of a school group: branches, classrooms and teachers, timetables, daily attendance, exams with a principal-approval workflow, fees with online payments, a parent portal, reports and performance analysis. Every role sees only what it is responsible for, and every important change is recorded in an activity log. Everything is also available through a documented REST API, and the whole stack (HTTPS, PostgreSQL, Redis, Celery) is ready to deploy on one Linux server.

![Overview dashboard](docs/screenshots/dashboard.png)

| One-tap attendance (teacher) | Exam review (principal) |
|---|---|
| ![Daily attendance register](docs/screenshots/attendance.png) | ![Exam review](docs/screenshots/exam-review.png) |
| **Weekly timetable (admin)** | **Student report (dark theme)** |
| ![Timetable editing](docs/screenshots/timetable.png) | ![Student report in dark mode](docs/screenshots/student-report-dark.png) |
| **Search with Ctrl+K** | **Parent portal on a phone** |
| ![Global search](docs/screenshots/search.png) | ![Parent overview on a phone](docs/screenshots/parent-phone.png) |
| **AI assistant beside any page** | **REST API (OpenAPI docs)** |
| ![AI assistant answering a teacher's question](docs/screenshots/ai-assistant.png) | ![API documentation](docs/screenshots/api-docs.png) |

## What it does

- **Seven roles:** super admin, branch admin, principal, teacher, accountant, student and parent. Each sees only its own branch, classes, records or children; accountants see fees and nothing academic.
- **Daily attendance:** one register per class per day, one tap per student (or "mark all present"), saved without reloading the page. Every student must be marked, corrections need a reason, before/after values are logged, and families alerted about an absence are told if it is corrected the same day.
- **Timetable and academic year:** grades and terms per branch and year, each branch's periods, and a weekly timetable per class in which the database refuses a class or a teacher booked twice in one period. Teachers see their week and today's lessons.
- **Exams and results:** teachers enter marks, then the workflow runs Draft → Submitted → Published. Only principals publish, and reopening a published exam needs a reason. Each exam sits in the term of its date, and results carry a grade (A1 ... E) from a versioned grading scale that never changes a result already published.
- **Parents:** parent accounts linked to one or more children, with a primary contact. Parents follow attendance and results, download report cards, and apply for leave, which the class teacher approves.
- **Admissions and year end:** import students and their guardians from a CSV with a full preview (all rows saved together, or none), and move a class on at the end of the year in one go (move up, repeat or leave), safe to run twice.
- **Fees and payments:** fee plans per grade, invoices, concessions, cash/UPI/cheque at the office, and online payment through Razorpay (test mode) or a built-in Sandbox. Receipts are numbered without gaps and emailed as PDFs; overdue families get a weekly reminder; finance staff get a collection report with CSV. No real money moves.
- **Notifications:** a notification bell (it refreshes itself) and email for absences, published results, leave decisions and announcements, sent in the background.
- **Students who leave:** an admin records the last day. The student's sign-in stops the next day; parents keep access for a grace period (30 days, or 90 while fees are owed) to download a ZIP of every report card, the fee statement and receipts. Nothing is deleted.
- **Search:** Ctrl+K from any page finds students, people and invoices, each limited to what you may see.
- **AI assistant:** from the "Ask AI" panel on any page, ask in plain language ("who is below 75% attendance?", "how did my child do?", "what is owed?") and a LangGraph agent on Google Gemini answers from read-only tools that see only what you may see. Switched on by `GEMINI_API_KEY`; see [ADR 0015](docs/adr/0015-ai-assistant.md).
- **Dashboards:** for each role, with attendance charts, students below 75% attendance, and what is waiting for you.
- **Reports:** report-card PDFs, printable student reports, subject performance analysis, and CSV exports scoped to your access and protected against spreadsheet formula injection.
- **Security:** login throttling, a forced password change on first sign-in, accounts switched off lose their sessions and tokens at once, a strict Content-Security-Policy (no inline scripts or styles), HSTS and secure cookies, and signed-in pages are never cached. See [SECURITY.md](docs/SECURITY.md).
- **A public showcase:** a responsive landing page and seven password-free demo roles on an isolated PostgreSQL instance. Visitors browse read-only sample records and try private, unsaved previews. See the [public demo guide](docs/PUBLIC_DEMO.md).
- **Interface:** light and dark themes, responsive down to phone width, and keyboard and screen-reader friendly.
- **REST API:** every feature under `/api/v1/` (password reset by email stays a web flow), with JWT sign-in, Swagger UI at `/api/docs/` and ReDoc at `/api/redoc/`. See [API.md](docs/API.md).

## Engineering highlights

| What | How |
|---|---|
| No lost updates | Registers and mark sheets carry a version number, and writes lock the classroom row. Two people saving at once gives one save and one "reload" message, tested with real threads on PostgreSQL. |
| Rules the database enforces | One register per class per day, one mark per student per exam (a score or absent, never both), valid role/branch combinations, no class or teacher booked twice in one timetable period: these are constraints in the database, not just form checks. Rules that compare with another table, such as a score never above the exam's maximum, are checked by the model on every save. |
| Bulk changes that are all or nothing | A CSV import is checked by running every row through the real services and rolling back; confirming replays them in one transaction. Promotion locks the classes and skips students already moved, so a double click or two leaders at once move each student once. See [ADR 0012](docs/adr/0012-import-and-promotion.md). |
| Business logic outside views | Each domain app has `selectors` (reads already limited to the user's scope), `policies` (who may do what) and `services` (writes with transactions, locks and audit). Views only parse input and render output. |
| One set of rules for web and API | The web pages and the REST API call the same selectors, policies and services, and every service checks its own policy, so the two can't disagree. See [ADR 0006](docs/adr/0006-rest-api.md). |
| Careful API security | 15-minute access tokens; refresh tokens that rotate and are blacklisted after use; a password change or deactivation revokes tokens; one sign-in limit shared with the web; out-of-scope records are 404. |
| Background jobs done properly | Celery and Redis. Jobs are queued only after the database commits, are safe to run twice (each notification has a unique key), and re-check the facts before acting. CI starts a real worker and checks it takes jobs. See [ADR 0007](docs/adr/0007-background-jobs-and-caching.md). |
| Payments done carefully | Money in integer paise. A payment is recorded only on a provider-signed webhook (HMAC, constant-time check) or a verified checkout whose amount is fetched from the provider. A repeated event records nothing; money beyond the balance is kept as excess, never discarded. Receipt numbers come from a locked counter inside the payment's transaction, so they are gapless. See [ADR 0008](docs/adr/0008-payments.md). |
| Data migrations tested on real copies | Turning grade text into records and placing every exam in a term ran on copies of existing databases with every row compared before and after, and the migrations run backwards too. See [ADR 0009](docs/adr/0009-grades-and-terms.md). |
| Caching that can't go stale | Dashboard numbers are cached in Redis under keys that include a fingerprint of the registers, so any change gives a new key. |
| No N+1 queries | A test measures each API list's SQL queries with few rows and with many; the count must not change. |
| Layered apps | Eleven apps ordered by dependency, with no circular imports, enforced by an import-linter contract on every test run. See [ARCHITECTURE.md](docs/ARCHITECTURE.md). |
| Production ready, and rehearsed | Caddy (automatic HTTPS) in front of Gunicorn, Celery and PostgreSQL in [`deploy/`](deploy/). Production refuses to start with incomplete settings. A script builds that stack locally under production settings and checks HTTPS, headers and cookies, runs the API checks, crawls every role's pages in a real browser, and runs a backup and restore drill that compares every table. See [DEPLOYMENT.md](docs/DEPLOYMENT.md). |
| Tested in a real browser | Playwright drives Chromium against the real Content-Security-Policy: one-tap attendance, timetable editing, live filters, Ctrl+K search, the bell, dialogs, charts, keyboard use and phone layouts. A crawl opens every page for every role and fails on any console error. |
| Saves that scale | A register or mark sheet is checked row by row, then written in bulk, in the same number of queries for 5 students or 50 (a test checks this). |
| Tested | 539 tests (plus about 1,200 table-driven cases, such as every API endpoint for every role) with about 94% coverage, run on PostgreSQL; CI fails below 85%. CI also runs lint, a migration check, an OpenAPI schema check, a dependency vulnerability scan, the browser tests, the Docker Compose stack with 69 API checks, the upgrade and migration rehearsals, and the production rehearsal. |

The frontend uses Django templates, custom CSS, **jQuery 4.1.0** for application
interactions, HTMX for partial-page updates, and Chart.js for dashboard charts.
These libraries are served locally; see [the frontend architecture](docs/ARCHITECTURE.md)
and [vendored dependency versions](static/vendor/README.md).

## Deploy on the shared Ubuntu VPS

For a **fresh AWS EC2 Ubuntu 24.04 installation alongside Vaani**, use the
[AWS EC2 runbook](docs/AWS_EC2_DEPLOYMENT.md), including its shared 2 GiB capacity
limits. It uses the same host-Nginx helpers and does not migrate the old VPS.

For host Nginx, Cloudflare Full (strict), port 8002 and the existing Video Studio
server, follow [the VPS runbook](docs/VPS_DEPLOYMENT.md). Keep the existing `.env`
and Compose project when upgrading; do not replace production credentials.

```bash
# After first-time environment, DNS and TLS setup in the runbook:
bash scripts/deploy.sh
# Existing VPS: back up, fetch main, build, migrate, restart and verify:
bash scripts/update.sh origin/main
# Optional standalone health verification and backup:
bash scripts/healthcheck.sh
bash scripts/backup.sh
```

Fresh environments can be initialized with `python3 scripts/env.py init .env`.
Nginx/certificate changes require a separate explicit `scripts/nginx.sh --apply`
invocation. See the runbook for demo mode, restore, rollback and safe adoption by
an existing installation. These scripts use `docker-compose.prod.yml`; the older
`deploy/` Caddy workflow remains a separate option. See the
[audit and validation report](docs/DEPLOYMENT_AUDIT.md) for tested scope and limits.

For an already-deployed site, follow the [SSH update quick start](docs/VPS_DEPLOYMENT.md#already-deployed-update-from-github-main).
The updater handles fetching and fast-forwarding Git; after this release,
`bash scripts/update.sh` defaults to `origin/main`. It stops on local edits or
divergent history and preserves the existing environment and database volumes.

## Run it on your computer

You need **Git**, **Python 3.12** and **Docker Desktop** (running). EduNexa uses **PostgreSQL only**, on every computer and server: locally, PostgreSQL runs in Docker and Django can run directly on Windows or in Docker too. These commands are for Windows PowerShell; on macOS or Linux use `python3.12` and `.venv/bin/python`.

```powershell
git clone https://github.com/Sandeepjanjirala/edunexa.git
cd edunexa
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements\dev.txt
.\.venv\Scripts\python.exe setup_local.py        # creates .env, starts PostgreSQL in Docker, migrates
.\.venv\Scripts\python.exe manage.py seed_demo   # under a minute; prints the demo password
.\run_server.bat                                 # or: .\.venv\Scripts\python.exe manage.py runserver
```

Open **http://127.0.0.1:8000/**, choose **Sign In**, and use the password that `seed_demo` printed. For a smaller dataset, use `seed_demo --size small`. For password-free visitor access, run the separate [public demo](docs/PUBLIC_DEMO.md); `DEMO_MODE=1` alone does not grant public login.

Each day, start Docker Desktop and run `.un_server.bat`: it starts PostgreSQL if needed, checks the connection, applies migrations and starts Django. If PostgreSQL can't start, it stops with what to do; it never falls back to SQLite. To get the latest version, run `git pull`, then `.\.venv\Scripts\python.exe -m pip install -r requirements\dev.txt`, then `run_server.bat`. Your `.env` and database are never in Git, so a pull doesn't touch them.

How `DATABASE_URL` works, viewing tables in pgAdmin or DBeaver, backups, troubleshooting, and moving data from an old `db.sqlite3`: **[docs/DATABASE.md](docs/DATABASE.md)**.

The browser tests need Chromium once: `.\.venv\Scripts\python.exe -m playwright install chromium`. Without it they are skipped.

| Role | Username |
|---|---|
| Super admin (whole group) | `superadmin` |
| Branch admin | `admin.madhapur` |
| Principal | `principal.madhapur` |
| Teacher (class teacher of Class 10-A, teaches Mathematics) | `teacher.madhapur` |
| Accountant (fees for Madhapur) | `accountant.madhapur` |
| Student (in Class 10-A) | `student1.madhapur` |
| Parent (of `student1.madhapur`) | `parent1.madhapur` |
| Second branch | `admin.benz-circle`, `principal.benz-circle`, `teacher.benz-circle`, `accountant.benz-circle`, `student1.benz-circle`, `parent1.benz-circle` |

The demo school, *Greenfield Group of Schools*, is synthetic: 2 branches, 250 students and their parents, about three months of attendance, two terms of results, leave requests, announcements, and two terms of fee invoices with office and online payments (some overdue). Accounts use `example.invalid` email addresses. Seeding refuses to run outside development settings or on a database that already has data. To reset the demo password, run `manage.py changepassword superadmin`.

### Everything in Docker

Run `python setup_local.py` once to create `.env`, then:

```powershell
docker compose up --build -d
docker compose exec web python manage.py seed_demo
```

Compose runs the full stack: PostgreSQL, Redis, the web app (gunicorn and WhiteNoise) on http://127.0.0.1:8000/, a Celery worker and scheduler, and Mailpit, which catches every email EduNexa sends so you can read them at http://127.0.0.1:8025/. It uses the same PostgreSQL database as `run_server.bat` (inside Docker, Django reaches it as `db`; from Windows, as `127.0.0.1`). When Django runs directly on Windows, background jobs run inside the request and emails print in the terminal. Data lives in this compose project's Docker volume `postgres_data` (named after the folder, e.g. `erp_postgres_data`): `docker compose stop` stops the stack and keeps it. **Never run `docker compose down -v`**: it deletes the database.

### Public showcase, with isolated sample data

The home page introduces EduNexa. School users choose **Sign In**. For password-free
visitor access, start a separate demo in Docker (PowerShell):

```powershell
.\.venv\Scripts\python.exe scripts/demo.py init --local
docker compose --env-file .env.demo -f compose.demo.yaml up -d --build --wait --wait-timeout 240
```

Open **http://127.0.0.1:8003/**. This creates its own sample PostgreSQL database,
Redis, media and expiring role sessions. Shared records are read-only; previews
are never saved. See [PUBLIC_DEMO.md](docs/PUBLIC_DEMO.md) for Linux/HTTPS deployment,
resource limits, maintenance and disabling access. Actual school data stays separate.

## Tests and code quality

```powershell
.\.venv\Scripts\python.exe -m pytest                 # all tests, on PostgreSQL (run setup_local.py first)
.\.venv\Scripts\python.exe -m pytest --cov           # with a coverage report
.\.venv\Scripts\ruff.exe check . ; .\.venv\Scripts\ruff.exe format --check .
.\.venv\Scripts\pre-commit.exe install               # run ruff and file checks before each commit
```

Tests run on the same local PostgreSQL server, in their own `test_edunexa` database that Django creates and removes, so your data is never touched. To use another server, set `TEST_DATABASE_URL`; the tests refuse any server that isn't on this computer or a Docker/CI service, so they can never reach production.

## Project structure

```text
apps/
  core/          base model, security headers, pagination, template tags, health check, shared API code
  organization/  school group and branches
  audit/         activity log: AuditEvent, audit(), events()
  accounts/      users and roles, sign-in and throttling, account management
  academics/     academic years, classrooms, subjects, teacher assignments
  students/      students, enrollments, admission, guardians (parents)
  communication/ announcements, notifications, email
  attendance/    daily registers, leave requests, absence alerts
  exams/         exams, marks, result workflow, results notifications
  reports/       dashboards and charts, student report, report-card PDF, performance, activity log
  demo/          public landing, isolated role sessions, sample seed and guarded reset
                 each domain app: selectors, policies, services, web views, api/, tests/ with factories
config/          settings (base, dev, prod, test, build), URLs, API URLs, WSGI
deploy/          production: Compose with Caddy HTTPS, env example, backup and restore scripts
e2e/             browser tests, API checks, crawl, and the upgrade, migration and deploy rehearsals
templates/       layout, partials and shared components
static/          design tokens, CSS, JavaScript, SVG icons
docs/            design, architecture, permissions, data rules, deployment, decision records
```

## Start a real school (without demo data)

Use a separate, empty database. After `setup_local.py`, skip `seed_demo` and run `manage.py createsuperuser`, then sign in and set up, in this order:

1. **Academic setup → Organisation name**, then **Branch** for each campus.
2. **Academic year** with its start and end dates.
3. **People & access → Staff account:** branch admins, principals and teachers.
4. **Academic setup → Classroom:** branch, year, grade, section and class teacher.
5. **Subjects**, then **Assign subject teacher** for each class and subject.
6. **Students → Add student** creates the login, admission number and enrollment together.

Initial passwords must be shared privately, and everyone must change theirs at first sign-in. There is no public sign-up.

## Documentation

- [Design and roadmap](docs/DESIGN.md): the six phases EduNexa was built in.
- [Architecture](docs/ARCHITECTURE.md): how the code is organised and how a request flows.
- [REST API](docs/API.md): signing in, conventions, errors and every endpoint.
- [Permissions](docs/PERMISSIONS.md): the full role-by-action access matrix.
- [Data rules](docs/DATA_RULES.md): attendance, results, grading, fees, timetable, import and promotion rules.
- [Database](docs/DATABASE.md): PostgreSQL locally and in Docker, `DATABASE_URL`, graphical tools, backups, troubleshooting, moving SQLite data.
- [Deployment](docs/DEPLOYMENT.md): a Linux server with Docker Compose and HTTPS, releases, backups and restores, the public demo.
- [Security](docs/SECURITY.md): what protects the data, and the pre-release review.
- [End-to-end checks](e2e/README.md): the browser tests and rehearsals, and how to run them.
- [Upgrading](docs/UPGRADING.md): moving data from the single-app version, tested.
- [Decision records](docs/adr/): why the main technical choices were made.
- [Backlog](docs/BACKLOG.md): known limitations and follow-ups, with the phase likely to take each on.

## Status

All six phases are built: the foundation and rebrand, the REST API, background jobs with the parent portal, fees with online payments (test mode), academic operations (grades and terms, a versioned grading scale, timetables, CSV import and year-end promotion), and the release (deployment, leavers' access, demo mode, search, real-browser tests and a security review). A demo instance runs in demo mode behind nginx and Cloudflare; the self-contained Caddy stack is rehearsed in CI. Payments stay in test mode. See the [deployment guide](docs/DEPLOYMENT.md), the [roadmap](docs/DESIGN.md#14-roadmap) and the [backlog](docs/BACKLOG.md).

## License

[MIT](LICENSE).
