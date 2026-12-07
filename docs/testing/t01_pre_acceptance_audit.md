# T01 pre-acceptance technical audit

## A. Scope and methodology

Reviewed the approved T01 requirements, design, metrics, code, migration and original independent fixture oracles. A second agent performed a read-only internal technical review. Ran a baseline and final suite on separate clean PostgreSQL databases, and reproduced the decimal defects before changing code. This is internal review. Acceptance criteria and metric definitions remain as approved.

## B. Findings by severity

| Severity | Evidence and disposition |
|---|---|
| Critical | None observed within the audited T01 scope. |
| Major | The stock validator rejected decimal multiples like 0.3 under `multipleOf: 0.1` due to binary floating-point division. This affected both import and schema validity scoring. Shared inline validation now checks exact divisibility over the decimal representations of the parsed numbers. Nested same-dialect schema declarations are removed from the validation-only projection so the custom validation remains active. Original manifest schema and digest remain intact. [Shared validation](../../evalops/datasets.py) · [Evaluator regression](../../tests/test_evaluation.py) · [Draft 2020-12 §6.2.1](https://json-schema.org/draft/2020-12/json-schema-validation#name-multipleof) |
| Minor | A privileged/direct SQL insert could leave a checksum-consistent but malformed manifest that failed with an unhandled evaluator error. Evaluation now rejects structurally invalid cases with a safe 409. The registry history query formerly fetched the whole JSONB of every listed version, despite returning summaries. It now defers the manifest column. Both have PostgreSQL regressions. [API](../../evalops/api.py) · [Database tests](../../tests/test_postgres.py) |
| Observation | The canonical manifest has no directly enforced post-serialization byte cap. T01 captures scoring evidence. True execution success requires target telemetry. [Import bounds](../../evalops/datasets.py) · [Aggregation](../../evalops/evaluation.py) |

## C. Evaluator correctness

Field comparisons use a shared JSON numeric type for integers and floats, with booleans distinct. Ordered arrays, nested objects, escaped pointers, null versus missing and empty strings are covered by independent assertions. Existing oracles cover invalid JSON, optional/disallowed extra fields, Vietnamese diacritics, NFC and casefold. Invalid schemas are import row errors. Out-of-domain integers, nonfinite values, arbitrary precision and remote schema behavior are outside this contract. Use of `format` as an assertion is N/A for the current validator. Scoring spec incompatibility is rejected before scoring. [Evaluation tests](../../tests/test_evaluation.py) · [Import tests](../../tests/test_imports.py) · [Metric specification](../evaluation/metrics_definition.md)

## D. Coverage and denominator

On the same malformed JSON output, Schema Validity has numerator 0/denominator 1, score 0, status FAIL, and counts toward coverage. Field Accuracy has no numerator or score, keeps the two expected paths as denominator, and emits MISSING/invalid_json. An unobserved output instead has reason missing. The API exposes planned, eligible, valid and per-status counts, coverage, mean and quality pass rate. All-N/A produces an unavailable coverage/mean/pass rate. Mixed errors stay in eligible counts and reduce coverage. Macro mean uses one valid score per case. Operational or end-to-end success is outside T01 and cannot be inferred from quality mean alone. [Coverage oracle](../../tests/test_evaluation.py) · [Implementation](../../evalops/evaluation.py)

## E. Dataset integrity

The fresh database suite exercised checksum-equivalent formats, numeric JSONB round-trip, Unicode preservation, deterministic case identity, duplicate detection, concurrent version allocation and freeze, transaction rollback, checksum mismatch and frozen DML refusal. The trigger also rejects TRUNCATE and the registry FK protects version identity. SHA-256 detects inconsistency in the manifest/checksum pair. The API verifies integrity at version read, freeze and scoring. DB owner or DDL access remains trusted. [Registry](../../evalops/database.py) · [Migration guards](../../migrations/versions/0001_t01.py) · [PostgreSQL evidence](../../tests/test_postgres.py)

## F. JSONB limits

| Limit or access path | Current contract |
|---|---|
| Dataset import | At most 500 records and 1,000,000 UTF-8 bytes of decoded content. HTTP JSON body limit is 6,000,000 bytes, including metadata and escapes. CSV also inherits the standard Python field limit, verified locally as 131,072 characters. |
| Stored manifest | No separate byte cap. Manifest adds dataset metadata, case defaults, digests and version fields. The decoded-content cap is not a cap on canonical manifest bytes or on storage. |
| Per-case retrieval | Read a verified frozen UUID via the version endpoint, retain checksum/scoring spec, and select a stable case ID from the manifest. There is no individual-case endpoint or sample table. |
| Consumption by later tasks | Read one verified frozen version and iterate its cases. The audit performs no T02 implementation. |
| Cost and scalability | Import buffers and parses the request, builds the manifest and canonicalizes it. Detail/score operations load the full manifest. Summary history omits JSONB after the audit fix. Cross-version field search and case-level pagination are unavailable. Large or concurrent workloads need measurement before changing architecture. |

[API and payload caps](../../evalops/api.py) · [Import size and digest](../../evalops/datasets.py) · [PostgreSQL JSON types](https://www.postgresql.org/docs/16/datatype-json.html)

## G. PostgreSQL environment

Native macOS process from the temporary Zonky PostgreSQL 16.9 bundle. Universal Mach-O binary. SQL and process inspection confirmed the actual version, current-user process ownership, UTF-8 data and private Unix socket only. Dev has its own database. Each audit run uses a separate newly created test database in the same dedicated cluster. A unique socket directory and no TCP listener isolate this cluster from other local installations. The user was given the current absolute path in the report. Machine-specific paths are kept out of the Git snapshot.

For this isolated installation, set `PGROOT` to its cluster root (containing runtime, data and socket). Shut down the dedicated server with `"$PGROOT/runtime/bin/pg_ctl" -D "$PGROOT/data" -m fast -w stop`. Start it against the existing data directory with:

```sh
"$PGROOT/runtime/bin/pg_ctl" -D "$PGROOT/data" -l "$PGROOT/postgres.log" \
  -o "-h '' -k '$PGROOT/socket' -p 55432 -c unix_socket_permissions=0700" -w start
```

Use `pg_ctl status` before restart. After an unclean exit, start against the same data directory and review the dedicated log. PostgreSQL handles WAL recovery. Do not reinitialize an existing data directory. A fresh environment uses its own private directories, UTF-8 `initdb`, private socket, dedicated databases, the locked dependencies and Alembic. Temporary storage can be removed by the host. For durable local use choose a persistent dedicated location before creating a new cluster. No database or global settings were removed or replaced. [Project setup](../../README.md)

## H. API/security

Verified token rejection, bounded request body, row/content limits, sanitized validation messages, unsupported media/schema/format inputs, rollback and frozen DML protections in the API and import suites. Stored invalid cases now fail closed with a typed 409 instead of returning unhandled diagnostics. Secret detection before Git is recorded separately. Public-facing deployment security, multi-tenant isolation, trusted DB administrator actions and load/availability are outside this audit. [API guards](../../evalops/api.py) · [Database tests](../../tests/test_postgres.py)

## I. Bugs fixed and targeted tests

Reproduced decimal false rejection independently in both import and nested evaluator validation before fixing. Added 14 tests covering decimal correctness, nested type/order, invalid schema, coverage/no eligible subjects, stored manifest rejection, summary query projection and real JSONB decimal round-trip. Existing expected results were retained. No change to scoring formulas or manifest schema.

## J. Test results

Baseline 60/60. Final on a separate fresh PostgreSQL 16.9 test database with `EVALOPS_TEST_DATABASE_URL` set to that instance and `.venv/bin/python -m pytest -q`: **74 passed, 0 failed, 0 skipped, 0 not run**. One upstream Starlette/httpx TestClient deprecation warning. No paid calls.

## K. Acceptance evidence

Existing R-01/A01, R-02/A02 and T01 subsets of R-18/A18 and R-21/A21 remain verified. [Acceptance matrix](acceptance_criteria.md#t01-execution-evidence)

## L. Remaining limitations

Inline Draft 2020-12 excludes schema references and regex. JSON input uses the supported parsed numerical domain. The schema divisibility correction uses exact decimal ratios of those parsed values. Manifest size and concurrent workload have no production capacity claim. Operational target success and provider behaviors were not exercised. Existing development storage is temporary.

## M. Recommendation

T01 was ready for user acceptance at the time of this audit. The user accepted T01 in the T02 authorization message (2026-12-07 ICT), relying on the reported evidence. See the worklog acceptance entry. This is an internal audit, not an external independent audit.
