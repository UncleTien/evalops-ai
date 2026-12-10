# Deployment guide

**Only a single-machine, loopback deployment is supported and verified.** No public or shared deployment is part of the delivery: packaging and hosting need an owner decision and an architecture record. The project license is MIT (see `LICENSE`).

## Supported: one private machine

1. Follow the [setup guide](setup.md).
2. Run the API and the worker under a process supervisor of your choice, each with the environment from `.env`.
3. Keep the API bound to `127.0.0.1`.
4. Schedule the backup from the [database guide](database.md) and test a restore.

## Upgrade

1. Stop the worker, then the API.
2. Back up the database.
3. `git` checkout the accepted revision, `uv sync --locked --no-install-project`, `(cd web && npm ci && npm run build)`.
4. `.venv/bin/python -m alembic upgrade head` and `alembic check`.
5. Start the API, then the worker.

Rollback: migrations refuse to discard evidence, so restore the backup and run the previous revision.

## Required before any wider exposure (not provided)

TLS and a reverse proxy, user accounts with rotation and expiry, rate limiting, secret management, encrypted and tested backups, log retention, monitoring and alerting, a privacy and retention policy, and a security review by someone other than the author.
