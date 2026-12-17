# Fresh EduNexa deployment on AWS EC2

Use the existing **host Nginx + `docker-compose.prod.yml` + `scripts/`** stack.
This runbook targets Ubuntu Server **24.04 LTS amd64**, SSH user **ubuntu**, in
**ap-southeast-2 (Sydney)**, with Cloudflare **Full (strict)** and the domain
**edunexa.sandeepwebsolutions.in**. It does not migrate or restore the old VPS.
Do not use the alternative Caddy files under `deploy/` for this installation.

The requested t3.small has 2 vCPUs, 2 GiB RAM, 2 GiB swap and 20 GiB gp3 EBS.
It is a constrained evaluation target, **not a verified production capacity for
EduNexa plus Vaani**. Read the capacity section before putting real users on it.
No AWS resources are created by these scripts. No remote deployment was performed
when preparing this runbook.

## Isolation and connections

```text
Browser -> Cloudflare -> EC2 host Nginx :443 -> 127.0.0.1:8002 -> web :8000
                                                               |      |
                                                         db:5432   redis:6379
                                                                      |
                                                            worker <- queue <- beat
```

| Item | EduNexa configuration |
|---|---|
| Checkout | `/home/ubuntu/edunexa` |
| Compose project | `edunexa` |
| Internal bridge network | `edunexa_default`, dedicated to this project |
| Host binding | `127.0.0.1:8002`; no public application binding |
| PostgreSQL database/user | `edunexa` / `edunexa`, inside its own `db` service |
| Database volume | `edunexa_postgres_data` -> `/var/lib/postgresql/data` |
| Redis | Own service and `edunexa_redis_data` -> `/data`; AOF every second |
| Media volume | `edunexa_media_data` -> `/app/media`, shared by application services |
| Scheduler | Exactly one `beat` container; deploy/rollback enforce `--scale beat=1` |
| Nginx file | `/etc/nginx/sites-available/edunexa-edunexa.sandeepwebsolutions.in.conf` |
| Let's Encrypt lineage | `/etc/letsencrypt/live/edunexa.sandeepwebsolutions.in/` |

Vaani must retain its own project, domain, loopback port, network, volumes and
credentials. Do not connect its services to `edunexa_default`, stop its containers,
edit its environment, or reuse its databases. The shared host Nginx can route
both domains using separate server blocks. Nothing here requires Vaani changes.

Run commands below in an **SSH terminal on EC2**, as `ubuntu`, unless `sudo` is
shown. Do not run `sudo docker compose` or `sudo scripts/deploy.sh`; keep the
checkout and deployment state owned by `ubuntu`. Docker group access grants
root-equivalent privileges.

## AWS and host prerequisites

Before SSH access, arrange these through your normal AWS administration process:

- Ubuntu 24.04 **x86_64**, not an ARM AMI; t3.small; 20 GiB gp3 root disk, encrypted.
- An SSH key pair and a public route to the instance. Use a stable public address
  for DNS; an auto-assigned address can change after stop/start. Review AWS charges
  for addresses, storage and compute yourself; this runbook creates none of them.
- Security group inbound TCP **22 only from your administrator IP/CIDR**, TCP
  **80 and 443** for HTTP-01 certificate issuance and HTTPS. No rules for 8002,
  5432, 6379, or the Docker API. Preserve Vaani's required rules.
- Outbound DNS, HTTPS for package/image/API downloads, and the configured SMTP
  port (normally 587). Use an SMTP provider with submission over TLS; do not
  depend on EC2 outbound port 25. More restrictive outbound rules must also permit
  existing Vaani traffic.
- If a host firewall already exists, permit 80/443 using its established policy.
  Do not reset UFW/iptables or replace shared Docker daemon configuration.
- Record Vaani's current health URL, container status and resource use before and
  after deploying EduNexa. Its capacity is not inferable from this repository.

Check the shared host without changing it:

```bash
whoami
cat /etc/os-release
uname -m
free -m
swapon --show
df -h / /var/lib/docker 2>/dev/null
sudo ss -ltnp
```

