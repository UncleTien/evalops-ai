"""Final local rehearsal of the planned two-model pilot against a loopback provider fixture. Nothing here is live evidence.

The fixture is written from the documented response shapes. Expected costs are computed in the test from the price
snapshot with Decimal, independently of the gateway. The rehearsal imports and freezes the pilot dataset only in a
throw-away test database, which is not the owner-approved freeze.
"""

import json
import math
import os
import subprocess
import sys
import threading
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy.exc import DBAPIError

from evalops.experiments import ExperimentRequest
from evalops.llm_gateway import OPENROUTER_ENDPOINT
from tests.t02_helpers import TOKEN, check_ledger

pytestmark = pytest.mark.postgres
FIXTURES = Path(__file__).parent / "fixtures"
CASES = json.loads((FIXTURES / "t06_pilot_cases.json").read_text())
PROMPT = json.loads((FIXTURES / "t06_pilot_prompt.json").read_text())
CREDENTIAL = "rehearsal-fixture-credential-0001"
MODELS = {  # slug: (USD per million input, USD per million output, reservation per request, serving host, dated suffix)
    "mistralai/mistral-nemo": (Decimal("0.029"), Decimal("0.03"), 12, "DeepInfra", ""),
    "openai/gpt-4o-mini": (Decimal("0.15"), Decimal("0.6"), 87, "OpenAI", "-2024-07-18"),
}
# What a correct model would answer, keyed by the user message. Written here, not read from the fixture's expected field.
ANSWERS = {
    "What is the chemical symbol for sodium? Answer with the symbol only.": "Na",
    "How many days are in a leap year? Answer with the number only.": "366",
    "What is the capital of Australia? Answer with the city name only.": "Canberra",
    "What is 17 multiplied by 3? Answer with the number only.": "51",
    'Return only a JSON object with keys "item" (string) and "qty" (integer). Copy the item word exactly as written in '
    "the source text. Text: Please ship 4 lamps by Friday.": '{"item":"lamps","qty":4}',
    'Return only a JSON object with keys "city" (string) and "year" (integer). Text: The fair opened in Lyon in 1998.':
        '{"city":"Lyon","year":1998}',
}
ORDER = ["p-ext-1", "p-ext-2", "p-qa-1", "p-qa-2", "p-qa-3", "p-qa-4"]  # dispatch order: repeat, then case id


def tokens(system, user):
    return math.ceil((len(system) + len(user)) / 4) + 8


def expected_micro(model, system, user, answer):
    pin, pout = MODELS[model][:2]
    return math.ceil(Decimal(tokens(system, user)) * pin + Decimal(max(1, math.ceil(len(answer) / 4))) * pout)


class Provider:
    def __init__(self):
        self.requests = []
        self.behavior = {}
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append((self.path, payload, self.headers.get("Authorization")))
                model = payload["model"]
                system, user = payload["messages"][0]["content"], payload["messages"][-1]["content"]
                answer = ANSWERS[user]
                pin, pout, _, host, suffix = MODELS[model]
                pt, ct = tokens(system, user), max(1, math.ceil(len(answer) / 4))
                exact = (Decimal(pt) * pin + Decimal(ct) * pout) / Decimal(1_000_000)
                mode = outer.behavior.get(model, "ok")
                document = {"id": f"gen-{len(outer.requests)}", "model": model + suffix, "provider": host,
                            "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": answer}}],
                            "usage": {"prompt_tokens": pt, "completion_tokens": ct, "total_tokens": pt + ct,
                                      "cost": float(exact)}}
                if mode == "wrong-model":
                    document["model"] = "other/vendor-model"
                if mode == "silent-provider":
                    del document["provider"]
                data = json.dumps(document).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def endpoint(self):
        return f"http://127.0.0.1:{self.server.server_port}/api/v1/chat/completions"


@pytest.fixture
def provider(monkeypatch):
    app = Provider()
    monkeypatch.setenv("EVALOPS_LLM_ALLOW_LOOPBACK", "1")
    monkeypatch.setenv("EVALOPS_LLM_APPROVED_ENDPOINTS", app.endpoint)
    monkeypatch.setenv("EVALOPS_LLM_APPROVED_MODELS", ",".join(MODELS))
    monkeypatch.setenv("EVALOPS_LLM_API_KEY_OPENROUTER", CREDENTIAL)
    app.thread.start()
    try:
        yield app
    finally:
        app.server.shutdown()
        app.server.server_close()
        app.thread.join(timeout=2)


