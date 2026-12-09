"""T10 erasure: remove feedback-derived content from every place the application copied it, leaving tombstones.

Copies are found by the case id that a proposal gives the item, so a re-import that keeps the id is found too. A copy
whose id was changed, a downloaded export, a database backup and anything a provider or application kept are out of
reach. A dataset version that held erased content is excluded from every later use."""

import hashlib
import json
from uuid import UUID, uuid4

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from evalops.database import DatasetVersion
from evalops.execution import Attempt, Experiment, Job, MockProviderReceipt, WorkItem
from evalops.experiments import DomainError
from evalops.research_models import (
    AnalysisReport,
    CalibrationLabel,
    ContentErasure,
    FeedbackItem,
    PairAdjudication,
    PairLabel,
    PairStudy,
)
from evalops.workspace_models import JudgeAttempt, JudgeRun, ReviewEvent

ERASED = "[erased]"
ACTIVE_JOBS = ("QUEUED", "RUNNING", "CANCEL_REQUESTED", "PAUSED")


def case_id_of(item_id: UUID) -> str:
    return f"fb-{item_id.hex[:16]}"


def _scope(session: Session, case_id: str) -> dict:
    versions = session.scalars(select(DatasetVersion).where(text("manifest->'cases' @> cast(:probe as jsonb)"))
                               .params(probe=json.dumps([{"id": case_id}])).order_by(DatasetVersion.id)
                               .with_for_update()).all()
    experiments = session.scalars(select(Experiment.id).where(
        Experiment.dataset_version_id.in_([v.id for v in versions]))).all()
    items = session.scalars(select(WorkItem.id).where(WorkItem.experiment_id.in_(experiments),
                                                      WorkItem.case_id == case_id)).all()
    judging = JudgeRun.experiment_id.in_(experiments) | JudgeRun.pair_experiment_id.in_(experiments)
    active = bool(
        session.scalar(select(Job.experiment_id).where(Job.experiment_id.in_(experiments), Job.state.in_(ACTIVE_JOBS)).limit(1))
        or session.scalar(select(JudgeRun.id).where(judging, JudgeRun.state.in_(("QUEUED", "RUNNING"))).limit(1)))
    return {"versions": versions, "experiments": experiments, "work_items": items, "active": active}


def _counts(scope: dict) -> dict:
    return {"dataset_versions": len(scope["versions"]), "experiments": len(scope["experiments"]),
            "work_items": len(scope["work_items"])}


def preview(session: Session, item_id: UUID) -> dict:
    item = session.get(FeedbackItem, item_id)
    if item is None:
        raise DomainError(404, "item_not_found")
    scope = _scope(session, case_id_of(item_id))
    done = session.scalar(select(ContentErasure.id).where(ContentErasure.feedback_item_id == item_id))
    return {"item_id": item_id, "already_erased": done is not None, "blocked_by_active_run": scope["active"],
            **_counts(scope), "version_ids": [v.id for v in scope["versions"]],
            "out_of_reach": ["downloaded exports", "database backups and write-ahead logs",
                             "copies whose case id was changed", "anything a target or provider retained"]}


def _tombstone(manifest: dict, case_id: str) -> dict:
    """The case keeps its id and grouping, so past counts stay readable. Its content and content digest go."""
    cases = [case if case["id"] != case_id else {
        "id": case_id, "task_type": "qa", "input": ERASED, "split": case.get("split", "dev"),
        "source_family": case.get("source_family", case_id), "expected": {"answers": [ERASED]},
        "metadata": {"erased": True},
        "content_digest": hashlib.sha256(ERASED.encode()).hexdigest(),
    } for case in manifest["cases"]]
    return manifest | {"cases": cases, "erased": sorted({*manifest.get("erased", []), case_id})}


def erase(session: Session, item_id: UUID, *, actor: str, reason: str, source: str) -> dict:
    item = session.execute(select(FeedbackItem).where(FeedbackItem.id == item_id).with_for_update()
                           .execution_options(populate_existing=True)).scalar_one_or_none()
    if item is None:
        raise DomainError(404, "item_not_found")
    if session.scalar(select(ContentErasure.id).where(ContentErasure.feedback_item_id == item_id)):
        raise DomainError(409, "already_erased")
    case_id = case_id_of(item_id)
    scope = _scope(session, case_id)
    if scope["active"]:  # a running worker could write the content again after the redaction
        raise DomainError(409, "erasure_blocked_by_active_run")
    record = ContentErasure(id=uuid4(), feedback_item_id=item_id, source=source, actor=actor, reason=reason,
                            detail=_counts(scope) | {"version_ids": [str(v.id) for v in scope["versions"]]})
    session.add(record)
    session.flush()
    session.execute(text("SELECT set_config('evalops.erasure', :id, true)"), {"id": str(record.id)})

    for version in scope["versions"]:
        version.manifest = _tombstone(version.manifest, case_id)
    ids = scope["work_items"]
    attempts = session.scalars(select(Attempt).where(Attempt.work_item_id.in_(ids))).all()
    for attempt in attempts:
        if attempt.output is not None:
            attempt.output = ERASED
    for receipt in session.scalars(select(MockProviderReceipt).where(
            MockProviderReceipt.attempt_id.in_([a.id for a in attempts]))):
        receipt.response = {"erased": True}
    for judged in session.scalars(select(JudgeAttempt).where(JudgeAttempt.work_item_id.in_(ids))):
        judged.rationale = None
    for review in session.scalars(select(ReviewEvent).where(ReviewEvent.work_item_id.in_(ids))):
        review.rationale = ERASED
    for label in session.scalars(select(CalibrationLabel).where(CalibrationLabel.work_item_id.in_(ids))):
        label.comment = None
    studies = select(PairStudy.id).where(PairStudy.experiment_a.in_(scope["experiments"])
                                         | PairStudy.experiment_b.in_(scope["experiments"]))
    for pair_label in session.scalars(select(PairLabel).where(PairLabel.study_id.in_(studies), PairLabel.case_id == case_id)):
        pair_label.comment = None
    for ruling in session.scalars(select(PairAdjudication).where(PairAdjudication.study_id.in_(studies),
                                                                 PairAdjudication.case_id == case_id)):
        ruling.reason = ERASED
    wanted = {str(i) for i in ids}
    for report in session.scalars(select(AnalysisReport).where(AnalysisReport.kind == "calibration")):
        events = report.result.get("label_events", [])
        if any(e["work_item_id"] in wanted and e["comment"] is not None for e in events):
            report.result = report.result | {"label_events": [
                e | {"comment": None} if e["work_item_id"] in wanted else e for e in events]}
    item.input = item.output = item.context = item.expected_answer = None
    if item.decision_reason is not None:
        item.decision_reason = ERASED
    item.status = "EXPIRED"
    session.flush()
    session.execute(text("SELECT set_config('evalops.erasure', '', true)"))
    return {"erasure_id": record.id, "item_id": item_id, **record.detail}


def cascade_expired(session: Session) -> int:
    """Expiry also reaches dataset copies made under this rule. A copy in use by an active run waits for the next pass."""
    due = session.scalars(select(FeedbackItem.id).where(
        FeedbackItem.status == "EXPIRED", FeedbackItem.copies_expire,
        ~select(ContentErasure.id).where(ContentErasure.feedback_item_id == FeedbackItem.id).exists())).all()
    done = 0
    for item_id in due:
        try:
            erase(session, item_id, actor="retention", reason="retention period ended", source="expiry")
            done += 1
        except DomainError as error:
            if error.code != "erasure_blocked_by_active_run":
                raise
    return done
