"""T10 erasure and retention across every copy the application makes. Disposable database, synthetic text only."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import DBAPIError

from evalops import judge
from evalops.api import create_app
from evalops.database import Settings
from tests.t02_helpers import TOKEN

pytestmark = pytest.mark.postgres
SECRET_INPUT = "Where is the cobalt ledger kept?"
SECRET_ANSWER = "Shelf ninety one"
REVIEWER_TOKEN = "r" * 40


@pytest.fixture(scope="module")
def reviewer(env):
    with TestClient(create_app(Settings(env.url, TOKEN, REVIEWER_TOKEN, "alex")),
                    headers={"Authorization": f"Bearer {REVIEWER_TOKEN}"}) as client:
        yield client


def post(client, path, body, status=201, **kw):
    response = client.post(path, json=body, **kw)
    assert response.status_code == status, response.text
    return response.json()


def code(client, path, body, **kw):
    response = client.post(path, json=body, **kw)
    return response.status_code, response.json().get("error", {}).get("code")


def promoted(env):
    policy = post(env.client, "/v1/feedback/policies", {"name": f"p-{uuid4().hex[:8]}", "purpose": "Synthetic erasure test.",
                                                        "sample_percent": 100, "retention_days": 30, "daily_limit": 50})
    item = post(env.client, "/v1/feedback/items", {
        "policy_id": policy["id"], "source_ref": uuid4().hex, "consent_ref": "consent-1", "rights_confirmed": True,
        "input": SECRET_INPUT, "output": SECRET_ANSWER})["id"]
    post(env.client, f"/v1/feedback/items/{item}/decision",
         {"decision": "APPROVE", "expected_answer": SECRET_ANSWER, "reason": "checked cobalt"}, 200)
    draft = post(env.client, "/v1/feedback/proposals", {"item_ids": [item], "dataset_key": f"fb-{uuid4().hex[:8]}",
                                                        "title": "Synthetic", "confirm": "create-draft"})
    return item, draft


def used_everywhere(env, draft):
    """A frozen copy that was run, judged, reviewed, labelled and analysed."""
    post(env.client, f"/v1/dataset-versions/{draft['version_id']}/freeze", {"expected_checksum": draft["checksum"]}, 200)
    experiment = env.create(env.body({"default": [{"kind": "correct"}]}, metrics=["exact-match"],
                                     version_id=draft["version_id"]))["id"]
    env.run(experiment)
    work_item = str(env.sql("SELECT id FROM work_item WHERE experiment_id = :e", e=experiment)[0][0])
    rubric = post(env.client, "/v1/rubrics", {"rubric_key": f"r-{uuid4().hex[:8]}", "criteria": "text", "scale_min": 1,
                                              "scale_max": 5, "pass_score": 4})["id"]
    run = post(env.client, "/v1/judge-runs", {"experiment_id": experiment, "rubric_id": rubric,
                                              "profile": {"adapter": "mock-judge"}, "cap_micro_usd": 100_000}, 202)["id"]
    while judge.run_once(env.sessions):
        pass
    env.sql("UPDATE judge_attempt SET rationale = :t WHERE judge_run_id = :r", t=SECRET_INPUT, r=run)
    post(env.client, "/v1/reviews", {"experiment_id": experiment, "work_item_id": work_item, "rubric_id": rubric,
                                     "verdict": "PASS", "score": 5, "rationale": SECRET_ANSWER,
                                     "expected_predecessor_id": None})
    study = post(env.client, "/v1/calibration-studies", {"name": "erasure study", "judge_run_id": run,
                                                                 "held_out_percent": 0})["id"]  # erasure, not held-out access, is under test
    post(env.client, f"/v1/calibration-studies/{study}/labels",
         {"work_item_id": work_item, "score": 4, "comment": SECRET_ANSWER})
    report = post(env.client, "/v1/analyses/calibration", {"study_id": study, "split": "all"})["id"]
    second = env.create(env.body({"default": [{"kind": "correct"}]}, metrics=["exact-match"],
                                 version_id=draft["version_id"]))["id"]
    env.run(second)
    pair = post(env.client, "/v1/pair-studies", {"name": "erasure pairs", "experiment_a": experiment,
                                                 "experiment_b": second, "rubric_ids": [rubric]})["id"]
    case_id = env.client.get(f"/v1/pair-studies/{pair}/assignment").json()["items"][0]["case_id"]
    post(env.client, f"/v1/pair-studies/{pair}/labels",
         {"case_id": case_id, "preference": "cannot_judge", "comment": SECRET_ANSWER})
    return experiment, work_item, report


def leftovers(env):
    """Every text column of every table that still holds one of the synthetic strings."""
    columns = env.sql("SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = 'public' "
                      "AND data_type IN ('text', 'jsonb', 'character varying', 'json')")
    found = set()
    for table, column in columns:
        hit = env.sql(f'SELECT count(*) FROM "{table}" WHERE "{column}"::text LIKE :a OR "{column}"::text LIKE :b '
                      f'OR "{column}"::text LIKE :c', a="%cobalt%", b=f"%{SECRET_ANSWER}%", c="%shelf ninety one%")
        if hit[0][0]:
            found.add(f"{table}.{column}")
    return found


def expire(env, item):
    env.sql("ALTER TABLE feedback_item DISABLE TRIGGER feedback_item_guard_rows")
    env.sql("UPDATE feedback_item SET expires_at = :t WHERE id = :i", t=datetime(2020, 1, 1, tzinfo=UTC), i=item)
    env.sql("ALTER TABLE feedback_item ENABLE TRIGGER feedback_item_guard_rows")


def test_a_deletion_request_reaches_every_copy_and_excludes_the_version(env, reviewer):
    item, draft = promoted(env)
    experiment, work_item, report = used_everywhere(env, draft)
    assert {"dataset_version.manifest", "attempt.output", "judge_attempt.rationale", "review_event.rationale",
            "calibration_label.comment", "pair_label.comment", "analysis_report.result", "feedback_item.input"} <= leftovers(env)
    path = f"/v1/feedback/items/{item}/erasure"
    preview = env.client.get(path).json()
    assert (preview["dataset_versions"], preview["experiments"], preview["work_items"]) == (1, 2, 2)
    assert preview["blocked_by_active_run"] is False and "downloaded exports" in preview["out_of_reach"]
    body = {"reason": "the person asked for deletion", "confirm": "erase-content"}
    assert code(reviewer, path, body) == (403, "owner_required")
    assert code(env.client, path, body | {"confirm": "yes"}) == (422, "confirmation_required")

    done = post(env.client, path, body)
    assert done["dataset_versions"] == 1
    assert leftovers(env) == set()
    assert code(env.client, path, body) == (409, "already_erased")
    record = env.sql("SELECT source, actor, reason FROM content_erasure WHERE feedback_item_id = :i", i=item)[0]
    assert tuple(record) == ("request", "owner", "the person asked for deletion")

    view = env.client.get(f"/v1/dataset-versions/{draft['version_id']}").json()
    assert view["erased"] and view["integrity_verified"] is False and view["checksum"] == draft["checksum"]
    refused = (409, "dataset_content_erased")
    assert code(env.client, "/v1/experiments", env.body({"default": [{"kind": "correct"}]}, metrics=["exact-match"],
                version_id=draft["version_id"]), headers={"Idempotency-Key": uuid4().hex}) == refused
    assert code(env.client, "/v1/analyses/stability", {"experiment_id": experiment, "metric": "exact-match"}) == refused
    assert env.client.get(f"/v1/experiments/{experiment}/work-items/{work_item}").json()["error"]["code"] == refused[1]
    assert env.client.get(f"/v1/analyses/{report}").status_code == 200  # the stored report stays, without comments


def test_a_redaction_is_the_only_change_the_guards_let_through(env):
    item, draft = promoted(env)
    experiment, _, _ = used_everywhere(env, draft)
    for statement in ("UPDATE attempt SET output = 'x' WHERE experiment_id = :e",
                      "UPDATE review_event SET rationale = 'x' WHERE experiment_id = :e"):
        with pytest.raises(DBAPIError):
            env.sql(statement, e=experiment)
    with pytest.raises(DBAPIError):  # a setting alone authorizes nothing: it must name a record of this transaction
        with env.engine.begin() as connection:
            connection.exec_driver_sql("SELECT set_config('evalops.erasure', '00000000-0000-0000-0000-000000000000', true)")
            connection.exec_driver_sql("UPDATE dataset_version SET manifest = manifest || '{\"x\": 1}'::jsonb")
    post(env.client, f"/v1/feedback/items/{item}/erasure", {"reason": "cleanup of this test", "confirm": "erase-content"})
    with pytest.raises(DBAPIError):  # an old record does not open a later transaction
        with env.engine.begin() as connection:
            connection.exec_driver_sql("SELECT set_config('evalops.erasure', (SELECT id::text FROM content_erasure "
                                       "LIMIT 1), true)")
            connection.exec_driver_sql("UPDATE attempt SET output = 'x'")
    for statement in ("DELETE FROM content_erasure", "UPDATE content_erasure SET reason = 'x'"):
        with pytest.raises(DBAPIError):
            env.sql(statement)


def test_an_active_run_blocks_erasure_so_content_cannot_be_written_back(env):
    item, draft = promoted(env)
    post(env.client, f"/v1/dataset-versions/{draft['version_id']}/freeze", {"expected_checksum": draft["checksum"]}, 200)
    queued = env.create(env.body({"default": [{"kind": "correct"}]}, metrics=["exact-match"],
                                 version_id=draft["version_id"]))["id"]
    path = f"/v1/feedback/items/{item}/erasure"
    assert env.client.get(path).json()["blocked_by_active_run"] is True
    body = {"reason": "requested while queued", "confirm": "erase-content"}
    assert code(env.client, path, body) == (409, "erasure_blocked_by_active_run")
    expire(env, item)
    env.worker().purge_feedback()  # the source goes at once, the copy waits for the run to end
    assert env.sql("SELECT input FROM feedback_item WHERE id = :i", i=item)[0][0] is None
    assert env.sql("SELECT count(*) FROM content_erasure WHERE feedback_item_id = :i", i=item)[0][0] == 0
    env.run(queued)
    env.worker().purge_feedback()
    assert tuple(env.sql("SELECT source, actor FROM content_erasure WHERE feedback_item_id = :i", i=item)[0]) == (
        "expiry", "retention")


def test_expiry_reaches_new_copies_but_never_rewrites_one_made_before_the_rule(env):
    new_item, new_draft = promoted(env)
    old_item, old_draft = promoted(env)
    env.sql("UPDATE feedback_item SET copies_expire = false WHERE id = :i", i=old_item)  # as migrated rows are
    for item in (new_item, old_item):
        expire(env, item)
    env.client.get("/v1/feedback/items")  # reading enforces retention too
    case = lambda draft: env.client.get(f"/v1/dataset-versions/{draft['version_id']}").json()["manifest"]["cases"][0]  # noqa: E731
    assert case(new_draft)["input"] == "[erased]"
    assert case(old_draft)["input"] == SECRET_INPUT
    post(env.client, f"/v1/feedback/items/{old_item}/erasure",  # still reachable by an explicit request
         {"reason": "requested for an older copy", "confirm": "erase-content"})
    assert case(old_draft)["input"] == "[erased]"
