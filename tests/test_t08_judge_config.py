# ruff: noqa: F811
"""T08 judge configuration freeze and held-out protection on PostgreSQL. All cases and labels are synthetic test input,
not human review, and the judge is the scripted mock. Nothing here says anything about judge accuracy.
"""

import json
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import DBAPIError

from evalops import judge, judge_config
from evalops.api import create_app
from evalops.database import Settings
from evalops.datasets import digest
from evalops.experiments import DomainError
from evalops.workspace_models import RubricVersion
from tests.t02_helpers import TOKEN

pytestmark = pytest.mark.postgres
ALEX = "t08-config-reviewer-local-test-token-0000"
MOCK = {"adapter": "mock-judge", "default": "high", "cases": {}}


@pytest.fixture(scope="module")
def reviewer(env):
    return TestClient(create_app(Settings(env.url, TOKEN, ALEX, "alex")), headers={"Authorization": f"Bearer {ALEX}"})


def post(client, path, body, status=201):
    response = client.post(path, json=body)
    assert response.status_code == status, f"{path}: {response.status_code} {response.text}"
    return response.json()


def code(client, path, body):
    response = client.post(path, json=body)
    return response.status_code, response.json().get("error", {}).get("code")


def name() -> str:
    return f"cfg-{uuid4().hex[:10]}"


def dataset(env, tag=None) -> str:
    """A frozen synthetic dataset. Cases with the same tag have the same inputs, so exposure carries over."""
    tag = tag or uuid4().hex[:10]
    cases = [{"id": f"q{n}", "task_type": "qa", "input": f"Synthetic question {n} of {tag}?",
              "expected": {"answers": [f"answer {n}"]}, "split": "test", "source_family": f"family-{n}-{tag}",
              "metadata": {"provenance": "synthetic test input"}} for n in range(3)]
    made = post(env.client, "/v1/datasets/imports", {"dataset_key": f"ds-{uuid4().hex[:10]}", "title": "synthetic",
                                                     "format": "json", "content": json.dumps(cases), "mode": "commit"})
    version = made["version"]
    post(env.client, f"/v1/dataset-versions/{version['id']}/freeze", {"expected_checksum": version["checksum"]}, 200)
    return version["id"]


def finished(env, version_id) -> str:
    created = env.create(env.body({"default": [{"kind": "correct"}]}, metrics=["exact-match"], version_id=version_id))
    env.run(created["id"])
    return created["id"]


def rubric(env, key=None, criteria="States the fact.") -> str:
    return post(env.client, "/v1/rubrics", {"rubric_key": key or name(), "criteria": criteria, "scale_min": 1,
                                            "scale_max": 5, "pass_score": 4})["id"]


def draft(env, rubric_id, key=None, **extra) -> dict:
    return post(env.client, "/v1/judge-configs", {"config_key": key or name(), "rubric_id": rubric_id,
                                                  "profile": MOCK, **extra})


def freeze(env, config) -> dict:
    return post(env.client, f"/v1/judge-configs/{config['id']}/freeze", {"expected_checksum": config["checksum"]}, 200)


def drain(env) -> None:
    while judge.run_once(env.sessions):
        pass


def judged(env, experiment, **body) -> str:
    run = post(env.client, "/v1/judge-runs", {"experiment_id": experiment, "cap_micro_usd": 100_000, **body}, 202)
    drain(env)
    return run["id"]


def study(env, run_id, **extra) -> dict:
    return post(env.client, "/v1/calibration-studies", {"name": "synthetic study", "judge_run_id": run_id, **extra})


def label_all(client, study_id, score=4) -> None:
    for item in client.get(f"/v1/calibration-studies/{study_id}/assignment").json()["items"]:
        post(client, f"/v1/calibration-studies/{study_id}/labels",
             {"work_item_id": item["work_item_id"], "score": score})


def audit(env, action) -> list:
    return env.sql("SELECT actor, subject_id, detail FROM audit_event WHERE action = :a ORDER BY id", a=action)


