# T06 pilot dataset: human review sheet (final rendered inputs)

**Status: NOT_REVIEWED.** Nobody has marked these six cases HUMAN_REVIEWED or APPROVED, and the dataset is not frozen. It is **not** EvalBench v1. Ground truth was set before any model ran and is pinned independently in [`tests/test_t06_pilot_fixture.py`](../../tests/test_t06_pilot_fixture.py). No ground truth or evaluator was or will be changed because of model output.

Files: [`tests/fixtures/t06_pilot_cases.json`](../../tests/fixtures/t06_pilot_cases.json) and [`tests/fixtures/t06_pilot_prompt.json`](../../tests/fixtures/t06_pilot_prompt.json).

## What changed since the first review sheet

1. `p-ext-1` now says "Copy the item word exactly as written in the source text." Expected output is unchanged: `{"item":"lamps","qty":4}`.
2. The pilot prompt `pilot-qa` version 1 now tells the model to answer with only the short answer, with no explanation, no Markdown and no added punctuation (earlier it only said "shortest correct answer, no explanation"). Its checksum is `394686905063bbf0616ccd8cc611777a469ba72c21da7688af443365ff62d22c`.
3. The evaluators are unchanged. `normalized-exact-match` still only applies Unicode NFC, case folding and whitespace collapsing, so a trailing period or Markdown still fails.

## Request as the provider receives it

Each request has two messages and no `context`:

- **system:** `Answer with only the short answer. No explanation, no Markdown and no added punctuation.`
- **user:** the case input below, unchanged (the template is `{input}`).

Sent options: `max_tokens` 64, `temperature` 0, `seed` 7, `stream` false, routing `allow_fallbacks` false, `require_parameters` true, `data_collection` deny, `max_price` equal to the price snapshot.

## Cases

| Case | Task | User message (verbatim) | Expected | Evaluation | Critical | Local bound | Approx. |
|---|---|---|---|---|---|---|---|
| p-qa-1 | qa | What is the chemical symbol for sodium? Answer with the symbol only. | `Na` | normalized-exact-match | yes | 204 | 47 |
| p-qa-2 | qa | How many days are in a leap year? Answer with the number only. | `366` | normalized-exact-match | no | 198 | 45 |
| p-qa-3 | qa | What is the capital of Australia? Answer with the city name only. | `Canberra` | normalized-exact-match | no | 201 | 46 |
| p-qa-4 | qa | What is 17 multiplied by 3? Answer with the number only. | `51` | normalized-exact-match | no | 192 | 44 |
| p-ext-1 | extraction | Return only a JSON object with keys "item" (string) and "qty" (integer). Copy the item word exactly as written in the source text. Text: Please ship 4 lamps by Friday. | `{"item":"lamps","qty":4}` | schema-validity, then field-accuracy on `/item` and `/qty` | no | 303 | 71 |
| p-ext-2 | extraction | Return only a JSON object with keys "city" (string) and "year" (integer). Text: The fair opened in Lyon in 1998. | `{"city":"Lyon","year":1998}` | schema-validity, then field-accuracy on `/city` and `/year` | no | 248 | 58 |

**Local bound** is the figure the gateway checks before sending: UTF-8 bytes of both messages, plus 16 per message, plus 16. **Approx.** is characters divided by 4 plus about 8. Both are local estimates. The provider counts with each model's own tokenizer, so neither is a provider limit and neither is guaranteed. All six are below the 320 limit. `p-ext-1` has the least margin (303).

## Checksums (what you are approving)

| Item | SHA-256 |
|---|---|
| `tests/fixtures/t06_pilot_cases.json` (file bytes) | `6651c6c33cc3a91b5223272b1356759397ebfc27f0bf28af7d9d9c50c726ae4c` |
| `tests/fixtures/t06_pilot_prompt.json` (file bytes) | `fe6092b0987c4ac43136374ad06e7f1b23af86ea4398347ef6c067c9cf8a2e47` |
| Prompt snapshot checksum (`pilot-qa` v1, canonical form of id, version, system and template) | `394686905063bbf0616ccd8cc611777a469ba72c21da7688af443365ff62d22c` |
| Dataset version checksum for the exact import request below | `d31b0478fcd51b019f058e9cdb89332fc9710dd30c927cc693010bed23298f3a` |

Case content digests (first 16 hex digits): p-qa-1 `86ce226b177fae46`, p-qa-2 `abed0f42ef1da482`, p-qa-3 `02396c4976e6259f`, p-qa-4 `dfe04eed8dae6c19`, p-ext-1 `610b9677e484a14e`, p-ext-2 `5514160b35251b63`.

The dataset checksum also depends on the dataset key and title. It is the value of the import request `{"dataset_key": "t06-pilot", "title": "T06 pilot synthetic cases", "format": "json", "content": <the cases file>, "mode": "commit"}`. The freeze call must pass this value as `expected_checksum`, so a changed file or request is refused. Nothing has been imported or frozen outside throw-away test databases.

## Evaluation contract

- QA: the output is compared with the expected answer list after NFC, case folding and whitespace collapsing. PASS gives 1.0, otherwise 0.0.
- Extraction: `schema-validity` parses the entire output as JSON and validates it against the case schema (an object with exactly the two keys and the two types, no extra keys). `field-accuracy` is the share of the listed paths whose value equals the expected value (type-strict).
- A provider error, empty output, truncation, content filter or missing response is scored as TARGET_ERROR or MISSING. It is an operational result, not a wrong answer, and it is reported separately.
- A code fence, leading text or trailing punctuation fails these checks by design.
- Six cases support no statistical or quality claim.

## Review checklist for the owner

For each case: ground truth correct and unambiguous, wording clear, evaluator fits, local bound acceptable. Mark accepted, changed or removed and say so in writing. Only then can the dataset be imported and frozen, and no status is set by me.

Checked by me, not a substitute for your review: all expected values are factually correct (Na, 366, Canberra, 51, lamps and 4, Lyon and 1998), the fixture validates against the case schema, and the six rendered requests are under the local limit.
