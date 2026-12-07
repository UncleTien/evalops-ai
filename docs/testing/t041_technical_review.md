# T04.1 internal technical review

Internal review by a separate read-only agent of the destination, provenance, read-back and payload-policy changes. Not an external independent audit. No Critical defect was found.

| # | Severity | Finding | Status |
|---|---|---|---|
| 1 | Major, reproduced | A project id over 80 characters sent the data, then failed to record provenance, leaving rows PENDING so every retry re-sent | Fixed. Project id and destination are validated in `load_config` (charset and length) before anything is sent |
| 2 | Major | The provenance migration would fail on rows delivered before provenance existed | Fixed. Backfill with an explicit `legacy-unknown` marker, tested by a downgrade and upgrade round trip |
| 3 | Major | Loopback configs have no project id, yet read-back rejected any remote project id | Fixed. The project check applies only when a project id is configured |
| 4 | Major, reproduced | Payload scan false negatives: JSON-escaped text, nested expected values, short answers, partial text | Fixed. Escaped, normalized, nested and leading-fragment matching. Short texts (3 to 7 characters) match as whole tokens. Texts under 3 characters remain a documented residual risk |
| 5 | Major, reproduced | The read-back request bound could be exceeded (pages inside polls, failed requests not counted) | Fixed. One exact request budget for pages and polls, failed requests counted, `truncated` reported |
| 6 | Minor, reproduced | IPv6 hosts crashed, port 0 was dropped | Fixed. Brackets kept, malformed URLs are ConfigError |
| 7 | Minor | Remote rows missing `traceId` or with duplicate ids could be confirmed | Fixed. Trace is required, duplicates are `duplicate_remote_id` mismatches |
| 8 | Minor | Pagination cap could hide a large trace | Fixed. Page size 1000, budget based, truncation reported |
| 9 | Minor | Confirm updates had no destination or status guard | Fixed |
| 10 | Minor | Evaluator spans on the budget-blocked and cancelled paths could start before their parent | Fixed by giving the parent span the first evaluator start. The first attempt (reordering) caused an autoflush CHECK failure that tests caught, so the fix passes an explicit start |
| 11 | Minor | A session-level advisory lock could stay held after an unlock failure | Fixed. The connection is invalidated |
| 12 | Minor | Over-broad text match blocks exports on common words | Mitigated with token matching for short texts. A common 8-plus character answer inside a span name would still block an export, which fails safe |
| 13 | Minor | Mixed destinations after a destination change, NOT_EXPORTED hid pending retries, `destination_matches_config` was True with no destinations | Status now has RETRYING and a null match value. Mixed destinations stay PARTIAL without a link, documented |

No defect found in: URL authorization rules (userinfo, backslashes, ports, schemes, loopback look-alikes), credentials never reaching another host (redirects, proxies, read-back), provenance and link construction, credential leakage into logs, rows, API and CLI output, POST bounds, migration downgrade and business-state isolation.

Limits: the read-back tests use stubs shaped from the documented Observations API v2, so they cannot reveal a mismatch with the real response. That is what the controlled run is for.


The user accepted these local hardening results in the T04.2 authorization. Real service behavior and compatibility remain unverified pending verification against the dedicated JP project after Hobby and free quota confirmation. [T04.2 execution record](langfuse_integration_plan.md#t042-execution-record)
