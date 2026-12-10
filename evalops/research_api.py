"""T07-T11 routes. Mounted on the same authenticated router: owners create, reviewers read, label and decide.

A reviewer who still owes blind labels for a judge run cannot read that run's opinions or reports built on them.
"""

import json
from datetime import UTC
from typing import (
    Annotated,
    Literal,
    get_args,
)
from uuid import UUID, uuid4

from fastapi import Depends, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from evalops import erasure, explain, feedback, judge_config, pairwise_service, research
from evalops.database import required
from evalops.datasets import Contract, Key, Text
from evalops.diagnosis import STAGES
from evalops.evaluation import Metric
from evalops.experiments import DomainError
from evalops.research_models import (
    AnalysisReport,
    CalibrationStudy,
    FeedbackItem,
    FeedbackPolicy,
    FeedbackReceipt,
    PairStudy,
)
from evalops.workspace_models import AuditEvent, JudgeConfig, JudgeRun

Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=1_000_000)]
Id = Annotated[UUID, Field(strict=False)]
Stage = Literal["retrieval", "context", "generation", "tool", "parser"]
assert set(STAGES) == set(get_args(Stage))


class StabilityRequest(Contract):
    experiment_id: Id
    metric: Metric


class PairedRequest(Contract):
    baseline_experiment_id: Id
    candidate_experiment_id: Id
    metrics: list[Metric] = Field(min_length=1, max_length=4)
    primary_metric: Metric
    cluster: Literal["case", "source_family"] = "source_family"
    seed: int = Field(default=20260101, ge=0, le=2**31 - 1)
    resamples: int = Field(default=2000, ge=100, le=20_000)
    allowed_axes: list[Annotated[str, Field(max_length=40)]] = Field(default_factory=list, max_length=8)


class ParetoRequest(Contract):
    experiment_ids: list[Id] = Field(min_length=2, max_length=50)
    quality_metric: Metric
    min_coverage: float = Field(default=1.0, ge=0.0, le=1.0, strict=False)


class DiagnosisRequest(Contract):
    experiment_id: Id
    labels: dict[Key, Stage] = Field(default_factory=dict, max_length=500)


class JudgeConfigInputs(Contract):
    """What an owner chooses. Prompts, templates, versions and limits are added by the server."""

    rubric_id: Id
    mode: Literal["single", "pairwise"] = "single"
    profile: dict
    perturbation: Literal["none", "verbose"] = "none"
    split_seed: int = Field(default=research.DEFAULT_SEED, ge=0, le=2**31 - 1)
    held_out_percent: int = Field(default=research.DEFAULT_HELD_OUT_PERCENT, ge=0, le=100)


class JudgeConfigRequest(JudgeConfigInputs):
    config_key: Key


class FreezeJudgeConfigRequest(Contract):
    expected_checksum: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class CalibrationReportRequest(Contract):
    study_id: Id
    split: Literal["calibration", "held_out", "all"] = "calibration"


class ConsistencyRequest(Contract):
    first_run_id: Id
    second_run_id: Id


class StageRecord(Contract):
    attempt_id: Id
    app_identity: Annotated[str, Field(min_length=3, max_length=170)]
    trace_id: Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")]
    stage: Stage
    status: Literal["ok", "empty", "error", "missed_evidence", "dropped_evidence"]
    evidence_pointer: Annotated[str, Field(min_length=1, max_length=160, pattern=r"^[A-Za-z0-9_./#:-]+$")]
    observed_at: Annotated[AwareDatetime, Field(strict=False)]


class StageBatch(Contract):
    records: list[StageRecord] = Field(min_length=1, max_length=2_000)


class StudyRequest(Contract):
    name: Annotated[str, Field(min_length=3, max_length=120)]
    judge_run_id: Id
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1)  # a frozen judge configuration decides these two
    held_out_percent: int | None = Field(default=None, ge=0, le=100)