def rubric_row(env, rubric_id):
    with env.sessions() as session:
        return session.get(RubricVersion, UUID(rubric_id))


# ---- snapshot and lifecycle ------------------------------------------------------------------------------------------
def test_the_snapshot_is_deterministic_and_every_input_changes_the_checksum(env, monkeypatch):
    criterion = rubric(env, "t08-hash")
    base = {"mode": "single", "profile": MOCK, "perturbation": "none", "split_seed": 7, "held_out_percent": 30}

    def checksum(row=None, **changed):
        return digest(judge_config.snapshot(row or rubric_row(env, criterion), **(base | changed)))

    first = checksum()
    assert checksum(profile=dict(reversed(list(MOCK.items())))) == first
    assert draft(env, criterion, split_seed=7)["checksum"] == draft(env, criterion, split_seed=7)["checksum"] == first
    changed = [checksum(split_seed=8), checksum(held_out_percent=40), checksum(perturbation="verbose"),
               checksum(profile=MOCK | {"default": "low"}), checksum(mode="pairwise", profile={"adapter": "mock-judge"}),
               checksum(row=rubric_row(env, rubric(env, "t08-hash", "States the fact and the source.")))]
    for attribute, value in (("SYSTEM_PROMPT", "Another prompt."), ("MAX_OUTPUT_TOKENS", 301), ("TIMEOUT_MS", 1)):
        with monkeypatch.context() as patch:
            patch.setattr(judge, attribute, value)
            changed.append(checksum())
    with monkeypatch.context() as patch:  # a changed request layout, with the same prompt
        patch.setattr(judge, "_document", lambda *_: "another layout")
        changed.append(checksum())
    with monkeypatch.context() as patch:
        patch.setattr(judge_config, "SCORING_VERSION", "judge-scoring-v2")
        changed.append(checksum())
    assert first not in changed and len(set(changed)) == len(changed)


def test_a_live_profile_is_stored_as_references_only(env, monkeypatch):
    secret = "synthetic" + uuid4().hex
    monkeypatch.setenv("EVALOPS_LLM_KEY_OPENROUTER", secret)
    profile = {"adapter": "llm-gateway", "model": "vendor/model-alias", "credential_alias": "OPENROUTER",
               "temperature": 0.0, "seed": 3,
               "pricing": {"version": "op-2026-01", "source": "https://example.test/prices", "verified_on": "2026-01-01",
                           "input_usd_per_million_tokens": "1",
                           "output_usd_per_million_tokens": "2"}}
    content = draft(env, rubric(env), profile=profile)["content"]
    assert secret not in json.dumps(content)
    assert content["provider"] == "openrouter" and content["profile"]["credential_alias"] == "OPENROUTER"
    assert content["model_identity"] == {"requested": "vendor/model-alias",
                                         "provider_may_change_weights_behind_this_name": True}
    assert content["routing"]["allow_fallbacks"] is False
    assert content["parameters"]["response_format_sent"] == "json_object"
    # A field that could carry a secret is not part of the contract.
    assert code(env.client, "/v1/judge-configs", {"config_key": name(), "rubric_id": rubric(env),
                                                  "profile": profile | {"api_key": secret}}) == (422, "invalid_judge_profile")


