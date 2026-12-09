"""T12 workspace routes: read models for the web app, prompt and target versions, rubrics, reviews, judge runs,
budget approvals, analytics, settings, audit and restricted export. Mounted on the same authenticated router."""

import html
import json
import os
import typing
from datetime import UTC
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import Depends, Query, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import Field, ValidationError
from sqlalchemy import String, cast, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from evalops import approvals, judge, telemetry_export
from evalops import experiments as xp
from evalops.database import (
    Dataset,
    DatasetVersion,
    required,
)
from evalops.datasets import Contract, Key, digest
from evalops.execution import Attempt, BudgetAccount, Experiment, Job, WorkItem
from evalops.http_target import HttpTargetSpec
from evalops.llm_gateway import LlmTargetSpec
from evalops.release_models import BaselineApproval, GatePolicyRow, GateReport
from evalops.research import hidden_judge_runs
from evalops.workspace_models import (
    AuditEvent,
    BudgetApproval,
    BudgetRevocation,
    ExperimentApproval,
    JudgeRun,
    PromptVersion,
    ReviewEvent,
    RubricVersion,
    TargetVersion,
)

Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=1_000_000)]


def _error(status: int, code: str) -> xp.DomainError:
    return xp.DomainError(status, code)


def _at(value):
    return value.astimezone(UTC).isoformat() if value else None


def _page(session: Session, statement, limit: int, offset: int) -> tuple[list, int]:
    total = session.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))
    return list(session.execute(statement.limit(limit).offset(offset)).all()), total or 0


class PromptRequest(Contract):
    prompt_id: Key
    version: Key
    system: Annotated[str, Field(min_length=1, max_length=2_000)] | None = None
    template: Annotated[str, Field(min_length=1, max_length=4_000)]


class PreviewRequest(Contract):
    input: Annotated[str, Field(min_length=1, max_length=4_000)]
    context: Annotated[str, Field(max_length=4_000)] | None = None


class TargetRequest(Contract):
    target_key: Key
    mode: Literal["mock", "http", "llm"]
    profile: dict


class RubricRequest(Contract):
    rubric_key: Key
    criteria: Annotated[str, Field(min_length=3, max_length=2_000)]
    scale_min: int = Field(ge=0, le=100)
    scale_max: int = Field(ge=0, le=100)
    pass_score: int = Field(ge=0, le=100)


class ReviewRequest(Contract):
    experiment_id: UUID = Field(strict=False)
    work_item_id: UUID = Field(strict=False)
    rubric_id: UUID = Field(strict=False)
    verdict: Literal["PASS", "FAIL", "UNSURE"]
    score: int | None = None
    rationale: Annotated[str, Field(min_length=3, max_length=2_000)]
    expected_predecessor_id: UUID | None = Field(default=None, strict=False)


class ExperimentApprovalRequest(Contract):
    scope: Literal["experiment"] = "experiment"
    request: xp.ExperimentRequest
    reason: Annotated[str, Field(min_length=3, max_length=200)]
    valid_hours: int = Field(default=24, ge=1, le=approvals.MAX_HOURS)
    confirm: str


class JudgeApprovalRequest(Contract):
    pair_experiment_id: UUID | None = Field(default=None, strict=False)
    experiment_id: UUID = Field(strict=False)
    rubric_id: UUID = Field(strict=False)
    profile: dict
    cap_micro_usd: int = Field(gt=0, le=10_000_000_000)
    reason: Annotated[str, Field(min_length=3, max_length=200)]
    valid_hours: int = Field(default=24, ge=1, le=approvals.MAX_HOURS)
    confirm: str


class RevokeRequest(Contract):
    reason: Annotated[str, Field(min_length=3, max_length=200)]


class JudgeRunRequest(Contract):
    pair_experiment_id: UUID | None = Field(default=None, strict=False)
    experiment_id: UUID = Field(strict=False)
    rubric_id: UUID | None = Field(default=None, strict=False)
    profile: dict | None = None
    judge_config_id: UUID | None = Field(default=None, strict=False)
    cap_micro_usd: int = Field(gt=0, le=10_000_000_000)
    approval_id: UUID | None = Field(default=None, strict=False)
    perturbation: Literal["none", "verbose"] = "none"


