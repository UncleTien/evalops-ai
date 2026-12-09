"""Migration 0010 refuses a database in which one judge approval was used twice (possible only with an obsolete
development build). The failure must leave the database untouched, and the documented recovery must work."""

from pathlib import Path

import pytest
from alembic import command
from sqlalchemy.exc import IntegrityError

from evalops import judge

pytestmark = pytest.mark.postgres
RECOVERY = Path(__file__).parents[1] / "scripts/recover_0010_duplicate_approval.sql"


def test_duplicate_approval_blocks_0010_cleanly_and_the_recovery_script_unblocks_it(env):
    experiment = env.create(env.body({"default": [{"kind": "correct"}]}, metrics=["exact-match"]))["id"]
    env.run(experiment)
    rubric = env.client.post("/v1/rubrics", json={"rubric_key": "r", "criteria": "text", "scale_min": 1,
                                                 "scale_max": 5, "pass_score": 4}).json()["id"]
    request = {"experiment_id": experiment, "rubric_id": rubric, "profile": {"adapter": "mock-judge"},
               "cap_micro_usd": 100_000}
    approval = env.client.post("/v1/budget-approvals/judge",
                               json=request | {"reason": "recovery test", "confirm": "approve-budget"})
    assert approval.status_code == 201, approval.text
    first = env.client.post("/v1/judge-runs", json=request | {"approval_id": approval.json()["id"]}).json()["id"]
    second = env.client.post("/v1/judge-runs", json=request).json()["id"]
    while judge.run_once(env.sessions):
        pass

    command.downgrade(env.config, "0009_t12_workspace")
    env.sql("UPDATE judge_run SET approval_id = :a WHERE id = :r", a=approval.json()["id"], r=second)  # the old state
    rows = "SELECT id::text, approval_id::text, spent_micro FROM judge_run ORDER BY created_at, id"
    before = env.sql(rows)

    with pytest.raises(IntegrityError, match="uq_judge_run_approval"):
        command.upgrade(env.config, "head")
    assert env.sql("SELECT version_num FROM alembic_version")[0][0] == "0009_t12_workspace"
    assert env.sql(rows) == before  # nothing was changed or lost by the failed upgrade

    with env.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.connection.cursor().execute(RECOVERY.read_text())
    command.upgrade(env.config, "head")
    command.check(env.config)  # the record kept outside the public schema does not count as schema drift
    after = {row[0]: row[1] for row in env.sql(rows)}
    assert after == {first: approval.json()["id"], second: None}
    assert [tuple(map(str, row)) for row in env.sql("SELECT judge_run_id, approval_id FROM recovery.unbound_0010")] == [
        (second, approval.json()["id"])]