def test_draft_frozen_superseded_and_no_mutation_after_freeze(env, reviewer):
    criterion, key = rubric(env), name()
    first = draft(env, criterion, key)
    assert (first["state"], first["version"], first["frozen_at"], first["problem"]) == ("DRAFT", 1, None, None)
    revised = post(env.client, f"/v1/judge-configs/{first['id']}/revise",
                   {"rubric_id": criterion, "profile": MOCK | {"default": "low"}}, 200)
    assert revised["checksum"] != first["checksum"]
    # The checksum that was reviewed is the one that gets frozen.
    assert code(env.client, f"/v1/judge-configs/{first['id']}/freeze",
                {"expected_checksum": first["checksum"]}) == (409, "judge_config_checksum_mismatch")
    frozen = freeze(env, revised)
    assert frozen["state"] == "FROZEN" and frozen["frozen_by"] == "owner" and frozen["frozen_at"]
    assert freeze(env, revised)["frozen_at"] == frozen["frozen_at"]  # a retry changes nothing
    assert [row for row in audit(env, "freeze_judge_config") if row[1] == first["id"]].__len__() == 1
    assert code(env.client, f"/v1/judge-configs/{first['id']}/revise",
                {"rubric_id": criterion, "profile": MOCK}) == (409, "judge_config_is_immutable")
    for statement in ("UPDATE judge_config SET content = '{}'::jsonb WHERE id = :i",
                      "UPDATE judge_config SET checksum = repeat('a', 64) WHERE id = :i",
                      "UPDATE judge_config SET state = 'DRAFT', frozen_at = NULL, frozen_by = NULL WHERE id = :i",
                      "UPDATE judge_config SET frozen_at = now() - interval '1 day' WHERE id = :i",
                      "DELETE FROM judge_config WHERE id = :i"):
        with pytest.raises(DBAPIError):
            env.sql(statement, i=first["id"])
    with pytest.raises(DBAPIError):
        env.sql("TRUNCATE judge_config CASCADE")

    second = draft(env, criterion, key)
    assert (second["version"], second["state"]) == (2, "DRAFT")
    # Drafting does not retire anything; freezing the new version does.
    assert env.client.get(f"/v1/judge-configs/{first['id']}").json()["state"] == "FROZEN"
    freeze(env, second)
    old = env.client.get(f"/v1/judge-configs/{first['id']}").json()
    assert old["state"] == "SUPERSEDED" and old["superseded_by_id"] == second["id"] and old["superseded_at"]
    assert old["content"] == revised["content"] and old["checksum"] == revised["checksum"]
    assert code(env.client, f"/v1/judge-configs/{first['id']}/freeze",
                {"expected_checksum": revised["checksum"]}) == (409, "judge_config_superseded")
    assert {c["id"] for c in env.client.get("/v1/judge-configs?limit=100").json()["configs"]} >= {first["id"], second["id"]}
    # The reviewer can neither read nor change configurations.
    assert reviewer.get("/v1/judge-configs").status_code == 403
    assert reviewer.get(f"/v1/judge-configs/{first['id']}").status_code == 403
    assert code(reviewer, f"/v1/judge-configs/{second['id']}/freeze",
                {"expected_checksum": second["checksum"]})[0] == 403


def test_an_older_draft_cannot_replace_a_newer_frozen_version(env):
    criterion, key = rubric(env), name()
    older, newer = draft(env, criterion, key), draft(env, criterion, key)
    freeze(env, newer)
    assert code(env.client, f"/v1/judge-configs/{older['id']}/freeze",
                {"expected_checksum": older["checksum"]}) == (409, "a_newer_version_is_already_frozen")


