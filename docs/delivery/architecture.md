# Architecture, data flow and deployment

These diagrams describe the code on this branch. Design rationale is in [ARCHITECTURE](../ARCHITECTURE.md) and [DECISIONS](../DECISIONS.md).

## Components

```mermaid
flowchart LR
  Browser["Web workspace<br/>React, TypeScript"] -->|"/v1 + bearer token"| API["FastAPI<br/>roles, validation, audit"]
  CLI["CLI and CI"] --> Services
  API --> Services["Domain services<br/>datasets, experiments, approvals,<br/>reviews, release"]
  Services --> DB[("PostgreSQL<br/>immutability and ledger triggers")]
  Worker["Worker process"] <-->|"fenced leases"| DB
  Worker --> Targets["Target adapters"]
  Targets --> Mock["Scripted mock"]
  Targets --> HTTP["Approved HTTP application<br/>pinned egress"]
  Targets --> LLM["Model gateway<br/>OpenRouter contract"]
  Worker --> Eval["Deterministic evaluators"]
  Worker --> Judge["Advisory judge<br/>own ledger"]
  Worker --> Trace["Local trace evidence"]
  Services --> Study["Studies: statistics, calibration,<br/>diagnosis, trade-offs, feedback"]
  Study --> DB
  App["Instrumented application"] -.->|"stage records, sent by the owner"| API
  Trace -.->|"explicit, metadata only"| Langfuse["Langfuse"]
```

## Data flow of a release decision

```mermaid
flowchart TD
  Import["Import rows"] --> Draft["Draft version<br/>canonical checksum"]
  Draft -->|"freeze with expected checksum"| Frozen["Frozen dataset"]
  Frozen --> Manifest["Immutable manifest<br/>prompt, target, price, limits"]
  Approval["Owner budget approval<br/>required for real spend"] --> Manifest
  Manifest --> Admit["Admission: fence, approval,<br/>checkpoint, reservation"]
  Admit --> Send["One request"]
  Send --> Settle["Settle, hold, release or overrun"]
  Settle --> Score["Evaluator results per case"]
  Score --> Evidence["Evidence snapshot"]
  Evidence -->|"explicit approval"| Baseline["Approved baseline"]
  Baseline --> Gate["Compatibility, then gate policy"]
  Evidence --> Gate
  Gate --> Verdict["PASS / FAIL / INCONCLUSIVE<br/>replayable digest"]
  Score -.-> Review["Human reviews and judge opinions<br/>beside the results, never changing them"]
```

## Study flow

```mermaid
flowchart LR
  Evidence["Finished evidence"] --> Report["Stored analysis<br/>config, result, digest"]
  Stages["Stage records"] --> Report
  Labels["Blind labels"] --> Report
  Report --> Replay["Replay and owner export"]
  Report -.->|"never changes"| Gate["Baselines and gates"]
  Online["Consented submissions"] --> Queue["Redacted quarantine<br/>expires"]
  Queue -->|"human ground truth"| Draft["Unfrozen dataset draft"]
```

## Local deployment

```mermaid
flowchart LR
  subgraph Host["One developer machine, loopback only"]
    B["Browser"] -->|"127.0.0.1:8000"| U["uvicorn<br/>API and built web files"]
    W["python -m evalops.worker"]
    subgraph Docker
      P[("postgres 16.15<br/>127.0.0.1:55433<br/>volume evalops_pgdata")]
    end
    U --> P
    W --> P
  end
  W -.->|"only exact approved endpoints"| Out["External application or provider"]
```

No public deployment, TLS termination, backup automation or multi-tenant isolation is provided. See [limitations](limitations.md).
