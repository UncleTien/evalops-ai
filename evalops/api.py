"""Private T01 registry and pure scoring endpoints."""

import hmac
import logging
import os
import re
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from http import HTTPStatus
from pathlib import Path
from typing import (
    Annotated,
    cast,
)
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.routing import APIRoute
from fastapi.staticfiles import StaticFiles
from pydantic import Field, ValidationError, model_validator
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, defer, sessionmaker
from starlette.requests import ClientDisconnect

from evalops import budget as ledger
from evalops import experiments as xp
from evalops import release as rel
from evalops import telemetry_export
from evalops.database import (
    Dataset,
    DatasetVersion,
    Settings,
    add_version,
    required,
    verify_integrity,
)
from evalops.datasets import (
    SCORING_SPEC_VERSION,
    SUITE,
    Case,
    Contract,
    DatasetImport,
    Issue,
    Key,
    parse_json,
    prepare_import,
)
from evalops.evaluation import Evidence, Metric, aggregate, evaluate
from evalops.execution import Attempt, Experiment, Job
from evalops.gates import GatePolicy
from evalops.http_target import HttpTargetError, HttpTargetSpec, validate_target
from evalops.llm_gateway import LlmTargetSpec, validate_llm
from evalops.release_models import BaselineApproval, GateReport
from evalops.report_html import render as render_report
from evalops.research_api import register as register_research
from evalops.worker import reconcile_hold
from evalops.workspace_api import register as register_workspace
from evalops.workspace_models import AuditEvent

MAX_REQUEST_BYTES = 6_000_000
log = logging.getLogger("evalops.api")
PageLimit = Annotated[int, Query(ge=1, le=100)]


class ApiError(Exception):
    def __init__(self, status: int, code: str, issues: list[Issue] | None = None):
        self.status = status
        self.code = code
        self.issues = issues or []


class FreezeRequest(Contract):
    expected_checksum: str = Field(pattern=r"^[0-9a-f]{64}$")


class EvaluationRequest(Contract):
    dataset_version_id: UUID = Field(strict=False)
    metrics: list[Metric] = Field(min_length=1, max_length=4)
    evidence: dict[Key, Evidence] = Field(default_factory=dict, max_length=500)

    @model_validator(mode="after")
    def ensure_unique_metrics(self) -> "EvaluationRequest":
        if len(set(self.metrics)) != len(self.metrics):
            raise ValueError("Metrics must be unique")
        return self


# POSTs that only read or compute. A reviewer may use them and they are not audit events.
READ_ONLY_POSTS = re.compile(
    r"^/v1/(comparisons|experiments/estimate|judge-runs/estimate|prompt-versions/[^/]+/preview|"
    r"gate-reports/[^/]+/replay|analyses/[^/]+/replay)$")
# Reviewers record human judgement only: reviews, blind labels and feedback decisions.
REVIEWER_WRITES = re.compile(
    r"^/v1/(reviews|calibration-studies/[^/]+/labels|feedback/items/[^/]+/decision|"
    r"pair-studies/[^/]+/(labels|adjudications))$")


def authorize(request: Request, authorization: Annotated[str | None, Header()] = None) -> None:
    """Identity and role come from the credential. Every protected rule is enforced here, not in the interface."""
    scheme, _, value = (authorization or "").partition(" ")
    state = request.app.state
    presented = value.encode()
    owner = hmac.compare_digest(presented, state.operator_token)
    reviewer = None
    for name, token in state.reviewers:  # every entry is compared, so timing does not depend on which one matched
        if hmac.compare_digest(presented, token):
            reviewer = name
    if scheme.lower() != "bearer" or not (owner or reviewer):
        raise ApiError(401, "operator_token_required")
    request.state.actor, request.state.role = ("owner", "owner") if owner else (reviewer, "reviewer")
    path = request.url.path
    if not owner and request.method not in ("GET", "HEAD") and not (
            READ_ONLY_POSTS.match(path) or REVIEWER_WRITES.match(path)):
        raise ApiError(403, "owner_required")


def actor_of(request: Request) -> tuple[str, str]:
    return request.state.actor, request.state.role


class BoundedJsonRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()
        if "POST" not in self.methods:
            return handler

        async def bounded(request: Request) -> Response:
            authorize(request, request.headers.get("authorization"))
            if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
                raise ApiError(415, "expected_json")
            body = bytearray()
            try:
                async for chunk in request.stream():
                    if len(body) + len(chunk) > MAX_REQUEST_BYTES:
                        raise ApiError(413, "request_too_large")
                    body.extend(chunk)
                parse_json(body.decode("utf-8"))
            except (ValueError, ClientDisconnect):
                raise ApiError(422, "invalid_json") from None

            async def receive():
                return {"type": "http.request", "body": bytes(body), "more_body": False}

            return await handler(Request(request.scope, receive))

        return bounded


def db_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session


Db = Annotated[Session, Depends(db_session)]
router = APIRouter(prefix="/v1", dependencies=[Depends(authorize)], route_class=BoundedJsonRoute)


def _revision(session: Session, version_id: UUID, *, lock: bool = False) -> DatasetVersion:
    statement = select(DatasetVersion).where(DatasetVersion.id == version_id)
    if lock:
        statement = statement.with_for_update()
    row = session.scalar(statement)
    if row is None:
        raise ApiError(404, "version_not_found")
    if row.manifest.get("erased") and lock:
        raise ApiError(409, "dataset_content_erased")
    if not row.manifest.get("erased") and not verify_integrity(row):
        raise ApiError(409, "integrity_mismatch")
    return row


def _version_output(row: DatasetVersion, *, include_manifest: bool = False) -> dict:
    data = {
        "id": row.id, "dataset_key": row.dataset_key, "version": row.version,
        "checksum": row.checksum, "state": row.state, "created_at": row.created_at.astimezone(UTC),
        "frozen_at": row.frozen_at.astimezone(UTC) if row.frozen_at else None,
    }
    if include_manifest:
        data.update(manifest=row.manifest, integrity_verified=verify_integrity(row), erased=row.manifest.get("erased", []))
    return data


@router.post("/datasets/imports", responses={201: {"description": "Draft created"}})
def import_dataset(body: DatasetImport, response: Response, session: Db) -> dict:
    prepared = prepare_import(body)
    if prepared.errors:
        raise ApiError(422, "dataset_invalid", prepared.errors)
    result: dict = {
        "valid": True, "checksum": prepared.checksum, "warnings": prepared.warnings,
        "case_count": len(cast(list, required(prepared.manifest)["cases"])), "suite": SUITE,
    }
    if body.mode == "commit":
        with session.begin():
            row = add_version(session, body.dataset_key, prepared)
            result["version"] = _version_output(row, include_manifest=True)
        response.status_code = 201
        response.headers["Location"] = f"/v1/dataset-versions/{result['version']['id']}"
    return result


@router.get("/datasets")
def list_datasets(session: Db, limit: PageLimit = 50, offset: Annotated[int, Query(ge=0)] = 0) -> dict:
    statement = (
        select(Dataset.key, Dataset.created_at, func.max(DatasetVersion.version).label("latest_version"))
        .join(DatasetVersion).group_by(Dataset.key, Dataset.created_at)
        .order_by(Dataset.key).limit(limit).offset(offset)
    )
    return {"datasets": [
        {"dataset_key": key, "created_at": created.astimezone(UTC), "latest_version": version}
        for key, created, version in session.execute(statement)
    ], "limit": limit, "offset": offset}


@router.get("/datasets/{dataset_key}")
def get_dataset(dataset_key: Key, session: Db, limit: PageLimit = 50, offset: Annotated[int, Query(ge=0)] = 0) -> dict:
    dataset = session.get(Dataset, dataset_key)
    if dataset is None:
        raise ApiError(404, "dataset_not_found")
    statement = (select(DatasetVersion).options(defer(DatasetVersion.manifest)).where(DatasetVersion.dataset_key == dataset_key)
                 .order_by(DatasetVersion.version).limit(limit).offset(offset))
    return {"dataset_key": dataset.key, "created_at": dataset.created_at.astimezone(UTC),
            "versions": [_version_output(row) for row in session.scalars(statement)],
            "limit": limit, "offset": offset}