def validate_profile(mode: str, profile: dict) -> dict:
    """A saved target holds configuration and secret references only, validated by the same contract as a run."""
    model = {"mock": xp.TargetSpec, "http": HttpTargetSpec, "llm": LlmTargetSpec}[mode]
    try:
        return typing.cast(type[Contract], model).model_validate(profile).model_dump(mode="json")
    except ValidationError:
        raise _error(422, "invalid_target_profile") from None


def integration_status() -> dict:
    """Presence and counts only. No value of any secret is ever returned."""
    def count(name: str) -> int:
        return len([x for x in os.getenv(name, "").split(",") if x.strip()])

    def keys(prefix: str) -> list[str]:
        return sorted(name.removeprefix(prefix) for name, value in os.environ.items()
                      if name.startswith(prefix) and value and not name.removeprefix(prefix).startswith("ENDPOINTS_"))

    try:
        langfuse = telemetry_export.load_config()
        destination = {"configured": langfuse is not None, "valid": True,
                       "destination": getattr(langfuse, "destination", None)}
    except telemetry_export.ConfigError as error:
        destination = {"configured": True, "valid": False, "problem": error.code}
    return {
        "langfuse": destination,
        "llm": {"approved_endpoints": count("EVALOPS_LLM_APPROVED_ENDPOINTS"),
                "approved_models": [x.strip() for x in os.getenv("EVALOPS_LLM_APPROVED_MODELS", "").split(",") if x.strip()],
                "credential_aliases": keys("EVALOPS_LLM_API_KEY_")},
        "http": {"approved_endpoints": count("EVALOPS_HTTP_TARGET_APPROVED_ENDPOINTS"),
                 "credential_aliases": keys("EVALOPS_HTTP_TARGET_TOKEN_")},
        "budget_approval_required_for_fixtures": os.getenv("EVALOPS_REQUIRE_BUDGET_APPROVAL") == "1",
    }


def _experiment_row(experiment: Experiment, job: Job, account: BudgetAccount) -> dict:
    manifest = experiment.manifest
    target = manifest["target"]
    label = (target["profile"]["model"] if target["mode"] == "llm"
             else f"{target['profile']['target_id']}@{target['profile']['revision']}" if target["mode"] == "http"
             else "scripted mock")
    return {
        "id": experiment.id, "name": manifest["name"], "created_at": _at(experiment.created_at),
        "state": job.state, "completion": job.completion, "terminal_reason": job.terminal_reason,
        "mode": target["mode"], "target": label, "evidence_class": manifest["evidence_class"],
        "dataset": {"key": manifest["dataset"]["dataset_key"], "version": manifest["dataset"]["version"],
                    "checksum": manifest["dataset"]["checksum"]},
        "cap_micro": account.cap_micro, "spent_micro": account.spent_micro, "held_micro": account.held_micro,
        "overrun_micro": account.overrun_micro,
    }


def _list_experiments(session: Session, limit: int, offset: int, state: str | None = None, mode: str | None = None,
                      query: str | None = None) -> dict:
    statement = (select(Experiment, Job, BudgetAccount).join(Job, Job.experiment_id == Experiment.id)
                 .join(BudgetAccount, BudgetAccount.experiment_id == Experiment.id)
                 .order_by(Experiment.created_at.desc(), Experiment.id))
    if state:
        statement = statement.where(Job.state == state)
    if mode:
        statement = statement.where(Experiment.manifest["target"]["mode"].as_string() == mode)
    if query:
        statement = statement.where(func.lower(Experiment.manifest["name"].as_string()).contains(query.lower(), autoescape=True)
                                    | cast(Experiment.id, String).startswith(query.lower(), autoescape=True))
    rows, total = _page(session, statement, limit, offset)
    return {"experiments": [_experiment_row(*row) for row in rows], "total": total, "limit": limit, "offset": offset}


def cohort_key(manifest: dict) -> dict:
    """Runs are summarized together only when the evidence is comparable. Model and application cohorts never mix."""
    return {"mode": manifest["target"]["mode"], "evidence_class": manifest["evidence_class"],
            "dataset_checksum": manifest["dataset"]["checksum"], "metrics": sorted(manifest["scoring"]["metrics"]),
            "scoring_spec_version": manifest["scoring"]["spec_version"],
            "evaluator_version": manifest["scoring"]["evaluator_version"], "repeats": manifest["execution"]["repeats"],
            "max_input_tokens": manifest["execution"]["max_input_tokens"],
            "max_output_tokens": manifest["execution"]["max_output_tokens"]}


