import csv
import io
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import DBAPIError

from evalops.api import create_app
from evalops.database import Settings
from evalops.datasets import digest

pytestmark = pytest.mark.postgres
TOKEN = "engine-verification-local-test-token"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}
CASES = json.loads((Path(__file__).parent / "fixtures/cases.json").read_text())


@pytest.fixture(scope="module")
def pg():
    url = os.getenv("EVALOPS_TEST_DATABASE_URL")
    if not url:
        pytest.fail("EVALOPS_TEST_DATABASE_URL must point to a fresh disposable PostgreSQL database")
    settings = Settings(url, TOKEN)
    engine = create_engine(url)
    with engine.connect() as connection:
        assert connection.dialect.name == "postgresql"
        assert connection.scalar(text("SELECT current_database()")).startswith("evalops_test")
        assert connection.scalar(text("SELECT to_regclass('dataset_version')")) is None
    old = os.environ.get("EVALOPS_DATABASE_URL")
    os.environ["EVALOPS_DATABASE_URL"] = url
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    try:
        command.upgrade(config, "head")
        with TestClient(create_app(settings), headers=HEADERS) as client:
            yield engine, client, config
    finally:
        if old is None:
            os.environ.pop("EVALOPS_DATABASE_URL", None)
        else:
            os.environ["EVALOPS_DATABASE_URL"] = old
        engine.dispose()


def import_body(key, rows=CASES, **changes):
    return {
        "dataset_key": key, "title": "Controlled fixture",
        "format": "json", "content": json.dumps(rows), "mode": "commit", **changes,
    }


def imported(client, key):
    response = client.post("/v1/datasets/imports", json=import_body(key))
    assert response.status_code == 201, response.text
    return response.json()["version"]


def freeze(client, record):
    return client.post(
        f"/v1/dataset-versions/{record['id']}/freeze",
        json={"expected_checksum": record["checksum"]},
    )


def test_migration_tables_and_guards_exist(pg):
    engine, _, _ = pg
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == ScriptDirectory.from_config(
            Config(str(Path(__file__).parents[1] / "alembic.ini"))).get_current_head()  # the T01 revision stays in the chain
        # 0013 (ADR-18) split the row guard so that only an audited redaction of the content column can pass.
        guards = connection.scalars(text("SELECT tgname FROM pg_trigger WHERE tgname LIKE 'dataset_version_guard_%' ORDER BY 1"))
        assert guards.all() == ["dataset_version_guard_rows", "dataset_version_guard_truncate", "dataset_version_guard_writes"]


def test_preview_commit_freeze_retrieve_and_evaluate(pg):
    _, client, _ = pg
    body = import_body("end-to-end")
    preview = client.post("/v1/datasets/imports", json={**body, "mode": "preview"})
    assert preview.status_code == 200 and preview.json()["valid"]
    assert client.get("/v1/datasets/end-to-end").status_code == 404
    draft = imported(client, "end-to-end")
    assert preview.json()["checksum"] == draft["checksum"]
    assert draft["version"] == 1 and draft["state"] == "DRAFT"
    assert draft["manifest"]["review_status"] == "UNREVIEWED"
    assert draft["manifest"]["suite"] == "engine-verification"
    revision_id = draft["id"]
    evidence = {"qa-city": {"output": "Hà Nội"}}
    payload = {"dataset_version_id": revision_id, "metrics": ["exact-match"], "evidence": evidence}
    assert client.post("/v1/evaluations/deterministic", json=payload).status_code == 409
    assert freeze(client, draft).json()["state"] == "FROZEN"
    assert freeze(client, draft).status_code == 200
    report = client.post("/v1/evaluations/deterministic", json=payload)
    assert report.status_code == 200
    data = report.json()
    assert data["aggregates"][0]["coverage"] == 1
    assert {row["status"] for row in data["results"]} == {"PASS", "N/A"}
    assert data["evidence_class"] == "fixture-oracle"
    assert data["scoring_spec_version"] == draft["manifest"]["scoring_spec_version"] == "1"
    lookup = client.get(f"/v1/dataset-versions/{revision_id}").json()
    assert lookup["checksum"] == draft["checksum"] and lookup["integrity_verified"]
    second = imported(client, "end-to-end")
    assert second["version"] == 2 and second["checksum"] == draft["checksum"]
    assert client.get("/v1/datasets/end-to-end").json()["versions"][0]["state"] == "FROZEN"
    assert any(row["dataset_key"] == "end-to-end" for row in client.get("/v1/datasets").json()["datasets"])


