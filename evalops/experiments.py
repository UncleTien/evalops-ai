"""Experiment registry service: manifest, estimate, creation, cancellation and the evidence report."""

import hashlib
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import Field, ValidationError, model_validator
from sqlalchemy import func, insert, select, text
from sqlalchemy.orm import Session

from evalops import budget, telemetry_export
from evalops.database import DatasetVersion, verify_integrity
from evalops.datasets import SCORING_SPEC_VERSION, SUITE, Case, Contract, digest
from evalops.evaluation import METRIC_TASK, Evidence, Metric, Result, aggregate, evaluate
from evalops.evaluation import VERSION as EVALUATOR_VERSION
from evalops.execution import Attempt, BudgetAccount, Experiment, Job, WorkItem
from evalops.http_target import HttpTargetError, HttpTargetSpec, authorize_target
from evalops.targets import ADAPTER, ADAPTER_VERSION, Scenario, capabilities, scenario_digest

SOFTWARE_VERSION = "0.2.0"
MANIFEST_VERSION = "1"
MAX_WORK_ITEMS = 1500
DEFAULT_TEMPLATE = "{input}"


class DomainError(Exception):
    def __init__(self, status: int, code: str):
        self.status, self.code = status, code


class TargetSpec(Contract):
    adapter: Literal["scripted-mock"] = ADAPTER
    adapter_version: Literal["1"] = ADAPTER_VERSION
    scenario: Scenario
    receipt_lookup: bool = True


class ExecutionSpec(Contract):
    repeats: int = Field(default=1, ge=1, le=3)
    max_attempts: int = Field(default=2, ge=1, le=4)
    concurrency: int = Field(default=1, ge=1, le=4)
    max_input_tokens: int = Field(default=512, ge=1, le=32_000)
    max_output_tokens: int = Field(default=256, ge=1, le=8_000)
    attempt_timeout_ms: int = Field(default=1_000, ge=10, le=60_000)
    lease_ttl_seconds: int = Field(default=30, ge=5, le=600)

    @model_validator(mode="after")
    def lease_outlives_attempt(self) -> "ExecutionSpec":
        # The heartbeat leaves at least 2/3 of the TTL, and a send is refused unless the lease outlives it.
        if self.lease_ttl_seconds * 1000 < 3 * self.attempt_timeout_ms:
            raise ValueError("lease_ttl_seconds must be at least three times attempt_timeout_ms")
        return self


class BudgetSpec(Contract):
    cap_micro_usd: int = Field(gt=0, le=10_000_000_000)
    price_table_version: Literal["mock-price-v1"] = "mock-price-v1"


class ExperimentRequest(Contract):
    name: Annotated[str, Field(min_length=1, max_length=120, pattern=r"^\S.*\S$|^\S$")]
    dataset_version_id: UUID = Field(strict=False)
    metrics: list[Metric] = Field(min_length=1, max_length=4)
    prompt_template: Annotated[str, Field(min_length=1, max_length=4_000)] = DEFAULT_TEMPLATE
    target: TargetSpec | HttpTargetSpec
    execution: ExecutionSpec = Field(default_factory=ExecutionSpec)
    budget: BudgetSpec

    @model_validator(mode="after")
    def validate_request(self) -> "ExperimentRequest":
        if len(set(self.metrics)) != len(self.metrics):
            raise ValueError("Metrics must be unique")
        if "{input}" not in self.prompt_template:
            raise ValueError("The prompt template must contain {input}")
        return self


def render_prompt(template: str, case: Case) -> str:
    return template.replace("{input}", case.input).replace("{context}", case.context or "")


def load_cases(version: DatasetVersion) -> list[Case]:
    if not verify_integrity(version):
        raise DomainError(409, "integrity_mismatch")
    if version.manifest.get("scoring_spec_version") != SCORING_SPEC_VERSION:
        raise DomainError(409, "unsupported_scoring_spec")
    try:
        cases = [Case.model_validate({k: v for k, v in item.items() if k != "content_digest"})
                 for item in version.manifest["cases"]]
    except (AttributeError, TypeError, ValidationError):
        raise DomainError(409, "invalid_stored_manifest") from None
    if not cases or len({case.id for case in cases}) != len(cases):
        raise DomainError(409, "invalid_stored_manifest")
    return cases


def _frozen_version(session: Session, version_id: UUID) -> tuple[DatasetVersion, list[Case]]:
    version = session.get(DatasetVersion, version_id)
    if version is None:
        raise DomainError(404, "version_not_found")
    if version.state != "FROZEN":
        raise DomainError(409, "freeze_required")
    return version, load_cases(version)


