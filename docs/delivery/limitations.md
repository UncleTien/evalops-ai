# Known limitations

## Evidence that does not exist

- **No real model inference.** The OpenRouter adapter is verified only against stand-ins written from its documentation. Billing, cost units, routing, `data_collection: deny`, `max_price`, token counting and serving-provider identity are unverified.
- **No real external application** has been evaluated. HTTPS, DNS and TLS behavior is tested with transport doubles.
- **No real pilot**, therefore P0-B is not met and not accepted.
- **No official benchmark** (EvalBench) exists or has run. Fixture results measure the engine, not any model.
- No independent human or third-party audit. Earlier rounds were reviewed by separate AI reviewer agents. The T07 to T11 round was only reviewed by the assistant that wrote it.

## Product limits

- One worker process by design. Cross-experiment coordination (for example creating a second pilot run only after reviewing the first) is an operating procedure, not enforced.
- The local budget cannot cap what a provider charges.
- Roles are two static tokens. No user accounts, rotation, expiry or rate limit.
- The advisory judge has agreement, verbosity and rubric studies, but no pairwise position swap, self-preference study or adjudication. No threshold is approved and no real human labels exist.
- Statistical methods are implemented but not yet approved by the owner. There is no sample-size or power planning. Analytics stays descriptive.
- Blinding is enforced for the reviewer role on judge results. A reviewer can still see outputs and target names elsewhere in the workspace, and the owner is never blind.
- Diagnosis relies on records the application reports. It was exercised only on a synthetic application whose faults and rules share an author.
- Feedback redaction is pattern based and will miss names, addresses and free-form identifiers. Content copied into a dataset draft does not expire. Backups keep removed content.
- The optional read-only assistant (T11) does not exist.
- Comparisons are computed on request and not stored. Gate reports are stored.
- Prompt and target versions are a registry for convenience. An experiment pins its own copy in the manifest.
- A halted experiment after an overrun can only be cancelled.
- The web workspace polls, has no live push, and the interface was tested in Google Chrome only.
- Analytics recomputes on every request and grows slower with history.
- No packaged production deployment, TLS, backups or retention policy.
- Stage records are joined to attempts by the idempotency key, not by standard trace context propagation.
- Upgrading to `0010_t12_review` fails on a database in which one judge approval was already used twice by the earlier development build. No released version had that build.

## Not accepted

T06 to T14 have no owner acceptance. See the [final audit](final_project_audit.md).
