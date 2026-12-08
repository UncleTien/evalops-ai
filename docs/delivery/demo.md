# Keyless demo

Everything shown is mock evidence: it demonstrates the machinery and says nothing about any model.

```sh
set -a; . ./.env; set +a
.venv/bin/python scripts/demo.py            # PASS (exit 0), FAIL (exit 10), INCONCLUSIVE (exit 20)
.venv/bin/python scripts/demo.py --serve    # the same, then opens the workspace on that data (needs web/dist)
```

The script creates a new throw-away database, loads an original fixture, approves a fixture baseline as test setup, evaluates three candidates through the real CLI, replays each report and writes JSON and HTML reports under `artifacts/demo/`.

Suggested walk-through with `--serve` (about five minutes):

1. **Overview**: recent runs and the three verdicts.
2. **Quality gates**: open the FAIL report, read the rule that failed, press *Replay from stored evidence*, export it.
3. **Experiments** → the regressed run → *cases*: filter FAIL, open the critical case, read input, expected, output and cost.
4. *traces*: the local trace of that run. Nothing was exported anywhere.
5. **Settings**: add a rubric, then add a human review to a case, and run the scripted advisory judge. Note that neither changes the verdict.
6. **Experiments** → *New experiment* with "Pause after N dispatches" 1: the run stops after one case until you resume it with a reason.
7. Sign out and sign in with the reviewer token: protected actions are gone, and the server refuses them if requested directly.