@pytest.fixture(scope="module")
def pilot_dataset(env):
    imported = env.client.post("/v1/datasets/imports", json={
        "dataset_key": "t06-pilot-rehearsal", "title": "Pilot rehearsal (throw-away)", "format": "json",
        "content": (FIXTURES / "t06_pilot_cases.json").read_text(), "mode": "commit"})
    assert imported.status_code == 201, imported.text
    version = imported.json()["version"]
    frozen = env.client.post(f"/v1/dataset-versions/{version['id']}/freeze", json={"expected_checksum": version["checksum"]})
    assert frozen.status_code == 200, frozen.text
    return frozen.json()["id"]


def request_for(dataset, model, provider, *, use_endpoint=True):
    pin, pout = MODELS[model][:2]
    target = {"adapter": "llm-gateway", "adapter_version": "1", "provider": "openrouter", "model": model,
              "credential_alias": "OPENROUTER", "temperature": 0, "seed": 7,
              "pricing": {"version": "openrouter-2026-12-08", "source": "https://openrouter.ai/api/v1/models",
                          "verified_on": "2026-12-08", "input_usd_per_million_tokens": str(pin),
                          "output_usd_per_million_tokens": str(pout)}}
    if use_endpoint:
        target["endpoint"] = provider.endpoint
    return {"name": f"t06 pilot {model.split('/')[1]}", "dataset_version_id": dataset,
            "metrics": ["normalized-exact-match", "schema-validity", "field-accuracy"], "prompt": PROMPT, "target": target,
            "execution": {"repeats": 1, "max_attempts": 1, "concurrency": 1, "max_input_tokens": 320,
                          "max_output_tokens": 64, "attempt_timeout_ms": 20000, "lease_ttl_seconds": 60,
                          "dispatch_limit": 1},
            "budget": {"cap_micro_usd": 5000}}


def cli_run(env, tmp_path, request, key):
    path = tmp_path / f"{key}.json"
    path.write_text(json.dumps(request))
    environment = {**os.environ, "EVALOPS_DATABASE_URL": env.url, "EVALOPS_OPERATOR_TOKEN": TOKEN,
                   **{name: value for name, value in os.environ.items() if name.startswith("EVALOPS_LLM_")}}
    done = subprocess.run([sys.executable, "-m", "evalops.cli", "experiment", "run", "--request", str(path), "--key", key,
                           "--timeout", "120"], env=environment, capture_output=True, text=True, timeout=180)
    return done.returncode, json.loads(done.stdout)


def resume(env, experiment, key, *, additional=5, dispatched=1):
    return env.client.post(f"/v1/experiments/{experiment}/checkpoint/resume", headers={"Idempotency-Key": key}, json={
        "actor": "owner", "reason": "stage 1 reviewed against the checklist", "additional_dispatches": additional,
        "expected_dispatched": dispatched, "confirm": "resume-checkpoint"})


def test_request_template_validates_with_the_default_provider_endpoint(provider):
    template = request_for("00000000-0000-0000-0000-000000000000", "mistralai/mistral-nemo", provider, use_endpoint=False)
    assert ExperimentRequest.model_validate(template).target.endpoint == OPENROUTER_ENDPOINT


