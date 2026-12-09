"""Experiment registry service: manifest, estimate, creation, cancellation and the evidence report."""

import hashlib
import re
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import Field, ValidationError, model_validator
from sqlalchemy import func, insert, or_, select, text
from sqlalchemy.orm import Session

from evalops import budget, telemetry_export
from evalops.database import (
    DatasetVersion,
    required,
    verify_integrity,
)
from evalops.datasets import SCORING_SPEC_VERSION, SUITE, Case, Contract, Key, digest
from evalops.evaluation import METRIC_TASK, Evidence, Metric, Result, aggregate, evaluate
from evalops.evaluation import VERSION as EVALUATOR_VERSION
from evalops.execution import (
    Attempt,
    BudgetAccount,
    CheckpointResume,
    DispatchCheckpoint,
    Experiment,
    Job,
    WorkItem,
)
from evalops.http_target import HttpTargetError, HttpTargetSpec, authorize_target
from evalops.llm_gateway import LlmTargetSpec, authorize_llm
from evalops.targets import ADAPTER, ADAPTER_VERSION, Scenario, capabilities, scenario_digest

SOFTWARE_VERSION = "0.2.0"
MANIFEST_VERSION = "1"
MAX_WORK_ITEMS = 1500
DEFAULT_TEMPLATE = "{input}"


class DomainError(Exception):
    def __init__(self, status: int, code: str):
        self.status, self.code = status, code


class TargetSpec(Contract):
    adapter: Literal["scripted-mock"] = "scripted-mock"
    adapter_version: Literal["1"] = "1"
    scenario: Scenario
    receipt_lookup: bool = True


class PromptAsset(Contract):
    """An exact, immutable prompt version. The manifest snapshots it, so later edits cannot change a run."""

    prompt_id: Key
    version: Key
    system: Annotated[str, Field(min_length=1, max_length=2_000)] | None = None
    template: Annotated[str, Field(min_length=1, max_length=4_000)]

    @model_validator(mode="after")
    def check_variables(self) -> "PromptAsset":
        if "{input}" not in self.template:
            raise ValueError("The prompt template must contain {input}")
        unknown = set(re.findall(r"\{([^{}]*)\}", self.template)) - {"input", "context"}
        if unknown:
            raise ValueError("Unknown template variable")
        return self

    def checksum(self) -> str:
        return digest({"prompt_id": self.prompt_id, "version": self.version, "system": self.system,
                       "template": self.template})


class ExecutionSpec(Contract):
    repeats: int = Field(default=1, ge=1, le=3)
    max_attempts: int = Field(default=2, ge=1, le=4)
    concurrency: int = Field(default=1, ge=1, le=4)
    max_input_tokens: int = Field(default=512, ge=1, le=32_000)
    max_output_tokens: int = Field(default=256, ge=1, le=8_000)
    attempt_timeout_ms: int = Field(default=1_000, ge=10, le=60_000)
    lease_ttl_seconds: int = Field(default=30, ge=5, le=600)
    dispatch_limit: int | None = Field(default=None, ge=1, le=1500)  # staged execution: first allowance

    @model_validator(mode="after")
    def lease_outlives_attempt(self) -> "ExecutionSpec":
        # The heartbeat leaves at least 2/3 of the TTL, and a send is refused unless the lease outlives it.
        if self.lease_ttl_seconds * 1000 < 3 * self.attempt_timeout_ms:
            raise ValueError("lease_ttl_seconds must be at least three times attempt_timeout_ms")
        return self


class BudgetSpec(Contract):
    cap_micro_usd: int = Field(gt=0, le=10_000_000_000)
    price_table_version: Literal["mock-price-v1"] = "mock-price-v1"
    approval_id: UUID | None = Field(default=None, strict=False)  # required for real-provider spend