@router.get("/dataset-versions/{version_id}")
def get_version(version_id: UUID, session: Db) -> dict:
    return _version_output(_revision(session, version_id), include_manifest=True)


@router.post("/dataset-versions/{version_id}/freeze")
def freeze_version(version_id: UUID, body: FreezeRequest, session: Db) -> dict:
    with session.begin():
        row = _revision(session, version_id, lock=True)
        if not hmac.compare_digest(row.checksum, body.expected_checksum):
            raise ApiError(409, "checksum_conflict")
        if row.state == "DRAFT":
            row.state, row.frozen_at = "FROZEN", datetime.now(UTC)
            session.flush()
        return _version_output(row, include_manifest=True)


@router.post("/evaluations/deterministic")
def evaluate_dataset(body: EvaluationRequest, session: Db) -> dict:
    row = _revision(session, body.dataset_version_id)
    if row.manifest.get("erased"):
        raise ApiError(409, "dataset_content_erased")
    if row.state != "FROZEN":
        raise ApiError(409, "freeze_required")
    if row.manifest.get("scoring_spec_version") != SCORING_SPEC_VERSION:
        raise ApiError(409, "unsupported_scoring_spec")
    try:
        cases = [Case.model_validate({k: v for k, v in item.items() if k != "content_digest"})
                 for item in row.manifest["cases"]]
    except (AttributeError, TypeError, ValidationError):
        raise ApiError(409, "invalid_stored_manifest") from None
    if not cases or len({case.id for case in cases}) != len(cases):
        raise ApiError(409, "invalid_stored_manifest")
    if body.evidence.keys() - {case.id for case in cases}:
        raise ApiError(422, "unknown_case_id")
    results = []
    reports = []
    for metric in body.metrics:
        scored = [evaluate(metric, case, body.evidence.get(case.id) or Evidence()) for case in cases]
        results.extend(scored)
        reports.append(aggregate(metric, scored))
    return {
        "suite": SUITE, "evidence_class": "fixture-oracle", "dataset_version_id": row.id,
        "dataset_checksum": row.checksum, "scoring_spec_version": SCORING_SPEC_VERSION,
        "results": results, "aggregates": reports,
    }


IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128,
                                       pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")]


class ReconcileRequest(Contract):
    actual_micro_usd: int | None = Field(default=None, ge=0, le=10_000_000_000)
    reason: str = Field(min_length=3, max_length=200)


class CancelRequest(Contract):
    pass


class AcknowledgeRequest(Contract):
    reason: str = Field(min_length=3, max_length=200)
    confirm: str


class ResumeRequest(Contract):
    actor: str = Field(min_length=1, max_length=120, pattern=r"^\S.*\S$|^\S$")
    reason: str = Field(min_length=3, max_length=200)
    additional_dispatches: int = Field(ge=1, le=1500)
    expected_dispatched: int = Field(ge=0, le=1500)
    confirm: str
    approval_id: UUID | None = Field(default=None, strict=False)  # renews an expired or revoked budget approval


def _experiment_summary(session: Session, experiment: Experiment) -> dict:
    return {
        "id": experiment.id, "manifest_checksum": experiment.manifest_checksum, "manifest": experiment.manifest,
        "evidence_class": experiment.manifest["evidence_class"], "created_at": experiment.created_at.astimezone(UTC),
        "job": xp.job_view(required(session.get(Job, experiment.id))), "progress": xp.progress(session, experiment.id),
        "budget": {k: v for k, v in ledger.ledger_view(session, experiment.id).items() if k != "events"},
        **({"checkpoint": view} if (view := xp.checkpoint_view(session, experiment)) is not None else {}),
    }


@router.post("/targets/{target_id}/validate")
def validate_http_target(target_id: Key, body: HttpTargetSpec) -> dict:
    if body.target_id != target_id:
        raise ApiError(422, "target_id_mismatch")
    try:
        validate_target(body)
    except HttpTargetError as error:
        raise ApiError(403 if error.code == "http_destination_denied" else 422, error.code) from None
    return {"valid": True, "target_id": target_id, "adapter_version": body.adapter_version}


