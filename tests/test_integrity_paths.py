"""A dataset version whose stored content no longer matches its checksum must be refused on every path that reads it,
and must never stop the worker. Corruption is simulated by disabling the immutability trigger in a disposable database."""

import threading
from pathlib import Path
from uuid import uuid4

import pytest

from evalops import judge

pytestmark = pytest.mark.postgres
CASES = (Path(__file__).parent / "fixtures/t02_cases.json").read_text()
CORRECT = {"default": [{"kind": "correct"}]}


def post(env, path, body, status=201, headers=None):
    response = env.client.post(path, json=body, headers=headers or {})
    assert response.status_code == status, response.text
    return response.json()


def dataset(env):
    version = post(env, "/v1/datasets/imports", {"dataset_key": f"integrity-{uuid4().hex[:8]}", "title": "Integrity",
                                                 "format": "json", "content": CASES, "mode": "commit"})["version"]
    post(env, f"/v1/dataset-versions/{version['id']}/freeze", {"expected_checksum": version["checksum"]}, 200)
    return version["id"]


def finished_run(env, version_id):
    experiment = env.create(env.body(CORRECT, metrics=["exact-match"], version_id=version_id))["id"]
    env.run(experiment)
    return experiment


def judge_request(env, experiment):
    rubric = post(env, "/v1/rubrics", {"rubric_key": f"r-{uuid4().hex[:8]}", "criteria": "text", "scale_min": 1,
                                       "scale_max": 5, "pass_score": 4})["id"]
    return {"experiment_id": experiment, "rubric_id": rubric, "profile": {"adapter": "mock-judge"},
            "cap_micro_usd": 100_000}


def corrupt(env, version_id):
    env.sql("ALTER TABLE dataset_version DISABLE TRIGGER dataset_version_guard_rows")
    env.sql("UPDATE dataset_version SET manifest = jsonb_set(manifest, '{cases,0,input}', '\"tampered\"') "
            "WHERE id = :i", i=version_id)
    env.sql("ALTER TABLE dataset_version ENABLE TRIGGER dataset_version_guard_rows")


def state(env, run_id):
    return tuple(env.sql("SELECT state, terminal_reason, lease_expires_at, reserved_micro, held_micro "
                         "FROM judge_run WHERE id = :r", r=run_id)[0])


def test_a_corrupted_dataset_fails_its_judge_run_and_the_worker_keeps_serving(env):
    bad_version, good_version = dataset(env), dataset(env)
    bad, good = finished_run(env, bad_version), finished_run(env, good_version)
    bad_judge = post(env, "/v1/judge-runs", judge_request(env, bad), 202)["id"]  # queued first, so claimed first
    good_judge = post(env, "/v1/judge-runs", judge_request(env, good), 202)["id"]
    corrupt(env, bad_version)

    stop = threading.Event()
    crashes = []

    def serve():
        try:
            env.worker().run_forever(stop, poll_seconds=0.05)
        except Exception as error:  # noqa: BLE001 - the test reports whatever escaped the loop
            crashes.append(error)

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        for _ in range(200):
            if crashes or state(env, good_judge)[0] == "COMPLETED":
                break
            stop.wait(0.05)
    finally:
        stop.set()
        thread.join(timeout=10)
    assert crashes == []
    assert state(env, bad_judge) == ("FAILED", "integrity_mismatch", None, 0, 0)
    assert state(env, good_judge)[0] == "COMPLETED"
    assert env.sql("SELECT count(*) FROM judge_attempt WHERE judge_run_id = :r", r=bad_judge)[0][0] == 0
    assert judge.run_once(env.sessions) is False  # terminal: neither retried nor lost


def test_every_path_that_reads_the_content_refuses_it(env):
    version_id = dataset(env)
    experiment = finished_run(env, version_id)
    request = judge_request(env, experiment)
    queued = env.create(env.body(CORRECT, metrics=["exact-match"], version_id=version_id))["id"]
    corrupt(env, version_id)

    def refused(path, body, headers=None):
        response = env.client.post(path, json=body, headers=headers or {})
        assert (response.status_code, response.json()["error"]["code"]) == (409, "integrity_mismatch"), (path, response.text)

    refused("/v1/experiments", env.body(CORRECT, metrics=["exact-match"], version_id=version_id),
            {"Idempotency-Key": uuid4().hex})
    refused("/v1/judge-runs", request)
    refused("/v1/judge-runs/estimate", request)
    refused("/v1/analyses/stability", {"experiment_id": experiment, "metric": "exact-match"})
    refused("/v1/analyses/pareto", {"experiment_ids": [experiment, queued], "quality_metric": "exact-match"})
    env.run(queued)
    job = env.sql("SELECT state, terminal_reason FROM job WHERE experiment_id = :e", e=queued)[0]
    assert tuple(job) == ("FAILED", "integrity_mismatch")
    refused("/v1/baselines", {"scope_key": "integrity-scope", "experiment_id": experiment, "actor": "owner",
                              "reason": "should not be accepted", "purpose": "release-baseline",
                              "confirm": "approve-baseline", "expected_predecessor_id": None})
    work_item = env.sql("SELECT id FROM work_item WHERE experiment_id = :e LIMIT 1", e=experiment)[0][0]
    response = env.client.get(f"/v1/experiments/{experiment}/work-items/{work_item}")
    assert response.status_code == 409 and "tampered" not in response.text
