# Synthetic RAG reference application

An original ten-document corpus and a deterministic pipeline (retrieval, context, generation, tool, parser) with faults
injected on purpose, so that T09 diagnosis can be compared with known labels. No model is called. Nothing here says
anything about the quality of a real application.

| File | Content |
| --- | --- |
| `cases.json` | Dataset to import and freeze |
| `answers.json` | Which fault each question carries |
| `labels.json` | Known faulty stage per case. Passed to the report for scoring only, never used by the rules |
| `app.py` | HTTP target that writes stage records keyed by the attempt id |
| `ingest.py` | Sends the stage log to `POST /v1/experiments/{id}/stage-evidence` |

Two cases are built so the rules must abstain: one has no context record, one has contradictory retrieval records.

Run: start the app, approve its exact loopback URL (`EVALOPS_HTTP_TARGET_ALLOW_LOOPBACK=1` and
`EVALOPS_HTTP_TARGET_APPROVED_ENDPOINTS=http://127.0.0.1:8901/answer` for the API and the worker), create an
experiment with an external HTTP target (`target_id` `rag-reference`, `revision` `1`, `idempotency_header` true), then
run `ingest.py` and create a diagnosis report in the Analysis page.