If Docker and Nginx are already installed, also run:

```bash
docker compose version
docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
docker stats --no-stream
sudo nginx -t
```

Resolve any owner of port 8002 before deployment; never stop it automatically.
If another proxy already owns 80/443, review that architecture before installing
Nginx. A fresh instance should not already contain an `edunexa` project/volume.

## Clone and install only missing host dependencies

SSH example (run on your computer; substitute the key path and actual address):

```bash
ssh -i /path/to/key.pem ubuntu@EC2_PUBLIC_IP
```

Then, on EC2:

```bash
if ! command -v git >/dev/null; then
  sudo apt-get update
  sudo env NEEDRESTART_MODE=l apt-get install -y --no-upgrade git
fi
cd /home/ubuntu
git clone --branch main https://github.com/Sandeepjanjirala/edunexa.git edunexa
cd /home/ubuntu/edunexa
git status --short
git rev-parse HEAD
bash scripts/bootstrap_ubuntu.sh
```

Clone once. On a rerun, use the existing folder; do not overwrite an existing
checkout or its `.env`. A nonzero bootstrap check lists missing dependencies or
an access/configuration issue. To install the reported missing packages:

```bash
sudo bash scripts/bootstrap_ubuntu.sh --install
```

The helper detects tools before installation: **Git, Python 3, curl, Nginx,
Certbot, OpenSSL, util-linux (`flock`), iproute2 (`ss`), CA certificates**.
On a host without a container runtime it installs Docker's official Ubuntu apt
packages: `docker-ce`, `docker-ce-cli`, `containerd.io`, `docker-buildx-plugin`,
`docker-compose-plugin`. It does not run an OS upgrade or replace an installed
Docker/Certbot distribution. Existing runtime packages or Docker apt configuration
without a usable CLI cause a refusal for manual repair, including interrupted
initial installations. It never uninstalls conflicts to force installation.
For a fresh Docker installation it selects the newest available **Compose v2**
package from that Ubuntu repository, and stops if no v2 package is available.
It does not silently substitute a different major version for the requested target.

Package installation can start newly installed services. `NEEDRESTART_MODE=l`
prevents automatic restarts of unrelated services by needrestart. Existing Nginx
sites, certificates and `/etc/docker/daemon.json` are preserved; no global log
settings or container cleanup is applied. Repeating the helper when all tools
are present performs no package installation.

Use Docker **Compose v2 or a compatible newer plugin**, invoked as `docker compose`,
with `up --wait --wait-timeout`, service `scale`, and standard Compose resource
limits, plus a compatible **Docker Buildx plugin** for builds. Both preflight and
bootstrap reject missing Buildx. Legacy `docker-compose` v1 is unsupported. Existing incompatible versions
must be upgraded separately in a planned maintenance window; the helper stops.

Grant the deployment user Docker access if necessary:

```bash
if ! id -nG ubuntu | tr ' ' '\n' | grep -qx docker; then
  sudo usermod -aG docker ubuntu
fi
```

Log out and SSH in again after changing membership. Then:

```bash
cd /home/ubuntu/edunexa
docker info >/dev/null
bash scripts/bootstrap_ubuntu.sh
```

If an already-installed Docker daemon or Nginx is stopped, investigate why before
starting it; the helper does not restart shared services. The rest of the workflow
requires Docker and host Nginx running.

## Swap without replacing an existing swap configuration

Skip creation if at least 2 GiB swap is already active. The following explicit
host step creates `/swapfile` only when no swap exists and there is enough disk;
it refuses an existing file or fstab entry instead of overwriting it:

