# Setup from a clean machine

Requirements: Python 3.13, [uv](https://docs.astral.sh/uv/), Node.js 22 or newer with npm, Docker with Compose v2.

```sh
uv sync --locked --no-install-project          # Python environment in .venv
test -f .env || .venv/bin/python scripts/gen_env.py   # random local database password and tokens, never overwritten
docker compose up -d postgres                  # PostgreSQL on 127.0.0.1:55433, data in the volume evalops_pgdata
docker compose ps                              # wait for "healthy"
(cd web && npm ci && npm run build)            # builds web/dist, served by the API
set -a; . ./.env; set +a
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m uvicorn evalops.api:create_app --factory --host 127.0.0.1 --port 8000
```

In a second terminal, with the same environment loaded, start the worker:

```sh
set -a; . ./.env; set +a
.venv/bin/python -m evalops.worker
```

Open <http://127.0.0.1:8000/> and sign in with the value of `EVALOPS_OPERATOR_TOKEN` (owner) or `EVALOPS_REVIEWER_TOKEN` (reviewer) from your `.env`. Tokens are kept for the browser tab only.

Agreement studies need at least two reviewers. Add more as `EVALOPS_ADDITIONAL_REVIEWERS="name=token;other=token"`, each token at least 32 characters and different from every other token. Restart the API after a change.

## Migrations

`alembic upgrade head` applies them in order. `alembic check` confirms the models match the schema. A downgrade is refused once it would discard evidence (provider cost records, overruns, checkpoints, reviews, approvals, analyses, labels, feedback). Roll forward, or restore a backup taken before the upgrade:

```sh
docker compose exec -T postgres pg_dump -U evalops -Fc evalops_dev > backup.dump
```

## Stop

`docker compose stop postgres` keeps the data. **Do not run `docker compose down -v`**: it deletes the data volume.

## Optional integrations

All are off unless configured in the ignored `.env`. See [.env.example](../../.env.example) and the [security guide](security.md). Real-provider spend additionally needs an owner budget approval inside the application.

More: [database](database.md) · [deployment](deployment.md) · [troubleshooting](troubleshooting.md).
