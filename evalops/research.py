"""T07, T08, T09 and T11 services: build inputs from immutable evidence, run the pure methods, store a replayable
artifact. Nothing here changes an experiment, a baseline, a gate or ground truth."""

from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from evalops import budget, calibration, diagnosis, judge_config, pairwise_service, pareto, stats
from evalops import release as rel
from evalops.database import (
    DatasetVersion,
    required,
)
from evalops.datasets import digest
from evalops.execution import Attempt, Experiment, Job, WorkItem
from evalops.experiments import DomainError, intact_cases
from evalops.regression import compatibility
from evalops.research_models import (
    AnalysisReport,
    CalibrationLabel,
    CalibrationStudy,
    PairAdjudication,
    PairLabel,
    PairStudy,
    StageEvidence,
)
from evalops.workspace_models import JudgeAttempt, JudgeConfig, JudgeRun, RubricVersion


def _evidence(session: Session, experiment_id: UUID) -> tuple[Experiment, dict]:
    evidence = rel.build_evidence(session, experiment_id)  # refuses unfinished and paused experiments
    return required(session.get(Experiment, experiment_id)), evidence


def _cases(session: Session, experiment: Experiment) -> dict[str, dict]:
    version = session.get(DatasetVersion, experiment.dataset_version_id)
    return intact_cases(required(version))


# ---- T07 -------------------------------------------------------------------------------------------------------------
def stability_result(session: Session, config: dict) -> dict:
    experiment, evidence = _evidence(session, UUID(config["experiment_id"]))
    if config["metric"] not in evidence["scoring"]["metrics"]:
        raise DomainError(422, "metric_not_run")
    return {"method": stats.METHOD_VERSION, "evidence_class": evidence["evidence_class"],
            "inputs": {"experiment_id": config["experiment_id"], "evidence_digest": evidence["evidence_digest"]},
            "completion": evidence["job"]["completion"], **stats.stability(evidence, config["metric"])}


def paired_result(session: Session, config: dict) -> dict:
    experiment, baseline = _evidence(session, UUID(config["baseline_experiment_id"]))
    _, candidate = _evidence(session, UUID(config["candidate_experiment_id"]))
    compat = compatibility(baseline, candidate, config["allowed_axes"])
    # Repeats must match exactly. Only the release rule "one repeat" is irrelevant to a descriptive analysis.
    failed = [name for name in compat["failed_checks"] if name != "single_repeat"]
    if failed:
        raise DomainError(409, "incompatible_" + failed[0])
    metrics = config["metrics"]
    if any(m not in baseline["scoring"]["metrics"] for m in metrics) or config["primary_metric"] not in metrics:
        raise DomainError(422, "metric_not_run")
    families = {case_id: case["source_family"] for case_id, case in _cases(session, required(experiment)).items()}
    results = {m: stats.paired(baseline, candidate, m, families=families, cluster=config["cluster"], seed=config["seed"],
                               resamples=config["resamples"]) for m in metrics}
    adjusted = stats.holm({m: r["mcnemar_p"] for m, r in results.items() if r["mcnemar_p"] is not None})
    for name, result in results.items():
        result["holm_adjusted_p"] = adjusted.get(name)
        result["role"] = "primary" if name == config["primary_metric"] else "exploratory"
    return {
        "method": stats.METHOD_VERSION, "evidence_class": candidate["evidence_class"], "changed_axes": compat["changed_axes"],
        "inputs": {"baseline": {"experiment_id": config["baseline_experiment_id"], "evidence_digest": baseline["evidence_digest"]},
                   "candidate": {"experiment_id": config["candidate_experiment_id"],
                                 "evidence_digest": candidate["evidence_digest"]}},
        "metrics": results,
        "claim": "Descriptive support for a human decision. Not a release verdict. Absence of significance is not equivalence.",
    }


# ---- T11 -------------------------------------------------------------------------------------------------------------
def _cohort(manifest: dict) -> dict:
    from evalops.workspace_api import cohort_key  # imported late: workspace_api imports this module
    return cohort_key(manifest)