```bash
sudo bash <<'SH'
set -euo pipefail
swap_kb=$(awk '/SwapTotal:/ {print $2}' /proc/meminfo)
# A swapfile reserves one page for its header; usable SwapTotal is slightly smaller.
target_swap_kb=$((2097152 - $(getconf PAGESIZE) / 1024))
if (( swap_kb >= target_swap_kb )); then
  echo 'Existing swap retained.'
  exit 0
fi
if (( swap_kb > 0 )) || [[ -e /swapfile || -L /swapfile ]] ||
   awk '$1 == "/swapfile" {found=1} END {exit !found}' /etc/fstab; then
  echo 'Review existing swap manually; nothing was replaced.' >&2
  exit 1
fi
[[ $(df -Pk / | awk 'END {print $4}') -ge 5242880 ]]
umask 077
set -o noclobber
: > /swapfile
fallocate -l 2G /swapfile
chmod 600 /swapfile
mkswap /swapfile
swapon /swapfile
printf '/swapfile none swap sw 0 0\n' >> /etc/fstab
SH
swapon --show
free -m
```

Swap provides emergency headroom and can cause substantial latency. It is never
counted as available RAM by deployment preflight. No system-wide swappiness
setting is changed for Vaani.

## Create a fresh production environment

```bash
cd /home/ubuntu/edunexa
python3 scripts/env.py init .env \
  --profile shared-small \
  --domain edunexa.sandeepwebsolutions.in \
  --port 8002
chmod 600 .env
nano .env
```

Initialization generates random secrets without displaying them and refuses to
overwrite an existing file. On subsequent runs, edit and validate the existing
file; do not initialize again. Do not paste the file into chats or logs.

| Setting | Required action |
|---|---|
| `COMPOSE_PROJECT_NAME`, `PORT` | Keep `edunexa` and `8002` |
| `SITE_DOMAIN`, `SITE_URL` | Generated domain and its `https://` URL |
| `ALLOWED_HOSTS` | Generated domain plus `127.0.0.1`; no wildcard |
| `CSRF_TRUSTED_ORIGINS` | `https://edunexa.sandeepwebsolutions.in` |
| `DEBUG`, `TRUST_PROXY` | Keep `False` and `1`; production also enforces `DEBUG=False` |
| `DJANGO_SECRET_KEY`, `POSTGRES_PASSWORD` | Keep generated values private and stable |
| `DEMO_MODE` | Keep **0** for school records |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS` | Real SMTP submission host, normally 587 with TLS=1 |
| `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | Your provider's credentials, if required |
| `DEFAULT_FROM_EMAIL` | Sender/domain verified with your email provider |
| `ERROR_EMAILS` | Optional monitored administrator addresses |
| `GEMINI_API_KEY` | Optional Google key; without it the AI assistant is disabled |
| `RAZORPAY_*` | Optional **test-only** credentials; live keys are rejected |

Payment processing in this application is currently test/sandbox only. Blank
payment keys enable simulated checkout; **this is not a live-money deployment**.
The AI assistant sends questions and relevant authorized records to Google when
configured. No external credentials are created or tested automatically.

The profile adds `WEB_CONCURRENCY=1`, `WEB_THREADS=2`, `WORKER_CONCURRENCY=1`,
`POSTGRES_SHARED_BUFFERS=64MB`, `POSTGRES_WORK_MEM=2MB`,
`POSTGRES_MAINTENANCE_WORK_MEM=32MB`, `POSTGRES_MAX_CONNECTIONS=40`.
Existing environments without these new keys retain the previous defaults.
The profile changes concurrency/working memory, not the container memory ceilings.

```bash
python3 scripts/env.py validate .env
docker compose --env-file .env -f docker-compose.prod.yml config --quiet
```

Use `config --quiet`: resolved Compose output contains secrets. Compose injects
the internal database/Redis URLs. Secure cookies, HTTPS redirect, HSTS and the
trusted proxy header remain enabled. `.env`, media and `.deploy/` are excluded
from Git and Docker builds. Plain `docker restart` does not load edited env values;
use the deployment workflow to recreate containers.

## First deployment before DNS/HTTPS

```bash
bash scripts/deploy.sh --local-only
bash scripts/healthcheck.sh --local-only
docker compose --env-file .env -f docker-compose.prod.yml ps
docker compose --env-file .env -f docker-compose.prod.yml exec web python manage.py createsuperuser
```