@router.post("/llm-targets/validate")
def validate_llm_target(body: LlmTargetSpec) -> dict:
    """Same authorization, model approval, credential and DNS policy as dispatch. No request reaches the provider."""
    try:
        validate_llm(body)
    except HttpTargetError as error:
        raise ApiError(403 if error.code in ("llm_destination_denied", "llm_model_not_approved") else 422, error.code) from None
    return {"valid": True, "provider": body.provider, "model": body.model, "adapter_version": body.adapter_version}


@router.post("/experiments/estimate")
def estimate_experiment(body: xp.ExperimentRequest, session: Db) -> dict:
    return xp.estimate(session, body)


@router.post("/experiments", responses={202: {"description": "Queued"}})
def create_experiment(body: xp.ExperimentRequest, idempotency_key: IdempotencyKey, response: Response,
                      session: Db) -> dict:
    with session.begin():
        experiment, created = xp.create_experiment(session, body, idempotency_key)
        out = _experiment_summary(session, experiment)
    out["idempotent_replay"] = not created
    response.status_code = 202 if created else 200
    response.headers["Location"] = f"/v1/experiments/{experiment.id}"
    return out


def _experiment(session: Session, experiment_id: UUID) -> Experiment:
    experiment = session.get(Experiment, experiment_id)
    if experiment is None:
        raise ApiError(404, "experiment_not_found")
    return experiment


@router.get("/experiments/{experiment_id}")
def get_experiment(experiment_id: UUID, session: Db) -> dict:
    return _experiment_summary(session, _experiment(session, experiment_id))


@router.get("/experiments/{experiment_id}/cases")
def experiment_cases(experiment_id: UUID, session: Db, limit: PageLimit = 50,
                     offset: Annotated[int, Query(ge=0)] = 0,
                     status: Annotated[str | None, Query(pattern=r"^[A-Z/_]{1,20}$")] = None,
                     q: Annotated[str | None, Query(max_length=80)] = None) -> dict:
    experiment = _experiment(session, experiment_id)
    return {"cases": xp.case_evidence(session, experiment_id, limit=limit, offset=offset,
                                      http=experiment.manifest["target"]["mode"] in ("http", "llm"), status=status, query=q),
            "total": xp.case_count(session, experiment_id, status=status, query=q), "limit": limit, "offset": offset}


@router.get("/experiments/{experiment_id}/budget")
def experiment_budget(experiment_id: UUID, session: Db) -> dict:
    _experiment(session, experiment_id)
    return ledger.ledger_view(session, experiment_id)


@router.get("/experiments/{experiment_id}/report")
def experiment_report(experiment_id: UUID, session: Db, limit: PageLimit = 100,
                      offset: Annotated[int, Query(ge=0)] = 0) -> dict:
    return xp.report(session, experiment_id, limit=limit, offset=offset)


class TelemetryExportRequest(Contract):
    requeue_failed: bool = False
    confirm_read_back: bool = False


@router.get("/experiments/{experiment_id}/telemetry")
def experiment_telemetry(experiment_id: UUID, session: Db, limit: PageLimit = 100,
                         offset: Annotated[int, Query(ge=0)] = 0) -> dict:
    """Trace availability, local evidence and export status. Business state does not depend on any of it."""
    from sqlalchemy import text
    _experiment(session, experiment_id)
    rows = session.execute(text(
        "SELECT o.observation_id, o.parent_observation_id, o.kind, o.name, o.level, o.status_code, o.start_time, o.end_time, "
        "o.attributes, e.status, e.attempts, e.error_class FROM observation o LEFT JOIN telemetry_export e USING "
        "(experiment_id, observation_id) WHERE o.experiment_id = :e ORDER BY o.seq LIMIT :l OFFSET :o"),
        {"e": experiment_id, "l": limit, "o": offset}).all()
    return {**telemetry_export.summary(session, experiment_id), "limit": limit, "offset": offset, "observations": [
        {"observation_id": r[0], "parent_observation_id": r[1], "kind": r[2], "name": r[3], "level": r[4], "status": r[5],
         "start_time": r[6].astimezone(UTC), "end_time": r[7].astimezone(UTC) if r[7] else None, "attributes": r[8],
         "export_status": r[9] or "NOT_EXPORTED", "export_attempts": r[10] or 0, "export_error_class": r[11]} for r in rows]}


