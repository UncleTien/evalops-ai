# T04 internal technical review

Internal review by a separate read-only agent plus mutation checks. Not an external independent audit. No Critical defect was found.

| # | Severity | Finding | Status |
|---|---|---|---|
| 1 | Major, reproduced | A 2xx answer that was not an OTLP response (HTML, a JSON list, a bad `rejectedSpans`) counted as delivered | Fixed. It is `bad_response`, transient, and rows stay RETRY. Empty 2xx bodies are accepted |
| 2 | Major, reproduced | httpx read proxy variables, so credentials and data could go to an unapproved proxy | Fixed with `trust_env=False`. Test with all three proxy variables set |
| 3 | Major | Export rows were silently capped at 5000 observations | Fixed. Every closed observation gets a row and the pass is bounded by the row count |
| 4 | Major | Two export passes could send the same rows and overwrite each other | Fixed with a per-experiment advisory lock (a second pass reports `export_in_progress`) and a status guard on the result update |
| 5 | Major | A Langfuse link appeared after partial delivery or an env change | Fixed. A link needs complete delivery. The HTML says whether it was verified by read-back. The link is built from the current configuration, so repointing the environment would mislead. Persisting the exported host is not done and is a limitation |
| 6 | Major | The export CLI exited 0 when nothing was delivered | Fixed. Exit 30 unless every closed observation is delivered |
| 7 | Minor | Span names and status messages were not sanitized | Fixed. Same rules as attributes, plus truncation |
| 8 | Minor, reproduced | Secret scan gaps (GitHub tokens, JWT, bare URLs, base64 keys), false positives on short secrets | Fixed. New patterns, `://` is rejected and live secrets under 8 characters are ignored |
| 9 | Minor | A stale owner could open a span after takeover that nothing closed | Fixed. The claim span is opened under the fence check |
| 10 | Minor | A PARTIAL completion had no warning level on the root span | Fixed |
| 11 | Minor | Read-back crashed on a JSON list | Fixed |
| 12 | Minor | Nanosecond timestamps used floats | Fixed with integer arithmetic |
| 13 | Minor | Lax URL validation (port, fragment, backslash) | Fixed. `EVALOPS_TELEMETRY_EGRESS_APPROVED` is still one global flag with no host allowlist |
| 14 | Minor | NaN or Infinity floats lost an observation | Fixed |
| 15 to 17 | Minor, accepted | Evaluator spans measure insert time only. Observation inserts run while job and budget locks are held. The export API route used to hold a pooled connection during network I/O | 15 and 16 documented. 17 fixed (the session is closed before sending) |

No defect found in: id derivation and collisions, parentage under concurrency, isolation of telemetry failure from business state (savepoints and lock order), success statuses, redirect handling, backoff and terminal states, OTLP JSON shape, HTML escaping and the append-only trigger.

Caveats from the reviewer that remain: the keyless smoke test checks summaries, not every attribute, and compatibility with a real Langfuse is untested. The pass and fail evidence against the real service is part of the pending integration.

## Mutation checks

Detected by tests: savepoint removed, secret scan off, wrong parent, duplicate-export upsert, timeout treated as success, unclosed spans not closed, proxy trust restored, advisory lock removed, link on partial delivery, fence check removed from claim span. Two mutations (the outer swallow and a second try/except layer) are covered by a second independent layer in `instrument.py`, which is intended defense in depth.
