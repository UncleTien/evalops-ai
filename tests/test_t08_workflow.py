# ruff: noqa: F811
"""T08 pairwise human evaluation and pairwise judge on PostgreSQL through the public API. All labels here are synthetic
test input, not human review. Expected values are derived by hand from the scripted outputs and labels.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import DBAPIError

from evalops import judge
from evalops.api import create_app
from evalops.database import Settings
from tests.t02_helpers import TOKEN

pytestmark = pytest.mark.postgres
ALEX, SAM, KIM = (f"t08-{name}-local-test-token-00000000000" for name in ("alex", "sam", "kim"))
CORRECT, WRONG = [{"kind": "correct"}], [{"kind": "incorrect"}]


@pytest.fixture(scope="module")
def people(env):
    app = create_app(Settings(env.url, TOKEN, ALEX, "alex", (("sam", SAM), ("kim", KIM))))
    clients = {name: TestClient(app, headers={"Authorization": f"Bearer {token}"})
               for name, token in (("alex", ALEX), ("sam", SAM), ("kim", KIM))}
    return clients


def post(client, path, body, status=201):
    response = client.post(path, json=body)
    assert response.status_code == status, f"{path}: {response.status_code} {response.text}"
    return response.json()


def code(client, path, body):
    response = client.post(path, json=body)
    return response.status_code, response.json().get("error", {}).get("code")


def qa_run(env, cases=None):
    created = env.create(env.body({"default": CORRECT, "cases": cases or {}}, metrics=["exact-match"]))
    env.run(created["id"])
    return created["id"]


def rubric(env, key):
    return post(env.client, "/v1/rubrics", {"rubric_key": key, "criteria": f"Judge {key}.", "scale_min": 1,
                                            "scale_max": 5, "pass_score": 4})["id"]


def work(env, study, items):
    """Which candidate each side shows, found by comparing the shown outputs with the two run reports."""
    def outputs(experiment):
        rows = env.sql("SELECT w.case_id, a.output FROM work_item w JOIN attempt a ON a.id = w.final_attempt_id "
                       "WHERE w.experiment_id = :e AND w.repeat_index = 0", e=experiment)
        return {case_id: output for case_id, output in rows}
    a, b = outputs(study["experiment_a"]), outputs(study["experiment_b"])
    sides = {}
    for item in items:
        case = item["case_id"]
        if a[case] != b[case]:
            sides[case] = "left" if item["left"] == a[case] else "right"  # the side that holds candidate A
    return sides


def label(client, study_id, case_id, preference, keys, comment=None):
    body = {"case_id": case_id, "preference": preference, "comment": comment,
            "scores": {} if preference == "cannot_judge" else {k: {"left": 4, "right": 2} for k in keys}}
    return post(client, f"/v1/pair-studies/{study_id}/labels", body)


def new_study(env, name, a, b, rubrics, **extra):
    return post(env.client, "/v1/pair-studies", {"name": name, "experiment_a": a, "experiment_b": b,
                                                 "rubric_ids": rubrics} | extra)


def test_blind_labels_adjudication_and_the_replayable_report(env, people):
    alex, sam, kim = people["alex"], people["sam"], people["kim"]
    good, bad = qa_run(env), qa_run(env, cases={"qa-a": [WRONG], "qa-b": [WRONG], "qa-c": [WRONG], "qa-d": [WRONG]})
    rubrics = [rubric(env, "t08-correct"), rubric(env, "t08-clear")]
    study = new_study(env, "pair study", good, bad, rubrics, thresholds={"min_items_with_two_labels": 3,
                                                                         "min_exact_agreement": 0.9})
    assert study["items"] == 6 and study["experiment_a"] == good
    sid = study["id"]
    listed = alex.get("/v1/pair-studies").json()["studies"][0]
    assert "experiment_a" not in listed and "experiment_b" not in listed

    first = alex.get(f"/v1/pair-studies/{sid}/assignment").json()
    assert first["total"] == 6 and {c["key"] for c in first["criteria"]} == {"t08-correct", "t08-clear"}
    assert all(set(item) == {"case_id", "input", "reference", "left", "right"} for item in first["items"])
    a_side = work(env, study, first["items"])
    assert {"qa-a", "qa-b", "qa-c", "qa-d"} == set(a_side)
    keys = ["t08-correct", "t08-clear"]
    path = f"/v1/pair-studies/{sid}/labels"
    assert code(alex, path, {"case_id": "qa-a", "preference": "left", "scores": {}}) == (422, "score_every_criterion")
    assert code(alex, path, {"case_id": "qa-a", "preference": "left",
                             "scores": {k: {"left": 9, "right": 1} for k in keys}}) == (422, "score_outside_scale")
    assert code(alex, path, {"case_id": "qa-a", "preference": "cannot_judge"}) == (422, "abstention_needs_a_reason")
    assert code(alex, path, {"case_id": "qa-a", "preference": "cannot_judge", "reviewer": "sam"})[0] == 422

    # alex and sam both prefer candidate A on qa-a..c whatever side it is shown on; sam disagrees on qa-d.
    # kim abstains on one case.
    for client, name in ((alex, "alex"), (sam, "sam")):
        sides = work(env, study, client.get(f"/v1/pair-studies/{sid}/assignment").json()["items"])
        for case in ("qa-a", "qa-b", "qa-c", "qa-d"):
            winner = sides[case]
            if (name, case) == ("sam", "qa-d"):
                winner = {"left": "right", "right": "left"}[winner]
            label(client, sid, case, winner, keys, comment=f"{name} on {case}")
    assert code(alex, path, {"case_id": "qa-a", "preference": "tie",
                             "scores": {k: {"left": 1, "right": 1} for k in keys}}) == (409, "already_labelled")
    label(kim, sid, "qa-a", "cannot_judge", keys, comment="I do not know this subject")

    # A reviewer who still owes labels cannot read the report; the owner can.
    early = post(env.client, "/v1/analyses/pairwise", {"study_id": sid})
    assert alex.get(f"/v1/analyses/{early['id']}").status_code == 403
    assert early["id"] not in {r["id"] for r in alex.get("/v1/analyses").json()["reports"]}
    result = early["result"]
    by_case = {c["case_id"]: (c["basis"], c["reference"]) for c in result["cases"]}
    assert by_case["qa-a"] == ("agreed", "a") and by_case["qa-d"] == ("unresolved", None)
    assert result["reference_counts"]["unlabelled"] == 2
    pair = next(p for p in result["between_reviewers"] if p["reviewers"] == ["alex", "sam"])
    assert pair["shared"] == 4 and pair["preference"]["exact_agreement"] == 0.75
    assert "small_sample" in pair["preference"]["limitations"]
    assert result["thresholds"]["status"] == "NOT_MET"  # 4 doubly labelled items, 0.75 agreement against 0.9
    assert {"small_sample", "unresolved_disagreements"} <= set(result["limitations"])
    assert "I do not know" not in str(result) and "sam on qa-d" not in str(result)

    # Adjudication: only a real dispute, only by someone who did not label it, once.
    rulings = f"/v1/pair-studies/{sid}/adjudications"
    ruling = {"case_id": "qa-d", "preference": "tie", "reason": "Both miss the point"}
    assert code(alex, rulings, ruling) == (403, "adjudicator_labelled_this_case")
    assert code(kim, rulings, ruling | {"case_id": "qa-b"}) == (409, "nothing_to_adjudicate")
    assert [d["case_id"] for d in kim.get(f"/v1/pair-studies/{sid}/disputes").json()["disputes"]] == ["qa-d"]
    assert alex.get(f"/v1/pair-studies/{sid}/disputes").json()["disputes"] == []
    post(kim, rulings, ruling)
    assert code(env.client, rulings, ruling) == (409, "already_adjudicated")
    later = post(env.client, "/v1/analyses/pairwise", {"study_id": sid})["result"]
    assert {c["case_id"]: c["basis"] for c in later["cases"]}["qa-d"] == "adjudicated"
    # The earlier report is pinned to what existed when it was made.
    assert post(env.client, f"/v1/analyses/{early['id']}/replay", {}, 200)["identical"] is True

    assert alex.get(f"/v1/pair-studies/{sid}/events").status_code == 403
    history = env.client.get(f"/v1/pair-studies/{sid}/events").json()
    assert len(history["labels"]) == 9 and history["adjudications"][0]["adjudicator"] == "kim"
    for statement in ("UPDATE pair_label SET preference = 'tie'", "DELETE FROM pair_label",
                      "UPDATE pair_adjudication SET preference = 'a'", "DELETE FROM pair_study",
                      "TRUNCATE pair_adjudication"):
        with pytest.raises(DBAPIError):
            env.sql(statement)


def pair_run(env, a, b, rubric_id, behaviour, **extra):
    run = post(env.client, "/v1/judge-runs", {
        "experiment_id": a, "pair_experiment_id": b, "rubric_id": rubric_id,
        "profile": {"adapter": "mock-judge", "default": behaviour, "cases": {}}, "cap_micro_usd": 100_000} | extra, 202)
    while judge.run_once(env.sessions):
        pass
    return run["id"]


def test_the_judge_sees_both_orders_and_position_bias_is_measured(env, people):
    alex = people["alex"]
    one, two = qa_run(env), qa_run(env, cases={"qa-a": [WRONG]})
    criterion = rubric(env, "t08-judge")
    study = new_study(env, "judged pairs", one, two, [criterion])
    biased = pair_run(env, one, two, criterion, "first")
    assert env.sql("SELECT count(*), count(DISTINCT work_item_id), count(*) FILTER (WHERE swapped) FROM judge_attempt "
                   "WHERE judge_run_id = :r", r=biased)[0] == (12, 6, 6)
    # Blind reviewers who still owe labels do not see the judge's opinion on these runs.
    assert alex.get(f"/v1/experiments/{one}/judge-runs").json() == {"runs": [], "hidden_until_labelled": 1}
    report = post(env.client, "/v1/analyses/pairwise", {"study_id": study["id"], "judge_run_id": biased})["result"]
    assert report["judge"]["evidence"] == "simulated judge"
    position = report["judge"]["position"]
    assert (position["complete_pairs"], position["swap_consistency"], position["first_position_share"]) == (6, 0.0, 1.0)
    assert report["judge"]["agreement_with_reference"]["n"] == 0  # nothing is consistent, and there are no labels

    fair = pair_run(env, one, two, criterion, "tie")
    report = post(env.client, "/v1/analyses/pairwise", {"study_id": study["id"], "judge_run_id": fair})["result"]
    position = report["judge"]["position"]
    assert (position["swap_consistency"], position["tie_rate"]) == (1.0, 1.0)
    # The money for both orders went through the same ledger, and nothing is left reserved.
    for spent, reserved, events in env.sql(
            "SELECT j.spent_micro, j.reserved_micro, (SELECT sum(e.d_spent) FROM judge_budget_event e "
            "WHERE e.judge_run_id = j.id) FROM judge_run j WHERE j.pair_experiment_id = :b", b=two):
        assert spent > 0 and spent == events and reserved == 0

    # A pairwise run is not a scoring run.
    assert code(env.client, "/v1/calibration-studies", {"name": "wrong kind", "judge_run_id": fair,
                                                        "held_out_percent": 0}) == (409, "pairwise_run_has_no_scores")
    assert code(env.client, "/v1/analyses/judge-consistency",
                {"first_run_id": biased, "second_run_id": fair}) == (409, "pairwise_run_has_no_scores")
    body = {"experiment_id": one, "pair_experiment_id": one, "rubric_id": criterion,
            "profile": {"adapter": "mock-judge", "default": "tie", "cases": {}}, "cap_micro_usd": 100_000}
    assert code(env.client, "/v1/judge-runs", body) == (409, "pair_runs_not_comparable")
    assert code(env.client, "/v1/judge-runs", body | {"pair_experiment_id": two, "perturbation": "verbose"}) == (
        422, "perturbation_not_supported_for_pairs")
    single = body | {"pair_experiment_id": None, "profile": {"adapter": "mock-judge", "default": "first", "cases": {}}}
    assert code(env.client, "/v1/judge-runs", single) == (422, "judge_behaviour_does_not_fit_this_run")


def test_a_study_needs_two_finished_comparable_runs(env, people):
    one = qa_run(env)
    queued = env.create(env.body({"default": CORRECT}, metrics=["exact-match"]))["id"]
    criterion = rubric(env, "t08-guard")
    body = {"name": "guards", "experiment_a": one, "experiment_b": one, "rubric_ids": [criterion]}
    assert code(env.client, "/v1/pair-studies", body) == (409, "pair_runs_not_comparable")
    assert code(env.client, "/v1/pair-studies", body | {"experiment_b": queued}) == (409, "experiment_not_finished")
    other = qa_run(env)
    assert code(env.client, "/v1/pair-studies",
                body | {"experiment_b": other, "rubric_ids": [criterion, criterion]}) == (422, "duplicate_criterion")
    assert code(people["alex"], "/v1/pair-studies", body | {"experiment_b": other}) == (403, "owner_required")


def test_reviewer_configuration_rejects_shared_names_and_tokens():
    url = "postgresql+psycopg://u:p@127.0.0.1/x"
    for extra in ((("alex", SAM),), (("sam", ALEX),), (("owner", SAM),), (("sam", "short"),)):
        with pytest.raises(ValueError):
            Settings(url, TOKEN, ALEX, "alex", extra)