def test_the_planned_two_model_pilot_runs_in_two_stages_within_twelve_requests(env, pilot_dataset, provider, tmp_path):
    system = PROMPT["system"]
    created = {}
    # Stage 1, model A only. B is created after A has been reviewed.
    code, out = cli_run(env, tmp_path, request_for(pilot_dataset, "mistralai/mistral-nemo", provider), "t06-rehearsal-a")
    assert (code, out["state"]) == (40, "PAUSED")
    a = out["experiment_id"]
    created["a"] = a
    assert len(provider.requests) == 1 and provider.requests[0][1]["messages"][-1]["content"] == next(
        c["input"] for c in CASES if c["id"] == "p-ext-1")  # dispatch order puts the extraction case first
    assert env.worker().claim() is None  # a worker that polls the global queue finds nothing to run
    view = env.client.get(f"/v1/experiments/{a}/checkpoint").json()
    assert (view["state"], view["dispatched"], view["allowance"], view["pending_cases"], view["blockers"]) == (
        "PAUSED", 1, 1, 5, [])
    # Stage 1, model B.
    code, out = cli_run(env, tmp_path, request_for(pilot_dataset, "openai/gpt-4o-mini", provider), "t06-rehearsal-b")
    assert (code, out["state"]) == (40, "PAUSED")
    b = out["experiment_id"]
    assert len(provider.requests) == 2 and provider.requests[1][1]["model"] == "openai/gpt-4o-mini"
    # Stage 2: explicit resume, then the same request and key continue the same experiment.
    for experiment, name, key in ((a, "mistralai/mistral-nemo", "t06-rehearsal-a"), (b, "openai/gpt-4o-mini", "t06-rehearsal-b")):
        assert resume(env, experiment, f"resume-{key}").status_code == 202
        code, out = cli_run(env, tmp_path, request_for(pilot_dataset, name, provider), key)
        assert (code, out["state"], out["completion"], out["experiment_id"]) == (0, "COMPLETED", "COMPLETE", experiment)
    assert len(provider.requests) == 12 and all(auth == f"Bearer {CREDENTIAL}" for *_, auth in provider.requests)
    # Per-request contract, checked against values written in this test.
    for path, payload, _ in provider.requests:
        model = payload["model"]
        assert path == "/api/v1/chat/completions"
        assert set(payload) == {"model", "messages", "max_tokens", "stream", "provider", "temperature", "seed"}
        assert (payload["max_tokens"], payload["stream"], payload["temperature"], payload["seed"]) == (64, False, 0, 7)
        assert payload["provider"] == {"allow_fallbacks": False, "require_parameters": True, "data_collection": "deny",
                                       "max_price": {"prompt": float(MODELS[model][0]), "completion": float(MODELS[model][1])}}
        assert [m["role"] for m in payload["messages"]] == ["system", "user"] and payload["messages"][0]["content"] == system
        assert payload["messages"][1]["content"] in ANSWERS
    # Reports, ledger and evidence for each experiment.
    reports = {model: env.report(experiment) for model, experiment in (("mistralai/mistral-nemo", a), ("openai/gpt-4o-mini", b))}
    for model, report in reports.items():
        pin, pout, reservation, host, suffix = MODELS[model]
        assert report["evidence_class"] == "llm-fixture-synthetic" and report["job"]["completion"] == "COMPLETE"
        attempts = [x for row in report["cases"] for x in row["attempts"]]
        assert len(attempts) == 6 and all(row["state"] == "SETTLED" and len(row["attempts"]) == 1 for row in report["cases"])
        assert {x["reserved_micro"] for x in attempts} == {reservation}
        spent = sum(expected_micro(model, system, c["input"], ANSWERS[c["input"]]) for c in CASES)
        assert {x["cost_provenance"] for x in attempts} == {"REPORTED"} and sum(x["cost_micro"] for x in attempts) == spent
        budget = report["budget"]
        assert (budget["spent_micro"], budget["overrun_micro"], budget["held_unknown_micro"], budget["budget_breach"],
                budget["cap_micro"], budget["actual_billed_micro"]) == (spent, 0, 0, False, 5000, None)
        meta = {x["response_meta"]["returned_model"] for x in attempts}
        assert meta == {model + suffix} and {x["response_meta"]["serving_provider"] for x in attempts} == {host}
        assert all(x["response_meta"]["requested_model"] == model for x in attempts)
        assert {r["status"] for row in report["cases"] for r in row["evaluation"] if r["status"] != "N/A"} == {"PASS"}
        assert report["llm_summary"]["operational_error_rate"] == 0 and report["llm_summary"]["cases_evaluated"] == 6
        assert report["checkpoint"]["resumes"] == 1 and report["checkpoint"]["dispatched"] == 6
    check_ledger(env, a)
    check_ledger(env, b)
    # The six-dispatch ceiling holds at the database: a seventh attempt cannot be created for either experiment.
    for experiment in (a, b):
        item = env.sql("SELECT id FROM work_item WHERE experiment_id = :e LIMIT 1", e=experiment)[0][0]
        with pytest.raises(DBAPIError, match="dispatch checkpoint"):
            env.sql("INSERT INTO attempt (id, work_item_id, experiment_id, attempt_no, fence, reserved_micro, request_digest, state) "
                    "VALUES (gen_random_uuid(), :w, :e, 2, 1, 12, :d, 'INTENT')", w=item, e=experiment, d="2" * 64)
        assert env.sql("SELECT allowance FROM dispatch_checkpoint WHERE experiment_id = :e", e=experiment)[0][0] == 6
    # Same dataset and a compatible evaluation configuration.
    manifests = {x: env.client.get(f"/v1/experiments/{x}").json()["manifest"] for x in (a, b)}
    assert manifests[a]["dataset"] == manifests[b]["dataset"]
    assert manifests[a]["scoring"] == manifests[b]["scoring"] and manifests[a]["prompt"] == manifests[b]["prompt"]
    assert manifests[a]["execution"] == manifests[b]["execution"] and manifests[a]["execution"]["dispatch_limit"] == 1
    assert manifests[a]["prompt"]["digest"] == "394686905063bbf0616ccd8cc611777a469ba72c21da7688af443365ff62d22c"
    approved = env.client.post("/v1/baselines", json={
        "scope_key": "t06-rehearsal", "experiment_id": a, "actor": "fixture-operator", "reason": "rehearsal baseline",
        "purpose": "test-fixture-setup", "confirm": "approve-baseline"})
    assert approved.status_code == 201, approved.text
    env.client.post("/v1/gate-policies", json={
        "policy_key": "t06-rehearsal", "version": 1, "kind": "fixture", "description": "rehearsal compatibility",
        "required_metrics": ["normalized-exact-match"], "compatibility": {"allowed_changed_axes": ["target"]},
        "rules": [{"id": "critical", "type": "no_critical_regression"}]})
    comparison = env.client.post("/v1/comparisons", json={
        "baseline_approval_id": approved.json()["approval_id"], "candidate_experiment_id": b,
        "policy_key": "t06-rehearsal", "policy_version": 1}).json()
    assert comparison["compatibility"]["compatible"] is True and comparison["compatibility"]["changed_axes"] == ["target"]
    # Privacy and credential isolation across every table that could hold it, and the local-only telemetry rule.
    for table in ("experiment", "job", "work_item", "attempt", "budget_event", "observation", "checkpoint_resume",
                  "dispatch_checkpoint", "telemetry_export"):
        assert env.sql(f"SELECT count(*) FROM {table} t WHERE to_jsonb(t)::text LIKE :c", c=f"%{CREDENTIAL}%")[0][0] == 0
    for experiment in (a, b):
        text = env.client.get(f"/v1/experiments/{experiment}/telemetry").text
        assert CREDENTIAL not in text and PROMPT["system"] not in text and not any(c["input"] in text for c in CASES)
        assert CREDENTIAL not in json.dumps(env.report(experiment))
    from evalops.telemetry_export import ExportConfig, preflight
    plan = preflight(env.sessions, UUID(a), ExportConfig("http://127.0.0.1:9", "pk", "sk"))
    assert plan["violations"] == ["llm_target_telemetry_local_only"]