# ---- runs ------------------------------------------------------------------------------------------------------------
def test_a_run_references_exactly_the_frozen_snapshot(env):
    criterion, experiment = rubric(env), finished(env, dataset(env))
    config = draft(env, criterion, profile=MOCK | {"default": "low"}, split_seed=11, held_out_percent=50)
    body = {"experiment_id": experiment, "judge_config_id": config["id"], "cap_micro_usd": 100_000}
    assert code(env.client, "/v1/judge-runs", body) == (409, "judge_config_not_frozen")  # evaluation before freeze
    assert code(env.client, "/v1/judge-runs/estimate", body) == (409, "judge_config_not_frozen")
    freeze(env, config)
    for extra in ({"rubric_id": criterion}, {"profile": MOCK}, {"perturbation": "verbose"}):
        assert code(env.client, "/v1/judge-runs", body | extra) == (
            422, "judge_config_decides_profile_rubric_and_perturbation")
    assert code(env.client, "/v1/judge-runs", body | {"pair_experiment_id": finished(env, dataset(env))})[0] == 409
    assert post(env.client, "/v1/judge-runs/estimate", body, 200)["judgeable"] == 3

    run_id = judged(env, experiment, judge_config_id=config["id"])
    view = next(r for r in env.client.get(f"/v1/experiments/{experiment}/judge-runs").json()["runs"] if r["id"] == run_id)
    assert view["exploratory"] is False and view["state"] == "COMPLETED"
    assert (view["judge_config_id"], view["config_checksum"]) == (config["id"], config["checksum"])
    assert {r["score"] for r in view["results"]} == {1}  # "low", as frozen
    for statement in ("UPDATE judge_run SET profile = '{}'::jsonb WHERE id = :r",
                      "UPDATE judge_run SET judge_config_id = NULL, config_checksum = NULL WHERE id = :r",
                      "UPDATE judge_run SET checksum = repeat('b', 64) WHERE id = :r",
                      "UPDATE judge_attempt SET score = 5 WHERE judge_run_id = :r",
                      "DELETE FROM judge_attempt WHERE judge_run_id = :r"):
        with pytest.raises(DBAPIError):
            env.sql(statement, r=run_id)
    # The database refuses a run that claims a configuration it does not match.
    with pytest.raises(DBAPIError, match="must match a frozen judge configuration"):
        env.sql("INSERT INTO judge_run (id, experiment_id, rubric_id, profile, checksum, state, fence, cancel_requested, "
                "perturbation, cap_micro, reserved_micro, spent_micro, held_micro, overrun_micro, created_by, "
                "judge_config_id, config_checksum) SELECT gen_random_uuid(), experiment_id, rubric_id, "
                "'{\"adapter\": \"mock-judge\"}'::jsonb, checksum, 'QUEUED', 0, false, perturbation, cap_micro, 0, 0, 0, 0, "
                "created_by, judge_config_id, config_checksum FROM judge_run WHERE id = :r", r=run_id)

    # The split comes from the frozen configuration. It cannot be re-chosen after the answers are visible.
    for extra in ({"seed": 12}, {"held_out_percent": 0}):
        assert code(env.client, "/v1/calibration-studies",
                    {"name": "shopping", "judge_run_id": run_id} | extra) == (409, "split_differs_from_frozen_config")
    made = study(env, run_id)
    assert (made["seed"], made["held_out_percent"]) == (11, 50) and made["judge_config"]["id"] == config["id"]


def test_tampering_and_code_drift_stop_evaluation_before_anything_is_sent(env, monkeypatch):
    criterion, experiment = rubric(env), finished(env, dataset(env))
    config = freeze(env, draft(env, criterion))
    body = {"experiment_id": experiment, "judge_config_id": config["id"], "cap_micro_usd": 100_000}
    queued = post(env.client, "/v1/judge-runs", body, 202)["id"]
    with monkeypatch.context() as patch:  # the code changes while the run waits for the worker
        patch.setattr(judge, "SYSTEM_PROMPT", "A prompt nobody froze.")
        assert code(env.client, "/v1/judge-runs", body) == (409, "judge_config_drift")
        assert env.client.get(f"/v1/judge-configs/{config['id']}").json()["problem"] == "judge_config_drift"
        drain(env)
    assert env.sql("SELECT state, terminal_reason, (SELECT count(*) FROM judge_attempt WHERE judge_run_id = :r), "
                   "spent_micro FROM judge_run WHERE id = :r", r=queued)[0] == ("FAILED", "judge_config_drift", 0, 0)

    # Someone with database rights bypasses the guard: the checksum still gives it away.
    env.sql("ALTER TABLE judge_config DISABLE TRIGGER judge_config_guard_rows")
    try:
        env.sql("UPDATE judge_config SET content = jsonb_set(content, '{prompts,system}', '\"edited\"') WHERE id = :i",
                i=config["id"])
    finally:
        env.sql("ALTER TABLE judge_config ENABLE TRIGGER judge_config_guard_rows")
    assert code(env.client, "/v1/judge-runs", body) == (409, "judge_config_checksum_mismatch")


