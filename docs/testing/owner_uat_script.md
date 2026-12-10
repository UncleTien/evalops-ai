# Owner acceptance test script (UAT-01) and fresh reviewer test

This page is a script for the owner. It records nothing and accepts nothing. Run it yourself, fill in the Result column, and decide afterwards. It uses the keyless demo, which creates a new `evalops_test_*` database on the same PostgreSQL server (one more of the existing test databases; none is deleted). It **does not touch the development database** (still at `0012_t10_receipt`), makes no provider request and costs nothing. Everything it shows is mock evidence and says nothing about any model.

Expected time: about 45 minutes for Part A, plus the time of one other person for Part B.

## Part A: owner acceptance test (UAT-01, supports T12, T13 and the screens of T07 to T11)

### Before you start

1. Docker running, and `.env` present (created once by `scripts/gen_env.py`; it is not edited by this script).
2. `docker compose up -d postgres` and wait for `healthy`. This only starts the container. Do **not** run `alembic upgrade head` against it for this test, and never run `docker compose down -v`.
3. `(cd web && npm ci && npm run build)`
4. `set -a; . ./.env; set +a` then `.venv/bin/python scripts/demo.py --serve`. Note the three verdicts it prints and open the address it shows. The owner token is the value of `EVALOPS_OPERATOR_TOKEN` in `.env`.

| # | You do | You should see | Result (PASS / FAIL / note) |
|---|---|---|---|
| 0 | Read the demo output | Three runs with verdicts PASS (exit 0), FAIL (exit 10) and INCONCLUSIVE (exit 20) | |
| 1 | Open the address, sign in with a wrong token, then the owner token | The wrong token is refused with a visible message. The owner token opens the workspace and shows the role `owner` | |
| 2 | **Overview** | Recent runs and counts that agree with what the demo printed | |
| 3 | **Quality gates**: open the FAIL report, read the rule that failed | A named rule, the evidence behind it, and `release eligible: no` | |
| 4 | In the same report press *Replay from stored evidence*, then export it | The replay gives the same digest. The export downloads | |
| 5 | **Experiments**: open the regressed run, then *cases* and filter FAIL | Failing cases listed. Opening the critical case shows input, expected value, output and cost | |
| 6 | *traces* of that run | A local trace. Nothing says it was exported anywhere | |
| 7 | **Settings**: add a rubric, add a human review to a case, run the scripted advisory judge | The review and the judge result appear. The gate verdict does **not** change | |
| 8 | **Experiments** → *New experiment*, set "Pause after N dispatches" to 1 | The run stops after one case and waits. It continues only after you resume it with a reason | |
| 9 | Sign out, sign in with the reviewer token (`EVALOPS_REVIEWER_TOKEN`) | Protected actions (approvals, new experiments, freezing) are not offered. Pages still read correctly | |
| 10 | Stop and look at a page in a narrow browser window (about 400 px wide) | Content is readable. A wide table scrolls inside its box | |
| 11 | Disconnect from the network (or stop the API) for a moment, then reload a page | The page says what is wrong. Earlier data, if any, is marked as stale | |
| 12 | Anything you found confusing, ugly or wrong | Write it in the note column. A wrong or misleading screen is a failed step | |

Studies (T07 to T11), optional for an MVP:

| # | You do | You should see | Result |
|---|---|---|---|
| S1 | **Analysis** → *Paired comparison* of the baseline and the regressed run, then *Replay* | An effect size with its uncertainty, the number of pairs and the coverage. The replay matches | |
| S2 | **Analysis** → *Trade-offs (Pareto)* | A frontier, and a reason for every excluded run | |
| S3 | **Calibration**: create a study, sign in as the reviewer and label | The judge's scores stay hidden until every case is labelled | |
| S4 | **Feedback**: add a policy and submit an invented interaction containing an e-mail address | The address is redacted in what is stored | |

When you stop, stop the demo with Ctrl-C and run `docker compose stop postgres`.

### Reading the result

- Any FAIL in steps 1 to 9 means the workspace does not yet meet the claims of [A09 and A18](acceptance_criteria.md). Tell the assistant which step and what you saw, and nothing is accepted until it is fixed and you have run the step again.
- A note in step 12 is not a failure by itself. You decide whether it matters.
- This script does not cover a real provider, a real application, real human labels or a real deployment. Those stay as listed in the [owner decision pack](owner_decision_pack.md).

## Part B: fresh reviewer test (supports T14, check A20)

The requirement is that someone other than the author reproduces the keyless artifacts from the instructions alone. Give another person the repository and this paragraph.

> Use only `README.md` and [setup](../delivery/setup.md). Do not ask the author. Use a machine where the project has never run (or a new user account). Follow the instructions up to the point where the workspace opens, then run the keyless demo from [demo](../delivery/demo.md). Write down every step that was unclear, every command that failed and what you did about it, and how long it took. Do not run `docker compose down -v`.

| Question for the reviewer | Answer |
|---|---|
| Did the workspace open and show the demo data? | |
| Every command that failed, with its message | |
| Every instruction that was missing, wrong or unclear | |
| Total time | |
| Does the README describe what you saw, and nothing more? | |

A reproduced setup with no failed command is the evidence for A20. Failed or unclear steps are documentation defects to fix before T14.

## Recording your decision

The assistant never marks a task accepted. If, after the test, you accept a task, write it in your own message and name the task and the exact scope, for example: "I accept T12 as tested in `owner_uat_script.md` Part A, steps 1 to 11, keyless only." The assistant then records that sentence, with the date, in the worklog and updates the statuses. A conditional acceptance should name the condition.