`--local-only` skips DNS preflight and public/origin HTTPS probes, but retains
Ubuntu/tool/env/project/port/disk/physical-RAM checks and all application checks.
It does not claim public deployment success. All five services must be healthy.

The helper builds **one application image** for web/worker/beat, serializes Compose
operations, validates production settings, starts PostgreSQL/Redis, runs migrations
once in a one-off container, verifies static collection, then starts application
services. The database starts empty; no demo users or passwords are created.
`createsuperuser` prompts privately for the first administrator's password.

Verify manually without weakening Django's HTTPS settings:

```bash
curl --fail -H 'Host: edunexa.sandeepwebsolutions.in' \
  -H 'X-Forwarded-Proto: https' http://127.0.0.1:8002/health/
docker compose --env-file .env -f docker-compose.prod.yml exec -T web python manage.py migrate --check
```

Repeat `bash scripts/deploy.sh --local-only` if necessary. Existing volumes and
credentials are reused, migrations are repeatable, and subsequent deployments
take backups before migrations. A failed migration leaves application services
stopped for repair rather than serving a partially migrated database.

Static assets are collected into the image at `/app/staticfiles` and served by
WhiteNoise through Django/Nginx. Media persists at `/app/media`; do not add a public
Nginx media alias for private school files. Current CSV imports are processed on
receipt rather than saved as uploaded files. The default proxy upload limit is
10 MiB (`UPLOAD_LIMIT=10m`); application limits still apply.

## DNS, Nginx and certificates, in order

1. Finish local-only deployment first.
2. In Cloudflare, set the domain's **A record to this EC2 public address**. This
   changes traffic away from the old VPS; no data is copied. Initially use
   **DNS only** for straightforward HTTP-01 validation. Keep SSL mode Full (strict).
3. Remove an obsolete AAAA record unless EC2 IPv6 routing/firewall and Nginx IPv6
   listeners are deliberately configured. This helper generates IPv4 listeners.
4. Ensure inbound 80/443 works. Cloudflare redirects/WAF must not intercept
   `/.well-known/acme-challenge/`. DNS must reach this instance before issuance.
5. Preview, then install only EduNexa's vhost and obtain its certificate:

```bash
bash scripts/nginx.sh
cat .deploy/nginx.conf
read -r -p 'ACME contact email: ' ACME_EMAIL
sudo bash scripts/nginx.sh --apply --obtain-certificate --email "$ACME_EMAIL"
bash scripts/healthcheck.sh
```

The helper checks existing Nginx config, refuses unmanaged files or a duplicate
domain, snapshots its own vhost, validates before reload, and restores its prior
configuration on failure. It uses Certbot **webroot**, not the Nginx plugin, and
retains unrelated vhosts/certificates. Existing matching valid certificates are
reused; a lineage with a `-0001` suffix needs manual review. Do not copy the old
server's private keys or overwrite Vaani's TLS configuration.

6. Enable the Cloudflare proxy after origin HTTPS works; retain Full (strict).
   Check again through Cloudflare and directly against the local origin:

```bash
curl --fail https://edunexa.sandeepwebsolutions.in/health/
curl --fail --resolve edunexa.sandeepwebsolutions.in:443:127.0.0.1 \
  https://edunexa.sandeepwebsolutions.in/health/
sudo certbot renew --cert-name edunexa.sandeepwebsolutions.in --dry-run
systemctl list-timers --all | grep -E 'certbot|renew'
bash scripts/healthcheck.sh
```

New issuance stores a validate/reload deploy hook. Inspect the renewal timer/hook
for reused certificates. A successful certificate-specific dry run is required.
Never use `curl -k` or weaken Cloudflare TLS to bypass an origin certificate error.
Finally verify logins, records, email delivery and Vaani's existing URL manually.

## Optional disposable demo instead of production

Choose this **instead of** production environment creation, in a fresh checkout
without an existing `.env` or database. Never run it against school records:

```bash
python3 scripts/env.py init .env --profile shared-small --demo \
  --domain edunexa.sandeepwebsolutions.in --port 8002
bash scripts/deploy.sh --seed-demo --local-only
```

