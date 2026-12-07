# Engine Verification Suite and EvalBench v1

Two distinct suites are **CONFIRMED** at T00.1. The exact cases, labels, size and configuration remain open.

| Suite | Purpose and test material | Evidence |
|---|---|---|
| Engine Verification Suite | Verify EvalOps AI using controlled original fixtures and independent manual oracles. Cover dataset validation, deterministic scorer, aggregation, denominators, missing evidence, execution errors, regression classes, baseline compatibility, gate verdicts, budget accounting, trace correlation and reproducibility. Keyless. | Fixture/oracle versions, expected vs observed outcomes and reason codes. End-to-end scripted scenarios also retain mock experiment provenance. |
| EvalBench v1 | Measure approved real model/app behavior on approved QA and structured extraction data. | Frozen benchmark revision, provenance, evaluator and target metadata, result coverage and actual ledger. |

Keep fixture/oracle results, scripted mock experiment reports and real benchmark reports separately identifiable in manifests, storage and exports. An authorized real pilot on a separately labeled dataset demonstrates platform functionality, with no EvalBench v1 label unless it used that approved benchmark revision.

| Task | Ground Truth / output | Applicability and priority |
|---|---|---|
| Verifiable QA | Question and approved answer aliases, canonical source evidence. Short answer or explicit abstain | Confirmed initial task type. Normalized exact match candidate. Ambiguous and open-ended items need separate rubric. |
| Information extraction | Source text, typed object, missing/nullable field rules, field assertions and versioned JSON Schema | Initial task for validity and field accuracy. |
| Grounded generation | Small original/licensed RAG corpus, expected evidence IDs and claim/abstention rubric. Answer + citations | P1 trace-aware app. Retrieval and generation annotations separated. |
| Reasoning | Verifiable answer and independently checked constraints. Supported output contract | P2 candidate if data supports it, no opaque reasoning score. |
| Instruction following | Explicit constraint checklist and allowed output | Deterministic subset may be used as QA/extraction constraints. General rubric depends on review. |

Candidate source is a hand-authored synthetic support or document domain. Before import, log source ID/version, license/right to redistribute, derivation and consent/redaction metadata. Avoid personal records, unlicensed artifacts, ambiguous prompts, hidden answer fields and copying reference data. Stratify by task, source family, difficulty (explicit operation count/ambiguity/structure rules), and critical failure consequences. Track exact duplicates on canonical content and review near-duplicate/source-family groups across splits. Manage dev/test partition at source-family level before tuning prompts or judges. Test labels withheld from tuning pipeline. Pass only designated fields to target. Synthetic data lowers exposure and contamination risk, with limited ecological validity. Public-source contamination cannot be ruled out.

Record stable case ID, split and grouping, schema version, input, context, expected typed data, admissible alternatives, rubric ID, task, difficulty, critical rationale and provenance. QA checks parse/validate round trip, type checks, expected consistency, duplicate flags, split leakage and license records. AI-assisted draft annotation may propose entries. Actual Human Review requires a human actor and timestamp, chosen label and revision history. An independent second reviewer, if available, labels blind before adjudication. Single reviewer permits judge–reviewer agreement only.

Freeze procedure: resolve all provenance/duplicate/split findings and required review, request user approval for exact version digest, commit immutable canonical manifest including stable sorted case membership, content digests, scoring contract and review snapshot. Canonical UTF-8 JSON per agreed RFC 8785 constraints, SHA-256 plus schema/canonicalization version. Any substantive change produces new version and comparison cohort. Store hashes and manifests with export and code revisions. Critical case definitions and data reuse are explicit. [Canonicalization](https://www.rfc-editor.org/rfc/rfc8785)

Open: final domain, languages, data sources, dataset size, distribution, minimum effective independent cases and reviewer availability. Size via bounded mock pilot plus minimum detectable practical effect and discordance/cluster sensitivity estimates before real testing. No official data assembled in T00. [Experiment plan](experiment_plan.md)