@router.post("/experiments/{experiment_id}/telemetry/export")
def export_experiment_telemetry(experiment_id: UUID, body: TelemetryExportRequest, request: Request, session: Db) -> dict:
    _experiment(session, experiment_id)
    session.close()  # no pooled connection or open transaction while waiting on the network
    try:
        config = telemetry_export.load_config()
    except telemetry_export.ConfigError as error:
        raise ApiError(409, error.code) from None
    if config is None:
        raise ApiError(409, "telemetry_not_configured")
    sink = telemetry_export.OtlpJsonSink(config)
    result = telemetry_export.export_pending(request.app.state.session_factory, experiment_id, sink, config,
                                             requeue_failed=body.requeue_failed)
    if body.confirm_read_back:
        result["read_back"] = telemetry_export.confirm(request.app.state.session_factory, experiment_id, sink, config)
    return {"result": result, **telemetry_export.summary(session, experiment_id)}


@router.post("/experiments/{experiment_id}/cancel")
def cancel_experiment(experiment_id: UUID, body: CancelRequest, session: Db) -> dict:
    with session.begin():
        _experiment(session, experiment_id)
        job = xp.cancel_experiment(session, experiment_id)
        return {"experiment_id": experiment_id, "job": xp.job_view(job)}


@router.post("/experiments/{experiment_id}/attempts/{attempt_id}/acknowledge")
def acknowledge(experiment_id: UUID, attempt_id: UUID, body: AcknowledgeRequest, request: Request, session: Db) -> dict:
    if body.confirm != xp.ACKNOWLEDGE_CONFIRMATION:
        raise ApiError(422, "confirmation_required")
    with session.begin():
        experiment = _experiment(session, experiment_id)
        attempt = xp.acknowledge_attempt(session, experiment_id, attempt_id, actor=getattr(request.state, "actor", "owner"),
                                         reason=body.reason)
        return {"attempt": xp.attempt_view(attempt, http=experiment.manifest["target"]["mode"] in ("http", "llm"))}


@router.get("/experiments/{experiment_id}/checkpoint")
def get_checkpoint(experiment_id: UUID, session: Db) -> dict:
    experiment = _experiment(session, experiment_id)
    view = xp.checkpoint_view(session, experiment)
    if view is None:
        raise ApiError(404, "no_checkpoint")
    return view


@router.post("/experiments/{experiment_id}/checkpoint/resume")
def resume_checkpoint(experiment_id: UUID, body: ResumeRequest, idempotency_key: IdempotencyKey, response: Response,
                      session: Db) -> dict:
    """Explicit, audited authorization to dispatch more cases of a paused experiment."""
    if body.confirm != xp.RESUME_CONFIRMATION:
        raise ApiError(422, "confirmation_required")
    with session.begin():
        experiment = _experiment(session, experiment_id)
        record, created = xp.resume_checkpoint(
            session, experiment_id, actor=body.actor, reason=body.reason, additional=body.additional_dispatches,
            expected_dispatched=body.expected_dispatched, key=idempotency_key, approval_id=body.approval_id)
        response.status_code = 202 if created else 200
        session.flush()
        return {"resume_no": record.resume_no, "created": created, "job": xp.job_view(required(session.get(Job, experiment_id))),
                "checkpoint": xp.checkpoint_view(session, experiment)}


@router.post("/experiments/{experiment_id}/attempts/{attempt_id}/reconcile")
def reconcile_attempt(experiment_id: UUID, attempt_id: UUID, body: ReconcileRequest, session: Db) -> dict:
    with session.begin():
        experiment = _experiment(session, experiment_id)
        owner = session.scalar(select(Attempt.experiment_id).where(Attempt.id == attempt_id))
        if owner != experiment_id:
            raise ApiError(404, "attempt_not_found")
        try:
            attempt = reconcile_hold(session, attempt_id, actual_micro=body.actual_micro_usd, reason=body.reason)
        except ValueError as error:
            raise ApiError(409, str(error)) from None
        except IntegrityError:
            raise ApiError(409, "reconciliation_exceeds_hold") from None
        return {"attempt": xp.attempt_view(attempt, http=experiment.manifest["target"]["mode"] in ("http", "llm")),
                "budget": {k: v for k, v in ledger.ledger_view(session, experiment_id).items() if k != "events"}}


