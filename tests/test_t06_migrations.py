# ruff: noqa: F401, F811
"""Migrations 0006, 0007 and 0008 on a database that holds real-provider rows. Runs on its own throw-away test database."""

import pytest
from alembic import command
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.t02_helpers import check_ledger
from tests.test_t06_llm_workflow import body, provider, run, stock_dataset

pytestmark = pytest.mark.postgres


HEAD = "0015_t08_judge_config"


def revision(env):
    return env.sql("SELECT version_num FROM alembic_version")[0][0]


def columns(env, table):
    return {row[0] for row in env.sql(
        "SELECT column_name FROM information_schema.columns WHERE table_name = :t", t=table)}


def test_0007_rolls_back_and_forward_over_historical_provider_rows(env, stock_dataset, provider):
    experiment, _ = run(env, stock_dataset, provider, path="ok")
    mock = env.create(env.body({"default": [{"kind": "correct"}]}, metrics=["exact-match"]))
    env.run(mock["id"])
    assert revision(env) == HEAD
    command.downgrade(env.config, "0006_t06")  # no overrun or checkpoint exists, so the rollback is allowed
    assert revision(env) == "0006_t06" and "overrun_micro" not in columns(env, "budget_account")
    assert "d_overrun" not in columns(env, "budget_event")
    command.upgrade(env.config, "head")
    assert revision(env) == HEAD
    for old in (experiment["id"], mock["id"]):  # historical experiments are unchanged and read as zero overrun
        assert env.sql("SELECT overrun_micro FROM budget_account WHERE experiment_id = :e", e=old)[0][0] == 0
        check_ledger(env, old)
    assert env.report(experiment["id"])["budget"]["overrun_micro"] == 0


def test_0006_downgrade_is_refused_while_real_provider_rows_exist(env, stock_dataset, provider):
    run(env, stock_dataset, provider, path="ok")
    before = env.sql("SELECT count(*) FROM attempt WHERE cost_provenance = 'REPORTED'")[0][0]
    assert before > 0
    with pytest.raises(RuntimeError, match="0006_t06 downgrade refused"):
        command.downgrade(env.config, "0005_t041")
    assert env.sql("SELECT count(*) FROM attempt WHERE cost_provenance = 'REPORTED'")[0][0] == before
    command.upgrade(env.config, "head")
    assert revision(env) == HEAD


def test_0007_downgrade_is_refused_once_an_overrun_is_recorded(env, stock_dataset, provider):
    experiment, _ = run(env, stock_dataset, provider, path="over-last")
    recorded = env.sql("SELECT overrun_micro FROM budget_account WHERE experiment_id = :e", e=experiment["id"])[0][0]
    assert recorded == 40
    with pytest.raises(RuntimeError, match="0007_t06_overrun downgrade refused"):
        command.downgrade(env.config, "0006_t06")
    assert revision(env) == HEAD
    assert env.sql("SELECT overrun_micro FROM budget_account WHERE experiment_id = :e", e=experiment["id"])[0][0] == 40
    check_ledger(env, experiment["id"])


def test_0008_rolls_back_empty_and_is_refused_once_a_checkpoint_exists(env, stock_dataset, provider):
    command.downgrade(env.config, "0007_t06_overrun")  # nothing staged yet in this database
    assert revision(env) == "0007_t06_overrun"
    assert "dispatch_checkpoint" not in {row[0] for row in env.sql("SELECT tablename FROM pg_tables")}
    assert env.sql("SELECT count(*) FROM pg_trigger WHERE tgname = 'attempt_dispatch_checkpoint'")[0][0] == 0
    command.upgrade(env.config, "head")
    assert revision(env) == HEAD
    staged = env.create(body(env, stock_dataset, provider, dispatch_limit=1))
    with pytest.raises(RuntimeError, match="0008_t06_checkpoint downgrade refused"):
        command.downgrade(env.config, "0007_t06_overrun")
    assert revision(env) == HEAD
    assert env.sql("SELECT dispatch_limit, allowance FROM dispatch_checkpoint WHERE experiment_id = :e", e=staged["id"]) == [(1, 1)]
    env.run(staged["id"])
    assert env.job(staged["id"])["state"] == "PAUSED"
    with pytest.raises(RuntimeError, match="0008_t06_checkpoint downgrade refused"):
        command.downgrade(env.config, "0007_t06_overrun")  # a paused job is also evidence
    assert env.job(staged["id"])["state"] == "PAUSED"


def test_0009_is_refused_while_workspace_evidence_exists_and_rolls_back_when_empty(env):
    env.client.post("/v1/rubrics", json={"rubric_key": "keep", "criteria": "text", "scale_min": 1, "scale_max": 2,
                                         "pass_score": 2})
    with pytest.raises(RuntimeError, match="0009_t12_workspace downgrade refused"):
        command.downgrade(env.config, "0008_t06_checkpoint")
    assert revision(env) == HEAD
    for table in ("rubric_version",):
        env.sql(f"ALTER TABLE {table} DISABLE TRIGGER USER")
        env.sql(f"DELETE FROM {table}")
        env.sql(f"ALTER TABLE {table} ENABLE TRIGGER USER")
    command.downgrade(env.config, "0008_t06_checkpoint")
    assert "review_event" not in {row[0] for row in env.sql("SELECT tablename FROM pg_tables")}
    command.upgrade(env.config, "head")
    assert revision(env) == HEAD


