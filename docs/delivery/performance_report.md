# Performance report (descriptive)

**No performance target has been set or approved, so nothing here is a pass or a capacity claim.** The numbers describe one developer laptop running everything at once.

## Method

[`scripts/measure_performance.py`](../../scripts/measure_performance.py) starts a real API and one worker on a new database and runs two workloads, each three times per concurrency level: 200 cases against the scripted mock, and 50 cases against a loopback application that waits 20 ms per request. Metric: `exact-match`. Throughput is items divided by the time between job start and finish. API latency is timed from the client (40 calls, 10 for analytics).

Environment: Apple M1 (8 logical cores, 8 GiB), macOS 15, Python 3.13, PostgreSQL 16.15 in Docker.

## Results: three separate measurement sessions

| Workload | Concurrency | Median items/s, session A | session B | session C |
|---|---|---|---|---|
| mock, 200 cases | 1 | 29.9 | 9.5 | 18.4 |
| mock, 200 cases | 4 | 39.3 | 11.3 | 10.5 |
| HTTP stand-in 20 ms, 50 cases | 1 | 11.6 | 6.7 | 6.0 |
| HTTP stand-in 20 ms, 50 cases | 4 | 33.5 | 12.2 | 9.5 |

| API call (p50 ms) | A | B | C |
|---|---|---|---|
| report, 100 cases | 26.4 | 60.5 | 62.4 |
| experiment list | 7.4 | 16.5 | 15.5 |
| filtered cases | 7.2 | 15.6 | 16.9 |
| analytics | 118.1 | 285.2 | 288.0 |

Queue wait before a job started was 0.17 to 0.41 s (the worker polls every 0.5 s). Worker peak resident memory was 43 to 85 MiB. The database grew from 9.1 MB to about 20 MB for 1,500 attempts, 7,524 observations and 3,000 ledger events.

## Reading these numbers

- **Variance between sessions is large (up to about 3 times).** In session C the host's load average was 10 to 11 on 8 cores, from other processes. Session B ran straight after the browser tests. Session A's load was not recorded. The code did not change in any way that affects execution between them.
- Concurrency 4 helped the 20 ms stand-in clearly only in session A. Each item costs several transactions (admission, intent, settlement, trace), so with fast targets the database dominates.
- Analytics is the slowest read: it recomputes aggregates for up to 50 completed runs on each call.
- Telemetry overhead with real inference, provider latency, larger datasets, multiple workers and resource limits were not measured.

## Session D, after the study modules (build `05fe2c4` plus the measurement script)

Load average before the run was about 3 on 8 cores.

| Workload | Concurrency | Median items/s |
|---|---|---|
| mock, 200 cases | 1 / 4 | 28.3 / 37.0 |
| HTTP stand-in 20 ms, 50 cases | 1 / 4 | 11.8 / 35.3 |

API p50 ms: report 25.1, experiment list 6.7, filtered cases 7.5, analytics 120.2. The database grew from 9.4 MB to 27.6 MB for 2,500 attempts, 12,528 observations and 5,000 ledger events.

Largest allowed dataset (500 cases, mock), client-timed, p50 / p95 ms, 3 to 5 calls each:

| Operation | p50 | p95 |
|---|---|---|
| JSON export | 62 | 98 |
| HTML export | 49 | 85 |
| stability report | 53 | 56 |
| paired report, 2,000 resamples | 241 | 280 |
| paired report, 20,000 resamples | 1,622 | 1,990 |
| Pareto, 2 runs | 100 | 181 |

Import and freeze of 500 rows took 0.1 s. Five samples do not support a real percentile claim: read p95 as the slowest observed. Calibration and diagnosis timings, concurrent users and long history were not measured.

To reproduce: `set -a; . ./.env; set +a; .venv/bin/python scripts/measure_performance.py --out artifacts/performance.json`