class GateRequest(Contract):
    scope_key: Key | None = None
    baseline_approval_id: UUID | None = Field(default=None, strict=False)
    candidate_experiment_id: UUID = Field(strict=False)
    policy_key: Key
    policy_version: int = Field(ge=1)

    @model_validator(mode="after")
    def one_baseline_reference(self) -> "GateRequest":
        if (self.scope_key is None) == (self.baseline_approval_id is None):
            raise ValueError("Give exactly one of scope_key or baseline_approval_id")
        return self


@router.post("/gate-policies", responses={201: {"description": "Registered"}})
def register_gate_policy(body: GatePolicy, response: Response, session: Db) -> dict:
    with session.begin():
        row, created = rel.register_policy(session, body)
        out = {"id": row.id, "policy_key": row.policy_key, "version": row.version, "checksum": row.checksum,
               "kind": row.kind, "created": created}
    response.status_code = 201 if created else 200
    return out


@router.get("/gate-policies/{policy_key}/{version}")
def get_gate_policy(policy_key: Key, version: int, session: Db) -> dict:
    row, _ = rel.load_policy(session, policy_key, version)
    return {"id": row.id, "policy_key": row.policy_key, "version": row.version, "checksum": row.checksum,
            "kind": row.kind, "policy": row.body}


@router.post("/baselines", responses={201: {"description": "Approved"}})
def approve_baseline(body: rel.ApprovalRequest, response: Response, session: Db) -> dict:
    with session.begin():
        row = rel.approve_baseline(session, body)
        out = rel.approval_view(session, row)
    response.status_code = 201
    response.headers["Location"] = f"/v1/baselines/{row.scope_key}"
    return out


@router.get("/baselines/{scope_key}")
def baseline_history(scope_key: Key, session: Db) -> dict:
    rows = session.scalars(select(BaselineApproval).where(BaselineApproval.scope_key == scope_key)
                           .order_by(BaselineApproval.revision)).all()
    if not rows:
        raise ApiError(404, "baseline_not_found")
    return {"scope_key": scope_key, "current_approval_id": rows[-1].id, "history": [rel.approval_view(session, r) for r in rows]}


@router.get("/baseline-approvals/{approval_id}")
def get_approval(approval_id: UUID, session: Db) -> dict:
    row = session.get(BaselineApproval, approval_id)
    if row is None:
        raise ApiError(404, "baseline_not_found")
    return {**rel.approval_view(session, row), "evidence": row.evidence}


def _compare(session: Session, body: GateRequest, policy: GatePolicy) -> dict:
    approval = session.get(BaselineApproval, body.baseline_approval_id) if body.baseline_approval_id else rel.current_approval(
        session, required(body.scope_key))  # the contract requires exactly one reference
    if approval is None:
        raise ApiError(404, "baseline_not_found")
    from evalops.gates import evaluate_gate
    candidate = rel.build_evidence(session, body.candidate_experiment_id)
    try:
        return evaluate_gate(approval.evidence, candidate, policy, baseline_meta=rel.approval_meta(approval))
    except ValueError as error:
        raise ApiError(422, str(error)) from None


@router.post("/comparisons")
def compare_experiments(body: GateRequest, session: Db) -> dict:
    """Read-only comparison and compatibility check. Persists nothing and carries no release verdict authority."""
    _, policy = rel.load_policy(session, body.policy_key, body.policy_version)
    report = _compare(session, body, policy)
    return {"compatibility": report["compatibility"], "comparison": report["comparison"], "rejected": report["rejected"]}


@router.post("/gates/evaluate", responses={201: {"description": "Report created"}})
def evaluate_gate_route(body: GateRequest, response: Response, session: Db) -> dict:
    try:
        with session.begin():
            report, created = rel.evaluate_candidate(
                session, scope_key=body.scope_key, approval_id=body.baseline_approval_id,
                candidate_id=body.candidate_experiment_id, policy_key=body.policy_key, policy_version=body.policy_version)
    except rel.IncompatibleComparison as error:
        issues = [Issue(code="incompatible_comparison", field=name) for name in error.report["compatibility"]["failed_checks"]]
        raise ApiError(409, "incompatible_comparison", issues) from None
    response.status_code = 201 if created else 200
    return report