def test_a_contract_issue_in_the_first_experiment_stops_the_plan_before_the_second_exists(env, pilot_dataset, provider, tmp_path):
    provider.behavior["mistralai/mistral-nemo"] = "wrong-model"
    code, out = cli_run(env, tmp_path, request_for(pilot_dataset, "mistralai/mistral-nemo", provider), "t06-rehearsal-issue")
    assert (code, out["state"]) == (40, "PAUSED")
    a = out["experiment_id"]
    assert env.client.get(f"/v1/experiments/{a}/checkpoint").json()["blockers"] == ["model_mismatch"]
    refused = resume(env, a, "resume-issue")
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "resume_blocked_model_mismatch")
    # The plan creates the second experiment only after the first stage review, so nothing of it exists or runs.
    assert [p["model"] for _, p, _ in provider.requests] == ["mistralai/mistral-nemo"]
    assert env.worker().claim() is None
    cancelled = env.client.post(f"/v1/experiments/{a}/cancel", json={})
    assert cancelled.status_code == 200 and env.job(a)["state"] == "CANCELLED" and len(provider.requests) == 1
    check_ledger(env, a)


def test_experiments_are_independent_so_creating_the_second_one_late_is_the_control(env, pilot_dataset, provider):
    """If both are queued, a worker on the global queue gives B its first request without any review of A.
    The checkpoint still caps each at one request. The plan therefore creates B only after A's stage 1 is reviewed."""
    provider.behavior["mistralai/mistral-nemo"] = "silent-provider"
    a = env.create(request_for(pilot_dataset, "mistralai/mistral-nemo", provider))["id"]
    b = env.create(request_for(pilot_dataset, "openai/gpt-4o-mini", provider))["id"]
    worker = env.worker()
    while worker.run_once() is not None:
        pass
    assert sorted(p["model"] for _, p, _ in provider.requests) == sorted(MODELS)  # one request each, nothing more
    assert env.job(a)["state"] == "PAUSED" and env.job(b)["state"] == "PAUSED"
    meta = [x["response_meta"] for x in env.report(a)["cases"][0]["attempts"]]
    assert meta[0]["provider_identity"] == "unavailable" and meta[0]["serving_provider"] is None
    check_ledger(env, a)
    check_ledger(env, b)
