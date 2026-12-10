# Known limitations

## Evidence that does not exist

- **Real model inference is a small pilot only.** The OpenRouter adapter ran once for real (owner-approved, 2026-12-09): 12 requests to two models on six synthetic cases, 72 micro-USD in the ledger. That showed the response contract, usage and reported cost for those requests. Still open: the account balance fell by less than the ledger recorded (unexplained), `mistralai/mistral-nemo` returned no serving provider, reported and computed cost differed by 1 to 2 micro-USD on 8 of 12 attempts, and whether failed requests are billed was not observed. Six synthetic cases say nothing about model quality.
- **No real external application** has been evaluated. HTTPS, DNS and TLS behavior is tested with transport doubles.
- **The pilot is not accepted and no real application was evaluated**, therefore P0-B is not met and not accepted.
- **No official benchmark** (EvalBench) exists or has run. Fixture results measure the engine, not any model.
- No independent human or third-party audit. Earlier rounds were reviewed by separate AI reviewer agents. The T07 to T11 round was only reviewed by the assistant that wrote it.

## Product limits

- An unexpected programming error in a job still stops the worker process, and no supervisor is provided. After a restart the lease expires and recovery holds the cost of any open attempt without resending it. A fault that recurs before dispatch would stop the worker again.
- One worker process by design. Cross-experiment coordination (for example creating a second pilot run only after reviewing the first) is an operating procedure, not enforced.
- The local budget cannot cap what a provider charges.
- Roles are static tokens: one owner and any number of named reviewers. No user accounts, rotation, expiry or rate limit.
- Judge and human studies (agreement, verbosity, rubric, pairwise position swap, self-preference, adjudication) were exercised only with a scripted judge and synthetic labels. No rubric or threshold is approved and no real human labels exist. Freezing the judge configuration before held-out labels are opened is enforced in the application (ADR-20), which orders the work but does not validate the judge. It cannot see labels read through direct database access, near-duplicate cases, pairwise labels or what the labelling people already know, and it discloses rather than caps how many frozen configurations were evaluated on the same held-out cases.
- A frozen judge configuration includes digests of the source of the request, answer, agreement, split and adjudication code, so it detects implementation drift. A harmless refactor of those functions changes the digests and makes existing frozen versions refuse to run until a new version is frozen (`judge_config_drift`). The check is conservative: it shows that source text differs, not that behaviour does. Explicit immutable version identifiers or build artifacts, with the digests kept as supporting evidence, are not implemented (ADR-20).
- Statistical methods are implemented but not yet approved by the owner. There is no sample-size or power planning. Analytics stays descriptive.
- Blinding is enforced for the reviewer role on judge results, labelling pages and the matching reports. A reviewer can still look up outputs and target names in run reports, and the owner is never blind.
- Diagnosis relies on records the application reports. It was exercised only on a synthetic application whose faults and rules share an author.
- Feedback redaction is pattern based and will miss names, addresses and free-form identifiers. Backups keep removed content.
- The optional read-only assistant (T11) does not exist.
- Comparisons are computed on request and not stored. Gate reports are stored.
- Prompt and target versions are a registry for convenience. An experiment pins its own copy in the manifest.
- A halted experiment after an overrun can only be cancelled.
- The web workspace polls, has no live push, and the interface was tested in Google Chrome only.
- Analytics recomputes on every request and grows slower with history.
- No packaged production deployment, TLS, backups or retention policy.
- Stage records are joined to attempts by the idempotency key, not by standard trace context propagation.
- Upgrading to `0010_t12_review` fails on a database in which one judge approval was used by more than one judge run. See [Migration 0010](#migration-0010-and-duplicated-judge-approvals).
- Stage records must share one trace id, not used by another attempt, and fall within five minutes of the attempt. The id is not matched to a distributed trace and the application's honesty is assumed.
- Statistics: cases with an unscored repeat are excluded from paired comparison; Wilson and McNemar treat cases as independent; replay of an older report differs after a later cost reconciliation.
- Pareto: latency is P95 of successful attempts only.
- Erasure removes feedback text from the application's own copies (ADR-18). It does not reach exports, backups, write-ahead logs, copies with a changed case id or provider retention, and content digests remain. A version that held erased content cannot be used again. See the [T10 design](../designs/task-10.md).

## Migration 0010 and duplicated judge approvals

**Who can be affected.** Only a database created at `0009_t12_workspace` by the development builds from `d1f5b4e` up to `dc453df`, which let one approval be used by several judge runs. Those builds were never pushed. Reproduced on a disposable database with `d1f5b4e`.

**What happens.** The upgrade stops with `UniqueViolation` on `uq_judge_run_approval`, the revision stays `0009_t12_workspace` and no row changes. A later migration cannot help because 0010 fails first, and 0010 does not repair rows itself because that would silently change authorization evidence.

**Check.** `SELECT approval_id, count(*) FROM judge_run WHERE approval_id IS NOT NULL GROUP BY approval_id HAVING count(*) > 1;`

**Recovery, preferred.** Keep the old database (or a dump) as the archive and initialize a new database. Nothing is modified.

**Recovery, keeping the data.** Take a backup, restore it into a copy, then on the copy run `psql -v ON_ERROR_STOP=1 -f scripts/recover_0010_duplicate_approval.sql` and `alembic upgrade head`. The script keeps the earliest run bound to each approval, sets `approval_id` to NULL on the later runs and records their original link in `recovery.unbound_0010`. Those later runs then no longer show an approval, so keep that table with the evidence. Tested by `tests/test_migration_0010_recovery.py`.

## Not accepted

T06 to T14 have no owner acceptance. See the [final audit](final_project_audit.md).
