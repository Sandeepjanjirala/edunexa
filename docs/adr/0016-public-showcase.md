# 16. Public showcase with isolated, read-only role sessions

Status: Accepted, December 2026.

The landing page must explain the existing product without granting school access.
A shared writable administrator account lets one visitor disable accounts, alter
sample results or affect another visitor. A nightly reset does not prevent that.

Use a separate demo application and PostgreSQL/Redis/media/secret/cookie namespace.
Only dedicated demo settings accept PUBLIC_DEMO_ENABLED. A fresh UUID bound to the
seeded database and exact database/user names detect configuration mistakes. Host-only
Secure cookies and separate secrets/databases prevent cross-site authentication.

Visitors share synthetic records but have independent expiring sessions. Every
shared record is read-only: middleware denies writes and PostgreSQL read-only
transactions protect browsing, including accidental side effects in GET views.
A bounded attendance preview computes an unsaved response for one visitor. The
existing business permissions continue to apply when browsing as each role.

Use the existing seed/reset commands, with stronger empty-database checks and
identity validation for public mode. Advisory locks coordinate requests and reset.
Reset is transactional and revokes sessions. Automatic resets are off by default.

The lightweight Docker configuration runs web, PostgreSQL, Redis and a small
gateway. Only the gateway joins an ingress network; the application and its data
services stay on an internal network with no external route. Host Nginx provides
HTTPS on VPS/EC2. Celery worker/Beat are optional for scheduled maintenance only.

Consequences: visitors explore genuine dashboards, filters and records without
credentials. They cannot exercise all real write workflows or heavy exports. This
is explicit in the UI. The synthetic seed is shared, but one visitor cannot change
another visitor's school data, session or preview. Operational administrator access
remains a trust boundary. Hosting requires measured headroom; a shared 2 GiB machine
is not assumed sufficient.
