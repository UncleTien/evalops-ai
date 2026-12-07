# Engine Verification Suite fixtures

Both JSON files were authored for T01 from invented examples. They contain no official EvalBench records and no labels certified by human review. The two dataset cases cover one QA question and one structured extraction prompt.

The 18 oracle rows independently specify a case, metric, input evidence, expected status, score and denominator. Exact match compares the listed Vietnamese answer with the literal string. Normalized match preserves the accents while ignoring the designated Unicode representation, case and whitespace differences. Extraction expects two fields. One matching field gives 1/2, two matching fields give 2/2. A nullable note present as JSON null matches its reference. A missing note does not. Schema validity checks the declared type, required fields and additional-field rule independently of field scoring. Broken JSON gives schema validity 0 and field score unavailable. No evaluator generated these expectations.

Additional tests construct invalid and boundary inputs directly. The aggregate oracle has two scored, one missing, one target error and one inapplicable result. Its quality pass rate and mean are 1/2, and coverage is 2/4. A separate field example with scores 1/2 and 1/1 checks that the per-case macro mean is 3/4. No target was invoked.