Demo mode enables role logins, mock email and nightly data resets for a marked
demo database. Seeding requires explicit `--seed-demo`, refuses real school data,
and does not print passwords. A demo database must never become a school's live
database. For a parallel demo, allocate a different project, port and domain.

## Logs, health, backups and future updates

```bash
cd /home/ubuntu/edunexa
bash scripts/healthcheck.sh
docker compose --env-file .env -f docker-compose.prod.yml logs --tail 100 web worker beat
docker compose --env-file .env -f docker-compose.prod.yml logs --tail 100 db redis
docker compose --env-file .env -f docker-compose.prod.yml exec -T worker celery -A config inspect active
bash scripts/backup.sh
```

Health checks cover DB, Redis, security settings, migrations, a real queued job,
HTTP/static, HTTPS and origin TLS; they also show OOM/restart counts and resource
snapshots. Beat health proves startup, not that every scheduled job completed.
Logs may contain personal data; restrict access.

Backups contain PostgreSQL dumps, media tarballs, checksums and Git revision under
`.deploy/backups/`. They exclude Redis. Copy them encrypted off-host and rehearse
restores. Default retention keeps everything; disk use must be monitored. An
optional `BACKUP_RETENTION_DAYS` removes only complete old local backup sets.
Keep a protected off-host copy of `.env` separately; the database backup does not
contain deployment secrets. No backup scheduler is installed automatically.

After DNS/TLS is verified, future updates use the existing updater:

```bash
git status --short
bash scripts/update.sh origin/main
git rev-parse --short=12 HEAD
cat .deploy/deployed-revision
```

Use a clean checkout and a maintenance window. Updates back up, fetch and
fast-forward, build once, stop only EduNexa writers, back up again, migrate,
recreate application services and verify HTTPS. There is downtime. Review script
changes before updating; never deploy unreviewed code simply because it is main.

For application-only rollback, first verify that the previous image supports the
current database schema, then:

```bash
bash scripts/rollback.sh --schema-compatible
```