def _run_summary(session: Session, experiment: Experiment, job: Job, account: BudgetAccount) -> dict:
    attempts = session.scalars(select(Attempt).where(Attempt.experiment_id == experiment.id,
                                                     Attempt.state != "ABANDONED_UNSENT")).all()
    latencies = sorted(a.latency_ms for a in attempts if a.latency_ms is not None)
    by_provenance: dict[str, int] = {}
    for attempt in attempts:
        if attempt.cost_micro is not None:
            kind = required(attempt.cost_provenance)
            by_provenance[kind] = by_provenance.get(kind, 0) + attempt.cost_micro
        reconciled = (attempt.reconciliation or {}).get("actual_micro")
        if reconciled is not None:  # recorded money, in the same class the ledger uses
            kind = "RECONCILED" if experiment.manifest["target"]["mode"] == "llm" else "SIMULATED"
            by_provenance[kind] = by_provenance.get(kind, 0) + reconciled
    from evalops import budget
    invoiced = budget.ledger_view(session, experiment.id)["actual_billed_micro"]  # None means unknown, never zero
    return {
        **_experiment_row(experiment, job, account),
        "metrics": {a["metric"] if a["repeat_index"] == 0 else f"{a['metric']} (repeat {a['repeat_index']})": {
            "mean": a["mean"], "coverage": a["coverage"], "eligible": a["eligible"], "passed": a["counts"].get("PASS", 0),
            "failed": a["counts"].get("FAIL", 0)} for a in xp.aggregates(session, experiment)},
        "latency": {"median_ms": latencies[len(latencies) // 2] if latencies else None,
                    "max_ms": latencies[-1] if latencies else None, "attempts": len(latencies),
                    "provenance": "simulated" if experiment.manifest["target"]["mode"] == "mock" else "measured-wall"},
        "cost": {"simulated_micro": by_provenance.get("SIMULATED"), "provider_reported_micro": by_provenance.get("REPORTED"),
                 "computed_estimate_micro": by_provenance.get("COMPUTED"),
                 "reconciled_micro": by_provenance.get("RECONCILED"),
                 "unknown_held_micro": account.held_micro, "overrun_micro": account.overrun_micro,
                 "actual_invoiced_micro": invoiced},
    }


def analytics(session: Session, limit: int = 50) -> dict:
    rows = session.execute(select(Experiment, Job, BudgetAccount).join(Job, Job.experiment_id == Experiment.id)
                           .join(BudgetAccount, BudgetAccount.experiment_id == Experiment.id)
                           .where(Job.state == "COMPLETED").order_by(Experiment.created_at.desc()).limit(limit)).all()
    cohorts: dict[str, dict] = {}
    for experiment, job, account in rows:
        key = cohort_key(experiment.manifest)
        cohort = cohorts.setdefault(digest(key), {"cohort_id": digest(key)[:16], **key,
                                                  "kind": {"llm": "model", "http": "application"}.get(key["mode"], "mock"),
                                                  "dataset": experiment.manifest["dataset"]["dataset_key"], "runs": []})
        cohort["runs"].append(_run_summary(session, experiment, job, account))
    return {"cohorts": list(cohorts.values()), "note": "Descriptive only. Runs in different cohorts are not comparable.",
            "window": limit}


def case_detail(session: Session, experiment_id: UUID, work_item_id: UUID) -> dict:
    experiment = session.get(Experiment, experiment_id)
    item = session.get(WorkItem, work_item_id)
    if experiment is None or item is None or item.experiment_id != experiment_id:
        raise _error(404, "case_not_found")
    version = session.get(DatasetVersion, experiment.dataset_version_id)
    case = xp.intact_cases(required(version))[item.case_id]
    attempts = session.scalars(select(Attempt).where(Attempt.work_item_id == item.id).order_by(Attempt.attempt_no)).all()
    external = experiment.manifest["target"]["mode"] in ("http", "llm")
    reviews = session.scalars(select(ReviewEvent).where(ReviewEvent.work_item_id == item.id)
                              .order_by(ReviewEvent.created_at, ReviewEvent.id)).all()
    return {
        "experiment_id": experiment_id, "work_item_id": item.id, "case_id": item.case_id, "repeat_index": item.repeat_index,
        "state": item.state, "evidence_class": experiment.manifest["evidence_class"],
        "case": {k: case.get(k) for k in ("task_type", "input", "context", "expected", "critical", "split",
                                          "content_digest")},
        "evaluation": item.evaluation, "attempts": [xp.attempt_view(a, http=external) for a in attempts],
        "reviews": [review_view(r) for r in reviews],
        "latest_review_ids": {r.rubric_key: str(r.id) for r in reviews
                              if not any(other.predecessor_id == r.id for other in reviews)},
    }


def review_view(row: ReviewEvent) -> dict:
    return {"id": row.id, "work_item_id": row.work_item_id, "rubric_id": row.rubric_id, "rubric_key": row.rubric_key,
            "verdict": row.verdict, "score": row.score, "rationale": row.rationale, "actor": row.actor, "role": row.role,
            "predecessor_id": row.predecessor_id, "created_at": _at(row.created_at)}


def create_review(session: Session, body: ReviewRequest, actor: str, role: str) -> ReviewEvent:
    item = session.execute(select(WorkItem).where(WorkItem.id == body.work_item_id).with_for_update()
                           .execution_options(populate_existing=True)).scalar_one_or_none()
    if item is None or item.experiment_id != body.experiment_id:
        raise _error(404, "case_not_found")
    if item.state in ("PENDING", "IN_FLIGHT"):
        raise _error(409, "case_not_finished")
    rubric = session.get(RubricVersion, body.rubric_id)
    if rubric is None:
        raise _error(404, "rubric_not_found")
    if body.score is not None and not rubric.scale_min <= body.score <= rubric.scale_max:
        raise _error(422, "score_outside_scale")
    chain = session.scalars(select(ReviewEvent).where(ReviewEvent.work_item_id == item.id,
                                                      ReviewEvent.rubric_key == rubric.rubric_key)).all()
    superseded = {r.predecessor_id for r in chain}
    latest = next((r.id for r in chain if r.id not in superseded), None)
    if body.expected_predecessor_id != latest:
        raise _error(409, "review_conflict")  # someone else reviewed meanwhile: refresh and confirm again
    row = ReviewEvent(id=uuid4(), experiment_id=body.experiment_id, work_item_id=item.id, rubric_id=rubric.id,
                      rubric_key=rubric.rubric_key, verdict=body.verdict, score=body.score, rationale=body.rationale,
                      actor=actor, role=role, predecessor_id=latest)
    session.add(row)
    try:
        session.flush()
    except IntegrityError:
        raise _error(409, "review_conflict") from None
    return row


def approval_view(session: Session, row: BudgetApproval) -> dict:
    revoked = session.get(BudgetRevocation, row.id)
    used_by = (session.scalar(select(ExperimentApproval.experiment_id).where(ExperimentApproval.approval_id == row.id))
               or session.scalar(select(JudgeRun.experiment_id).where(JudgeRun.approval_id == row.id)))
    return {"id": row.id, "scope": row.scope, "subject_digest": row.subject_digest, "estimate_digest": row.estimate_digest,
            "cap_micro": row.cap_micro, "max_requests": row.max_requests, "actor": row.actor, "reason": row.reason,
            "expires_at": _at(row.expires_at), "created_at": _at(row.created_at),
            "status": approvals.problem(session, row.id) or ("in_use" if used_by else "usable"),
            "used_by_experiment_id": used_by,
            "revoked_by": revoked.actor if revoked else None}


def experiment_html(report: dict, manifest: dict) -> str:
    def e(value) -> str:
        return html.escape("" if value is None else str(value))

    rows = "".join(
        f"<tr><td>{e(c['case_id'])}</td><td>{e(c['state'])}</td><td>"
        + "<br>".join(f"{e(r['metric'])}: {e(r['status'])}" for r in c["evaluation"] or [])
        + f"</td><td>{e(c['attempts'][-1]['output'] if c['attempts'] else '')}</td></tr>" for c in report["cases"])
    metrics = "".join(f"<tr><td>{e(m['metric'])}</td><td>{e(m['mean'])}</td><td>{e(m['coverage'])}</td></tr>"
                      for m in report["aggregates"])
    budget = report["budget"]
    spent = budget["spent_micro"] if "spent_micro" in budget else budget["simulated_spent_micro"]
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'><title>EvalOps experiment report</title><style>"
        "body{font:14px system-ui;margin:2rem;max-width:70rem}table{border-collapse:collapse;margin:1rem 0}"
        "td,th{border:1px solid #bbb;padding:.35rem .6rem;vertical-align:top;text-align:left}</style></head><body>"
        f"<h1>{e(manifest['name'])}</h1><p>Evidence class <strong>{e(report['evidence_class'])}</strong>. "
        f"State {e(report['job']['state'])} / {e(report['job']['completion'])}. Manifest {e(report['manifest_checksum'])}."
        f"</p><p>Cost class {e(budget['cost_class'])}; spent {e(spent)} micro-USD; held {e(budget['held_unknown_micro'])}; "
        f"invoiced {e(budget['actual_billed_micro'])} (blank means unknown).</p>"
        f"<h2>Metrics</h2><table><tr><th>Metric</th><th>Mean</th><th>Coverage</th></tr>{metrics}</table>"
        f"<h2>Cases ({len(report['cases'])} shown)</h2><table><tr><th>Case</th><th>State</th><th>Results</th>"
        f"<th>Output</th></tr>{rows}</table></body></html>")