def estimate_for(request: ExperimentRequest, case_count: int) -> dict:
    table = budget.PRICE_TABLES[request.budget.price_table_version]
    per_attempt = budget.worst_case_attempt_micro(table, request.execution.max_input_tokens,
                                                  request.execution.max_output_tokens)
    items = case_count * request.execution.repeats
    http = isinstance(request.target, HttpTargetSpec)
    evaluation_only = http and request.target.budget_mode == "evaluation-only"
    max_attempts = 1 if http else request.execution.max_attempts
    worst_total = items * max_attempts * per_attempt
    cap = request.budget.cap_micro_usd
    return {
        "cost_class": "evaluation-only" if evaluation_only else "estimated-upper-bound",
        "work_items": items, "max_attempts_per_item": max_attempts,
        "worst_case_attempt_micro": per_attempt, "worst_case_total_micro": worst_total,
        "worst_case_total_usd": None if evaluation_only else budget.usd(worst_total),
        "cap_micro": cap, "cap_usd": budget.usd(cap),
        "fully_funded": cap >= worst_total, "min_attempts_funded": cap // per_attempt,
        "can_dispatch_one_attempt": cap >= per_attempt,
        "price_table": table.as_dict(), "actual_billed_micro": None if evaluation_only else 0,
    }


def estimate(session: Session, request: ExperimentRequest) -> dict:
    _authorize_profile(request.target)
    _, cases = _frozen_version(session, request.dataset_version_id)
    result = estimate_for(request, len(cases))
    if result["work_items"] > MAX_WORK_ITEMS:
        raise DomainError(422, "too_many_work_items")
    return result


def _authorize_profile(target: TargetSpec | HttpTargetSpec) -> None:
    if isinstance(target, HttpTargetSpec):
        try:
            authorize_target(target)
        except HttpTargetError as error:
            raise DomainError(403 if error.code == "http_destination_denied" else 422, error.code) from None


def build_manifest(request: ExperimentRequest, version: DatasetVersion, cases: list[Case]) -> dict:
    estimated = estimate_for(request, len(cases))
    table = budget.PRICE_TABLES[request.budget.price_table_version]
    applicable = {m for m in request.metrics if any(METRIC_TASK[m] == case.task_type for case in cases)}
    if applicable != set(request.metrics):
        raise DomainError(422, "metric_without_applicable_cases")
    if isinstance(request.target, HttpTargetSpec):
        profile = request.target.model_dump(mode="json")
        target = {
            "adapter": request.target.adapter, "adapter_version": request.target.adapter_version, "mode": "http",
            "capabilities": {"network": True, "mode": "http", "reports_usage": "optional", "receipt_lookup": False,
                             "returns_simulated_output": False, "idempotency_header": request.target.idempotency_header},
            "profile": profile, "profile_digest": digest(profile),
        }
        evidence_class = "http-fixture-synthetic" if request.target.endpoint.startswith("http:") else "http-evaluation-only"
        provenance = "unknown" if request.target.budget_mode == "evaluation-only" else "simulated"
    else:
        target = {
            "adapter": ADAPTER, "adapter_version": ADAPTER_VERSION, "mode": "mock",
            "capabilities": capabilities(request.target.receipt_lookup),
            "scenario": request.target.scenario.model_dump(mode="json"),
            "scenario_digest": scenario_digest(request.target.scenario),
        }
        evidence_class, provenance = "mock-simulated", "simulated"
    return {
        "kind": "experiment-manifest", "manifest_version": MANIFEST_VERSION, "suite": SUITE,
        "evidence_class": evidence_class, "name": request.name,
        "dataset": {
            "dataset_key": version.dataset_key, "version": version.version, "version_id": str(version.id),
            "checksum": version.checksum, "case_count": len(cases),
            "case_digests": [{"id": item["id"], "content_digest": item["content_digest"]}
                             for item in version.manifest["cases"]],
        },
        "scoring": {"spec_version": SCORING_SPEC_VERSION, "evaluator_version": EVALUATOR_VERSION,
                    "metrics": list(request.metrics)},
        "prompt": {"template": request.prompt_template,
                   "digest": hashlib.sha256(request.prompt_template.encode()).hexdigest()},
        "target": target,
        "execution": request.execution.model_dump(mode="json") | {"max_attempts": estimated["max_attempts_per_item"]},
        "budget": {
            "currency": "USD", "unit": "micro-usd", "cap_micro": request.budget.cap_micro_usd,
            "price_table": table.as_dict(), "price_table_digest": digest(table.as_dict()),
            "cost_provenance": provenance, "estimate": {k: estimated[k] for k in (
                "work_items", "worst_case_attempt_micro", "worst_case_total_micro", "fully_funded")},
        },
        "provenance": {"software_version": SOFTWARE_VERSION, "created_via": "api",
                       "inference": "unknown" if evidence_class == "http-evaluation-only" else "none"},
    }