class ExperimentRequest(Contract):
    name: Annotated[str, Field(min_length=1, max_length=120, pattern=r"^\S.*\S$|^\S$")]
    dataset_version_id: UUID = Field(strict=False)
    metrics: list[Metric] = Field(min_length=1, max_length=4)
    prompt_template: Annotated[str, Field(min_length=1, max_length=4_000)] = DEFAULT_TEMPLATE
    prompt: PromptAsset | None = None
    target: TargetSpec | HttpTargetSpec | LlmTargetSpec
    execution: ExecutionSpec = Field(default_factory=ExecutionSpec)
    budget: BudgetSpec

    @model_validator(mode="after")
    def validate_request(self) -> "ExperimentRequest":
        if len(set(self.metrics)) != len(self.metrics):
            raise ValueError("Metrics must be unique")
        if "{input}" not in self.prompt_template:
            raise ValueError("The prompt template must contain {input}")
        if self.prompt is not None and self.prompt_template != DEFAULT_TEMPLATE:
            raise ValueError("Use either prompt or prompt_template")
        if isinstance(self.target, LlmTargetSpec) and self.prompt is None:
            raise ValueError("A model target requires a versioned prompt")
        if self.prompt is not None and self.prompt.system and not isinstance(self.target, LlmTargetSpec):
            raise ValueError("A system prompt requires a model target")
        return self


def render_prompt(template: str, case: Case) -> str:
    values = {"{input}": case.input, "{context}": case.context or ""}
    return re.sub(r"\{input\}|\{context\}", lambda match: values[match.group(0)], template)


def refuse_erased(version: DatasetVersion) -> None:
    """A version that held erased content is excluded from every later use. Checked before the checksum."""
    if isinstance(version.manifest, dict) and version.manifest.get("erased"):
        raise DomainError(409, "dataset_content_erased")


def load_cases(version: DatasetVersion) -> list[Case]:
    refuse_erased(version)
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


def intact_cases(version: DatasetVersion) -> dict[str, dict]:
    """Every path that reads case content goes through the checksum, so tampered content is never used or shown."""
    refuse_erased(version)
    if not verify_integrity(version):
        raise DomainError(409, "integrity_mismatch")
    return {case["id"]: case for case in version.manifest["cases"]}


def _frozen_version(session: Session, version_id: UUID) -> tuple[DatasetVersion, list[Case]]:
    version = session.get(DatasetVersion, version_id)
    if version is None:
        raise DomainError(404, "version_not_found")
    if version.state != "FROZEN":
        raise DomainError(409, "freeze_required")
    return version, load_cases(version)


def _price_table(request: ExperimentRequest) -> budget.PriceTable:
    if isinstance(request.target, LlmTargetSpec):
        pricing = request.target.pricing
        inp, out = pricing.micro_per_mtok()
        return budget.PriceTable(pricing.version, inp, out, synthetic=False)
    return budget.PRICE_TABLES[request.budget.price_table_version]


def estimate_for(request: ExperimentRequest, case_count: int) -> dict:
    table = _price_table(request)
    per_attempt = budget.worst_case_attempt_micro(table, request.execution.max_input_tokens,
                                                  request.execution.max_output_tokens)
    items = case_count * request.execution.repeats
    llm = isinstance(request.target, LlmTargetSpec)
    http = isinstance(request.target, (HttpTargetSpec, LlmTargetSpec))
    evaluation_only = isinstance(request.target, HttpTargetSpec) and request.target.budget_mode == "evaluation-only"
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
        "price_table": table.as_dict(), "actual_billed_micro": None if evaluation_only or llm else 0,
        **({"pricing_snapshot": request.target.pricing.model_dump(mode="json"),
            "input_bound": "bytes plus framing, conservative for byte-level tokenizers"}
           if isinstance(request.target, LlmTargetSpec) else {}),
    }


def estimate(session: Session, request: ExperimentRequest) -> dict:
    _authorize_profile(request.target)
    _, cases = _frozen_version(session, request.dataset_version_id)
    result = estimate_for(request, len(cases))
    if result["work_items"] > MAX_WORK_ITEMS:
        raise DomainError(422, "too_many_work_items")
    return result


def _authorize_profile(target: TargetSpec | HttpTargetSpec | LlmTargetSpec) -> None:
    if isinstance(target, LlmTargetSpec):
        try:
            authorize_llm(target)
        except HttpTargetError as error:
            denied = error.code in ("llm_destination_denied", "llm_model_not_approved")
            raise DomainError(403 if denied else 422, error.code) from None
    if isinstance(target, HttpTargetSpec):
        try:
            authorize_target(target)
        except HttpTargetError as error:
            raise DomainError(403 if error.code == "http_destination_denied" else 422, error.code) from None


