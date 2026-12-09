"""T03 domain service shared by the API and the CLI: evidence snapshots, baselines, policies and gate reports."""

from uuid import UUID, uuid4

from pydantic import Field
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from evalops import budget, telemetry_export
from evalops.database import (
    DatasetVersion,
    required,
)
from evalops.datasets import Contract, Key, digest
from evalops.evaluation import VERSION as EVALUATOR_VERSION
from evalops.execution import Experiment, Job, WorkItem
from evalops.experiments import SOFTWARE_VERSION, DomainError, intact_cases
from evalops.gates import EXIT_CODES, EXIT_ERROR, GatePolicy, evaluate_gate, policy_checksum, report_digest
from evalops.regression import EVIDENCE_VERSION
from evalops.release_models import BaselineApproval, GatePolicyRow, GateReport

CONFIRMATION = "approve-baseline"


class ApprovalRequest(Contract):
    scope_key: Key
    experiment_id: UUID = Field(strict=False)
    actor: str = Field(min_length=1, max_length=120, pattern=r"^\S.*$")
    reason: str = Field(min_length=3, max_length=2000)
    purpose: str = Field(pattern=r"^(release-baseline|test-fixture-setup)$")
    expected_predecessor_id: UUID | None = Field(default=None, strict=False)
    confirm: str


def build_evidence(session: Session, experiment_id: UUID) -> dict:
    """Immutable, canonical snapshot of a finished experiment. Same terminal experiment, same snapshot."""
    experiment = session.get(Experiment, experiment_id)
    if experiment is None:
        raise DomainError(404, "experiment_not_found")
    job = required(session.get(Job, experiment_id))
    if job.state in ("QUEUED", "RUNNING", "CANCEL_REQUESTED", "PAUSED"):
        raise DomainError(409, "experiment_not_finished")
    manifest = experiment.manifest
    version = required(session.get(DatasetVersion, experiment.dataset_version_id))
    stored = intact_cases(version)
    if version.checksum != manifest["dataset"]["checksum"]:
        raise DomainError(409, "dataset_checksum_mismatch")
    critical = {case_id: bool(case.get("critical")) for case_id, case in stored.items()}
    items = session.scalars(select(WorkItem).where(WorkItem.experiment_id == experiment_id)).all()
    results = []
    for item in sorted(items, key=lambda i: (i.repeat_index, i.case_id)):
        for r in item.evaluation or []:
            results.append({
                "case_id": item.case_id, "repeat_index": item.repeat_index, "item_state": item.state,
                "metric": r["metric"], "status": r["status"], "score": r["score"], "numerator": r["numerator"],
                "denominator": r["denominator"], "reason": r["reason"], "failed_paths": r["failed_paths"],
                "suite": r["suite"], "version": r["version"],
            })
    ledger = budget.ledger_view(session, experiment_id)
    execution, target = manifest["execution"], manifest["target"]
    target_axis = {"adapter": target["adapter"], "adapter_version": target["adapter_version"]}
    if target["mode"] == "http":
        target_axis |= {"target_id": target["profile"]["target_id"], "revision": target["profile"]["revision"],
                        "profile_digest": target["profile_digest"]}
    elif target["mode"] == "llm":
        target_axis |= {"provider": target["profile"]["provider"], "model": target["profile"]["model"],
                        "profile_digest": target["profile_digest"]}
    else:
        target_axis["scenario_digest"] = target["scenario_digest"]
    snapshot = {
        "evidence_version": EVIDENCE_VERSION, "experiment_id": str(experiment_id),
        "manifest_checksum": experiment.manifest_checksum, "suite": manifest["suite"],
        "evidence_class": manifest["evidence_class"], "mode": target["mode"],
        "job": {"state": job.state, "completion": job.completion, "terminal_reason": job.terminal_reason},
        "dataset": {k: manifest["dataset"][k] for k in ("dataset_key", "version", "checksum")},
        "cases": [{"case_id": c["id"], "content_digest": c["content_digest"], "critical": critical[c["id"]]}
                  for c in sorted(version.manifest["cases"], key=lambda c: c["id"])],
        "scoring": manifest["scoring"],
        "controls": {"repeats": execution["repeats"], "max_input_tokens": execution["max_input_tokens"],
                     "max_output_tokens": execution["max_output_tokens"]},
        "axes": {"target": target_axis,
                 "prompt": {"digest": manifest["prompt"]["digest"]}},
        "operational": {k: execution[k] for k in ("max_attempts", "attempt_timeout_ms", "concurrency", "lease_ttl_seconds")}
        | {"cap_micro": manifest["budget"]["cap_micro"], "price_table_digest": manifest["budget"]["price_table_digest"]},
        "results": results,
        "cost": {"simulated_spent_micro": ledger["simulated_spent_micro"], "held_unknown_micro": ledger["held_unknown_micro"],
                 "unreconciled_holds": ledger["unreconciled_holds"], "actual_billed_micro": ledger["actual_billed_micro"],
                 "spent_micro": ledger.get("spent_micro"),
                 **({"overrun_micro": ledger["overrun_micro"], "liability_micro": ledger["liability_micro"],
                     "budget_breach": ledger["budget_breach"]} if target["mode"] == "llm" else {})},
        "built_by": SOFTWARE_VERSION, "evaluator_version": EVALUATOR_VERSION,
    }
    snapshot["evidence_digest"] = digest(snapshot)
    return snapshot