# ---- concurrency and failure -----------------------------------------------------------------------------------------
def test_concurrent_freezes_leave_one_frozen_version(env):
    criterion, key = rubric(env), name()
    same = draft(env, criterion, key)

    def attempt(config):
        with env.sessions() as session:
            try:
                with session.begin():
                    judge_config.freeze(session, UUID(config["id"]), expected_checksum=config["checksum"], actor="owner")
                return "ok"
            except DomainError as error:
                return error.code

    with ThreadPoolExecutor(8) as pool:
        assert list(pool.map(attempt, [same] * 8)) == ["ok"] * 8
    assert len([row for row in audit(env, "freeze_judge_config") if row[1] == same["id"]]) == 1

    with ThreadPoolExecutor(8) as pool:
        made = list(pool.map(lambda _: draft(env, criterion, key), range(8)))
    assert sorted(c["version"] for c in made) == list(range(2, 10))
    with ThreadPoolExecutor(8) as pool:
        outcomes = list(pool.map(attempt, made))
    assert set(outcomes) <= {"ok", "a_newer_version_is_already_frozen"}
    assert env.sql("SELECT version FROM judge_config WHERE config_key = :k AND state = 'FROZEN'", k=key) == [(9,)]


def test_a_failed_freeze_transaction_changes_nothing(env):
    criterion, key = rubric(env), name()
    current = freeze(env, draft(env, criterion, key))
    following = draft(env, criterion, key)
    env.sql("CREATE FUNCTION boom() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "
            "IF NEW.action = 'freeze_judge_config' THEN RAISE EXCEPTION 'injected failure'; END IF; RETURN NEW; END $$")
    env.sql("CREATE TRIGGER boom BEFORE INSERT ON audit_event FOR EACH ROW EXECUTE FUNCTION boom()")
    try:
        with pytest.raises(DBAPIError, match="injected failure"), env.sessions() as session, session.begin():
            judge_config.freeze(session, UUID(following["id"]), expected_checksum=following["checksum"], actor="owner")
    finally:
        env.sql("DROP TRIGGER boom ON audit_event")
        env.sql("DROP FUNCTION boom()")
    states = env.sql("SELECT version, state, superseded_by_id FROM judge_config WHERE config_key = :k ORDER BY version",
                     k=key)
    assert states == [(1, "FROZEN", None), (2, "DRAFT", None)]
    assert not [row for row in audit(env, "supersede_judge_config") if row[1] == current["id"]]
    assert freeze(env, following)["state"] == "FROZEN"