def build_manifest(request: ExperimentRequest, version: DatasetVersion, cases: list[Case]) -> dict:
    estimated = estimate_for(request, len(cases))
    table = _price_table(request)
    applicable = {m for m in request.metrics if any(METRIC_TASK[m] == case.task_type for case in cases)}
    if applicable != set(request.metrics):
        raise DomainError(422, "metric_without_applicable_cases")
    prompt: dict = {"template": request.prompt_template,
              "digest": hashlib.sha256(request.prompt_template.encode()).hexdigest()}
    if request.prompt is not None:
        if "{context}" in request.prompt.template and any(not case.context for case in cases):
            raise DomainError(422, "prompt_missing_context")
        prompt = {"template": request.prompt.template, "digest": request.prompt.checksum(),
                  "prompt_id": request.prompt.prompt_id, "version": request.prompt.version,
                  "system": request.prompt.system}
    pricing_snapshot = None
    if isinstance(request.target, LlmTargetSpec):
        profile = request.target.model_dump(mode="json")
        target = {
            "adapter": request.target.adapter, "adapter_version": request.target.adapter_version, "mode": "llm",
            "capabilities": {"network": True, "mode": "llm", "provider": request.target.provider,
                             "reports_usage": "required-for-settlement", "receipt_lookup": False,
                             "returns_simulated_output": False, "idempotency": "none-documented",
                             "provider_fallback": "disabled", "determinism": "not-guaranteed"},
            "profile": profile, "profile_digest": digest(profile),
        }
        fixture = request.target.endpoint.startswith("http:")
        evidence_class = "llm-fixture-synthetic" if fixture else "llm-real-inference"
        provenance = "provider-metered"
        pricing_snapshot = profile["pricing"]
    elif isinstance(request.target, HttpTargetSpec):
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
        "prompt": prompt,
        "target": target,
        "execution": request.execution.model_dump(mode="json", exclude_none=True)
        | {"max_attempts": estimated["max_attempts_per_item"]},
        "budget": {
            "currency": "USD", "unit": "micro-usd", "cap_micro": request.budget.cap_micro_usd,
            **({"approval_id": str(request.budget.approval_id)} if request.budget.approval_id else {}),
            "price_table": table.as_dict(), "price_table_digest": digest(table.as_dict()),
            "cost_provenance": provenance, "pricing_snapshot": pricing_snapshot, "estimate": {k: estimated[k] for k in (
                "work_items", "worst_case_attempt_micro", "worst_case_total_micro", "fully_funded")},
        },
        "provenance": {"software_version": SOFTWARE_VERSION, "created_via": "api",
                       "inference": ("provider" if evidence_class == "llm-real-inference"
                                    else "unknown" if evidence_class == "http-evaluation-only" else "none")},
    }


def create_experiment(session: Session, request: ExperimentRequest, idempotency_key: str) -> tuple[Experiment, bool]:
    """Returns (experiment, created). The caller owns the transaction. Manifest, job, ledger and work items
    commit together or not at all."""
    dumped = request.model_dump(mode="json")
    # Fields added later are dropped when unset, so the digest of every earlier request is unchanged.
    for section, field in (("execution", "dispatch_limit"), ("budget", "approval_id")):
        if dumped[section].get(field) is None:
            dumped[section].pop(field, None)
    request_digest = digest(dumped)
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
    from evalops import approvals
    approvals.check_new_experiment(session, request, manifest, len(cases))
    experiment = Experiment(
        id=uuid4(), idempotency_key=idempotency_key, request_digest=request_digest, manifest=manifest,
        manifest_checksum=digest(manifest), dataset_version_id=version.id,
    )
    session.add(experiment)
    session.flush()
    approvals.bind(session, experiment.id, request.budget.approval_id)
    session.add(Job(experiment_id=experiment.id))
    session.add(BudgetAccount(experiment_id=experiment.id, cap_micro=request.budget.cap_micro_usd))
    if request.execution.dispatch_limit is not None:
        session.add(DispatchCheckpoint(experiment_id=experiment.id, dispatch_limit=request.execution.dispatch_limit,
                                       allowance=request.execution.dispatch_limit))
    session.flush()
    session.execute(insert(WorkItem), [
        {"id": uuid4(), "experiment_id": experiment.id, "case_id": case.id, "repeat_index": repeat,
         "stage": "target", "state": "PENDING"}
        for repeat in range(request.execution.repeats) for case in cases
    ])
    return experiment, True