def test_validation_is_atomic_and_redacted(pg):
    _, client, _ = pg
    rows = [CASES[0], {**CASES[1], "task_type": "TOP_SECRET"}]
    response = client.post("/v1/datasets/imports", json=import_body("invalid", rows))
    assert response.status_code == 422 and "TOP_SECRET" not in response.text
    assert response.json()["error"]["issues"][0]["row"] == 2
    assert response.json()["error"]["request_id"] == response.headers["X-Request-ID"]
    assert client.get("/v1/datasets/invalid").status_code == 404
    first = imported(client, "existing")
    assert client.post("/v1/datasets/imports", json=import_body("existing", rows)).status_code == 422
    second = imported(client, "existing")
    assert (first["version"], second["version"]) == (1, 2)


def test_database_write_failure_rolls_back_new_registry_entry(pg):
    engine, client, _ = pg
    with engine.begin() as connection:
        connection.execute(text(
            "ALTER TABLE dataset_version ADD CONSTRAINT test_reject_version "
            "CHECK (dataset_key <> 'reject-at-db')"
        ))
    try:
        assert client.post("/v1/datasets/imports", json=import_body("reject-at-db")).status_code == 409
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT count(*) FROM dataset WHERE key = 'reject-at-db'")) == 0
    finally:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE dataset_version DROP CONSTRAINT test_reject_version"))


def test_database_rejects_update_delete_and_truncate_for_frozen_version(pg):
    engine, client, _ = pg
    draft = imported(client, "frozen")
    assert freeze(client, draft).status_code == 200
    for sql in (
        "UPDATE dataset_version SET manifest = '{}'::jsonb WHERE id = :id",
        "UPDATE dataset_version SET checksum = repeat('0', 64) WHERE id = :id",
        "UPDATE dataset_version SET state = 'DRAFT', frozen_at = NULL WHERE id = :id",
        "DELETE FROM dataset_version WHERE id = :id",
        "TRUNCATE dataset_version",
        "DELETE FROM dataset WHERE key = 'frozen'",
    ):
        with pytest.raises(DBAPIError), engine.begin() as connection:
            connection.execute(text(sql), {"id": draft["id"]})
    assert client.get(f"/v1/dataset-versions/{draft['id']}").json()["integrity_verified"]


def test_freeze_precondition_and_concurrent_retry(pg):
    _, client, _ = pg
    draft = imported(client, "race-freeze")
    path = f"/v1/dataset-versions/{draft['id']}/freeze"
    assert client.post(path, json={"expected_checksum": "0" * 64}).status_code == 409
    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(lambda _: freeze(client, draft), range(2)))
    assert [response.status_code for response in responses] == [200, 200]
    assert responses[0].json()["frozen_at"] == responses[1].json()["frozen_at"]


def test_concurrent_imports_allocate_distinct_versions(pg):
    _, client, _ = pg
    with ThreadPoolExecutor(max_workers=2) as executor:
        records = list(executor.map(lambda _: imported(client, "race-import"), range(2)))
    assert sorted(record["version"] for record in records) == [1, 2]


def test_auth_request_limits_and_no_official_freeze(pg):
    _, client, _ = pg
    assert client.get("/v1/datasets", headers={"Authorization": "Bearer invalid"}).status_code == 401
    assert client.post("/v1/datasets/imports", json=import_body("bad", purpose="evalbench-v1")).status_code == 422
    assert client.post("/v1/datasets/imports", content=b"x" * 6_100_000, headers={"Content-Type": "application/json"}).status_code == 413
    assert client.post("/v1/datasets/imports", content="{}", headers={"Content-Type": "text/plain"}).status_code == 415
    assert client.post("/v1/datasets/imports", content='{"x":1,"x":2}', headers={"Content-Type": "application/json"}).status_code == 422
    assert client.get("/v1/dataset-versions/secret-input").status_code == 422


def test_database_roundtrip_csv_matches_json_checksum(pg):
    _, client, _ = pg
    control = imported(client, "cross-format")
    string = io.StringIO()
    writer = csv.DictWriter(string, fieldnames=list(CASES[0]))
    writer.writeheader()
    for case in reversed(CASES):
        writer.writerow({**case, "expected": json.dumps(case["expected"]), "metadata": json.dumps(case["metadata"])})
    response = client.post("/v1/datasets/imports", json=import_body("cross-format", format="csv", content=string.getvalue()))
    assert response.status_code == 201
    assert response.json()["version"]["checksum"] == control["checksum"]