def pareto_result(session: Session, config: dict) -> dict:
    metric = config["quality_metric"]
    reference = None
    points = []
    for raw in config["experiment_ids"]:
        experiment = session.get(Experiment, UUID(raw))
        if experiment is None:
            raise DomainError(404, "experiment_not_found")
        job = session.get(Job, experiment.id)
        manifest = experiment.manifest
        point = {"id": raw, "name": manifest["name"], "evidence_class": manifest["evidence_class"],
                 "quality": None, "cost_micro": None, "latency_p95_ms": None}
        reference = reference or _cohort(manifest)
        if _cohort(manifest) != reference:
            points.append(point | {"excluded_reason": "incompatible_cohort"})
            continue
        job = required(job)
        if job.state != "COMPLETED" or job.completion != "COMPLETE":
            points.append(point | {"excluded_reason": "incomplete_run"})
            continue
        evidence = rel.build_evidence(session, experiment.id)
        scored = [r for r in evidence["results"] if r["metric"] == metric and r["status"] in ("PASS", "FAIL")]
        eligible = [r for r in evidence["results"] if r["metric"] == metric and r["status"] != "N/A"]
        if not eligible:
            points.append(point | {"excluded_reason": "metric_not_run"})
            continue
        passes = sum(r["status"] == "PASS" for r in scored)
        point["quality"] = sum(r["score"] for r in scored) / len(scored) if scored else None
        point["coverage"], point["n"] = len(scored) / len(eligible), len(scored)
        point["pass_rate_wilson95"] = list(stats.wilson(passes, len(scored)) or []) or None
        ledger = budget.ledger_view(session, experiment.id)
        unknown = ledger["unreconciled_holds"] or ledger["cost_class"] == "evaluation-only"
        spent = ledger.get("spent_micro") if manifest["target"]["mode"] == "llm" else ledger["simulated_spent_micro"]
        point["cost_micro"] = None if unknown else spent + ledger["overrun_micro"]
        point["cost_provenance"] = "unknown" if unknown else ledger["cost_class"]
        latencies = list(session.scalars(select(Attempt.latency_ms).where(
            Attempt.experiment_id == experiment.id, Attempt.target_status == "OK", Attempt.latency_ms.is_not(None))))
        point["latency_p95_ms"] = pareto.percentile_rank([v for v in latencies if v is not None], 0.95)
        point["latency_n"] = len(latencies)
        point["latency_provenance"] = "simulated" if manifest["target"]["mode"] == "mock" else "measured-wall"
        point["evidence_digest"] = evidence["evidence_digest"]
        if point["coverage"] < config["min_coverage"]:
            point["excluded_reason"] = "coverage_below_minimum"
        points.append(point)
    result = pareto.frontier(points)
    details = {p["id"]: p for p in points}
    result["excluded"] = [e | {"name": details[e["id"]]["name"]} for e in result["excluded"]]
    return {"method": pareto.METHOD_VERSION, "quality_metric": metric, "cohort": reference, **result,
            "claim": "A frontier for these runs only. Different units are not combined and no run is ranked overall."}


# ---- T09 -------------------------------------------------------------------------------------------------------------
def app_identity(manifest: dict) -> str:
    if manifest["target"]["mode"] != "http":
        raise DomainError(409, "stage_evidence_needs_an_application_target")
    profile = manifest["target"]["profile"]
    return f"{profile['target_id']}@{profile['revision']}"


def ingest_stages(session: Session, experiment_id: UUID, records: list[dict], actor: str) -> dict:
    experiment = session.get(Experiment, experiment_id)
    if experiment is None:
        raise DomainError(404, "experiment_not_found")
    identity = app_identity(experiment.manifest)
    attempts = set(session.scalars(select(Attempt.id).where(Attempt.experiment_id == experiment_id)))
    for record in records:
        if record["app_identity"] != identity:
            raise DomainError(409, "app_identity_mismatch")
        if record["attempt_id"] not in attempts:
            raise DomainError(409, "attempt_not_in_experiment")
    stored = duplicates = 0
    keys = {(r.attempt_id, r.stage, r.status, r.evidence_pointer) for r in session.scalars(
        select(StageEvidence).where(StageEvidence.experiment_id == experiment_id))}
    for record in records:
        key = (record["attempt_id"], record["stage"], record["status"], record["evidence_pointer"])
        if key in keys:
            duplicates += 1
            continue
        keys.add(key)
        session.add(StageEvidence(experiment_id=experiment_id, created_by=actor, **record))
        stored += 1
    session.flush()
    return {"stored": stored, "duplicates": duplicates}