def missing_evaluation(case: Case, metrics: list[Metric]) -> list[dict]:
    """Evidence for work that never produced output. Same T01 evaluator, MISSING evidence."""
    return [evaluate(m, case, Evidence(status="MISSING")).model_dump(mode="json") for m in metrics]


def cancel_experiment(session: Session, experiment_id: UUID, cases: dict[str, Case] | None = None) -> Job:
    """Serialized against dispatch admission by the job row lock."""
    job = session.scalar(select(Job).where(Job.experiment_id == experiment_id).with_for_update())
    if job is None:
        raise DomainError(404, "experiment_not_found")
    if job.state == "QUEUED":
        experiment = required(session.get(Experiment, experiment_id))
        version = required(session.get(DatasetVersion, experiment.dataset_version_id))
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
    elif job.state == "PAUSED":
        # A paused experiment holds no lease. Its pending cases never ran, so they are cancelled, not failed.
        experiment = required(session.get(Experiment, experiment_id))
        version = required(session.get(DatasetVersion, experiment.dataset_version_id))
        by_id = cases or {c["id"]: Case.model_validate({k: v for k, v in c.items() if k != "content_digest"})
                          for c in version.manifest["cases"]}
        metrics = experiment.manifest["scoring"]["metrics"]
        for item in session.scalars(select(WorkItem).where(WorkItem.experiment_id == experiment_id,
                                                           WorkItem.state == "PENDING")):
            item.state, item.evaluation = "CANCELLED", missing_evaluation(by_id[item.case_id], metrics)
        session.flush()
        job.state, job.finished_at, job.terminal_reason = "CANCELLED", func.now(), "cancelled_while_paused"
        job.completion = "PARTIAL"
        job.cancel_requested_at = func.now()
        session.flush()
        from evalops.instrument import Trace
        Trace().finish(session, experiment_id, job.fence, job_state="CANCELLED", completion="PARTIAL", level="WARNING",
                       status="cancelled_while_paused")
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
        "response_meta": attempt.response_meta,
        "request_digest": attempt.request_digest,
        "settled_at": attempt.settled_at.astimezone(UTC) if attempt.settled_at else None,
    }


def _case_filter(experiment_id: UUID, status: str | None, query: str | None) -> list:
    """`status` matches a work item state or any evaluator result status. Filtering happens before pagination."""
    conditions = [WorkItem.experiment_id == experiment_id]
    if status:
        conditions.append(or_(WorkItem.state == status, WorkItem.evaluation.contains([{"status": status}])))
    if query:
        conditions.append(WorkItem.case_id.contains(query, autoescape=True))
    return conditions


def case_count(session: Session, experiment_id: UUID, *, status: str | None = None, query: str | None = None) -> int:
    return required(session.scalar(select(func.count()).select_from(WorkItem).where(*_case_filter(experiment_id, status, query))))