def create_experiment(session: Session, request: ExperimentRequest, idempotency_key: str) -> tuple[Experiment, bool]:
    """Returns (experiment, created). The caller owns the transaction. Manifest, job, ledger and work items
    commit together or not at all."""
    request_digest = digest(request.model_dump(mode="json"))
    session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": idempotency_key})
    existing = session.scalar(select(Experiment).where(Experiment.idempotency_key == idempotency_key))
    if existing is not None:
        if existing.request_digest != request_digest:
            raise DomainError(409, "idempotency_conflict")
        return existing, False
    _authorize_profile(request.target)
    version, cases = _frozen_version(session, request.dataset_version_id)
    estimated = estimate_for(request, len(cases))
    if estimated["work_items"] > MAX_WORK_ITEMS:
        raise DomainError(422, "too_many_work_items")
    if not estimated["can_dispatch_one_attempt"]:
        raise DomainError(422, "budget_below_one_attempt")
    manifest = build_manifest(request, version, cases)
    experiment = Experiment(
        id=uuid4(), idempotency_key=idempotency_key, request_digest=request_digest, manifest=manifest,
        manifest_checksum=digest(manifest), dataset_version_id=version.id,
    )
    session.add(experiment)
    session.flush()
    session.add(Job(experiment_id=experiment.id))
    session.add(BudgetAccount(experiment_id=experiment.id, cap_micro=request.budget.cap_micro_usd))
    session.flush()
    session.execute(insert(WorkItem), [
        {"id": uuid4(), "experiment_id": experiment.id, "case_id": case.id, "repeat_index": repeat,
         "stage": "target", "state": "PENDING"}
        for repeat in range(request.execution.repeats) for case in cases
    ])
    return experiment, True


def missing_evaluation(case: Case, metrics: list[str]) -> list[dict]:
    """Evidence for work that never produced output. Same T01 evaluator, MISSING evidence."""
    return [evaluate(m, case, Evidence(status="MISSING")).model_dump(mode="json") for m in metrics]


def cancel_experiment(session: Session, experiment_id: UUID, cases: dict[str, Case] | None = None) -> Job:
    """Serialized against dispatch admission by the job row lock."""
    job = session.scalar(select(Job).where(Job.experiment_id == experiment_id).with_for_update())
    if job is None:
        raise DomainError(404, "experiment_not_found")
    if job.state == "QUEUED":
        experiment = session.get(Experiment, experiment_id)
        version = session.get(DatasetVersion, experiment.dataset_version_id)
        # Cancelling must not depend on re-validating the dataset: parse the pinned cases without the integrity gate.
        by_id = cases or {c["id"]: Case.model_validate({k: v for k, v in c.items() if k != "content_digest"})
                          for c in version.manifest["cases"]}
        metrics = experiment.manifest["scoring"]["metrics"]
        items = session.scalars(select(WorkItem).where(WorkItem.experiment_id == experiment_id)).all()
        for item in items:
            item.state, item.evaluation = "CANCELLED", missing_evaluation(by_id[item.case_id], metrics)
        session.flush()
        job.state, job.finished_at, job.terminal_reason = "CANCELLED", func.now(), "cancelled_before_start"
        job.completion = "PARTIAL"
        job.cancel_requested_at = func.now()
    elif job.state == "RUNNING":
        job.state, job.cancel_requested_at = "CANCEL_REQUESTED", func.now()
        from evalops.instrument import Trace
        Trace().event(session, experiment_id, "cancel.requested", attrs={"evalops.cancel.reason": "operator_request"},
                      level="WARNING", status="cancel_requested")
    session.flush()
    session.refresh(job)
    return job


def progress(session: Session, experiment_id: UUID) -> dict:
    rows = {state: count for state, count in session.execute(
        select(WorkItem.state, func.count()).where(WorkItem.experiment_id == experiment_id).group_by(WorkItem.state))}
    total = sum(rows.values())
    done = sum(v for k, v in rows.items() if k not in ("PENDING", "IN_FLIGHT"))
    return {"total": total, "finished": done, "by_state": rows}