def diagnosis_result(session: Session, config: dict) -> dict:
    experiment_id = UUID(config["experiment_id"])
    experiment, evidence = _evidence(session, experiment_id)
    app_identity(experiment.manifest)
    records: dict[UUID, list[dict]] = {}
    for row in session.scalars(select(StageEvidence).where(StageEvidence.experiment_id == experiment_id,
                                                           StageEvidence.id <= config["stage_cutoff"])
                               .order_by(StageEvidence.id)):
        records.setdefault(row.attempt_id, []).append(
            {"stage": row.stage, "status": row.status, "evidence_pointer": row.evidence_pointer,
             "trace_id": row.trace_id, "observed_at": row.observed_at})
    users: dict[str, set[UUID]] = {}
    for attempt_id, stage_rows in records.items():
        for stage_row in stage_rows:
            users.setdefault(stage_row["trace_id"], set()).add(attempt_id)
    windows = {a.id: (a.created_at, a.settled_at or a.created_at) for a in session.scalars(
        select(Attempt).where(Attempt.experiment_id == experiment_id))}
    cases, attributions = [], {}
    for item in sorted(session.scalars(select(WorkItem).where(WorkItem.experiment_id == experiment_id)),
                       key=lambda i: (i.case_id, i.repeat_index)):
        if item.repeat_index != 0:
            continue  # one episode per case: the registered diagnostic unit
        outcome = diagnosis.black_box(item.state, item.evaluation or [])
        final = item.final_attempt_id
        trace = records.get(final, []) if final else []
        aware = diagnosis.attribute(
            trace, outcome=outcome, window=windows.get(final) if final else None,
            foreign_traces={t for t, ids in users.items() if ids - {item.final_attempt_id}})
        attributions[item.case_id] = aware
        cases.append({"case_id": item.case_id, "attempt_id": str(item.final_attempt_id) if item.final_attempt_id else None,
                      "black_box": outcome, "trace_aware": aware, "stage_records": len(trace)})
    return {
        "method": diagnosis.RULES_VERSION, "evidence_class": evidence["evidence_class"],
        "inputs": {"experiment_id": config["experiment_id"], "evidence_digest": evidence["evidence_digest"],
                   "stage_records_digest": digest(sorted(
                       [str(k), r["stage"], r["status"], r["evidence_pointer"], r["trace_id"], r["observed_at"].isoformat()]
                       for k, v in records.items() for r in v))},
        "cases": cases,
        "summary": diagnosis.score_against_labels(attributions, config["labels"]) if cases else None,
        "claim": "Stages are what the application reported. This is observation, not proof of cause.",
    }


DEFAULT_SEED = 20260101
DEFAULT_HELD_OUT_PERCENT = 30


# ---- T08 -------------------------------------------------------------------------------------------------------------
def _pairwise_config(session: Session, config: dict) -> dict | None:
    """A pairwise study has no held-out split. The report states whether the judge was frozen before its first label."""
    run = session.get(JudgeRun, UUID(config["judge_run_id"]))
    if run is None or run.judge_config_id is None:
        return None
    row = required(session.get(JudgeConfig, run.judge_config_id))
    judge_config.intact(row)
    first = session.scalar(select(func.min(PairLabel.created_at)).where(PairLabel.study_id == UUID(config["study_id"])))
    return {"id": str(row.id), "checksum": row.checksum,
            "frozen_before_first_label": bool(row.frozen_at and (first is None or row.frozen_at < first))}