# ---- policies ------------------------------------------------------------------------------------------------
def register_policy(session: Session, policy: GatePolicy) -> tuple[GatePolicyRow, bool]:
    checksum = policy_checksum(policy)
    session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 1))"), {"k": f"policy:{policy.policy_key}"})
    row = session.scalar(select(GatePolicyRow).where(GatePolicyRow.policy_key == policy.policy_key,
                                                     GatePolicyRow.version == policy.version))
    if row is not None:
        if row.checksum != checksum:
            raise DomainError(409, "policy_version_conflict")
        return row, False
    row = GatePolicyRow(id=uuid4(), policy_key=policy.policy_key, version=policy.version, checksum=checksum,
                        kind=policy.kind, body=policy.model_dump(mode="json"))
    session.add(row)
    session.flush()
    return row, True


def load_policy(session: Session, key: str, version: int) -> tuple[GatePolicyRow, GatePolicy]:
    row = session.scalar(select(GatePolicyRow).where(GatePolicyRow.policy_key == key, GatePolicyRow.version == version))
    if row is None:
        raise DomainError(404, "policy_not_found")
    policy = GatePolicy.model_validate(row.body)
    if policy_checksum(policy) != row.checksum:
        raise DomainError(409, "policy_integrity_mismatch")
    return row, policy


# ---- baselines -----------------------------------------------------------------------------------------------
def current_approval(session: Session, scope_key: str) -> BaselineApproval | None:
    return session.scalar(select(BaselineApproval).where(BaselineApproval.scope_key == scope_key)
                          .order_by(BaselineApproval.revision.desc()).limit(1))


def approve_baseline(session: Session, request: ApprovalRequest) -> BaselineApproval:
    """The only code path that creates an approval. It needs an explicit actor, reason, confirmation phrase and the
    expected predecessor. Nothing calls it automatically, a passing run never approves itself."""
    if request.confirm != CONFIRMATION:
        raise DomainError(422, "confirmation_required")
    session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 2))"), {"k": f"baseline:{request.scope_key}"})
    current = current_approval(session, request.scope_key)  # None before the first approval of a scope
    if (current.id if current else None) != request.expected_predecessor_id:
        raise DomainError(409, "predecessor_conflict")
    evidence = build_evidence(session, request.experiment_id)
    if evidence["mode"] in ("http", "llm") and request.purpose != "test-fixture-setup":
        raise DomainError(409, f"{evidence['mode']}_evidence_not_release_eligible")
    if evidence["job"] != {"state": "COMPLETED", "completion": "COMPLETE", "terminal_reason": evidence["job"]["terminal_reason"]}:
        raise DomainError(409, "baseline_evidence_incomplete")
    if evidence["cost"]["unreconciled_holds"]:
        raise DomainError(409, "baseline_has_unreconciled_cost")
    if evidence["cost"].get("overrun_micro"):
        raise DomainError(409, "baseline_has_budget_breach")
    row = BaselineApproval(
        id=uuid4(), scope_key=request.scope_key, revision=(current.revision if current else 0) + 1,
        predecessor_id=current.id if current else None, experiment_id=request.experiment_id,
        manifest_checksum=evidence["manifest_checksum"], evidence=evidence, evidence_digest=evidence["evidence_digest"],
        purpose=request.purpose, actor=request.actor, reason=request.reason)
    try:
        with session.begin_nested():
            session.add(row)
            session.flush()
    except IntegrityError:
        raise DomainError(409, "predecessor_conflict") from None
    session.refresh(row)
    return row


def approval_meta(row: BaselineApproval) -> dict:
    return {"approval_id": str(row.id), "scope_key": row.scope_key, "revision": row.revision,
            "experiment_id": str(row.experiment_id), "manifest_checksum": row.manifest_checksum,
            "evidence_digest": row.evidence_digest, "purpose": row.purpose, "actor": row.actor,
            "approved_at": row.approved_at.isoformat(), "predecessor_id": str(row.predecessor_id) if row.predecessor_id else None}


def approval_view(session: Session, row: BaselineApproval) -> dict:
    current = required(current_approval(session, row.scope_key))
    return {**approval_meta(row), "reason": row.reason, "superseded": current.id != row.id,
            "superseded_by": None if current.id == row.id else str(current.id), "evidence_class": row.evidence["evidence_class"]}


