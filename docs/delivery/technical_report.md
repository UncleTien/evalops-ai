# Technical report

> Written for the workspace delivery (build `859020d`). The study modules added later are covered by the [final project report](final_project_report.md).

## Problem

Teams change prompts, models and applications often. A release decision needs the same inputs, case-level differences, cost and failure accounting, and an explicit human approval, in a form that can be replayed later.

## Approach

A Python modular monolith with PostgreSQL as the source of truth, one background worker with fenced leases, and the same domain services behind the HTTP API, the CLI and the web workspace.

| Design choice | Why | Verified by |
|---|---|---|
| Canonical JSON (RFC 8785) checksums for datasets, manifests, policies and reports | Identity that survives key order and number formatting | system audit recomputes the dataset checksum independently |
| Invariants in the database (triggers, checks, unique indexes) as well as in code | A bug or a race in the application cannot rewrite evidence or overspend | direct SQL attempts are rejected in tests |
| Reservation before send, append-only ledger, hold when cost is unknown, explicit overrun | Money is never assumed free and never silently exceeds the record | independent SQL ledger checks after each scenario |
| Intent committed before dispatch, no automatic resend | A crash cannot cause a second paid call | killed-worker test counts requests at the stand-in |
| Persistent dispatch checkpoint enforced by a trigger | Staged execution does not depend on a process staying alive | restart, race and direct-insert tests |
| Pure compatibility and gate functions over stored snapshots | A verdict can be replayed to the same digest | CLI and API replays agree |
| Human reviews and judge opinions stored beside results | Opinions never silently change ground truth, baselines or gates | before and after comparison tests |

## Method of verification

Expected values are written independently of the code under test. The system audit re-implements the scoring rules from their description and drives real processes through public entry points. Browser tests exercise the workflows end to end. Defects found are recorded in the [worklog](../../worklog.md) with their fixes. Several were found only by a separate reviewer or by new tests after earlier checks had passed, including a paused run that could never be resumed, a judge approval usable more than once, and unknown external billing shown as zero.

## Results

See the [acceptance matrix](../testing/t13_acceptance_matrix.md) for each criterion, the [performance report](performance_report.md) and the [limitations](limitations.md). In short: the keyless engine, workspace and release workflow pass their checks. A small owner-approved live pilot ran on 2026-12-09 and awaits the owner's decision. Everything that needs a real application, an accepted pilot or an official benchmark is blocked or not run.

## Benchmark status

**Not run.** No official benchmark dataset has been approved or frozen, and no authorized real run exists. This section intentionally reports no model or application scores.