def register(router, db_dependency, actor_of) -> None:
    Db = Annotated[Session, Depends(db_dependency)]

    @router.get("/me")
    def me(request: Request) -> dict:
        actor, role = actor_of(request)
        return {"actor": actor, "role": role}

    @router.get("/experiments")
    def list_experiments(session: Db, limit: Limit = 20, offset: Offset = 0, state: str | None = None,
                         mode: str | None = None, q: Annotated[str | None, Query(max_length=80)] = None) -> dict:
        return _list_experiments(session, limit, offset, state, mode, q)

    @router.get("/overview")
    def overview(session: Db) -> dict:
        states = dict(session.execute(select(Job.state, func.count()).group_by(Job.state)).all())
        recent_gates = session.scalars(select(GateReport).order_by(GateReport.created_at.desc()).limit(8)).all()
        return {
            "datasets": session.scalar(select(func.count()).select_from(Dataset)), "experiment_states": states,
            "recent": _list_experiments(session, 8, 0)["experiments"],
            "gates": [{"id": g.id, "verdict": g.verdict, "release_eligible": g.release_eligible,
                       "candidate_experiment_id": g.candidate_experiment_id, "created_at": _at(g.created_at)}
                      for g in recent_gates],
            "baselines": session.scalar(select(func.count()).select_from(BaselineApproval)),
        }

    @router.get("/experiments/{experiment_id}/work-items/{work_item_id}")
    def get_case(experiment_id: UUID, work_item_id: UUID, session: Db) -> dict:
        return case_detail(session, experiment_id, work_item_id)

    @router.get("/experiments/{experiment_id}/export")
    def export_report(experiment_id: UUID, request: Request, session: Db,
                      format: Literal["json", "html"] = "json") -> Response:
        actor, role = actor_of(request)
        if role != "owner":  # exports carry case outputs out of the application
            raise _error(403, "owner_required")
        with session.begin():
            experiment = session.get(Experiment, experiment_id)
            if experiment is None:
                raise _error(404, "experiment_not_found")
            report = xp.report(session, experiment_id, limit=1500)
            session.add(AuditEvent(actor=actor, role=role, action="export_experiment", subject_type="experiment",
                                   subject_id=str(experiment_id), detail={"format": format}))
            name = f"evalops-experiment-{experiment_id}.{format}"
            headers = {"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"}
            if format == "html":
                return HTMLResponse(experiment_html(report, experiment.manifest), headers=headers)
            reviews = session.scalars(select(ReviewEvent).where(ReviewEvent.experiment_id == experiment_id)
                                      .order_by(ReviewEvent.created_at, ReviewEvent.id)).all()
            document = {"manifest": experiment.manifest, "report": report,
                        "human_reviews": [review_view(r) for r in reviews]}
            return JSONResponse(json.loads(json.dumps(document, default=str)), headers=headers)

    @router.get("/analytics")
    def get_analytics(session: Db, limit: Limit = 50) -> dict:
        return analytics(session, limit)

    @router.get("/settings")
    def settings(request: Request, session: Db) -> dict:
        actor, role = actor_of(request)
        from evalops import budget
        return {"actor": actor, "role": role, "integrations": integration_status(),
                "price_tables": [t.as_dict() for t in budget.PRICE_TABLES.values()]}

    @router.get("/baselines")
    def list_baselines(session: Db, limit: Limit = 50, offset: Offset = 0) -> dict:
        statement = select(BaselineApproval).order_by(BaselineApproval.scope_key, BaselineApproval.revision.desc())
        rows, total = _page(session, statement, limit, offset)
        seen: set[str] = set()
        result = []
        for (row,) in rows:
            result.append({"approval_id": row.id, "scope_key": row.scope_key, "revision": row.revision,
                           "experiment_id": row.experiment_id, "purpose": row.purpose, "actor": row.actor,
                           "reason": row.reason, "evidence_digest": row.evidence_digest, "approved_at": _at(row.approved_at),
                           "current": offset == 0 and row.scope_key not in seen})
            seen.add(row.scope_key)
        return {"approvals": result, "total": total}

    @router.get("/gate-policies")
    def list_policies(session: Db, limit: Limit = 100, offset: Offset = 0) -> dict:
        rows, total = _page(session, select(GatePolicyRow).order_by(GatePolicyRow.policy_key, GatePolicyRow.version.desc()),
                            limit, offset)
        return {"policies": [{"policy_key": r.policy_key, "version": r.version, "kind": r.kind, "checksum": r.checksum,
                              "body": r.body, "created_at": _at(r.created_at)} for (r,) in rows], "total": total}

    @router.get("/gate-reports")
    def list_gate_reports(session: Db, limit: Limit = 20, offset: Offset = 0) -> dict:
        rows, total = _page(session, select(GateReport).order_by(GateReport.created_at.desc()), limit, offset)
        return {"reports": [{"id": r.id, "verdict": r.verdict, "exit_code": r.exit_code,
                             "release_eligible": r.release_eligible, "report_digest": r.report_digest,
                             "candidate_experiment_id": r.candidate_experiment_id,
                             "baseline_approval_id": r.baseline_approval_id, "created_at": _at(r.created_at)}
                            for (r,) in rows], "total": total}

    # ---- prompts and targets ----------------------------------------------------------------------------------
    def prompt_view(row: PromptVersion) -> dict:
        return {"id": row.id, "prompt_id": row.prompt_id, "version": row.version, "system": row.system,
                "template": row.template, "checksum": row.checksum, "created_by": row.created_by,
                "created_at": _at(row.created_at)}

    @router.get("/prompts")
    def list_prompts(session: Db, limit: Limit = 100, offset: Offset = 0) -> dict:
        rows, total = _page(session, select(PromptVersion).order_by(PromptVersion.prompt_id, PromptVersion.created_at.desc()),
                            limit, offset)
        return {"prompts": [prompt_view(r) for (r,) in rows], "total": total}

    @router.post("/prompts", status_code=201)
    def create_prompt(body: PromptRequest, request: Request, session: Db) -> dict:
        try:
            asset = xp.PromptAsset(prompt_id=body.prompt_id, version=body.version, system=body.system, template=body.template)
        except ValidationError:
            raise _error(422, "invalid_prompt_template") from None
        with session.begin():
            row = PromptVersion(id=uuid4(), prompt_id=asset.prompt_id, version=asset.version, system=asset.system,
                                template=asset.template, checksum=asset.checksum(), created_by=actor_of(request)[0])
            session.add(row)
            try:
                session.flush()
            except IntegrityError:
                raise _error(409, "prompt_version_exists") from None
            session.refresh(row)
            return prompt_view(row)

    @router.post("/prompt-versions/{version_id}/preview")
    def preview_prompt(version_id: UUID, body: PreviewRequest, session: Db) -> dict:
        row = session.get(PromptVersion, version_id)
        if row is None:
            raise _error(404, "prompt_not_found")
        if "{context}" in row.template and not body.context:
            raise _error(422, "prompt_missing_context")
        from evalops.datasets import AnswerKey, Case
        case = Case(id="preview", task_type="qa", input=body.input, context=body.context or None,
                    expected=AnswerKey(answers=["preview"]), split="test", source_family="preview")
        return {"system": row.system, "user": xp.render_prompt(row.template, case), "checksum": row.checksum}

    def target_view(row: TargetVersion) -> dict:
        return {"id": row.id, "target_key": row.target_key, "version": row.version, "mode": row.mode,
                "profile": row.profile, "checksum": row.checksum, "created_by": row.created_by,
                "created_at": _at(row.created_at)}

    @router.get("/targets")
    def list_targets(session: Db, limit: Limit = 100, offset: Offset = 0) -> dict:
        rows, total = _page(session, select(TargetVersion).order_by(TargetVersion.target_key, TargetVersion.version.desc()),
                            limit, offset)
        return {"targets": [target_view(r) for (r,) in rows], "total": total}

    @router.post("/targets", status_code=201)
    def create_target(body: TargetRequest, request: Request, session: Db) -> dict:
        profile = validate_profile(body.mode, body.profile)
        with session.begin():
            latest = session.scalar(select(func.max(TargetVersion.version))
                                    .where(TargetVersion.target_key == body.target_key)) or 0
            row = TargetVersion(id=uuid4(), target_key=body.target_key, version=latest + 1, mode=body.mode, profile=profile,
                                checksum=digest(profile), created_by=actor_of(request)[0])
            session.add(row)
            try:
                session.flush()
            except IntegrityError:
                raise _error(409, "target_version_conflict") from None
            session.refresh(row)
            return target_view(row)

    # ---- rubrics, reviews, judge ------------------------------------------------------------------------------
    def rubric_view(row: RubricVersion) -> dict:
        return {"id": row.id, "rubric_key": row.rubric_key, "version": row.version, "criteria": row.criteria,
                "scale_min": row.scale_min, "scale_max": row.scale_max, "pass_score": row.pass_score,
                "checksum": row.checksum, "created_at": _at(row.created_at)}

    @router.get("/rubrics")
    def list_rubrics(session: Db) -> dict:
        rows = session.scalars(select(RubricVersion).order_by(RubricVersion.rubric_key, RubricVersion.version.desc())
                               .limit(200)).all()
        return {"rubrics": [rubric_view(r) for r in rows]}

    @router.post("/rubrics", status_code=201)
    def create_rubric(body: RubricRequest, request: Request, session: Db) -> dict:
        if not body.scale_min < body.scale_max or not body.scale_min <= body.pass_score <= body.scale_max:
            raise _error(422, "invalid_rubric_scale")
        with session.begin():
            latest = session.scalar(select(func.max(RubricVersion.version))
                                    .where(RubricVersion.rubric_key == body.rubric_key)) or 0
            content = body.model_dump(mode="json") | {"version": latest + 1}
            row = RubricVersion(id=uuid4(), version=latest + 1, checksum=digest(content),
                                created_by=actor_of(request)[0], **body.model_dump())
            session.add(row)
            try:
                session.flush()
            except IntegrityError:
                raise _error(409, "rubric_version_conflict") from None
            session.refresh(row)
            return rubric_view(row)

    @router.post("/reviews", status_code=201)
    def post_review(body: ReviewRequest, request: Request, session: Db) -> dict:
        actor, role = actor_of(request)  # identity comes from the credential, never from the body
        with session.begin():
            row = create_review(session, body, actor, role)
            session.refresh(row)
            return review_view(row)

    @router.post("/judge-runs/estimate")
    def judge_estimate(body: JudgeRunRequest, session: Db) -> dict:
        profile = body.profile
        if body.judge_config_id is not None:
            if profile is not None or body.rubric_id is not None:
                raise _error(422, "judge_config_decides_profile_rubric_and_perturbation")
            profile = judge.configured(session, body.judge_config_id, body.pair_experiment_id is not None).content["profile"]
        if profile is None:
            raise _error(422, "rubric_and_profile_required")
        try:
            return judge.estimate(session, body.experiment_id, profile, body.pair_experiment_id)
        except ValidationError:
            raise _error(422, "invalid_judge_profile") from None

    @router.post("/judge-runs", status_code=202)
    def create_judge_run(body: JudgeRunRequest, request: Request, session: Db) -> dict:
        with session.begin():
            run = judge.create_run(session, experiment_id=body.experiment_id, rubric_id=body.rubric_id,
                                   profile=body.profile, cap_micro=body.cap_micro_usd, approval_id=body.approval_id,
                                   actor=actor_of(request)[0], perturbation=body.perturbation,
                                   pair_experiment_id=body.pair_experiment_id, judge_config_id=body.judge_config_id)
            session.refresh(run)
            return judge.view(session, run)

    @router.get("/experiments/{experiment_id}/judge-runs")
    def judge_runs(experiment_id: UUID, request: Request, session: Db) -> dict:
        rows = session.scalars(select(JudgeRun).where(JudgeRun.experiment_id == experiment_id)
                               .order_by(JudgeRun.created_at.desc()).limit(20)).all()
        actor, role = actor_of(request)
        hidden = hidden_judge_runs(session, actor) if role != "owner" else set()  # blind labelling comes first
        return {"runs": [judge.view(session, r) for r in rows if r.id not in hidden],
                "hidden_until_labelled": sum(r.id in hidden for r in rows)}

    @router.post("/judge-runs/{run_id}/cancel")
    def cancel_judge(run_id: UUID, session: Db) -> dict:
        with session.begin():
            return judge.view(session, judge.cancel_run(session, run_id))

    # ---- budget approvals and audit ---------------------------------------------------------------------------
    @router.get("/budget-approvals")
    def list_approvals(session: Db, limit: Limit = 50, offset: Offset = 0) -> dict:
        rows, total = _page(session, select(BudgetApproval).order_by(BudgetApproval.created_at.desc()), limit, offset)
        return {"approvals": [approval_view(session, r) for (r,) in rows], "total": total}

    @router.post("/budget-approvals", status_code=201)
    def approve_experiment_budget(body: ExperimentApprovalRequest, request: Request, session: Db) -> dict:
        """Authorizes exactly this configuration at exactly this estimate. Nothing is run or sent."""
        if body.confirm != "approve-budget":
            raise _error(422, "confirmation_required")
        with session.begin():
            xp._authorize_profile(body.request.target)
            version, cases = xp._frozen_version(session, body.request.dataset_version_id)
            manifest = xp.build_manifest(body.request, version, cases)
            row = approvals.create(
                session, scope="experiment", subject_digest=approvals.subject_of(manifest),
                estimate_digest=approvals.estimate_of(manifest), cap_micro=manifest["budget"]["cap_micro"],
                max_requests=approvals.requests_of(manifest), actor=actor_of(request)[0], reason=body.reason,
                hours=body.valid_hours)
            session.refresh(row)
            return approval_view(session, row) | {"estimate": manifest["budget"]["estimate"]}

    @router.post("/budget-approvals/judge", status_code=201)
    def approve_judge_budget(body: JudgeApprovalRequest, request: Request, session: Db) -> dict:
        if body.confirm != "approve-budget":
            raise _error(422, "confirmation_required")
        with session.begin():
            experiment = session.get(Experiment, body.experiment_id)
            rubric = session.get(RubricVersion, body.rubric_id)
            if experiment is None or rubric is None:
                raise _error(404, "subject_not_found")
            try:
                profile = judge.parse_profile(body.profile).model_dump(mode="json")
            except ValidationError:
                raise _error(422, "invalid_judge_profile") from None
            pair = session.get(Experiment, body.pair_experiment_id) if body.pair_experiment_id else None
            if body.pair_experiment_id and pair is None:
                raise _error(404, "subject_not_found")
            estimated = judge.estimate(session, body.experiment_id, profile, body.pair_experiment_id)
            row = approvals.create(
                session, scope="judge", subject_digest=judge.subject_digest(experiment, rubric, profile, pair),
                estimate_digest=digest(estimated), cap_micro=body.cap_micro_usd,
                max_requests=max(estimated["judgeable"], 1), actor=actor_of(request)[0], reason=body.reason,
                hours=body.valid_hours)
            session.refresh(row)
            return approval_view(session, row) | {"estimate": estimated}

    @router.post("/budget-approvals/{approval_id}/revoke")
    def revoke(approval_id: UUID, body: RevokeRequest, request: Request, session: Db) -> dict:
        with session.begin():
            row = session.get(BudgetApproval, approval_id)
            if row is None:
                raise _error(404, "approval_not_found")
            if session.get(BudgetRevocation, approval_id) is None:
                session.add(BudgetRevocation(approval_id=approval_id, actor=actor_of(request)[0], reason=body.reason))
                session.flush()
            return approval_view(session, row)

    @router.get("/audit-events")
    def audit_events(request: Request, session: Db, limit: Limit = 50, offset: Offset = 0) -> dict:
        if actor_of(request)[1] != "owner":
            raise _error(403, "owner_required")
        rows, total = _page(session, select(AuditEvent).order_by(AuditEvent.id.desc()), limit, offset)
        return {"events": [{"id": r.id, "actor": r.actor, "role": r.role, "action": r.action,
                            "subject_type": r.subject_type, "subject_id": r.subject_id, "detail": r.detail,
                            "at": _at(r.at)} for (r,) in rows], "total": total}
