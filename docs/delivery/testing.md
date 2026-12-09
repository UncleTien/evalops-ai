# Testing guide

All tests are keyless. Pytest removes provider, telemetry and target settings before collecting and confines HTTP clients to loopback.

```sh
set -a; . ./.env; set +a
.venv/bin/ruff check .
export EVALOPS_TEST_DATABASE_URL="$(.venv/bin/python scripts/new_test_db.py)"   # a new empty evalops_test_* database
.venv/bin/python -m pytest -q --cov=evalops --cov-report=term                    # unit, integration and system audit
.venv/bin/python -m alembic check
(cd web && npm ci && npm run build && npx playwright test)                       # browser journeys
.venv/bin/python scripts/check_docs.py
.venv/bin/python scripts/ci_audit.py artifacts/audit                             # pip-audit (needs network)
```

The browser tests use the installed Google Chrome (`channel: "chrome"` in `web/playwright.config.ts`) and start their own API, worker, loopback stand-ins and database on ports 8765 to 8767 (the third runs the synthetic RAG reference application).

| Layer | Location | What it shows |
|---|---|---|
| Contracts and oracles | `tests/test_*.py` without the postgres mark | parsing, scoring, pricing, adapters, with hand-written expected values |
| PostgreSQL integration | `tests/test_t0*.py`, `tests/test_t12_workspace.py` | state machines, ledger, concurrency, recovery, approvals, reviews, judge, studies |
| Statistical oracles | `tests/test_t07_t11_methods.py`, `tests/test_research_oracles.py` | hand-derived values, and independent definitions checked by enumeration |
| Black-box system audit | `tests/system/` | real API and worker processes over HTTP and CLI, independent scoring oracle, killed worker, telemetry outage, security boundaries, migrations |
| Browser | `web/e2e/` | import to export journeys, both target kinds against stand-ins, roles, states, keyboard, narrow screen |
| Performance | `scripts/measure_performance.py` | descriptive measurements, no threshold |

Python has no static type checker configured; the web app is type checked by `npm run build`.

Stand-ins and fixtures show how the platform behaves. They are never evidence about a model or an application.