def create_study(session: Session, *, name: str, judge_run_id: UUID, seed: int | None, held_out_percent: int | None,
                 actor: str) -> CalibrationStudy:
    run = session.get(JudgeRun, judge_run_id)
    if run is None:
        raise DomainError(404, "judge_run_not_found")
    if run.state != "COMPLETED":
        raise DomainError(409, "judge_run_not_finished")
    if run.pair_experiment_id is not None:
        raise DomainError(409, "pairwise_run_has_no_scores")
    planned = (required(session.get(JudgeConfig, run.judge_config_id)).content["split"]
               if run.judge_config_id else None)
    if planned and ((seed is not None and seed != planned["seed"])
                    or (held_out_percent is not None and held_out_percent != planned["held_out_percent"])):
        raise DomainError(409, "split_differs_from_frozen_config")
    fallback = planned or {"seed": DEFAULT_SEED, "held_out_percent": DEFAULT_HELD_OUT_PERCENT}
    seed = fallback["seed"] if seed is None else seed
    held_out_percent = fallback["held_out_percent"] if held_out_percent is None else held_out_percent
    experiment = session.get(Experiment, run.experiment_id)
    families = {case_id: c["source_family"] for case_id, c in _cases(session, required(experiment)).items()}
    rows = session.execute(select(WorkItem.id, WorkItem.case_id).join(JudgeAttempt, JudgeAttempt.work_item_id == WorkItem.id)
                           .where(JudgeAttempt.judge_run_id == run.id, WorkItem.final_attempt_id.is_not(None))
                           .order_by(WorkItem.case_id, WorkItem.repeat_index)).all()
    items = [{"work_item_id": str(item_id), "case_id": case_id,
              "split": calibration.split_of(families[case_id], seed, held_out_percent)} for item_id, case_id in rows]
    if not items:
        raise DomainError(422, "nothing_to_label")
    study = CalibrationStudy(id=uuid4(), name=name, judge_run_id=run.id, seed=seed, held_out_percent=held_out_percent,
                             items=items, created_by=actor)
    session.add(study)
    session.flush()
    return study


def _study(session: Session, study_id: UUID) -> tuple[CalibrationStudy, JudgeRun, RubricVersion]:
    study = session.get(CalibrationStudy, study_id)
    if study is None:
        raise DomainError(404, "study_not_found")
    run = session.get(JudgeRun, study.judge_run_id)
    run = required(run)
    return study, run, required(session.get(RubricVersion, run.rubric_id))


def labelled(session: Session, study_id: UUID, reviewer: str) -> set[str]:
    return {str(x) for x in session.scalars(select(CalibrationLabel.work_item_id).where(
        CalibrationLabel.study_id == study_id, CalibrationLabel.reviewer == reviewer))}


def assignment(session: Session, study_id: UUID, reviewer: str) -> dict:
    """Blinded: only input, reference and output, in a reviewer-specific order. No target, judge or other labels."""
    study, run, rubric = _study(session, study_id)
    experiment = session.get(Experiment, run.experiment_id)
    cases = _cases(session, required(experiment))
    done = labelled(session, study_id, reviewer)
    by_id = {item["work_item_id"]: item for item in study.items}
    pending = [i for i in calibration.blind_order(list(by_id), study.seed, reviewer) if i not in done]
    items = []
    for item_id in pending[:20]:
        work = required(session.get(WorkItem, UUID(item_id)))
        case = cases[work.case_id]
        output = required(session.get(Attempt, work.final_attempt_id)).output
        items.append({"work_item_id": item_id, "input": case["input"], "reference": case["expected"], "output": output})
    return {"study_id": study_id, "name": study.name, "total": len(study.items), "labelled": len(done),
            "remaining": len(pending), "items": items,
            "rubric": {"criteria": rubric.criteria, "scale_min": rubric.scale_min, "scale_max": rubric.scale_max}}


def add_label(session: Session, study_id: UUID, *, work_item_id: UUID, score: int, comment: str | None,
              reviewer: str) -> None:
    study, _, rubric = _study(session, study_id)
    if str(work_item_id) not in {i["work_item_id"] for i in study.items}:
        raise DomainError(404, "item_not_in_study")
    if not rubric.scale_min <= score <= rubric.scale_max:
        raise DomainError(422, "score_outside_scale")
    if str(work_item_id) in labelled(session, study_id, reviewer):
        raise DomainError(409, "already_labelled")
    session.add(CalibrationLabel(study_id=study_id, work_item_id=work_item_id, reviewer=reviewer, score=score,
                                 comment=comment))
    session.flush()