class LabelRequest(Contract):
    work_item_id: Id
    score: int = Field(ge=0, le=100)
    comment: Annotated[str, Field(max_length=500)] | None = None


class PolicyRequest(Contract):
    name: Key
    purpose: Annotated[str, Field(min_length=10, max_length=300)]
    sample_percent: int = Field(ge=0, le=100)
    retention_days: int = Field(ge=1, le=365)
    daily_limit: int = Field(ge=1, le=10_000)


class FeedbackRequest(Contract):
    policy_id: Id
    source_ref: Annotated[str, Field(min_length=1, max_length=200)]
    consent_ref: Annotated[str, Field(max_length=160)]
    rights_confirmed: bool
    input: Text
    output: Text
    context: Text | None = None


class DecisionRequest(Contract):
    decision: Literal["APPROVE", "REJECT"]
    expected_answer: Annotated[str, Field(max_length=4_000)] | None = None
    reason: Annotated[str, Field(min_length=3, max_length=300)]


class ProposalRequest(Contract):
    item_ids: list[Id] = Field(min_length=1, max_length=500)
    dataset_key: Key
    title: Annotated[str, Field(min_length=3, max_length=250)]
    confirm: str


class ErasureRequest(Contract):
    reason: Annotated[str, Field(min_length=3, max_length=300)]
    confirm: str


class PairThresholds(Contract):
    """Set by the owner when the study is created. There are no defaults."""

    min_items_with_two_labels: int | None = Field(default=None, ge=1, le=500)
    min_exact_agreement: float | None = Field(default=None, ge=0, le=1, strict=False)
    min_kappa: float | None = Field(default=None, ge=-1, le=1, strict=False)


class PairStudyRequest(Contract):
    name: Annotated[str, Field(min_length=3, max_length=120)]
    experiment_a: Id
    experiment_b: Id
    rubric_ids: list[Id] = Field(min_length=1, max_length=8)
    thresholds: PairThresholds = Field(default_factory=PairThresholds)
    seed: int = Field(default=20260101, ge=0, le=2**31 - 1)


class SideScores(Contract):
    left: int
    right: int


class PairLabelRequest(Contract):
    case_id: Annotated[str, Field(min_length=1, max_length=80)]
    preference: Literal["left", "right", "tie", "cannot_judge"]
    scores: dict[Annotated[str, Field(max_length=80)], SideScores] = Field(default_factory=dict, max_length=8)
    comment: Annotated[str, Field(max_length=500)] | None = None


class AdjudicationRequest(Contract):
    case_id: Annotated[str, Field(min_length=1, max_length=80)]
    preference: Literal["left", "right", "tie", "cannot_judge"]
    reason: Annotated[str, Field(min_length=3, max_length=500)]


class PairReportRequest(Contract):
    study_id: Id
    judge_run_id: Id | None = None
    judge_family_candidate: Literal["a", "b"] | None = None


def _at(value):
    return value.astimezone(UTC).isoformat() if value else None


def _report_view(row: AnalysisReport, *, full: bool = True) -> dict:
    view = {"id": row.id, "kind": row.kind, "digest": row.digest, "created_by": row.created_by,
            "created_at": _at(row.created_at), "config": row.config}
    return view | {"result": row.result} if full else view


def _reviewer_may_read(session: Session, row: AnalysisReport, actor: str, role: str) -> bool:
    if role != "owner" and judge_config.holds_held_out(session, row):
        return False
    if role == "owner" or row.kind not in ("calibration", "judge-consistency", "pairwise"):
        return True
    if row.kind == "pairwise":
        pair = session.get(PairStudy, UUID(row.config["study_id"]))
        return not pairwise_service.owes_labels(session, required(pair), actor)
    hidden = research.hidden_judge_runs(session, actor)
    if row.kind == "judge-consistency":
        return not hidden & {UUID(row.config["first_run_id"]), UUID(row.config["second_run_id"])}
    study = session.get(CalibrationStudy, UUID(row.config["study_id"]))
    return required(study).judge_run_id not in hidden


