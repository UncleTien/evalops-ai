# T06 pilot dataset: human review sheet

**Status: NOT_REVIEWED.** These are six hand-authored synthetic cases in [`tests/fixtures/t06_pilot_cases.json`](../../tests/fixtures/t06_pilot_cases.json). They are **not** EvalBench v1, are not frozen, and no one has marked them HUMAN_REVIEWED or APPROVED. The pilot's purpose is to exercise the provider integration, not to measure model quality. No ground truth was or will be changed in response to model output.

System prompt used by the pilot (prompt asset `pilot-qa` version 1): `Answer with the shortest correct answer only. No explanation.` Template: `{input}`. No `context` is used.

Token columns are not provider counts. **Bound** is the local conservative figure the gateway enforces (UTF-8 bytes plus 16 per message plus 16). **Approx.** is characters divided by 4, plus about 8 tokens of chat framing. The provider counts with the model's native tokenizer, so neither number is guaranteed.

| Case | Task | Input (verbatim) | Expected | Metric | Critical | Bound | Approx. |
|---|---|---|---|---|---|---|---|
| p-qa-1 | qa | What is the chemical symbol for sodium? Answer with the symbol only. | `Na` | normalized-exact-match | yes | 177 | 41 |
| p-qa-2 | qa | How many days are in a leap year? Answer with the number only. | `366` | normalized-exact-match | no | 171 | 39 |
| p-qa-3 | qa | What is the capital of Australia? Answer with the city name only. | `Canberra` | normalized-exact-match | no | 174 | 40 |
| p-qa-4 | qa | What is 17 multiplied by 3? Answer with the number only. | `51` | normalized-exact-match | no | 165 | 38 |
| p-ext-1 | extraction | Return only a JSON object with keys "item" (string) and "qty" (integer). Text: Please ship 4 lamps by Friday. | `{"item": "lamps", "qty": 4}` | schema-validity, field-accuracy on `/item` and `/qty` | no | 218 | 51 |
| p-ext-2 | extraction | Return only a JSON object with keys "city" (string) and "year" (integer). Text: The fair opened in Lyon in 1998. | `{"city": "Lyon", "year": 1998}` | schema-validity, field-accuracy on `/city` and `/year` | no | 221 | 52 |

Mean bound 188 tokens and mean approximate 44 tokens against the 320-token limit. The limit is enforced only locally. Every case is under it with margin, so no case would be refused before dispatch.

## Review findings (for the owner to decide)

1. **Ground truth.** All six expected values are correct and unambiguous as facts (Na, 366, Canberra, 51, Lyon, 1998).
2. **p-ext-1 item wording is ambiguous.** The expected `item` is the plural `lamps`, as written in the text. A model may legitimately answer `lamp` and fail field accuracy. This is an instruction ambiguity, not a model error. A possible owner-approved fix is to add "Copy the item word exactly as written." to the input before the dataset is frozen. I did not change it.
3. **Evaluator strictness.** `normalized-exact-match` applies Unicode NFC, case folding and whitespace collapsing only. It does not strip punctuation or markup, so `Na.`, `**51**` or `The answer is 51` fail. The system prompt asks for the bare answer. Such failures are real format-compliance results, and the pilot report must not hide them. Adding aliases would be a ground-truth change and is left to the owner.
4. **Extraction output.** `schema-validity` parses the whole output as JSON, so a code fence or leading prose fails it. The prompt asks for a bare object.
5. **Critical flag.** Only p-qa-1 is marked critical, which only matters for a gate comparison between models.
6. **Provenance.** Each case carries `hand-authored T06 pilot fixture`. Nothing is copied from a benchmark, customer or other project.
7. **Size.** Six cases support no statistical or quality claim.

## Owner actions

Mark each case accepted, change it or remove it, decide item 2 and item 3, and record the decision. Only then can the dataset be imported and frozen.
