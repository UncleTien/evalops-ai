from uuid import UUID

from evalops.experiments import ExperimentRequest, estimate_for


def test_http_profile_is_pinned_and_budget_estimate_distinguishes_unknown_billing():
    request = ExperimentRequest.model_validate({
        "name": "fixture profile",
        "dataset_version_id": UUID(int=1),
        "metrics": ["exact-match"],
        "target": {
            "adapter": "external-http",
            "target_id": "fixture",
            "revision": "v1",
            "endpoint": "http://127.0.0.1:9000/evaluate",
            "credential_alias": "FIXTURE",
        },
        "budget": {"cap_micro_usd": 5000},
    })
    assert request.target.model_dump(mode="json")["credential_alias"] == "FIXTURE"
    estimate = estimate_for(request, 2)
    assert estimate["cost_class"] == "evaluation-only"
    assert estimate["worst_case_total_usd"] is None
    assert estimate["actual_billed_micro"] is None
    assert estimate["worst_case_attempt_micro"] > 0
