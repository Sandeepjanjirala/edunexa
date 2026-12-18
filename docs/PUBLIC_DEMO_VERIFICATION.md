# Public showcase implementation and verification

Verified locally on 18 December 2026. Base revision: `1ecdd13` on `main`; the
working tree was clean before implementation. All rehearsal data was generated
in disposable PostgreSQL databases. No production server, DNS record or real
school dataset was used.

## Architecture findings and changes

The repository already used PostgreSQL exclusively, Django 5.2.20, role and branch
permissions, session/JWT authentication, Redis, Celery, Docker and host-Nginx/Caddy
deployment workflows. `/` previously required authentication and rendered the
role-specific dashboard. Existing `DEMO_MODE` included shared writable role
accounts, a synthetic seed and a marker-guarded nightly reset.

The public home now explains implemented features and links to school login or
the independently deployed demo. The existing dashboard is at `/dashboard/`;
signed-in home visitors are redirected there. Login retains its authentication,
recovery and throttling behavior and adds visitor guidance and navigation.

Seven role cards reuse the actual role enum and seeded accounts. POST/CSRF login
creates an independent 30-minute session. A visible banner identifies the role,
fictional data, role switching, exit and an unsaved attendance preview.

The public demo requires dedicated settings, explicit enablement, a fresh instance
UUID, its own `edunexa_demo` PostgreSQL database/user, Redis, media, secrets and
host-only cookies. Standard school settings reject public demo authentication.
Only the gateway has an ingress network; web/database/cache stay on an internal
network. Shared records are read-only, including for Super Admin. Mutation requests
are blocked; SQL read-only transactions additionally protect browsing.

## Screenshots

These are actual Playwright screenshots, not design mockups. All dashboard records
come from the fictional seed. The desktop landing screenshot shows a normal
school instance; the mobile/dark examples show the separate demo instance.

| View | Screenshot |
|---|---|
| Public landing, desktop | [Open](images/public-demo/landing-desktop.png) |
| Public landing, mobile | [Open](images/public-demo/landing-mobile.png) |
| Public landing, dark theme | [Open](images/public-demo/landing-dark.png) |
| Seven-role selection | [Open](images/public-demo/demo-roles.png) |
| Super Admin dashboard | [Open](images/public-demo/dashboard-superadmin.png) |
| Branch Admin dashboard | [Open](images/public-demo/dashboard-admin.png) |
| Principal dashboard | [Open](images/public-demo/dashboard-principal.png) |
| Teacher dashboard | [Open](images/public-demo/dashboard-teacher.png) |
| Accountant dashboard | [Open](images/public-demo/dashboard-accountant.png) |
| Student dashboard | [Open](images/public-demo/dashboard-student.png) |
| Parent dashboard | [Open](images/public-demo/dashboard-parent.png) |

Browser checks cover 390, 768 and 1440-pixel viewports, horizontal overflow, keyboard
entry and skip navigation, theme switching, all seven dashboards, role switching,
private preview and exit, with JavaScript/CSP errors treated as failures.

## Security and data

- No public registration, credentials in responses or authentication through GET.
- All public seed accounts have unusable passwords; password and JWT flows are
  disabled on the public instance. Normal school authentication is preserved.
- Read-only sessions retain the existing role and branch visibility rules.
- POST/PUT/PATCH/DELETE mutations, uploads, imports, API calls, paid assistant,
  payment checkout and heavy PDF/ZIP/CSV exports are blocked.
- SMTP/payment/AI credentials are refused at startup. Mail uses the dummy backend;
  notification jobs are suppressed. The app has no external network route.
- Redis rate limits fail closed on cache failure. The HTTPS proxy limits requests,
  connections and body size. Session expiry is absolute, not extended by browsing.
- Public seed refuses occupied application tables. Data uses example.invalid email
  addresses and blank phone numbers; no school backup is imported.
- Reset validates configuration, database name and bound identity; PostgreSQL
  advisory locks coordinate visitors and maintenance. Flush/reseed is atomic.
  New seed generations revoke old sessions. Automatic resets default to off.

This is a shared **read-only** demonstration, not a writable per-visitor school.
The private preview is a hypothetical calculation. Database/server administrators
remain trusted operators. A seed marker does not protect a database that an
administrator deliberately repurposes or modifies outside the application.

## Resource measurements

Docker Desktop Linux containers; PostgreSQL 17; small seed (16 students, four
classrooms, two branches). Values are snapshots from `docker stats --no-stream`.
The browsing exercise used two independent browser sessions and repeated dashboard
visits; it is not a sustained load test or a measured peak.

