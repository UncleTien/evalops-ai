# Sources and verification

Access date for every item is **2026-12-07 ICT**. Living docs were read as served. Record package version, license, entitlement and runtime results again before integrating. Official docs establish advertised capabilities. No competitor was installed or tested. Research papers support methodology with limitations stated in the protocol.

| ID | Primary source | Version and verification | Relevant finding |
|---|---|---|---|
| S01 | [AI EvalOps repository](https://github.com/abhishekharis/ai-evalops) | main at 8943cfaabc5ea88a9216701841435b680211d248, source + 9 static tests | Reference workflow, release comparison, CI. See [source audit](reference_project_analysis.md). |
| S02 | [Langfuse observability](https://langfuse.com/docs/observability/overview), [evaluation](https://langfuse.com/docs/evaluation/overview), [prompts](https://langfuse.com/docs/prompt-management/overview), [OTel](https://langfuse.com/integrations/native/opentelemetry) | Living, docs | Trace views, datasets and evaluators, prompt versions and OTel integration. |
| S03 | [LangSmith evaluation](https://docs.langchain.com/langsmith/evaluation) | Living, docs | Offline datasets/experiments, human or automated evaluators, online evaluation. |
| S04 | [DeepEval quickstart](https://deepeval.com/docs/getting-started) | Living, docs | Test-case metrics and Python testing integration. |
| S05 | [Ragas metrics](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/), [original paper](https://arxiv.org/abs/2309.15217) | Stable docs and arXiv:2309.15217 | RAG metrics for retrieval and generated output. Metric input requirements vary. |
| S06 | [Promptfoo CI/CD](https://www.promptfoo.dev/docs/integrations/ci-cd/) | Living, docs | Configurable assertions and eval in CI. |
| S07 | [Arize Phoenix](https://arize.com/docs/phoenix) | Living, docs | Tracing, evaluation, datasets and experiments. |
| S08 | [MLflow GenAI](https://mlflow.org/docs/latest/genai/) | Latest docs as served | Tracking, tracing, evaluation and prompt tooling. |
| S09 | [LiteLLM](https://docs.litellm.ai/docs/) | Living, docs | Unified Python model calls and optional proxy. |
| S10 | [OpenRouter quickstart](https://openrouter.ai/docs/quickstart), [provider routing](https://openrouter.ai/docs/guides/routing/provider-selection) | Living, docs | Single endpoint and routing controls. |
| S11 | [OpenTelemetry overview](https://opentelemetry.io/docs/specs/otel/overview/), [GenAI conventions](https://github.com/open-telemetry/semantic-conventions-genai), [W3C Trace Context](https://www.w3.org/TR/trace-context/) | Living specs + W3C recommendation | Portable span and propagation conventions. Version GenAI mappings explicitly. |
| S12 | [Zheng et al., MT-Bench and Chatbot Arena](https://arxiv.org/abs/2306.05685) | NeurIPS 2023, paper | Position, verbosity, self-enhancement biases and judge limitations. |
| S13 | [Dror et al., statistical testing in NLP](https://aclanthology.org/P18-1128/), [Fagerland et al., paired binomial proportions](https://onlinelibrary.wiley.com/doi/10.1002/sim.6148), [SciPy bootstrap](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.bootstrap.html) | ACL 2018, 2014 paper, current docs | Match test to design. Paired binary tests. Common indices for paired resampling. |
| S14 | [Wilson, Probable Inference](https://www.jhanley.biostat.mcgill.ca/c607/ch08/wilson_jasa_1927.pdf) | 1927, original paper | Score interval for a single binomial proportion. |
| S15 | [OWASP SSRF prevention](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html), [GitHub Actions secure use](https://docs.github.com/en/actions/reference/security/secure-use) | Living guidance | Egress restrictions and CI trust separation. |
| S16 | [RFC 8785](https://www.rfc-editor.org/rfc/rfc8785), [PostgreSQL SELECT](https://www.postgresql.org/docs/current/sql-select.html), [SQLite WAL](https://www.sqlite.org/wal.html) | RFC and living official docs | Canonical JSON, queue-like locking and single-writer trade-off. |
| S17 | [GitHub licensing guidance](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository) | Living, docs | Public visibility and licensing are separate. |