# ---- held-out protection ---------------------------------------------------------------------------------------------
def test_held_out_labels_open_only_for_a_config_frozen_before_anyone_saw_them(env, reviewer):
    criterion, version = rubric(env), dataset(env)
    experiment = finished(env, version)

    exploratory = judged(env, experiment, rubric_id=criterion, profile=MOCK)
    loose = study(env, exploratory, held_out_percent=100)
    report = {"study_id": loose["id"], "split": "held_out"}
    assert code(env.client, "/v1/analyses/calibration", report) == (409, "held_out_requires_frozen_judge_config")
    assert code(env.client, "/v1/analyses/calibration", report | {"split": "all"}) == (
        409, "held_out_requires_frozen_judge_config")
    assert audit(env, "held_out_refused")[-1][1:] == (loose["id"], {"reason": "held_out_requires_frozen_judge_config"})
    assert post(env.client, "/v1/analyses/calibration",  # no held-out item is revealed by an empty split
                report | {"split": "calibration"})["result"]["items"] == 0

    first = freeze(env, draft(env, criterion, held_out_percent=100))
    second = freeze(env, draft(env, criterion, profile=MOCK | {"default": "low"}, held_out_percent=100))
    studies = {c["id"]: study(env, judged(env, experiment, judge_config_id=c["id"]))["id"] for c in (first, second)}
    label_all(reviewer, studies[first["id"]])

    made = post(env.client, "/v1/analyses/calibration", {"study_id": studies[first["id"]], "split": "held_out"})
    guard = made["result"]["held_out_guard"]
    assert guard["judge_config"]["checksum"] == first["checksum"] and guard["held_out_items"] == 3
    assert guard["other_configs_evaluated_on_these_cases"] == 0
    assert len(made["result"]["label_events"]) == 3

    # Only the owner reads held-out labels, even after the reviewer has finished labelling. Every access is recorded.
    denied = reviewer.get(f"/v1/analyses/{made['id']}")
    assert (denied.status_code, denied.json()["error"]["code"]) == (403, "held_out_owner_only")
    assert code(reviewer, f"/v1/analyses/{made['id']}/replay", {}) == (403, "held_out_owner_only")
    assert made["id"] not in {r["id"] for r in reviewer.get("/v1/analyses?limit=100").json()["reports"]}
    assert env.client.get(f"/v1/analyses/{made['id']}").status_code == 200
    assert post(env.client, f"/v1/analyses/{made['id']}/replay", {}, 200)["identical"] is True
    assert env.client.get(f"/v1/analyses/{made['id']}/export").status_code == 200
    assert [row[2]["how"] for row in audit(env, "held_out_access") if row[1] == made["id"]] == [
        "create", "read", "replay", "export"]
    assert [row[0] for row in audit(env, "held_out_denied") if row[1] == made["id"]] == ["alex", "alex"]

    # A second config that was already frozen may still be evaluated, and the report says it is not the first.
    label_all(reviewer, studies[second["id"]])
    other = post(env.client, "/v1/analyses/calibration", {"study_id": studies[second["id"]], "split": "held_out"})
    assert other["result"]["held_out_guard"]["other_configs_evaluated_on_these_cases"] == 1

    # A config frozen after the labels were shown could have been tuned on them. It is refused, also through a new
    # dataset version that holds the same inputs, a new experiment and a new study.
    late = freeze(env, draft(env, criterion, profile=MOCK | {"cases": {"q0": "low"}}, held_out_percent=100))
    copy = dataset(env, tag=env.sql("SELECT split_part(manifest->'cases'->0->>'source_family', '-', 3) "
                                    "FROM dataset_version WHERE id = :v", v=version)[0][0])
    for target in (experiment, finished(env, copy)):
        retry = study(env, judged(env, target, judge_config_id=late["id"]))
        label_all(env.client, retry["id"])
        assert code(env.client, "/v1/analyses/calibration", {"study_id": retry["id"], "split": "held_out"}) == (
            409, "held_out_labels_seen_before_freeze")
    # Unrelated cases are still available to it.
    fresh = study(env, judged(env, finished(env, dataset(env)), judge_config_id=late["id"]))
    label_all(env.client, fresh["id"])
    assert post(env.client, "/v1/analyses/calibration", {"study_id": fresh["id"], "split": "held_out"})["result"][
        "held_out_guard"]["other_configs_evaluated_on_these_cases"] == 0

    # History stays reproducible after a newer version supersedes the config.
    freeze(env, draft(env, criterion, first["key"], held_out_percent=100))
    assert env.client.get(f"/v1/judge-configs/{first['id']}").json()["state"] == "SUPERSEDED"
    again = post(env.client, f"/v1/analyses/{made['id']}/replay", {}, 200)
    assert again["identical"] is True and again["recorded_digest"] == made["digest"]