def _report_row(session: Session, report_id: UUID) -> GateReport:
    row = session.get(GateReport, report_id)
    if row is None:
        raise ApiError(404, "report_not_found")
    return row


@router.get("/gate-reports/{report_id}")
def get_gate_report(report_id: UUID, session: Db) -> dict:
    return rel.report_view(session, _report_row(session, report_id))


@router.post("/gate-reports/{report_id}/replay")
def replay_gate_report(report_id: UUID, body: CancelRequest, session: Db) -> dict:
    _report_row(session, report_id)
    return rel.replay(session, report_id)


@router.get("/gate-reports/{report_id}/view", response_class=HTMLResponse)
def view_gate_report(report_id: UUID, session: Db) -> HTMLResponse:
    return HTMLResponse(render_report(rel.report_view(session, _report_row(session, report_id))))


register_workspace(router, db_session, actor_of)
register_research(router, db_session, actor_of)


def record_access(app: FastAPI, actor: str, role: str, path: str, status: int) -> None:
    with app.state.session_factory() as session, session.begin():
        session.add(AuditEvent(actor=actor, role=role, action="denied" if status == 403 else "change",
                               subject_type="route", subject_id=path[:128], detail={"status": status}))


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    engine = create_engine(settings.database_url, hide_parameters=True, pool_pre_ping=True)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(title="EvalOps AI", version="0.2.0", lifespan=lifespan)
    app.state.session_factory = sessionmaker(engine)
    app.state.operator_token = settings.operator_token.encode()
    app.state.reviewers = tuple((name, token.encode()) for name, token in settings.reviewers())

    @app.middleware("http")
    async def audit_and_headers(request: Request, call_next):
        response = await call_next(request)
        path = request.url.path
        actor = getattr(request.state, "actor", None)
        # Every accepted or denied change by an authenticated actor leaves a record. Domain records (approvals, reviews,
        # ledger events) stay the authoritative evidence. This is the access trail around them.
        if (actor and request.method == "POST" and path.startswith("/v1/") and not READ_ONLY_POSTS.match(path)
                and (response.status_code < 300 or response.status_code == 403)):
            try:
                await run_in_threadpool(record_access, app, actor, request.state.role, path, response.status_code)
            except Exception:  # noqa: BLE001 - a failed audit insert must not turn a committed change into an error
                log.exception("audit insert failed")
        if not path.startswith("/v1"):
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; style-src 'self'; script-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        return response

    @app.exception_handler(ApiError)
    async def api_error(_: Request, exc: ApiError) -> JSONResponse:
        request_id = str(uuid4())
        headers = {"X-Request-ID": request_id}
        if exc.status == 401:
            headers["WWW-Authenticate"] = "Bearer"
        return JSONResponse(
            {"error": {
                "code": exc.code, "message": HTTPStatus(exc.status).phrase, "request_id": request_id,
                "issues": [item.model_dump(exclude_none=True) for item in exc.issues],
            }},
            status_code=exc.status, headers=headers,
        )

    @app.exception_handler(xp.DomainError)
    async def domain_error(request: Request, exc: xp.DomainError) -> JSONResponse:
        return await api_error(request, ApiError(exc.status, exc.code))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, _: RequestValidationError) -> JSONResponse:
        return await api_error(request, ApiError(422, "invalid_request"))

    @app.exception_handler(IntegrityError)
    async def integrity_error(request: Request, _: IntegrityError) -> JSONResponse:
        return await api_error(request, ApiError(409, "database_constraint"))

    @app.exception_handler(OperationalError)
    async def database_error(request: Request, _: OperationalError) -> JSONResponse:
        return await api_error(request, ApiError(503, "database_unavailable"))

    app.include_router(router)
    web = Path(os.getenv("EVALOPS_WEB_DIR") or Path(__file__).resolve().parent.parent / "web" / "dist")
    if web.is_dir():
        app.mount("/", StaticFiles(directory=web, html=True), name="web")
    return app
