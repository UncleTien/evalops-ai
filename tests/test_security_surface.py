# ruff: noqa: F401, F811
"""Authentication and role boundaries across every operation the API publishes, not a hand-picked list. A new route
cannot be added without a credential check, and the set of operations a reviewer may write is pinned here."""

import re

import pytest
from fastapi.testclient import TestClient

from evalops.api import create_app
from evalops.database import Settings
from tests.t02_helpers import TOKEN
from tests.test_t12_workspace import REVIEWER_TOKEN, reviewer

pytestmark = pytest.mark.postgres
ZERO = "00000000-0000-0000-0000-000000000000"
WRITES = ("post", "put", "patch", "delete")
# Operations a reviewer may call besides reads: read-only POSTs and the human judgement writes.
REVIEWER_ALLOWED_WRITES = {
    ("post", "/v1/comparisons"), ("post", "/v1/experiments/estimate"), ("post", "/v1/judge-runs/estimate"),
    ("post", "/v1/prompt-versions/{version_id}/preview"), ("post", "/v1/gate-reports/{report_id}/replay"),
    ("post", "/v1/analyses/{report_id}/replay"), ("post", "/v1/reviews"),
    ("post", "/v1/calibration-studies/{study_id}/labels"), ("post", "/v1/feedback/items/{item_id}/decision"),
    ("post", "/v1/pair-studies/{study_id}/labels"), ("post", "/v1/pair-studies/{study_id}/adjudications"),
}


def operations(client):
    spec = client.get("/openapi.json", headers={"Authorization": f"Bearer {TOKEN}"}).json()
    return [(method, path) for path, item in spec["paths"].items() for method in item
            if method in ("get", *WRITES) and path.startswith("/v1")]


def call(client, method, path, headers):
    url = re.sub(r"\{[^}]+\}", ZERO, path)
    kwargs = {"json": {}} if method in ("post", "put", "patch") else {}
    return client.request(method.upper(), url, headers=headers, **kwargs)


def test_every_v1_operation_refuses_a_missing_or_wrong_credential(env):
    with TestClient(create_app(Settings(env.url, TOKEN, REVIEWER_TOKEN, "alex"))) as anonymous:
        found = operations(anonymous)
        assert len(found) > 60  # the whole surface is enumerated, not a sample
        failures = []
        for method, path in found:
            for headers in ({}, {"Authorization": "Bearer " + "x" * 40}, {"Authorization": "Basic " + TOKEN},
                            {"Authorization": TOKEN}):
                status = call(anonymous, method, path, headers).status_code
                if status != 401:
                    failures.append((method, path, sorted(headers), status))
        assert failures == []


def test_a_reviewer_can_write_only_the_pinned_set_of_operations(env, reviewer):
    found = operations(reviewer)
    writes = {(m, p) for m, p in found if m in WRITES}
    assert REVIEWER_ALLOWED_WRITES <= writes  # the pinned names still exist
    refused, allowed = [], []
    for method, path in sorted(writes):
        response = call(reviewer, method, path, {})
        forbidden = response.status_code == 403 and response.json()["error"]["code"] == "owner_required"
        (refused if forbidden else allowed).append((method, path))
        assert response.status_code != 401, (method, path)
    assert set(allowed) == REVIEWER_ALLOWED_WRITES, sorted(set(allowed) ^ REVIEWER_ALLOWED_WRITES)
    assert len(refused) == len(writes) - len(REVIEWER_ALLOWED_WRITES)