def _config_of(session: Session, judge_run_id: UUID) -> JudgeConfig | None:
    config_id = required(session.get(JudgeRun, judge_run_id)).judge_config_id
    return session.get(JudgeConfig, config_id) if config_id else None


def _config_view(session: Session, row: JudgeConfig) -> dict:
    try:
        judge_config.verify(session, row)
        problem = None
    except DomainError as error:
        problem = error.code
    return required(judge_config.reference(row)) | {
        "content": row.content, "created_by": row.created_by, "created_at": _at(row.created_at),
        "superseded_by_id": row.superseded_by_id, "superseded_at": _at(row.superseded_at),
        "problem": problem, "returned_models": judge_config.returned_models(session, row)}


def _policy_view(row: FeedbackPolicy) -> dict:
    return {"id": row.id, "name": row.name, "version": row.version, "purpose": row.purpose,
            "sample_percent": row.sample_percent, "retention_days": row.retention_days,
            "daily_limit": row.daily_limit, "created_by": row.created_by, "created_at": _at(row.created_at)}


def _item_view(row: FeedbackItem) -> dict:
    return {"id": row.id, "policy_id": row.policy_id, "status": row.status, "input": row.input, "output": row.output,
            "context": row.context, "redactions": row.redactions, "consent_ref": row.consent_ref,
            "expected_answer": row.expected_answer, "decided_by": row.decided_by,
            "decided_at": _at(row.decided_at), "decision_reason": row.decision_reason,
            "proposed_version_id": row.proposed_version_id, "created_at": _at(row.created_at),
            "expires_at": _at(row.expires_at)}


