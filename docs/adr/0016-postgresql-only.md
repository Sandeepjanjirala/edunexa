# 16. PostgreSQL is the only database, in every environment

**Status:** Accepted, December 2026. Supersedes the SQLite fallback in [ADR 0003](0003-settings-per-environment.md).

## Context

Production always ran on PostgreSQL, but development and the default test run fell back to a SQLite file or memory whenever `DATABASE_URL` was empty. That had costs:

- The concurrency tests (row locks with real threads: two teachers saving one register, two people paying one invoice) were skipped on SQLite, so the default local test run never exercised them.
- SQLite differs from PostgreSQL in locking, constraint timing and type checking, so a local pass did not mean the same as a CI pass.
- A missing `DATABASE_URL` silently produced a second, empty database instead of an error, and real data built up in `db.sqlite3` on developer machines.

## Decision

- `database_config()` accepts only a PostgreSQL `DATABASE_URL` with a host and a database name. A missing URL, a `sqlite://` URL or another engine stops the app at startup with `ImproperlyConfigured` and instructions. There is no fallback.
- **Local development** uses PostgreSQL 17 in Docker (`compose.yaml`'s `db` service), published on `127.0.0.1:${POSTGRES_HOST_PORT:-5434}` for Django running directly on Windows. Containers reach it as `db`. `setup_local.py`, run by `run_server.bat`, writes `DATABASE_URL`, starts the container, waits for it, checks the connection and migrates.
- **Tests** take `TEST_DATABASE_URL` (or `DATABASE_URL`) and run in Django's own `test_<name>` database. The test settings refuse any server that is not on this computer or a Docker/CI service, so tests cannot reach a production server. The concurrency tests always run.
- **CI** gives every job that runs tests a PostgreSQL 17 service.
- **Production** is unchanged: it already required PostgreSQL; volumes, names and backup scripts are untouched.
- Existing SQLite data moves with `scripts/sqlite_to_postgres.py`: a read-only source copy, a refusal to touch a non-empty target, one-transaction loading with foreign keys checked, sequence reset and per-table count comparison.

## Consequences

- Running EduNexa locally needs Docker Desktop (or another PostgreSQL); `run_server.bat` explains what is missing instead of starting on another database.
- Local, CI and production behave the same way; the 6 tests that used to be skipped locally now always run.
- The upgrade rehearsal still runs the *old single-app release's* own code on SQLite, because that is what that release used; only this codebase is PostgreSQL-only.
