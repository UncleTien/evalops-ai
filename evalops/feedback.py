"""T10 governed online feedback: opt-in, consented, redacted before storage, quarantined, expiring, human reviewed.

Nothing here calls a model. Feedback never enters an offline gate. The only way into a dataset is an explicit proposal
that creates a new DRAFT version from approved items with reviewer-supplied ground truth. Freezing stays a separate
owner action.
"""

import hashlib
import json
import re
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID, uuid4

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from evalops import erasure
from evalops.database import add_version
from evalops.datasets import DatasetImport, prepare_import
from evalops.experiments import DomainError
from evalops.research_models import FeedbackItem, FeedbackPolicy, FeedbackReceipt
from evalops.telemetry import SECRET_PATTERNS, live_secrets

PII = (
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("phone", re.compile(r"(?<!\w)\+?\d[\d ().-]{7,}\d(?!\w)")),
    ("number", re.compile(r"(?<!\w)\d{7,}(?!\w)")),
    ("url", re.compile(r"\bhttps?://\S+")),
)
CREDENTIALS = tuple(p for p in SECRET_PATTERNS if p.pattern not in (r"://", "authorization"))


def redact(value: str | None) -> tuple[str | None, int]:
    """Replace personal-looking data before anything is stored. A credential in the content blocks ingestion."""
    if value is None:
        return None, 0
    if any(secret in value for secret in live_secrets()) or any(p.search(value) for p in CREDENTIALS):
        raise DomainError(422, "credential_in_content")
    count = 0
    for name, pattern in PII:
        value, found = pattern.subn(f"[{name}]", value)
        count += found
    return value, count


def purge_expired(session: Session) -> int:
    """Retention: expired content is removed, a tombstone with provenance stays."""
    done = session.execute(text(
        "UPDATE feedback_item SET status = 'EXPIRED', input = NULL, output = NULL, context = NULL, "
        "expected_answer = NULL "
        "WHERE expires_at <= now() AND status <> 'EXPIRED'"))
    erasure.cascade_expired(session)
    return cast(CursorResult, done).rowcount


def sampled(source_digest: str, percent: int) -> bool:
    return int(source_digest[:8], 16) % 100 < percent


def ingest(session: Session, *, policy_id: UUID, source_ref: str, consent_ref: str, rights_confirmed: bool,
           input_text: str, output_text: str, context: str | None) -> dict:
    policy = session.get(FeedbackPolicy, policy_id)
    if policy is None:
        raise DomainError(404, "policy_not_found")
    latest = session.scalar(select(func.max(FeedbackPolicy.version)).where(FeedbackPolicy.name == policy.name))
    if policy.version != latest:
        raise DomainError(409, "policy_superseded")
    if not consent_ref.strip() or not rights_confirmed:
        raise DomainError(403, "consent_and_rights_required")
    if PII[0][1].search(consent_ref):
        raise DomainError(422, "consent_ref_must_be_opaque")  # it outlives the content, so it must not identify anyone
    purge_expired(session)
    source_digest = hashlib.sha256(f"{policy.name}:{source_ref}".encode()).hexdigest()
    chosen = sampled(source_digest, policy.sample_percent)
    # The receipt holds no content: only that a consented submission arrived and whether it was sampled.
    session.execute(insert(FeedbackReceipt).values(policy_id=policy_id, source_digest=source_digest, sampled=chosen)
                    .on_conflict_do_nothing())
    if not chosen:
        return {"stored": False, "reason": "not_sampled"}
    # One lock per policy so the daily ceiling holds under concurrent submissions.
    session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 7))"), {"k": f"feedback:{policy.name}"})
    if session.scalar(select(FeedbackItem.id).where(FeedbackItem.policy_id == policy_id,
                                                    FeedbackItem.source_digest == source_digest)):
        return {"stored": False, "reason": "duplicate"}
    today = session.scalar(select(func.count()).select_from(FeedbackItem).where(
        FeedbackItem.policy_id == policy_id, FeedbackItem.created_at > func.now() - text("interval '1 day'")))
    if (today or 0) >= policy.daily_limit:
        raise DomainError(429, "daily_limit_reached")
    cleaned = [redact(v) for v in (input_text, output_text, context)]
    item = FeedbackItem(
        id=uuid4(), policy_id=policy_id, source_digest=source_digest, consent_ref=consent_ref, input=cleaned[0][0],
        output=cleaned[1][0], context=cleaned[2][0], redactions=sum(n for _, n in cleaned), status="QUARANTINED",
        expires_at=datetime.now(UTC) + timedelta(days=policy.retention_days))
    session.add(item)
    session.flush()
    return {"stored": True, "id": item.id, "redactions": item.redactions}


def decide(session: Session, item_id: UUID, *, decision: str, expected_answer: str | None, reason: str,
           actor: str) -> FeedbackItem:
    purge_expired(session)
    item = session.execute(select(FeedbackItem).where(FeedbackItem.id == item_id).with_for_update()
                           .execution_options(populate_existing=True)).scalar_one_or_none()
    if item is None:
        raise DomainError(404, "item_not_found")
    if item.status != "QUARANTINED":
        raise DomainError(409, "item_already_decided")
    if decision == "APPROVE" and not (expected_answer or "").strip():
        raise DomainError(422, "ground_truth_required")  # a person states the truth, the output never becomes it
    item.status = "APPROVED" if decision == "APPROVE" else "REJECTED"
    item.expected_answer = redact(expected_answer)[0] if decision == "APPROVE" else None
    item.decided_by, item.decision_reason, item.decided_at = actor, redact(reason)[0], func.now()
    session.flush()
    return item


def propose_dataset(session: Session, *, item_ids: list[UUID], dataset_key: str, title: str, actor: str) -> dict:
    purge_expired(session)
    items = list(session.scalars(select(FeedbackItem).where(FeedbackItem.id.in_(item_ids))
                                 .order_by(FeedbackItem.id).with_for_update()))
    if len(items) != len(set(item_ids)):
        raise DomainError(404, "item_not_found")
    if any(item.status != "APPROVED" for item in items):
        raise DomainError(409, "only_approved_items_can_be_proposed")
    cases = [{
        "id": f"fb-{item.id.hex[:16]}", "task_type": "qa", "input": item.input, "split": "dev",
        "source_family": f"feedback-{item.source_digest[:12]}", "expected": {"answers": [item.expected_answer]},
        **({"context": item.context} if item.context else {}),
        "metadata": {"provenance": "online feedback, human reviewed", "reviewed_by": item.decided_by,
                     "consent_ref": item.consent_ref},
    } for item in items]
    prepared = prepare_import(DatasetImport(dataset_key=dataset_key, title=title, format="json",
                                            content=json.dumps(cases), mode="commit",
                                            metadata={"source": "online-feedback-proposal", "proposed_by": actor}))
    if prepared.errors:
        raise DomainError(422, "proposal_invalid")
    version = add_version(session, dataset_key, prepared)
    for item in items:
        item.status, item.proposed_version_id, item.copies_expire = "PROMOTED", version.id, True
    session.flush()
    return {"version_id": version.id, "state": version.state, "checksum": version.checksum, "cases": len(cases),
            "note": "Draft only. Review it and freeze it separately. The copy is erased when its source expires."}
