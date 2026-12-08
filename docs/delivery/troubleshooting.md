# Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `Cannot connect to the Docker daemon` | Start Docker, then `docker compose up -d postgres` |
| `set EVALOPS_POSTGRES_PASSWORD in .env` | Run `scripts/gen_env.py` (it never overwrites) |
| API fails to start on a token | `EVALOPS_OPERATOR_TOKEN` needs at least 32 characters. Load `.env` with `set -a; . ./.env; set +a` |
| `GET /` returns 404 | Build the web app: `(cd web && npm ci && npm run build)`, then restart the API |
| 401 / 403 | Wrong token / action needs the owner, or an approval is missing or stale |
| Experiment stays QUEUED | The worker is not running |
| Experiment stays RUNNING after a crash | The lease expires, then a new worker recovers. Unsent work resumes, ambiguous work is held, nothing is resent |
| PAUSED | A dispatch checkpoint. Review, then resume with a reason, or cancel |
| `budget_approval_required` / `_stale_estimate` | Approve the exact configuration and estimate again |
| HTTP or model target refused | Add the exact URL (and model) to the approved list for **both** API and worker, then restart them |
| `experiment_not_finished` in an analysis | Wait for the run to finish |
| `incompatible_…` in a paired analysis | The runs differ in something other than the allowed axes, or have different repeat counts |
| Diagnosis only abstains | No stage records were added, or their identity is not `target_id@revision` |
| `label_before_reading_judge_results` | Finish your blind labels for that experiment first |
| `policy_superseded` | Submit against the newest version of the feedback policy |
| Replay reports a difference | The evidence changed since the report (for example a cost reconciliation). Create a new report |
| `alembic check` reports operations | Models and migrations differ: do not edit an applied revision, add a new one |
| Postgres tests fail on a used database | They need a new one: `scripts/new_test_db.py` |
| Browser tests cannot start | Google Chrome must be installed and ports 8765 to 8767 free |

Never run `docker compose down -v`: it deletes the data volume.