def case_evidence(session: Session, experiment_id: UUID, *, limit: int, offset: int, http: bool = False,
                  status: str | None = None, query: str | None = None) -> list[dict]:
    items = session.scalars(
        select(WorkItem).where(*_case_filter(experiment_id, status, query))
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


def llm_summary(session: Session, experiment: Experiment, ledger: dict) -> dict:
    """Operational facts of a real-provider run. Descriptive only: no ranking, no significance claim."""
    attempts = session.scalars(select(Attempt).where(Attempt.experiment_id == experiment.id)).all()
    sent = [a for a in attempts if a.state != "ABANDONED_UNSENT"]
    usage = [a.usage for a in sent if a.usage]
    latencies = sorted(a.latency_ms for a in sent if a.latency_ms is not None)
    items = session.scalars(select(WorkItem).where(WorkItem.experiment_id == experiment.id)).all()
    results = [r for item in items for r in (item.evaluation or []) if r["status"] != "N/A"]
    operational = sum(1 for r in results if r["status"] in ("TARGET_ERROR", "EVALUATOR_ERROR", "MISSING"))
    evaluated = {item.id for item in items if any(r["status"] in ("PASS", "FAIL") for r in item.evaluation or [])}
    spent = ledger["spent_micro"] + ledger["overrun_micro"]  # actual settled cost, overrun included
    return {
        "model": experiment.manifest["target"]["profile"]["model"],
        "returned_models": sorted({a.response_meta["returned_model"] for a in sent
                                   if a.response_meta and a.response_meta.get("returned_model")}),
        "serving_providers": sorted({a.response_meta["serving_provider"] for a in sent
                                     if a.response_meta and a.response_meta.get("serving_provider")}),
        "provider_identity_unavailable": sum(1 for a in sent if a.response_meta
                                             and a.response_meta.get("provider_identity") == "unavailable"),
        "attempts_sent": len(sent), "input_tokens": sum(u["input_tokens"] for u in usage),
        "output_tokens": sum(u["output_tokens"] for u in usage), "attempts_without_usage": len(sent) - len(usage),
        "latency_ms": {"mean": round(sum(latencies) / len(latencies), 1) if latencies else None,
                       "median": latencies[len(latencies) // 2] if latencies else None,
                       "max": latencies[-1] if latencies else None, "provenance": "measured-wall"},
        "operational_error_rate": operational / len(results) if results else None,
        "cases_evaluated": len(evaluated),
        "spent_micro": spent, "spent_usd": budget.usd(spent), "overrun_micro": ledger["overrun_micro"],
        "liability_micro": ledger["liability_micro"], "budget_breach": ledger["budget_breach"],
        "held_unknown_micro": ledger["held_unknown_micro"],
        "cost_per_evaluated_case_micro": spent // len(evaluated) if evaluated and not ledger["unreconciled_holds"] else None,
        "cost_per_case_note": "undefined while unreconciled holds exist" if ledger["unreconciled_holds"] else None,
        "exceeds_reservation_attempts": sum(1 for a in sent if a.response_meta
                                            and (a.response_meta.get("cost") or {}).get("exceeds_reservation")),
        "cost_mismatch_attempts": sum(1 for a in sent if a.response_meta
                                      and (a.response_meta.get("cost") or {}).get("difference_micro") not in (None, 0)),
        "claim": "descriptive evidence for this run only, not a model ranking",
    }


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
        "job": job_view(required(job)), "progress": progress(session, experiment_id), "budget": ledger,
        "telemetry": telemetry_export.summary(session, experiment_id),
        "aggregates": aggregates(session, experiment),
        **({"checkpoint": view} if (view := checkpoint_view(session, experiment)) is not None else {}),
        **({"llm_summary": llm_summary(session, experiment, ledger)} if experiment.manifest["target"]["mode"] == "llm" else {}),
        "cases": case_evidence(session, experiment_id, limit=limit, offset=offset,
                               http=experiment.manifest["target"]["mode"] in ("http", "llm")),
        "limit": limit, "offset": offset,
    }


# ---- staged execution checkpoint ------------------------------------------------------------------------------
RESUME_CONFIRMATION = "resume-checkpoint"


def dispatched_count(session: Session, experiment_id: UUID) -> int:
    """Attempts that count against the allowance: everything except a request proven never sent."""
    return session.scalar(select(func.count()).where(Attempt.experiment_id == experiment_id,
                                                     Attempt.state != "ABANDONED_UNSENT")) or 0


def _model_ok(requested: str, returned: str | None) -> bool:
    """The same model, or the same model with a dated snapshot suffix. A different model that merely shares a prefix
    (gpt-4 versus gpt-4-turbo) is a mismatch."""
    return returned is not None and re.fullmatch(
        re.escape(requested) + r"(-(\d{4}(-\d{2}){0,2}|\d{8}))?", returned) is not None


def checkpoint_blockers(session: Session, experiment: Experiment) -> list[str]:
    """Reasons a paused experiment must not continue. Wrong answers are not among them: only provider, cost and
    routing evidence that needs a human decision."""
    blockers = []
    from evalops import approvals
    stale = approvals.dispatch_problem(session, experiment.manifest, experiment.id)
    if stale is not None:  # resuming would only block every pending case: renew the approval first
        blockers.append("approval_invalid")
    account = required(session.get(BudgetAccount, experiment.id))
    if account.overrun_micro > 0 or account.spent_micro + account.held_micro + account.overrun_micro > account.cap_micro:
        blockers.append("overrun")
    attempts = session.scalars(select(Attempt).where(Attempt.experiment_id == experiment.id,
                                                     Attempt.state != "ABANDONED_UNSENT")).all()
    if any(a.reconciliation is None and (a.state == "AMBIGUOUS" or (a.state == "SETTLED" and a.cost_provenance == "UNKNOWN"))
           for a in attempts):
        blockers.append("unreconciled_holds")
    # An attempt the owner already reconciled has been reviewed, so it no longer blocks.
    if any((a.target_status in ("ERROR", "TIMEOUT") or a.state == "AMBIGUOUS") and a.reconciliation is None
           for a in attempts):
        blockers.append("operational_failure")
    if experiment.manifest["target"]["mode"] == "llm":
        requested = experiment.manifest["target"]["profile"]["model"]
        ok = [a for a in attempts if a.target_status == "OK"]
        meta = [a.response_meta or {} for a in ok]
        if any(m.get("returned_model") and not _model_ok(requested, m["returned_model"]) for m in meta):
            blockers.append("model_mismatch")
        if any(a.reconciliation is None and (not m.get("returned_model") or a.usage is None)
               for m, a in zip(meta, ok, strict=True)):
            blockers.append("response_evidence_missing")
    return blockers


def checkpoint_view(session: Session, experiment: Experiment) -> dict | None:
    checkpoint = session.get(DispatchCheckpoint, experiment.id)
    if checkpoint is None:
        return None
    job = required(session.get(Job, experiment.id))
    used = dispatched_count(session, experiment.id)
    pending = session.scalar(select(func.count()).where(WorkItem.experiment_id == experiment.id,
                                                        WorkItem.state == "PENDING")) or 0
    resumes = session.scalars(select(CheckpointResume).where(CheckpointResume.experiment_id == experiment.id)
                              .order_by(CheckpointResume.resume_no)).all()
    return {
        "dispatch_limit": checkpoint.dispatch_limit, "allowance": checkpoint.allowance, "dispatched": used,
        "remaining_allowance": max(checkpoint.allowance - used, 0), "pending_cases": pending,
        "state": "ACTIVE" if job.state in ("QUEUED", "RUNNING", "CANCEL_REQUESTED") else job.state,
        "job_state": job.state, "resumes": checkpoint.resumes,
        "blockers": checkpoint_blockers(session, experiment) if job.state == "PAUSED" else [],
        "audit": [{"resume_no": r.resume_no, "actor": r.actor, "reason": r.reason, "dispatched_at_resume": r.dispatched_at_resume,
                   "allowance_before": r.allowance_before, "allowance_after": r.allowance_after,
                   "at": r.created_at.astimezone(UTC)} for r in resumes],
    }


def resume_checkpoint(session: Session, experiment_id: UUID, *, actor: str, reason: str, additional: int,
                      expected_dispatched: int, key: str, approval_id: UUID | None = None) -> tuple[CheckpointResume, bool]:
    """One audited resume. The caller owns the transaction. Returns (record, created)."""
    request_digest = digest({"actor": actor, "reason": reason, "additional": additional,
                             "expected_dispatched": expected_dispatched,
                             **({"approval_id": str(approval_id)} if approval_id else {})})
    job = session.scalar(select(Job).where(Job.experiment_id == experiment_id).with_for_update())
    if job is None:
        raise DomainError(404, "experiment_not_found")
    checkpoint = session.scalar(select(DispatchCheckpoint).where(DispatchCheckpoint.experiment_id == experiment_id)
                                .with_for_update().execution_options(populate_existing=True))
    if checkpoint is None:
        raise DomainError(409, "no_checkpoint")
    existing = session.scalar(select(CheckpointResume).where(CheckpointResume.experiment_id == experiment_id,
                                                             CheckpointResume.idempotency_key == key))
    if existing is not None:
        if existing.request_digest != request_digest:
            raise DomainError(409, "idempotency_conflict")
        return existing, False
    if job.state != "PAUSED":
        raise DomainError(409, {"CANCELLED": "experiment_cancelled", "CANCEL_REQUESTED": "experiment_cancelled",
                                "COMPLETED": "experiment_finished", "FAILED": "experiment_finished",
                                "INTERRUPTED": "experiment_finished"}.get(job.state, "not_paused"))
    used = dispatched_count(session, experiment_id)
    if used != expected_dispatched:
        raise DomainError(409, "checkpoint_state_changed")
    experiment = required(session.get(Experiment, experiment_id))
    if approval_id is not None:
        from evalops import approvals
        waiting = session.scalar(select(func.count()).where(WorkItem.experiment_id == experiment_id,
                                                            WorkItem.state == "PENDING")) or 0
        approvals.renew(session, experiment_id, experiment.manifest, approval_id, waiting)
    blockers = checkpoint_blockers(session, experiment)
    if blockers:
        raise DomainError(409, f"resume_blocked_{blockers[0]}")
    pending = session.scalar(select(func.count()).where(WorkItem.experiment_id == experiment_id,
                                                        WorkItem.state == "PENDING")) or 0
    if additional > pending:
        raise DomainError(422, "additional_exceeds_pending")
    before = checkpoint.allowance
    checkpoint.allowance = before + additional
    checkpoint.resumes += 1
    record = CheckpointResume(
        experiment_id=experiment_id, resume_no=checkpoint.resumes, idempotency_key=key, request_digest=request_digest,
        actor=actor, reason=reason, dispatched_at_resume=used, allowance_before=before,
        allowance_after=checkpoint.allowance)
    session.add(record)
    session.flush()
    job.state = "QUEUED"
    session.flush()
    from evalops.instrument import Trace
    Trace().event(session, experiment_id, "checkpoint.resumed", checkpoint.resumes, level="WARNING",
                  status="resumed")
    return record, True


ACKNOWLEDGE_CONFIRMATION = "acknowledge-attempt"


def acknowledge_attempt(session: Session, experiment_id: UUID, attempt_id: UUID, *, actor: str, reason: str) -> Attempt:
    """Record that the owner reviewed a failed or evidence-poor attempt whose money is already final.

    A held attempt is not handled here: its cost is open and goes through reconciliation. This writes no ledger event,
    changes no outcome and never resends. It only closes the review, so a paused experiment can be resumed.
    """
    attempt = session.execute(select(Attempt).where(Attempt.id == attempt_id, Attempt.experiment_id == experiment_id)
                              .with_for_update().execution_options(populate_existing=True)).scalar_one_or_none()
    if attempt is None:
        raise DomainError(404, "attempt_not_found")
    record = {"resolution": "ACKNOWLEDGED", "actual_micro": None, "actor": actor, "reason": reason,
              "provenance": "operator-declared"}
    if attempt.reconciliation is not None:
        if attempt.reconciliation == record:
            return attempt
        raise DomainError(409, "already_reconciled")
    if attempt.state == "INTENT":
        raise DomainError(409, "attempt_in_flight")
    if attempt.state == "AMBIGUOUS" or attempt.cost_provenance == "UNKNOWN":
        raise DomainError(409, "attempt_is_held_use_reconcile")
    meta = attempt.response_meta or {}
    experiment = required(session.get(Experiment, experiment_id))
    evidence_missing = (experiment.manifest["target"]["mode"] == "llm" and attempt.target_status == "OK"
                        and (not meta.get("returned_model") or attempt.usage is None))
    if attempt.target_status not in ("ERROR", "TIMEOUT") and not evidence_missing:
        raise DomainError(409, "nothing_to_acknowledge")
    attempt.reconciliation = record
    session.flush()
    return attempt