Rollback does not reverse migrations or reset Git. Before the first successful
deployment there is no previous image. If a deployment failed, review
`.deploy/latest-backup`, `.deploy/previous-image` and scoped logs. A later database
recovery requires the explicit restore procedure in
[VPS_DEPLOYMENT.md](VPS_DEPLOYMENT.md#backups-restore-and-rollback); it is not part
of this fresh deployment. Restoring historical data can lose later writes and
requires deliberate media/queued-task reconciliation.

## Capacity and operational limits

The shared-small profile saves one Django worker process and reduces PostgreSQL
working memory. Threads share the web process; they do not provide CPU parallelism
for Python-heavy tasks. Celery retains prefork concurrency 1, late acknowledgment,
prefetch 1 and existing task time limits. Its parent and child still consume RAM.
There is one scheduler. No feature or required service was removed.

| Service | Memory ceiling retained | CPU ceiling retained |
|---|---:|---:|
| Web | 512 MiB | 1 CPU |
| Celery worker | 768 MiB | 1 CPU |
| Beat | 192 MiB | 1 CPU |
| PostgreSQL | 512 MiB | 1 CPU |
| Redis | 256 MiB | 1 CPU |
| Total | **2,240 MiB** | Shared host can supply only 2 vCPUs |

Ceilings are neither reservations nor measured normal usage. Lowering them just
to make their sum fit 2 GiB can kill workers during imports/reports/AI requests.
Redis's data ceiling remains 128 MiB with `noeviction` and AOF every second; a full
queue can reject jobs, and AOF rewrite needs extra memory. PostgreSQL `work_mem`
applies per query operation, not once per server; 40 connections do not have a
fixed aggregate memory cost. Do not increase concurrency without reviewing DB
connections and total memory.

For preliminary planning, allow roughly **0.7-1.2 GiB for EduNexa at light load**,
**0.3-0.5 GiB for Ubuntu/Docker/Nginx**, plus Vaani's independently measured peak
and a reserve of at least 0.3 GiB. These are estimates, not measurements or hard
upper bounds. A 2 GiB machine then leaves roughly **0-0.7 GiB for Vaani**, depending
on EduNexa/host use. Ten application/database/cache services plus host services
have little burst headroom. Voice processing, PDF generation, imports, concurrent
AI calls, Redis rewrites and image builds can exceed it.

Local Docker rehearsals measured **436-437 MiB idle across all five EduNexa
containers**: web about 124 MiB, worker 151 MiB, Beat 120 MiB, PostgreSQL 35-36 MiB,
Redis 5.5 MiB. These snapshots used a small synthetic dataset and are not peak
memory measurements; they exclude the host, Vaani and build memory. The tested
application image occupied approximately **559 MiB** locally. Docker's reported
container memory excludes some reclaimable cache, so do not treat the idle sum
as a production RAM allocation.

Deployment refuses less than **512 MiB MemAvailable** or **3 GiB free checkout
disk**, and warns below 2 GiB MemAvailable. These are minimum preflight floors,
not a capacity certificate; swap does not satisfy RAM checks. Check Docker's data
filesystem separately if it is on another mount. Runtime limits do not constrain
BuildKit. Only the web image is built, and Compose operations are serialized, but
pip/static build work still overlaps existing applications. Do not build both
applications at once or stop Vaani to make room.

20 GiB storage must hold Ubuntu, the 2 GiB swapfile, both applications' images and
build caches, two databases/WAL, media and backups. EduNexa JSON logs rotate at
10 MiB x 5 files x 5 services (about 250 MiB), independently of Vaani. Retained
release/rollback images and backups grow over time. Measure `docker system df`
and `df -h`; never run global prune or delete volumes to recover space.

**Production recommendation:** use at least a 4 GiB host as a measured starting
point, preferably 8 GiB or separate hosts for sustained voice workloads, and
consider 40+ GiB EBS with monitored growth. These require your own AWS decisions;
no paid resources are created here. Building images on a separate builder is
another option, but the current updater builds locally; that alternative needs
an intentional image-delivery workflow rather than silently bypassing safeguards.

t3.small earns 24 CPU credits/hour and has a 20% baseline per vCPU (about 0.4 CPU
aggregate sustained baseline). Monitor `CPUCreditBalance` and surplus credits:
standard mode can throttle, while unlimited mode can incur surplus-credit charges.
Swap cannot fix CPU exhaustion or voice latency. Measure both apps under expected
traffic before declaring this hardware ready.

## Audit and verification

Audit began on `main` at `87f713e`, with a clean working tree. Reviewed the tracked
repository layout, Dockerfiles/Compose stacks, production settings, requirements,
CI, deployment scripts, Nginx generator, backups/restores, tests and deployment
guides. Changes are limited to deployment configuration, its tests and docs.

- Existing Ubuntu checks already accepted 24.04 and did not hardcode an SSH user.
- Root Compose already isolated projects/volumes and kept DB/Redis unpublished.
- Existing local-only deployment incorrectly required DNS: corrected.
- Original 4 GiB/Video Studio assumptions were in comments/docs and a RAM warning;
  added an opt-in fresh shared-small profile and a host-neutral warning.
- Added a missing-dependency bootstrap helper; deployment itself still never
  installs packages or modifies host proxy files.
- Kept security settings, external-service restrictions, restore safeguards,
  optional demo behavior, log rotation and memory ceilings.
- Image copy ownership now avoids a recursive source chown layer; dependency
  caching, slim base, no pip cache, non-root execution and all features remain.
- Existing environments, Vaani and the Caddy stack were not reconfigured.

Local verification on 2026-12-17:

| Check | Result |
|---|---|
| Full pytest suite with isolated PostgreSQL 17, including browser/integration tests | **581 passed**, no skips; **94.67%** coverage (85% required) |
| Django system checks and migration consistency | Passed; no model/migration changes needed |
| Production settings and static collection | Passed with generated test values; image collected 63 static files, 167 post-processing operations |
| Docker image build | Passed on local Docker Engine 29.9.3, Linux amd64 |
| Compose validation and complete persistence rehearsal | Passed with installed Compose **5.7.1** and separately with official, checksum-verified Compose **2.40.3** |
| Empty production initialization | Passed: repeated migrations left zero users and zero organizations before explicitly enabling demo seeding |
| HTTP health/static, queued Celery job and service restart | Passed under production settings and shared-small profile |
| Database/media/Redis persistence | Passed forced container recreation; pg_dump/pg_restore sentinel check passed |
| Container isolation | Dedicated network/volumes, loopback web binding, no DB/Redis host bindings, one Beat verified; seven unrelated running containers retained IDs/start times/restart counts |
| Actual deployment scripts on local Ubuntu 24.04 | Passed as unprivileged `ubuntu` with Compose 2.40.3: fresh `deploy.sh --local-only`, repeat deployment, stopped-writer backup, real `restore.sh --replace-database` swap with sentinel verification, services left stopped as designed, restart and local health |
| Bash parsing and ShellCheck | Passed for all deployment helpers and shell tests |
| Preflight and failure tests | Passed: DNS required except local-only, physical RAM/disk floors enforced, duplicate Beat rejected, foreign port refused, DB/migration failures prevent restart |
| Update and rollback orchestration | Mocked flow tests passed; real isolated Git histories verify fetch/fast-forward/retry and refusal of dirty/ahead/divergent histories |
| Ubuntu dependency installer | Mocked package tests passed: missing-only installation, fresh Compose v2 selection, repeated no-op, missing Buildx/old Compose/conflicting runtime/occupied proxy-port refusal, unrelated config preservation |
| Nginx configuration | Generated TLS configuration passed real `nginx -t` with Ubuntu 24.04's **Nginx 1.24.0** and Nginx 1.31.6 using a disposable test certificate; mocked failed validation restored previous vhost |
| Ruff and whitespace validation | Passed |
| Runbook command syntax | All 18 Bash command blocks parsed successfully |

The first shell-test invocation used the slim runtime image, which intentionally
lacks Git; the real-Git tests were then run with local Git and passed. A new
bootstrap test initially lacked its fake key-download file; the fixture was fixed
and the tests passed. Neither was an application/deployment failure left unresolved.

The Ubuntu rehearsal used a disposable Ubuntu 24.04 container and the local
Docker engine, not an EC2 VM. Its private project was `edunexa-host-test-cf20ba6f`;
Compose rehearsals used `edunexa-test-4dbb1bbd` and `edunexa-test-1a5178b2`.
Local evidence is in ignored `.deploy/ec2-full.log`, `.deploy/ec2-smoke.log`,
`.deploy/ec2-v2.log`, `.deploy/ec2-native-host.log` and the corresponding project
artifact folders. Only test containers/networks were removed; test volumes and
images were retained. No global cleanup occurred.

**Still untested/required on EC2:** actual package installation on the target,
systemd/Certbot renewal integration, public DNS and Cloudflare routing, real
certificate issuance, SMTP delivery, optional external API credentials, and
combined peak load/voice latency with Vaani on 2 GiB. A local container rehearsal
does not verify EC2 security groups, EBS performance or CPU-credit behavior.
The full host rollback path with live public TLS is also not exercised locally.

**Readiness:** the application configuration is suitable for a controlled EC2
deployment rehearsal. The requested shared t3.small is **not approved as a
production capacity** without combined-load evidence or more RAM. No AWS/VPS
deployment or production data migration was performed.

References: [Docker Ubuntu installation](https://docs.docker.com/engine/install/ubuntu/),
[Compose networking](https://docs.docker.com/compose/how-tos/networking/),
[Gunicorn threads](https://gunicorn.org/design/),
[PostgreSQL memory settings](https://www.postgresql.org/docs/17/runtime-config-resource.html),
[AWS CPU credits](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/burstable-credits-baseline-concepts.html),
[AWS SMTP port 25 restriction](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-resource-limits.html#port-25-throttle).
