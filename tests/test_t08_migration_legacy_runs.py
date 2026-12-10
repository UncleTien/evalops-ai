# ruff: noqa: F401, F811
"""Migration 0015 over a database that already holds judge runs from before judge configurations existed. A separate
module so that it gets its own empty test database: this check needs a database without any judge configuration."""

import pytest
from alembic import command
from sqlalchemy.exc import DBAPIError

from evalops import judge
from tests.test_t06_llm_workflow import body, provider, run, stock_dataset
from tests.test_t06_migrations import HEAD, columns, revision

pytestmark = pytest.mark.postgres


def test_0015_upgrades_over_an_exploratory_judge_run_and_keeps_it_usable(env):
    """The development database upgrades over judge runs created before judge configurations existed. Such a run has no
    configuration, stays readable as exploratory, still settles and cancels, and its own configuration stays immutable."""
    experiment = env.create(env.body({"default": [{"kind": "correct"}]}, metrics=["exact-match"]))["id"]
    env.run(experiment)
    rubric = env.client.post("/v1/rubrics", json={"rubric_key": "legacy", "criteria": "text", "scale_min": 1,
                                                  "scale_max": 5, "pass_score": 4}).json()["id"]
    request = {"experiment_id": experiment, "rubric_id": rubric, "profile": {"adapter": "mock-judge"}, "cap_micro_usd": 100_000}
    finished = env.client.post("/v1/judge-runs", json=request).json()["id"]
    while judge.run_once(env.sessions):
        pass
    queued = env.client.post("/v1/judge-runs", json=request).json()["id"]
    command.downgrade(env.config, "0014_t08_pairwise")  # allowed: no judge configuration exists yet
    assert not {"judge_config_id", "config_checksum"} & columns(env, "judge_run")
    before = env.sql("SELECT id::text, state, checksum, profile::text, spent_micro FROM judge_run ORDER BY id")
    attempts = env.sql("SELECT count(*) FROM judge_attempt")[0][0]
    assert attempts > 0 and len(before) == 2

    command.upgrade(env.config, "head")
    command.check(env.config)
    assert revision(env) == HEAD
    assert env.sql("SELECT id::text, state, checksum, profile::text, spent_micro FROM judge_run ORDER BY id") == before
    assert env.sql("SELECT count(*) FROM judge_attempt")[0][0] == attempts
    assert env.sql("SELECT count(*) FROM judge_run WHERE judge_config_id IS NOT NULL OR config_checksum IS NOT NULL")[0][0] == 0
    runs = {r["id"]: r for r in env.client.get(f"/v1/experiments/{experiment}/judge-runs").json()["runs"]}
    assert {runs[finished]["exploratory"], runs[queued]["exploratory"]} == {True}
    assert runs[finished]["config_checksum"] is None and runs[finished]["judge_config_id"] is None
    # The legacy run still moves through its lifecycle, while its configuration cannot be rewritten.
    assert env.client.post(f"/v1/judge-runs/{queued}/cancel", json={}).json()["state"] == "CANCELLED"
    with pytest.raises(DBAPIError, match="immutable"):
        env.sql("UPDATE judge_run SET perturbation = 'format' WHERE id = :r", r=finished)
    with pytest.raises(DBAPIError, match="never deleted"):
        env.sql("DELETE FROM judge_run WHERE id = :r", r=finished)
    with pytest.raises(DBAPIError, match="settled judge opinion is immutable"):
        env.sql("UPDATE judge_attempt SET score = 1 WHERE judge_run_id = :r AND settled_at IS NOT NULL", r=finished)