def test_labels_shown_as_calibration_data_cannot_become_held_out_later(env):
    criterion, experiment = rubric(env), finished(env, dataset(env))
    exploratory = judged(env, experiment, rubric_id=criterion, profile=MOCK)
    tuning = study(env, exploratory, held_out_percent=0)
    label_all(env.client, tuning["id"])
    shown = post(env.client, "/v1/analyses/calibration", {"study_id": tuning["id"], "split": "calibration"})["result"]
    assert shown["held_out_guard"] == {"version": "held-out-v1", "judge_config": None, "held_out_items": 0}

    config = freeze(env, draft(env, criterion, held_out_percent=100))  # tuned after looking
    later = study(env, judged(env, experiment, judge_config_id=config["id"]))
    label_all(env.client, later["id"])
    assert code(env.client, "/v1/analyses/calibration", {"study_id": later["id"], "split": "held_out"}) == (
        409, "held_out_labels_seen_before_freeze")


def test_a_prompt_change_needs_a_new_version_and_history_still_replays(env, monkeypatch):
    criterion, key, experiment = rubric(env), name(), finished(env, dataset(env))
    old = freeze(env, draft(env, criterion, key, held_out_percent=100))
    made = study(env, judged(env, experiment, judge_config_id=old["id"]))
    label_all(env.client, made["id"])
    report = post(env.client, "/v1/analyses/calibration", {"study_id": made["id"], "split": "held_out"})
    monkeypatch.setattr(judge, "SYSTEM_PROMPT", "A revised prompt.")
    assert post(env.client, f"/v1/analyses/{report['id']}/replay", {}, 200)["identical"] is True
    new = draft(env, criterion, key, held_out_percent=100)
    assert new["version"] == 2 and new["checksum"] != old["checksum"]
    assert new["content"]["prompts"]["system"] == "A revised prompt." != old["content"]["prompts"]["system"]
    freeze(env, new)
    assert env.client.get(f"/v1/judge-configs/{old['id']}").json()["content"] == old["content"]


def test_erased_cases_do_not_all_count_as_the_same_case():
    def case(family, erased):
        return {"id": family, "input": "[erased]", "source_family": family, "metadata": {"erased": erased}}

    one, two = (judge_config.case_identity("ds", case(family, True)) for family in ("a", "b"))
    assert one and not one & two
    assert judge_config.case_identity("ds", case("a", False)) & judge_config.case_identity("other", case("b", False))


def test_a_pairwise_report_says_whether_the_judge_was_frozen_before_the_labels(env):
    criterion, version = rubric(env), dataset(env)
    one, two = finished(env, version), finished(env, version)
    before = freeze(env, draft(env, criterion, mode="pairwise", profile={"adapter": "mock-judge"}))
    assert before["content"]["split"] is None and before["content"]["profile"]["default"] == "longer"
    assert before["content"]["presentation"]["orders_per_case"] == 2
    pair = post(env.client, "/v1/pair-studies", {"name": "frozen pairs", "experiment_a": one, "experiment_b": two,
                                                 "rubric_ids": [criterion]})
    case = env.client.get(f"/v1/pair-studies/{pair['id']}/assignment").json()["items"][0]["case_id"]
    post(env.client, f"/v1/pair-studies/{pair['id']}/labels", {"case_id": case, "preference": "cannot_judge",
                                                              "comment": "synthetic reason"})
    after = freeze(env, draft(env, criterion, mode="pairwise", profile={"adapter": "mock-judge", "default": "tie"}))

    for config, expected in ((before, True), (after, False)):
        run = judged(env, one, judge_config_id=config["id"], pair_experiment_id=two)
        result = post(env.client, "/v1/analyses/pairwise", {"study_id": pair["id"], "judge_run_id": run})["result"]
        assert result["judge"]["config"] == {"id": config["id"], "checksum": config["checksum"],
                                             "frozen_before_first_label": expected}
    single = {"experiment_id": one, "judge_config_id": before["id"], "cap_micro_usd": 100_000}
    assert code(env.client, "/v1/judge-runs", single) == (409, "judge_config_mode_mismatch")