def hidden_judge_runs(session: Session, reviewer: str) -> set[UUID]:
    """Judge opinions a reviewer must not see yet. While blind labels are owed, every judge run over the same
    experiment is hidden: another run scores the same outputs."""
    owed = [study.judge_run_id for study in session.scalars(select(CalibrationStudy))
            if len(labelled(session, study.id, reviewer)) < len(study.items)]
    experiments = set(session.scalars(select(JudgeRun.experiment_id).where(JudgeRun.id.in_(owed))))
    for pair in session.scalars(select(PairStudy)):
        if pairwise_service.owes_labels(session, pair, reviewer):
            experiments |= {pair.experiment_a, pair.experiment_b}
    if not experiments:
        return set()
    return set(session.scalars(select(JudgeRun.id).where(
        JudgeRun.experiment_id.in_(experiments) | JudgeRun.pair_experiment_id.in_(experiments))))


def calibration_result(session: Session, config: dict) -> dict:
    study, run, rubric = _study(session, UUID(config["study_id"]))
    split = config["split"]
    items = [i for i in study.items if split == "all" or i["split"] == split]
    judged = {str(a.work_item_id): a for a in session.scalars(select(JudgeAttempt).where(JudgeAttempt.judge_run_id == run.id))}
    labels: dict[str, dict[str, int]] = {}
    events = []
    case_of = {i["work_item_id"]: i["case_id"] for i in items}
    for row in session.scalars(select(CalibrationLabel).where(CalibrationLabel.study_id == study.id,
                                                              CalibrationLabel.id <= config["label_cutoff"])
                               .order_by(CalibrationLabel.id)):
        labels.setdefault(row.reviewer, {})[str(row.work_item_id)] = row.score
        if str(row.work_item_id) in case_of:
            events.append({"reviewer": row.reviewer, "case_id": case_of[str(row.work_item_id)],
                           "work_item_id": str(row.work_item_id), "score": row.score, "comment": row.comment,
                           "labelled_at": row.created_at.isoformat()})
    judge_scores = {i: required(a.score) for i, a in judged.items() if a.status == "SCORED"}
    reviewers = {}
    for reviewer, scores in sorted(labels.items()):
        pairs = [(scores[i["work_item_id"]], judge_scores[i["work_item_id"]]) for i in items
                 if i["work_item_id"] in scores and i["work_item_id"] in judge_scores]
        reviewers[reviewer] = calibration.agreement(pairs, rubric.scale_min, rubric.scale_max, planned=len(items))
        reviewers[reviewer]["measure"] = "judge-reviewer agreement"
        reviewers[reviewer]["blinding_enforced"] = reviewer != "owner"  # the owner can always read judge results
        reviewers[reviewer]["disagreements"] = sorted(
            i["case_id"] for i in items if i["work_item_id"] in scores and i["work_item_id"] in judge_scores
            and scores[i["work_item_id"]] != judge_scores[i["work_item_id"]])
    between = None
    if len(labels) >= 2:
        first, second = sorted(labels)[:2]
        pairs = [(labels[first][i["work_item_id"]], labels[second][i["work_item_id"]]) for i in items
                 if i["work_item_id"] in labels[first] and i["work_item_id"] in labels[second]]
        between = {"reviewers": [first, second],
                   **calibration.agreement(pairs, rubric.scale_min, rubric.scale_max, planned=len(items))}
    failures = sum(1 for i in items if i["work_item_id"] in judged and judged[i["work_item_id"]].status != "SCORED")
    return {
        "method": calibration.METHOD_VERSION, "study_id": config["study_id"], "split": split, "items": len(items),
        "inputs": {"judge_run_id": str(run.id), "judge_checksum": run.checksum, "rubric_checksum": rubric.checksum,
                   "labels_digest": digest({r: dict(sorted(v.items())) for r, v in labels.items()})},
        "judge_failures": failures, "judge_budget": {"spent_micro": run.spent_micro, "held_micro": run.held_micro},
        "reviewers": reviewers, "between_reviewers": between, "label_events": events,
        "claim": "No approved threshold exists. The judge stays advisory.",
        # Absent on reports made before configurations existed, so those replay unchanged.
        **({"held_out_guard": config["held_out_guard"]} if "held_out_guard" in config else {}),
    }


