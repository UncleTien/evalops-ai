"""Budget approvals: an owner authorizes one exact run for a limited time. Checked at admission and again at dispatch.

Required for real-provider inference. EVALOPS_REQUIRE_BUDGET_APPROVAL=1 extends the requirement to every model or HTTP
target, including local fixtures, so the whole path can be verified without spending anything.
"""

import os
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from evalops.database import required
from evalops.datasets import digest
from evalops.workspace_models import BudgetApproval, BudgetRevocation, ExperimentApproval

MAX_HOURS = 168


def _error(status: int, code: str) -> Exception:
    from evalops.experiments import DomainError
    return DomainError(status, code)


def required_for(manifest: dict) -> bool:
    if manifest["evidence_class"] == "llm-real-inference" or manifest["evidence_class"] == "http-evaluation-only":
        return True
    return os.getenv("EVALOPS_REQUIRE_BUDGET_APPROVAL") == "1" and manifest["target"]["mode"] in ("llm", "http")


def subject_of(manifest: dict) -> str:
    """What is being authorized: data, prompt, target, scoring and limits. Names and timestamps do not matter."""
    return digest({
        "dataset": manifest["dataset"]["checksum"], "prompt": manifest["prompt"]["digest"], "target": manifest["target"],
        "scoring": manifest["scoring"], "execution": manifest["execution"],
    })


def estimate_of(manifest: dict) -> str:
    """Freshness: any change of price, reservation size, case count or cap changes this digest."""
    budget = manifest["budget"]
    return digest({"price_table": budget["price_table"], "cap_micro": budget["cap_micro"], "estimate": budget["estimate"]})


def requests_of(manifest: dict) -> int:
    return manifest["budget"]["estimate"]["work_items"] * manifest["execution"]["max_attempts"]


def create(session: Session, *, scope: str, subject_digest: str, estimate_digest: str, cap_micro: int, max_requests: int,
           actor: str, reason: str, hours: int) -> BudgetApproval:
    row = BudgetApproval(
        id=uuid4(), scope=scope, subject_digest=subject_digest, estimate_digest=estimate_digest, cap_micro=cap_micro,
        max_requests=max_requests, actor=actor, reason=reason,
        expires_at=datetime.now(UTC) + timedelta(hours=min(max(hours, 1), MAX_HOURS)))
    session.add(row)
    session.flush()
    return row


def problem(session: Session, approval_id: UUID | None) -> str | None:
    """Why an approval cannot be used now, or None."""
    if approval_id is None:
        return "budget_approval_required"
    row = session.get(BudgetApproval, approval_id)
    if row is None:
        return "budget_approval_unknown"
    if session.get(BudgetRevocation, approval_id) is not None:
        return "budget_approval_revoked"
    if row.expires_at <= datetime.now(UTC):
        return "budget_approval_expired"
    return None


def check(session: Session, approval_id: UUID | None, *, scope: str, subject_digest: str, estimate_digest: str,
          cap_micro: int, requests: int) -> None:
    reason = problem(session, approval_id)
    if reason is not None:
        raise _error(403, reason)
    row = required(session.get(BudgetApproval, approval_id))
    if row.scope != scope or row.subject_digest != subject_digest:
        raise _error(403, "budget_approval_scope_mismatch")
    if row.estimate_digest != estimate_digest:
        raise _error(409, "budget_approval_stale_estimate")
    if cap_micro > row.cap_micro or requests > row.max_requests:
        raise _error(403, "budget_approval_limit_exceeded")


def check_new_experiment(session: Session, request, manifest: dict, case_count: int) -> None:
    approval_id = request.budget.approval_id
    if approval_id is None:
        if required_for(manifest):
            raise _error(403, "budget_approval_required")
        return
    check(session, approval_id, scope="experiment", subject_digest=subject_of(manifest), estimate_digest=estimate_of(manifest),
          cap_micro=manifest["budget"]["cap_micro"], requests=requests_of(manifest))
    if session.scalar(select(ExperimentApproval.experiment_id).where(ExperimentApproval.approval_id == approval_id)):
        raise _error(409, "budget_approval_already_used")


def bind(session: Session, experiment_id: UUID, approval_id: UUID | None) -> None:
    if approval_id is not None:
        session.add(ExperimentApproval(experiment_id=experiment_id, approval_id=approval_id))
        session.flush()


def current_for(session: Session, experiment_id: UUID) -> UUID | None:
    """The most recently bound approval governs. An older one never comes back after a newer one."""
    return session.scalar(select(ExperimentApproval.approval_id).where(ExperimentApproval.experiment_id == experiment_id)
                          .order_by(ExperimentApproval.created_at.desc(), ExperimentApproval.approval_id).limit(1))


def dispatch_problem(session: Session, manifest: dict, experiment_id: UUID) -> str | None:
    """Re-checked inside every admission transaction, so a revocation or expiry stops the next send."""
    approval_id = current_for(session, experiment_id)
    if approval_id is None:
        return "budget_approval_required" if required_for(manifest) else None
    return problem(session, approval_id)


def renew(session: Session, experiment_id: UUID, manifest: dict, approval_id: UUID, remaining_requests: int) -> None:
    """Attach a fresh approval for exactly the same configuration and estimate to a paused experiment."""
    check(session, approval_id, scope="experiment", subject_digest=subject_of(manifest), estimate_digest=estimate_of(manifest),
          cap_micro=manifest["budget"]["cap_micro"], requests=remaining_requests)
    if session.scalar(select(ExperimentApproval.experiment_id).where(ExperimentApproval.approval_id == approval_id)):
        raise _error(409, "budget_approval_already_used")
    bind(session, experiment_id, approval_id)