def test_0011_rolls_back_when_empty_and_is_refused_while_analysis_evidence_exists(env):
    command.downgrade(env.config, "0010_t12_review")
    assert "analysis_report" not in {row[0] for row in env.sql("SELECT tablename FROM pg_tables")}
    assert "perturbation" not in columns(env, "judge_run")
    command.upgrade(env.config, "head")
    assert revision(env) == HEAD
    created = env.client.post("/v1/feedback/policies", json={
        "name": "keep", "purpose": "Evidence that blocks a rollback.", "sample_percent": 0, "retention_days": 1,
        "daily_limit": 1})
    assert created.status_code == 201, created.text
    with pytest.raises(RuntimeError, match="0011_t07_t11 downgrade refused"):
        command.downgrade(env.config, "0010_t12_review")
    assert revision(env) == HEAD


def test_0012_rolls_back_when_empty_and_is_refused_once_a_receipt_exists(env):
    command.downgrade(env.config, "0011_t07_t11")
    assert "feedback_receipt" not in {row[0] for row in env.sql("SELECT tablename FROM pg_tables")}
    command.upgrade(env.config, "head")
    policy = env.client.post("/v1/feedback/policies", json={
        "name": "receipts", "purpose": "A receipt blocks a rollback.", "sample_percent": 0, "retention_days": 1,
        "daily_limit": 1}).json()
    env.client.post("/v1/feedback/items", json={
        "policy_id": policy["id"], "source_ref": "one", "consent_ref": "form-1", "rights_confirmed": True,
        "input": "q", "output": "a"})
    with pytest.raises(RuntimeError, match="0012_t10_receipt downgrade refused"):
        command.downgrade(env.config, "0011_t07_t11")
    assert revision(env) == HEAD


def test_0013_rollback_restores_the_original_guards_and_is_refused_after_an_erasure(env):
    triggers = ("SELECT tgname, pg_get_triggerdef(oid) FROM pg_trigger WHERE NOT tgisinternal "
                "AND tgrelid::regclass::text = 'dataset_version' ORDER BY tgname")
    upgraded = env.sql(triggers)
    command.downgrade(env.config, "0012_t10_receipt")
    assert [name for name, _ in env.sql(triggers)] == ["dataset_version_guard_rows", "dataset_version_guard_truncate"]
    assert "BEFORE INSERT OR DELETE OR UPDATE" in env.sql(triggers)[0][1]
    with pytest.raises(DBAPIError):
        env.sql("DELETE FROM dataset_version")
    command.upgrade(env.config, "head")
    assert env.sql(triggers) == upgraded
    command.check(env.config)

    policy = env.client.post("/v1/feedback/policies", json={
        "name": "erase-rollback", "purpose": "An erasure blocks a rollback.", "sample_percent": 100, "retention_days": 1,
        "daily_limit": 5}).json()
    item = env.client.post("/v1/feedback/items", json={
        "policy_id": policy["id"], "source_ref": "two", "consent_ref": "form-2", "rights_confirmed": True,
        "input": "q", "output": "a"}).json()["id"]
    assert env.client.post(f"/v1/feedback/items/{item}/erasure",
                           json={"reason": "rollback test", "confirm": "erase-content"}).status_code == 201
    with pytest.raises(RuntimeError, match="0013_t10_erasure downgrade refused"):
        command.downgrade(env.config, "0012_t10_receipt")
    assert revision(env) == HEAD


def test_0014_rolls_back_when_empty_and_is_refused_once_a_pair_study_exists(env):
    command.downgrade(env.config, "0013_t10_erasure")
    assert env.sql("SELECT to_regclass('pair_study')")[0][0] is None
    command.upgrade(env.config, "head")
    command.check(env.config)

    runs = []
    for _ in range(2):
        created = env.create(env.body({"default": [{"kind": "correct"}]}, metrics=["exact-match"]))["id"]
        env.run(created)
        runs.append(created)
    rubric = env.client.post("/v1/rubrics", json={"rubric_key": "rollback", "criteria": "text", "scale_min": 1,
                                                  "scale_max": 5, "pass_score": 4}).json()["id"]
    assert env.client.post("/v1/pair-studies", json={"name": "rollback", "experiment_a": runs[0],
                                                     "experiment_b": runs[1], "rubric_ids": [rubric]}).status_code == 201
    with pytest.raises(RuntimeError, match="0014_t08_pairwise downgrade refused"):
        command.downgrade(env.config, "0013_t10_erasure")
    assert revision(env) == HEAD


def test_0015_rolls_back_when_empty_and_is_refused_once_a_judge_configuration_exists(env):
    command.downgrade(env.config, "0014_t08_pairwise")
    assert env.sql("SELECT to_regclass('judge_config')")[0][0] is None
    assert not {"judge_config_id", "config_checksum"} & columns(env, "judge_run")
    command.upgrade(env.config, "head")
    command.check(env.config)

    rubric = env.client.post("/v1/rubrics", json={"rubric_key": "rollback-config", "criteria": "text", "scale_min": 1,
                                                  "scale_max": 5, "pass_score": 4}).json()["id"]
    assert env.client.post("/v1/judge-configs", json={"config_key": "rollback", "rubric_id": rubric,
                                                      "profile": {"adapter": "mock-judge"}}).status_code == 201
    with pytest.raises(RuntimeError, match="0015_t08_judge_config downgrade refused"):
        command.downgrade(env.config, "0014_t08_pairwise")
    assert revision(env) == HEAD