def judge_consistency_result(session: Session, config: dict) -> dict:
    """Test-retest, verbosity or rubric sensitivity: the same experiment judged twice."""
    first, second = (session.get(JudgeRun, UUID(config[k])) for k in ("first_run_id", "second_run_id"))
    if first is None or second is None:
        raise DomainError(404, "judge_run_not_found")
    if first.experiment_id != second.experiment_id or "COMPLETED" != first.state or "COMPLETED" != second.state:
        raise DomainError(409, "judge_runs_not_comparable")
    if first.pair_experiment_id is not None or second.pair_experiment_id is not None:
        raise DomainError(409, "pairwise_run_has_no_scores")
    rubrics = [required(session.get(RubricVersion, r.rubric_id)) for r in (first, second)]
    if (rubrics[0].scale_min, rubrics[0].scale_max) != (rubrics[1].scale_min, rubrics[1].scale_max):
        raise DomainError(409, "judge_scales_differ")
    scores = [{a.work_item_id: required(a.score) for a in session.scalars(select(JudgeAttempt).where(
        JudgeAttempt.judge_run_id == run.id, JudgeAttempt.status == "SCORED"))} for run in (first, second)]
    shared = sorted(set(scores[0]) & set(scores[1]), key=str)
    pairs = [(scores[0][i], scores[1][i]) for i in shared]
    varied = ([name for name, same in (("rubric", rubrics[0].checksum == rubrics[1].checksum),
                                       ("perturbation", first.perturbation == second.perturbation),
                                       ("judge", first.profile == second.profile)) if not same])
    return {
        "method": calibration.METHOD_VERSION, "varied": varied or ["nothing (test-retest)"],
        "inputs": {"first": first.checksum, "second": second.checksum},
        **calibration.agreement(pairs, rubrics[0].scale_min, rubrics[0].scale_max,
                                planned=len(set(scores[0]) | set(scores[1]))),
        "mean_shift": sum(b - a for a, b in pairs) / len(pairs) if pairs else None,
    }


# ---- stored artifacts ------------------------------------------------------------------------------------------------
BUILDERS = {"stability": stability_result, "paired": paired_result, "pareto": pareto_result,
            "diagnosis": diagnosis_result, "calibration": calibration_result, "pairwise": pairwise_service.report,
            "judge-consistency": judge_consistency_result}


CUTOFFS = {"diagnosis": (("stage_cutoff", StageEvidence.id),), "calibration": (("label_cutoff", CalibrationLabel.id),),
           "pairwise": (("label_cutoff", PairLabel.id), ("adjudication_cutoff", PairAdjudication.id))}


def create_report(session: Session, kind: str, config: dict, actor: str) -> AnalysisReport:
    if kind == "calibration":  # decided before any label is read
        study, run, _ = _study(session, UUID(config["study_id"]))
        config = config | {"held_out_guard": judge_config.guard_calibration(session, study, run, config["split"])}
    if kind == "pairwise" and config.get("judge_run_id"):
        config = config | {"judge_config": _pairwise_config(session, config)}
    for name, column in CUTOFFS.get(kind, ()):
        config = config | {name: session.scalar(select(func.max(column))) or 0}
    result = BUILDERS[kind](session, config)
    row = AnalysisReport(id=uuid4(), kind=kind, config=config, result=result, digest=digest(result), created_by=actor)
    session.add(row)
    session.flush()
    return row


def replay_report(session: Session, report_id: UUID) -> dict:
    row = session.get(AnalysisReport, report_id)
    if row is None:
        raise DomainError(404, "report_not_found")
    again = BUILDERS[row.kind](session, row.config)
    return {"report_id": report_id, "recorded_digest": row.digest, "replayed_digest": digest(again),
            "recorded_method": row.result.get("method"), "current_method": again.get("method"),
            "identical": digest(again) == row.digest == digest(row.result)}