| Service | Idle MiB | During browsing MiB |
|---|---:|---:|
| Django/Gunicorn | 125.60 | 132.50 |
| PostgreSQL | 33.56 | 37.57 |
| Redis | 4.04 | 4.06 |
| Nginx gateway | 12.50 | 13.91 |
| **Total** | **175.70** | **188.04** |

Earlier repeated default-stack samples were approximately 174–191 MiB. With the
optional worker and Beat enabled, a separate snapshot totaled **439.03 MiB**.
The worker successfully ran a job through the separate demo Redis/queue.

Default runtime memory ceilings total 544 MiB; initialization can add 384 MiB.
Optional worker/Beat add 448 MiB of ceilings. OS, Docker, image building and the
existing school's workload are additional. Two complete stacks on a shared 2 GiB
EC2 instance are not approved by these measurements. Prefer a separate demo host,
or measure existing peak usage and leave substantial operational headroom before
adding the small demo. Build elsewhere when host build memory is constrained.

## Validation results

The complete PostgreSQL suite passed: **617 passed, 0 failed, 0 skipped**, in
433.36 seconds, including all **23 Playwright browser tests**. Total coverage was
**94.40%**. The coverage gate remains 85%; no gate or security check was disabled.

| Check | Result |
|---|---|
| Complete PostgreSQL suite, including concurrency and browser tests | 617 passed; 0 failed; 0 skipped |
| Coverage | 94.40%; existing 85% gate retained |
| Playwright browser tests | All 23 passed, including public pages and seven demo roles |
| Ruff lint and format | Passed |
| Django system checks | Passed |
| Migration consistency | Passed; one new marker-identity migration |
| Import architecture contract | Passed |
| pip-audit, production and development requirements | No known vulnerabilities found |
| Docker image builds | Passed |
| Production/demo Compose validation | Passed |
| Nginx HTTPS template with disposable certificate | `nginx -t` passed |
| Public demo deployment checks | Passed with production HTTPS settings |
| Public demo integration rehearsal | Passed: separate networks/volumes/database, independent sessions, CSRF, secure cookie attributes, preview, reset revocation, restart, optional worker/Beat |
| Host-Nginx production rehearsal | Passed: empty initialization, migrations, worker, database/media/Redis persistence, backup and restore |
| HTTPS production rehearsal | Passed: trusted local TLS, security headers/cookies, API checks, all seven browser roles, 48-table/1,538-row backup comparison, restore and guarded reset |

The first iterations caught a test URL fixture missing auth routes, tests that
still treated `/` as the protected dashboard (including the public-route allowlist), and Docker Desktop's inability to
publish directly from the internal application network. They were corrected;
the gateway preserves application egress isolation. The HTTPS rehearsal now uses
a unique project and an ignored workspace directory so temporary-file cleanup
cannot remove its configuration mid-run, and paths work through Windows/Git Bash.

## Files changed

- Public presentation: `templates/public/`, `templates/demo/`, login and banner
  templates, `static/css/public.css`, shared banner styling and navigation.
- Routing/session boundary: `apps/demo/views.py`, `urls.py`, `middleware.py`, context
  processor; dashboard URL moved in `apps/reports/urls.py`.
- Data safety: marker fields/migration, existing seed/initialize/reset commands and
  services; public notification suppression and hidden assistant setup.
- Configuration: `config/demo.py`, dedicated demo settings, base/production guards,
  environment examples, `compose.demo.yaml`, `scripts/demo.py`, Nginx templates.
- Verification: public security/settings/browser tests, updated authentication
  routing expectations, production/public rehearsal harnesses and CI demo job.
- Documentation: README, deployment guides, ADRs 0014/0016, this report, the beginner
  demo guide and screenshots. Secrets, databases, backups and raw logs stay ignored.

## Local startup and deployment handoff

From `C:\ERP\ERP` in PowerShell with Docker Desktop running:

```powershell
.\.venv\Scripts\python.exe scripts/demo.py init --local
docker compose --env-file .env.demo -f compose.demo.yaml up -d --build --wait --wait-timeout 240
```

Open **http://127.0.0.1:8003/**. An existing `.env.demo` is deliberately not
overwritten; reuse it or choose a separate configuration file as documented.

For Ubuntu/VPS/EC2, follow [PUBLIC_DEMO.md](PUBLIC_DEMO.md): choose a separate demo
hostname/host, generate new secrets using `--domain`, start the separate stack,
install the HTTPS proxy/certificate and link from the school environment with
PUBLIC_DEMO_URL. DNS, certificates, capacity review and actual remote deployment
are manual actions. No live deployment was performed.

The final handoff records the commit hash, normal GitHub push and Actions result.
Rehearsal artifacts remain ignored under `.deploy/`; owned test containers are
stopped, and the public/VPS rehearsal volumes are retained for inspection.