def job_view(job: Job) -> dict:
    def at(value):
        return value.astimezone(UTC) if isinstance(value, datetime) else value
    return {
        "state": job.state, "completion": job.completion, "terminal_reason": job.terminal_reason,
        "fence": job.fence, "lease_owner": job.lease_owner, "lease_expires_at": at(job.lease_expires_at),
        "created_at": at(job.created_at), "started_at": at(job.started_at), "finished_at": at(job.finished_at),
        "cancel_requested_at": at(job.cancel_requested_at),
    }


def attempt_view(attempt: Attempt, *, http: bool = False) -> dict:
    return {
        "attempt_id": attempt.id, "attempt_no": attempt.attempt_no, "state": attempt.state, "fence": attempt.fence,
        "target_status": attempt.target_status, "error_class": attempt.error_class, "output": attempt.output,
        "usage": attempt.usage, "latency_ms": attempt.latency_ms, "latency_provenance": "measured-wall" if http else "simulated",
        "reserved_micro": attempt.reserved_micro, "cost_micro": attempt.cost_micro,
        "cost_usd": budget.usd(attempt.cost_micro), "cost_provenance": attempt.cost_provenance or "NONE",
        "output_provenance": "external-http" if http else "simulated-mock", "reconciliation": attempt.reconciliation,
        "request_digest": attempt.request_digest,
        "settled_at": attempt.settled_at.astimezone(UTC) if attempt.settled_at else None,
    }


def case_evidence(session: Session, experiment_id: UUID, *, limit: int, offset: int, http: bool = False) -> list[dict]:
    items = session.scalars(
        select(WorkItem).where(WorkItem.experiment_id == experiment_id)
        .order_by(WorkItem.repeat_index, WorkItem.case_id).limit(limit).offset(offset)).all()
    attempts: dict[UUID, list[Attempt]] = {}
    if items:
        for attempt in session.scalars(select(Attempt).where(Attempt.work_item_id.in_([i.id for i in items]))
                                       .order_by(Attempt.attempt_no)):
            attempts.setdefault(attempt.work_item_id, []).append(attempt)
    return [{
        "work_item_id": item.id, "case_id": item.case_id, "repeat_index": item.repeat_index, "stage": item.stage,
        "state": item.state, "final_attempt_id": item.final_attempt_id, "evaluation": item.evaluation,
        "attempts": [attempt_view(a, http=http) for a in attempts.get(item.id, [])],
    } for item in items]


def aggregates(session: Session, experiment: Experiment) -> list[dict]:
    """T01 aggregate per metric and repeat. Not-run work counts as MISSING so coverage reflects it."""
    items = session.scalars(select(WorkItem).where(WorkItem.experiment_id == experiment.id)).all()
    out = []
    for metric in experiment.manifest["scoring"]["metrics"]:
        for repeat in sorted({item.repeat_index for item in items}):
            results = [Result.model_validate(r) for item in items if item.repeat_index == repeat
                       and item.evaluation for r in item.evaluation if r["metric"] == metric]
            if len(results) == len([i for i in items if i.repeat_index == repeat]):
                out.append({"repeat_index": repeat, **aggregate(metric, results).model_dump(mode="json")})
    return out


def report(session: Session, experiment_id: UUID, *, limit: int = 100, offset: int = 0) -> dict:
    experiment = session.get(Experiment, experiment_id)
    if experiment is None:
        raise DomainError(404, "experiment_not_found")
    job = session.get(Job, experiment_id)
    ledger = budget.ledger_view(session, experiment_id)
    return {
        "experiment_id": experiment.id, "manifest_checksum": experiment.manifest_checksum,
        "dataset": {k: experiment.manifest["dataset"][k] for k in ("dataset_key", "version", "version_id", "checksum")},
        "suite": SUITE, "evidence_class": experiment.manifest["evidence_class"],
        "evaluator": {"version": EVALUATOR_VERSION, "scoring_spec_version": SCORING_SPEC_VERSION,
                      "metrics": experiment.manifest["scoring"]["metrics"]},
        "job": job_view(job), "progress": progress(session, experiment_id), "budget": ledger,
        "telemetry": telemetry_export.summary(session, experiment_id),
        "aggregates": aggregates(session, experiment),
        "cases": case_evidence(session, experiment_id, limit=limit, offset=offset,
                               http=experiment.manifest["target"]["mode"] == "http"),
        "limit": limit, "offset": offset,
    }