# ---- gates -----------------------------------------------------------------------------------------------
def _fingerprint(report: dict) -> dict:
    """Replay identity: everything except the volatile approval timestamp."""
    clone = {**report}
    clone["baseline"] = {k: v for k, v in report["baseline"].items() if k != "approved_at"}
    return clone


def evaluate_candidate(session: Session, *, scope_key: str | None, approval_id: UUID | None, candidate_id: UUID,
                       policy_key: str, policy_version: int) -> tuple[dict, bool]:
    """Returns (report, created). A scope without any approval is INCONCLUSIVE and nothing is persisted."""
    policy_row, policy = load_policy(session, policy_key, policy_version)
    candidate = build_evidence(session, candidate_id)  # an unknown or unfinished candidate is an error, never INCONCLUSIVE
    if approval_id is not None:
        approval = session.get(BaselineApproval, approval_id)
        if approval is None:
            raise DomainError(404, "baseline_not_found")
    else:
        approval = current_approval(session, required(scope_key))  # callers give an approval id or a scope
    if approval is None:
        return {"gate_version": "1", "verdict": "INCONCLUSIVE", "exit_code": EXIT_CODES["INCONCLUSIVE"], "rejected": False,
                "persisted": False, "release_eligible": False, "reasons": ["baseline_missing"], "scope_key": scope_key,
                "policy_checksum": policy_row.checksum, "rules": []}, False
    session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 3))"),
                    {"k": f"gate:{approval.id}:{candidate_id}:{policy_row.id}"})
    existing = session.scalar(select(GateReport).where(
        GateReport.baseline_approval_id == approval.id, GateReport.candidate_experiment_id == candidate_id,
        GateReport.policy_id == policy_row.id))
    if existing is not None:
        return report_view(session, existing), False
    try:
        report = evaluate_gate(approval.evidence, candidate, policy, baseline_meta=approval_meta(approval))
    except ValueError as error:
        raise DomainError(422, str(error)) from None
    if report["rejected"]:
        raise IncompatibleComparison(report)
    row = GateReport(
        id=uuid4(), baseline_approval_id=approval.id, candidate_experiment_id=candidate_id, policy_id=policy_row.id,
        candidate_evidence=candidate, verdict=report["verdict"], exit_code=report["exit_code"],
        release_eligible=report["release_eligible"], report=report, report_digest=report_digest(_fingerprint(report)))
    session.add(row)
    session.flush()
    return report_view(session, row), True


class IncompatibleComparison(Exception):
    def __init__(self, report: dict):
        self.report = report


def report_view(session: Session, row: GateReport) -> dict:
    approval = required(session.get(BaselineApproval, row.baseline_approval_id))
    current = required(current_approval(session, approval.scope_key))
    telemetry = {"candidate": telemetry_export.summary(session, row.candidate_experiment_id),
                 "baseline": telemetry_export.summary(session, approval.experiment_id)}
    return {**row.report, "telemetry": telemetry, "report_id": str(row.id), "report_digest": row.report_digest, "persisted": True,
            "created_at": row.created_at.isoformat(), "baseline_superseded": current.id != approval.id,
            "current_baseline_id": str(current.id)}


def _stable(evidence: dict) -> str:
    """Evidence digest without the builder version, so a software upgrade does not make old reports unreplayable."""
    return digest({k: v for k, v in evidence.items() if k not in ("evidence_digest", "built_by")})


def replay(session: Session, report_id: UUID) -> dict:
    """Recompute the verdict from the stored immutable inputs and compare with what was recorded."""
    row = session.get(GateReport, report_id)
    if row is None:
        raise DomainError(404, "report_not_found")
    approval = required(session.get(BaselineApproval, row.baseline_approval_id))
    _, policy = load_policy(session, row.report["policy"]["policy_key"], row.report["policy"]["version"])
    again = evaluate_gate(approval.evidence, row.candidate_evidence, policy, baseline_meta=approval_meta(approval))
    live = build_evidence(session, row.candidate_experiment_id)
    recorded = _fingerprint(row.report)
    return {
        "report_id": str(row.id), "recorded_verdict": row.verdict, "replayed_verdict": again["verdict"],
        "recorded_digest": row.report_digest, "replayed_digest": report_digest(_fingerprint(again)),
        "identical": report_digest(_fingerprint(again)) == row.report_digest == report_digest(_fingerprint(recorded)),
        "candidate_evidence_unchanged": _stable(live) == _stable(row.candidate_evidence),
        "software_version_changed": live["built_by"] != row.candidate_evidence["built_by"],
        "baseline_evidence_intact": digest({k: v for k, v in approval.evidence.items() if k != "evidence_digest"})
        == approval.evidence_digest,
        "policy_checksum": again["policy_checksum"],
    }


EXIT_ERROR_CODE = EXIT_ERROR
