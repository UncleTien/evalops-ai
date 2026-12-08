# Known limitations

## Evidence that does not exist

- **No real model inference.** The OpenRouter adapter is verified only against stand-ins written from its documentation. Billing, cost units, routing, `data_collection: deny`, `max_price`, token counting and serving-provider identity are unverified.
- **No real external application** has been evaluated. HTTPS, DNS and TLS behavior is tested with transport doubles.
- **No real pilot**, therefore P0-B is not met and not accepted.
- **No official benchmark** (EvalBench) exists or has run. Fixture results measure the engine, not any model.
- No independent human or third-party audit. Reviews were done by separate AI reviewer agents.

## Product limits

- One worker process by design. Cross-experiment coordination (for example creating a second pilot run only after reviewing the first) is an operating procedure, not enforced.
- The local budget cannot cap what a provider charges.
- Roles are two static tokens. No user accounts, rotation, expiry or rate limit.
- The advisory judge has no calibration, agreement study or bias check (that is T08).
- No statistical inference, repeats analysis or Pareto view (T07, T11). Analytics is descriptive.
- Comparisons are computed on request and not stored. Gate reports are stored.
- Prompt and target versions are a registry for convenience. An experiment pins its own copy in the manifest.
- A halted experiment after an overrun can only be cancelled.
- The web workspace polls, has no live push, and the interface was tested in Google Chrome only.
- Analytics recomputes on every request and grows slower with history.
- No packaged production deployment, TLS, backups or retention policy.
- Upgrading to `0010_t12_review` fails on a database in which one judge approval was already used twice by the earlier development build. No released version had that build.

## Deferred by priority

T07 to T11 (statistics, calibration, trace-aware RAG, online evaluation, Pareto and assistant) were not started.