def test_numeric_roundtrip_and_new_version_checksum(pg):
    _, client, _ = pg
    body = import_body("numeric", metadata={"safe": 9007199254740991.0, "tiny": 1e-20})
    response = client.post("/v1/datasets/imports", json=body)
    assert response.status_code == 201
    first = response.json()["version"]
    assert first["integrity_verified"] and freeze(client, first).status_code == 200
    assert client.get(f"/v1/dataset-versions/{first['id']}").json()["checksum"] == first["checksum"]
    bad = client.post("/v1/datasets/imports", json={**body, "metadata": {"unsafe": 1e20}})
    assert bad.status_code == 422
    response = client.post("/v1/datasets/imports", json={**body, "metadata": {"safe": 1}})
    second = response.json()["version"]
    assert second["version"] == 2 and second["checksum"] != first["checksum"]
    assert client.get(f"/v1/dataset-versions/{first['id']}").json()["manifest"] == first["manifest"]


def test_unsupported_scoring_spec_is_never_evaluated(pg, monkeypatch):
    _, client, _ = pg
    draft = imported(client, "old-scoring")
    assert freeze(client, draft).status_code == 200
    monkeypatch.setattr("evalops.api.SCORING_SPEC_VERSION", "future")
    response = client.post("/v1/evaluations/deterministic", json={
        "dataset_version_id": draft["id"], "metrics": ["exact-match"],
    })
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "unsupported_scoring_spec"


def test_mismatched_manifest_digest_blocks_reads_and_freeze(pg):
    engine, client, _ = pg
    source = imported(client, "integrity")
    inserted_id = uuid4()
    with engine.begin() as connection:
        connection.execute(text("""
            INSERT INTO dataset_version (id, dataset_key, version, state, manifest, checksum)
            SELECT :new_id, dataset_key, 2, 'DRAFT',
                jsonb_set(manifest, '{title}', to_jsonb(CAST('Different title' AS text))), checksum
            FROM dataset_version WHERE id = :source_id
        """), {"new_id": inserted_id, "source_id": source["id"]})
    path = f"/v1/dataset-versions/{inserted_id}"
    assert client.get(path).json()["error"]["code"] == "integrity_mismatch"
    response = client.post(path + "/freeze", json={"expected_checksum": source["checksum"]})
    assert response.status_code == 409 and response.json()["error"]["code"] == "integrity_mismatch"


def test_invalid_stored_manifest_returns_safe_integrity_error(pg):
    engine, client, _ = pg
    source = imported(client, "structure-check")
    manifest = {**source["manifest"], "cases": [0]}
    revision_id = uuid4()
    checksum = digest(manifest)
    with engine.begin() as connection:
        connection.execute(text("""
            INSERT INTO dataset_version (id, dataset_key, version, state, manifest, checksum)
            VALUES (:id, 'structure-check', 2, 'DRAFT', CAST(:manifest AS jsonb), :checksum)
        """), {"id": revision_id, "manifest": json.dumps(manifest), "checksum": checksum})
        connection.execute(text(
            "UPDATE dataset_version SET state = 'FROZEN', frozen_at = now() WHERE id = :id"
        ), {"id": revision_id})
    response = client.post("/v1/evaluations/deterministic", json={
        "dataset_version_id": str(revision_id), "metrics": ["exact-match"],
    })
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_stored_manifest"


def test_dataset_history_query_omits_manifest(pg):
    _, client, _ = pg
    imported(client, "history-summary")
    engine = client.app.state.session_factory.kw["bind"]
    statements = []

    def record(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        response = client.get("/v1/datasets/history-summary")
    finally:
        event.remove(engine, "before_cursor_execute", record)
    assert response.status_code == 200
    assert "manifest" not in response.json()["versions"][0]
    assert any("FROM dataset_version" in statement for statement in statements)
    assert all("dataset_version.manifest" not in statement for statement in statements)


def test_decimal_schema_survives_postgres_roundtrip_and_scoring(pg):
    _, client, _ = pg
    row = {**CASES[1], "expected": {
        "value": {"amount": 0.3},
        "schema": {"properties": {"amount": {"multipleOf": 0.1}}},
        "paths": ["/amount"],
    }}
    imported_response = client.post("/v1/datasets/imports", json=import_body("decimal-schema", [row]))
    assert imported_response.status_code == 201
    revision = imported_response.json()["version"]
    assert freeze(client, revision).status_code == 200
    response = client.post("/v1/evaluations/deterministic", json={
        "dataset_version_id": revision["id"], "metrics": ["schema-validity"],
        "evidence": {row["id"]: {"output": '{"amount":0.3}'}},
    })
    assert response.status_code == 200
    assert response.json()["results"][0]["score"] == 1


def test_migration_downgrade_and_reupgrade(pg):
    engine, _, config = pg
    command.downgrade(config, "base")
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT to_regclass('dataset_version')")) is None
    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM dataset_version")) == 0
