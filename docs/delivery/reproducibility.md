# Reproducibility

| Item | Pinned by |
|---|---|
| Python dependencies | `uv.lock` (`uv sync --locked`) |
| Web dependencies | `web/package-lock.json` (`npm ci`) |
| Database | `postgres:16.15-alpine` by digest in `docker-compose.yml` |
| Schema | Alembic revisions up to `0015_t08_judge_config` |
| Datasets, manifests, policies, reports | canonical SHA-256 checksums stored with each record |
| CI actions | pinned by commit SHA |

Fixture files used by the demo and tests live in [`tests/fixtures`](../../tests/fixtures). Their SHA-256 values at this delivery:

| File | SHA-256 |
|---|---|
| `tests/fixtures/cases.json` | `6cda5e38026dc5bc4ba66b85ea54f9d0ee152c4da25a4ab61c09e156ec7b79da` |
| `tests/fixtures/oracle.json` | `e08d2669a7fb74932c4bcf1c44e3c3497322b2bc2de63b1d7bbe99aac75c4240` |
| `tests/fixtures/t02_cases.json` | `42f06a700987498d20a9a6cc921e3a78dd1505bd82705f02a752c4db1f5bf559` |
| `tests/fixtures/t03_cases.json` | `d21bc165e9d5b921cb575504275241e823cc9299352df98e888f4b9a2543342b` |
| `tests/fixtures/t06_pilot_cases.json` | `6651c6c33cc3a91b5223272b1356759397ebfc27f0bf28af7d9d9c50c726ae4c` |
| `tests/fixtures/t06_pilot_prompt.json` | `fe6092b0987c4ac43136374ad06e7f1b23af86ea4398347ef6c067c9cf8a2e47` |
| `examples/rag_reference/cases.json` | `57aeee75906593367cc8d002ed4bd86e261934fa1a10d2690b32c7a8c10c4241` |
| `examples/rag_reference/corpus.json` | `d2f7a28666d8aa511a4932ab69f416ac8748287d86d96ccd22ffb42d2f798740` |
| `examples/rag_reference/answers.json` | `3ed8731f6f49c19ab46ecfba8d791670abbe3f825c3f5b32bfd4b9b3b01ac6b2` |
| `examples/rag_reference/labels.json` | `cb737b323962f7490c5146eb0c22f4624d534d6fdca79e4d8c3e7f0b0d538357` |
| `ci/gate-policy.fixture.json` | `801ea46700e20a8fc6fbbfff12ef1397c6d2a0ca3b3879131bec3cbd8fc8a5c1` |

Study reports replay to the same digest from stored evidence; paired intervals use the recorded seed.

Steps: follow [setup](setup.md), then [testing](testing.md), then [demo](demo.md). Verdicts and checksums reproduce exactly. Timings, ids and timestamps differ between runs. Output of a hosted model would not reproduce exactly and no such output is part of this delivery.