def register(router, db_dependency, actor_of) -> None:
    Db = Annotated[Session, Depends(db_dependency)]

    # ---- analyses --------------------------------------------------------------------------------------------
    def create(kind: str, body: Contract, request: Request, session: Session) -> dict:
        try:
            with session.begin():
                row = research.create_report(session, kind, body.model_dump(mode="json"), actor_of(request)[0])
                session.refresh(row)
                audit_held_out(session, row, request, "create")
                return _report_view(row)
        except DomainError as error:
            if error.code.startswith("held_out_") or error.code == "split_differs_from_frozen_config":
                record(request, "held_out_refused", "calibration_study", body.model_dump(mode="json")["study_id"],
                       {"reason": error.code})
            raise

    def record(request: Request, action: str, subject_type: str, subject_id: str, detail: dict) -> None:
        """An audit row in its own transaction, for a request that is about to be refused."""
        actor, role = actor_of(request)
        with request.app.state.session_factory() as session, session.begin():
            session.add(AuditEvent(actor=actor, role=role, action=action, subject_type=subject_type,
                                   subject_id=subject_id, detail=detail))

    def audit_held_out(session: Session, row: AnalysisReport, request: Request, how: str) -> bool:
        if not judge_config.holds_held_out(session, row):
            return False
        actor, role = actor_of(request)
        session.add(AuditEvent(actor=actor, role=role, action="held_out_access", subject_type="analysis",
                               subject_id=str(row.id), detail={"how": how}))
        return True

    @router.post("/analyses/stability", status_code=201)
    def analyse_stability(body: StabilityRequest, request: Request, session: Db) -> dict:
        return create("stability", body, request, session)

    @router.post("/analyses/paired", status_code=201)
    def analyse_paired(body: PairedRequest, request: Request, session: Db) -> dict:
        return create("paired", body, request, session)

    @router.post("/analyses/pareto", status_code=201)
    def analyse_pareto(body: ParetoRequest, request: Request, session: Db) -> dict:
        if len(set(body.experiment_ids)) != len(body.experiment_ids):
            raise DomainError(422, "duplicate_experiment")
        return create("pareto", body, request, session)

    @router.post("/analyses/diagnosis", status_code=201)
    def analyse_diagnosis(body: DiagnosisRequest, request: Request, session: Db) -> dict:
        return create("diagnosis", body, request, session)

    @router.post("/analyses/calibration", status_code=201)
    def analyse_calibration(body: CalibrationReportRequest, request: Request, session: Db) -> dict:
        return create("calibration", body, request, session)

    @router.post("/analyses/judge-consistency", status_code=201)
    def analyse_consistency(body: ConsistencyRequest, request: Request, session: Db) -> dict:
        return create("judge-consistency", body, request, session)

    @router.get("/analyses")
    def list_reports(request: Request, session: Db, kind: str | None = None, limit: Limit = 50,
                     offset: Offset = 0) -> dict:
        statement = select(AnalysisReport)
        if kind:
            statement = statement.where(AnalysisReport.kind == kind)
        total = session.scalar(select(func.count()).select_from(statement.subquery()))
        rows = session.scalars(statement.order_by(AnalysisReport.created_at.desc(), AnalysisReport.id)
                               .limit(limit).offset(offset))
        actor, role = actor_of(request)
        return {"reports": [_report_view(r, full=False) for r in rows if _reviewer_may_read(session, r, actor, role)],
                "total": total}

    def readable(session: Session, report_id: UUID, request: Request) -> AnalysisReport:
        row = session.get(AnalysisReport, report_id)
        if row is None:
            raise DomainError(404, "report_not_found")
        if not _reviewer_may_read(session, row, *actor_of(request)):
            held = judge_config.holds_held_out(session, row)
            if held:
                record(request, "held_out_denied", "analysis", str(row.id), {})
            raise DomainError(403, "held_out_owner_only" if held else "label_before_reading_judge_results")
        return row

    @router.get("/analyses/{report_id}")
    def get_report(report_id: UUID, request: Request, session: Db) -> dict:
        row = readable(session, report_id, request)
        view = _report_view(row)
        if audit_held_out(session, row, request, "read"):
            session.commit()
        return view

    @router.get("/analyses/{report_id}/explain")
    def explain_report(report_id: UUID, request: Request, session: Db,
                       topic: Literal["summary", "frontier", "excluded", "dominance"] = "summary",
                       run_id: Annotated[str | None, Query(max_length=64)] = None) -> dict:
        """Cited, deterministic statements about one stored report. Read-only, no model, same access as reading it."""
        row = readable(session, report_id, request)
        try:
            answer = explain.explain(str(row.id), row.kind, row.result, topic, run_id)
        except explain.ExplainError as error:
            raise DomainError(422, error.code) from error
        if audit_held_out(session, row, request, "explain"):
            session.commit()
        return answer

    @router.post("/analyses/{report_id}/replay")
    def replay(report_id: UUID, request: Request, session: Db) -> dict:
        row = readable(session, report_id, request)
        outcome = research.replay_report(session, report_id)
        if audit_held_out(session, row, request, "replay"):
            session.commit()
        return outcome

    @router.get("/analyses/{report_id}/export")
    def export(report_id: UUID, request: Request, session: Db) -> Response:
        actor, role = actor_of(request)
        if role != "owner":
            raise DomainError(403, "owner_required")
        with session.begin():
            row = readable(session, report_id, request)
            audit_held_out(session, row, request, "export")
            session.add(AuditEvent(actor=actor, role=role, action="export_analysis", subject_type="analysis",
                                   subject_id=str(report_id), detail={"kind": row.kind}))
            return JSONResponse(
                json.loads(json.dumps(_report_view(row), default=str)),
                headers={"Content-Disposition": f'attachment; filename="evalops-{row.kind}-{row.id}.json"',
                         "Cache-Control": "no-store"})

    @router.post("/analyses/pairwise", status_code=201)
    def analyse_pairwise(body: PairReportRequest, request: Request, session: Db) -> dict:
        return create("pairwise", body, request, session)

    # ---- blind pairwise studies ------------------------------------------------------------------------------
    def pair_view(session: Session, row: PairStudy, actor: str, role: str) -> dict:
        view = {"id": row.id, "name": row.name, "items": len(row.items), "thresholds": row.thresholds,
                "criteria": [{k: c[k] for k in ("rubric_id", "key", "version")} for c in row.criteria],
                "labelled_by_you": len(pairwise_service.labelled_by(session, row.id, actor)),
                "created_by": row.created_by, "created_at": _at(row.created_at)}
        if role == "owner":  # reviewers are not told which runs are being compared
            view |= {"experiment_a": row.experiment_a, "experiment_b": row.experiment_b}
        return view

    @router.post("/pair-studies", status_code=201)
    def create_pair_study(body: PairStudyRequest, request: Request, session: Db) -> dict:
        with session.begin():
            thresholds = body.thresholds.model_dump(exclude_none=True)
            row = pairwise_service.create_study(
                session, name=body.name, experiment_a=body.experiment_a, experiment_b=body.experiment_b,
                rubric_ids=body.rubric_ids, thresholds=thresholds, seed=body.seed, actor=actor_of(request)[0])
            session.refresh(row)
            return pair_view(session, row, *actor_of(request))

    @router.get("/pair-studies")
    def list_pair_studies(request: Request, session: Db, limit: Limit = 50) -> dict:
        rows = session.scalars(select(PairStudy).order_by(PairStudy.created_at.desc()).limit(limit))
        return {"studies": [pair_view(session, r, *actor_of(request)) for r in rows]}

    @router.get("/pair-studies/{study_id}/assignment")
    def pair_assignment(study_id: UUID, request: Request, session: Db) -> dict:
        return pairwise_service.assignment(session, study_id, actor_of(request)[0])

    @router.post("/pair-studies/{study_id}/labels", status_code=201)
    def pair_label(study_id: UUID, body: PairLabelRequest, request: Request, session: Db) -> dict:
        actor = actor_of(request)[0]
        with session.begin():
            pairwise_service.add_label(session, study_id, case_id=body.case_id, preference=body.preference,
                                       scores={k: v.model_dump() for k, v in body.scores.items()},
                                       comment=body.comment, reviewer=actor)
            return {"labelled": len(pairwise_service.labelled_by(session, study_id, actor))}

    @router.get("/pair-studies/{study_id}/disputes")
    def pair_disputes(study_id: UUID, request: Request, session: Db) -> dict:
        return pairwise_service.disputes(session, study_id, actor_of(request)[0])

    @router.post("/pair-studies/{study_id}/adjudications", status_code=201)
    def pair_adjudicate(study_id: UUID, body: AdjudicationRequest, request: Request, session: Db) -> dict:
        with session.begin():
            pairwise_service.adjudicate(session, study_id, case_id=body.case_id, preference=body.preference,
                                        reason=body.reason, actor=actor_of(request)[0])
            return {"adjudicated": body.case_id}

    @router.get("/pair-studies/{study_id}/events")
    def pair_events(study_id: UUID, request: Request, session: Db) -> dict:
        if actor_of(request)[1] != "owner":
            raise DomainError(403, "owner_required")
        return pairwise_service.events(session, study_id)

    # ---- stage evidence --------------------------------------------------------------------------------------
    @router.post("/experiments/{experiment_id}/stage-evidence", status_code=201)
    def add_stages(experiment_id: UUID, body: StageBatch, request: Request, session: Db) -> dict:
        with session.begin():
            return research.ingest_stages(session, experiment_id, [r.model_dump() for r in body.records],
                                          actor_of(request)[0])

    # ---- judge configurations --------------------------------------------------------------------------------
    # Owner only, reads included: a snapshot can hold scripted opinions that a blind reviewer must not see.
    def owner_only(request: Request) -> str:
        actor, role = actor_of(request)
        if role != "owner":
            raise DomainError(403, "owner_required")
        return actor

    @router.post("/judge-configs", status_code=201)
    def create_config(body: JudgeConfigRequest, request: Request, session: Db) -> dict:
        actor = owner_only(request)
        with session.begin():
            row = judge_config.create(session, actor=actor, **dict(body))
            session.refresh(row)
            return _config_view(session, row)

    @router.post("/judge-configs/{config_id}/revise")
    def revise_config(config_id: UUID, body: JudgeConfigInputs, request: Request, session: Db) -> dict:
        owner_only(request)
        with session.begin():
            return _config_view(session, judge_config.revise(session, config_id, **dict(body)))

    @router.post("/judge-configs/{config_id}/freeze")
    def freeze_config(config_id: UUID, body: FreezeJudgeConfigRequest, request: Request, session: Db) -> dict:
        actor = owner_only(request)
        with session.begin():
            return _config_view(session, judge_config.freeze(session, config_id, actor=actor,
                                                             expected_checksum=body.expected_checksum))

    @router.get("/judge-configs")
    def list_configs(request: Request, session: Db, limit: Limit = 50, offset: Offset = 0) -> dict:
        owner_only(request)
        total = session.scalar(select(func.count()).select_from(JudgeConfig))
        rows = session.scalars(select(JudgeConfig).order_by(JudgeConfig.config_key, JudgeConfig.version.desc())
                               .limit(limit).offset(offset))
        return {"configs": [_config_view(session, r) for r in rows], "total": total}

    @router.get("/judge-configs/{config_id}")
    def get_config(config_id: UUID, request: Request, session: Db) -> dict:
        owner_only(request)
        row = session.get(JudgeConfig, config_id)
        if row is None:
            raise DomainError(404, "judge_config_not_found")
        return _config_view(session, row)

    # ---- blind calibration -----------------------------------------------------------------------------------
    def study_view(session: Session, row: CalibrationStudy, actor: str) -> dict:
        splits = {name: sum(i["split"] == name for i in row.items) for name in ("calibration", "held_out")}
        return {"id": row.id, "name": row.name, "judge_run_id": row.judge_run_id, "seed": row.seed,
                "held_out_percent": row.held_out_percent, "items": len(row.items), "splits": splits,
                "labelled_by_you": len(research.labelled(session, row.id, actor)), "created_by": row.created_by,
                "judge_config": judge_config.reference(_config_of(session, row.judge_run_id)),
                "created_at": _at(row.created_at)}

    @router.post("/calibration-studies", status_code=201)
    def create_study(body: StudyRequest, request: Request, session: Db) -> dict:
        actor = actor_of(request)[0]
        with session.begin():
            row = research.create_study(session, name=body.name, judge_run_id=body.judge_run_id, seed=body.seed,
                                        held_out_percent=body.held_out_percent, actor=actor)
            session.refresh(row)
            return study_view(session, row, actor)

    @router.get("/calibration-studies")
    def list_studies(request: Request, session: Db, limit: Limit = 50) -> dict:
        rows = session.scalars(select(CalibrationStudy).order_by(CalibrationStudy.created_at.desc()).limit(limit))
        return {"studies": [study_view(session, r, actor_of(request)[0]) for r in rows]}

    @router.get("/calibration-studies/{study_id}/assignment")
    def assignment(study_id: UUID, request: Request, session: Db) -> dict:
        return research.assignment(session, study_id, actor_of(request)[0])

    @router.post("/calibration-studies/{study_id}/labels", status_code=201)
    def label(study_id: UUID, body: LabelRequest, request: Request, session: Db) -> dict:
        actor = actor_of(request)[0]  # the label belongs to the credential, never to a name in the body
        with session.begin():
            research.add_label(session, study_id, work_item_id=body.work_item_id, score=body.score,
                               comment=body.comment, reviewer=actor)
            return {"labelled": len(research.labelled(session, study_id, actor))}

    # ---- governed online feedback ----------------------------------------------------------------------------
    @router.post("/feedback/policies", status_code=201)
    def create_policy(body: PolicyRequest, request: Request, session: Db) -> dict:
        with session.begin():
            previous = session.scalar(select(func.max(FeedbackPolicy.version)).where(FeedbackPolicy.name == body.name))
            row = FeedbackPolicy(id=uuid4(), version=(previous or 0) + 1, created_by=actor_of(request)[0],
                                 **body.model_dump())
            session.add(row)
            session.flush()
            session.refresh(row)
            return _policy_view(row)

    @router.get("/feedback/policies")
    def list_policies(session: Db) -> dict:
        rows = session.scalars(select(FeedbackPolicy).order_by(FeedbackPolicy.name, FeedbackPolicy.version.desc())
                               .limit(100))
        counts = {(policy_id, chosen): n for policy_id, chosen, n in session.execute(
            select(FeedbackReceipt.policy_id, FeedbackReceipt.sampled, func.count())
            .group_by(FeedbackReceipt.policy_id, FeedbackReceipt.sampled))}
        return {"policies": [_policy_view(r) | {"received": {"sampled": counts.get((r.id, True), 0),
                                                             "not_sampled": counts.get((r.id, False), 0)}}
                             for r in rows]}

    @router.post("/feedback/items", status_code=201)
    def submit(body: FeedbackRequest, session: Db) -> dict:
        with session.begin():
            return feedback.ingest(
                session, policy_id=body.policy_id, source_ref=body.source_ref, consent_ref=body.consent_ref,
                rights_confirmed=body.rights_confirmed, input_text=body.input, output_text=body.output,
                context=body.context)

    @router.get("/feedback/items")
    def list_items(session: Db, status: str | None = None, limit: Limit = 50, offset: Offset = 0) -> dict:
        with session.begin():
            feedback.purge_expired(session)  # expired content is never served
            statement = select(FeedbackItem)
            if status:
                statement = statement.where(FeedbackItem.status == status)
            total = session.scalar(select(func.count()).select_from(statement.subquery()))
            rows = session.scalars(statement.order_by(FeedbackItem.created_at.desc(), FeedbackItem.id)
                                   .limit(limit).offset(offset))
            return {"items": [_item_view(r) for r in rows], "total": total}

    @router.post("/feedback/items/{item_id}/decision")
    def decide(item_id: UUID, body: DecisionRequest, request: Request, session: Db) -> dict:
        with session.begin():
            row = feedback.decide(session, item_id, decision=body.decision, expected_answer=body.expected_answer,
                                  reason=body.reason, actor=actor_of(request)[0])
            session.refresh(row)
            return _item_view(row)

    @router.get("/feedback/items/{item_id}/erasure")
    def erasure_preview(item_id: UUID, session: Db) -> dict:
        with session.begin():
            return erasure.preview(session, item_id)

    @router.post("/feedback/items/{item_id}/erasure", status_code=201)
    def erase_item(item_id: UUID, body: ErasureRequest, request: Request, session: Db) -> dict:
        if body.confirm != "erase-content":
            raise DomainError(422, "confirmation_required")
        with session.begin():
            return erasure.erase(session, item_id, actor=actor_of(request)[0], reason=required(feedback.redact(body.reason)[0]),
                                 source="request")

    @router.post("/feedback/proposals", status_code=201)
    def propose(body: ProposalRequest, request: Request, session: Db) -> dict:
        if body.confirm != "create-draft":
            raise DomainError(422, "confirmation_required")
        with session.begin():
            return feedback.propose_dataset(session, item_ids=body.item_ids, dataset_key=body.dataset_key,
                                            title=body.title, actor=actor_of(request)[0])
