"""T08 judge configuration freeze and held-out protection (ADR-20).

A configuration is a server-built snapshot of everything that decides how the judge answers and how its answers are
compared with human labels. It is edited while DRAFT, becomes immutable when FROZEN and is SUPERSEDED when a later
version of the same key is frozen. A run that references it stores its id and checksum.

Held-out labels are opened only for a run of a configuration that was frozen before anyone was shown human labels for
those cases. What was shown is read from the stored calibration reports, so reports made before this module count too.

This controls the order of work inside the application. It does not show that a judge is accurate or unbiased.
"""

import inspect
from types import SimpleNamespace
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from evalops import calibration, judge, llm_gateway, pairwise, pairwise_service
from evalops.database import DatasetVersion, required
from evalops.datasets import digest
from evalops.execution import Experiment, WorkItem
from evalops.experiments import DomainError
from evalops.research_models import AnalysisReport, CalibrationStudy
from evalops.workspace_models import AuditEvent, JudgeConfig, JudgeRun, RubricVersion

SCHEMA = "judge-config-v1"
PROMPT_VERSION = "judge-prompt-v1"
SCORING_VERSION = "judge-scoring-v1"
ADJUDICATION_VERSION = "human-adjudication-v1"
GUARD_VERSION = "held-out-v1"
SPLIT_METHOD = "source-family-sha256"


def _source_digest(*objects) -> str:
    """Identity of the code that builds requests and reads answers. A change makes frozen configurations unrunnable."""
    return digest([inspect.getsource(item) for item in objects])


def _template(pair: bool, perturbation: str) -> str:
    """The request document rendered with placeholders, so a changed layout changes the snapshot."""
    rubric = RubricVersion(criteria="{criteria}", scale_min=0, scale_max=1)
    case = SimpleNamespace(input="{input}", expected="{reference}")
    if pair:
        return judge._pair_document(rubric, case, "{first}", "{second}")  # type: ignore[arg-type]
    return judge._document(rubric, case, "{output}", perturbation)  # type: ignore[arg-type]


def snapshot(rubric: RubricVersion, *, mode: str, profile: dict, perturbation: str, split_seed: int,
             held_out_percent: int) -> dict:
    """Validates the inputs and builds the full configuration. The same inputs and code give the same document."""
    pair = mode == "pairwise"
    try:
        spec = judge.parse_profile(profile)
    except ValidationError:
        raise DomainError(422, "invalid_judge_profile") from None
    if isinstance(spec, judge.ScriptedJudge):
        spec = judge.fit_scripted(spec, profile, pair)
    if pair and perturbation != "none":
        raise DomainError(422, "perturbation_not_supported_for_pairs")
    stored = spec.model_dump(mode="json")
    live = isinstance(spec, llm_gateway.LlmTargetSpec)
    gateway = ((llm_gateway.build_body, llm_gateway.routing, llm_gateway.parse_completion, llm_gateway.LlmTarget)
               if live else (judge._scripted,))
    return {
        "schema": SCHEMA, "mode": mode,
        "provider": spec.provider if isinstance(spec, llm_gateway.LlmTargetSpec) else "mock",
        "model": spec.model if isinstance(spec, llm_gateway.LlmTargetSpec) else spec.adapter,
        "model_identity": {
            "requested": spec.model if isinstance(spec, llm_gateway.LlmTargetSpec) else spec.adapter,
            "provider_may_change_weights_behind_this_name": live,
        },
        "profile": stored,
        "routing": llm_gateway.routing(spec) if isinstance(spec, llm_gateway.LlmTargetSpec) else None,
        "rubric": {"id": str(rubric.id), "key": rubric.rubric_key, "version": rubric.version,
                   "criteria": rubric.criteria, "scale_min": rubric.scale_min, "scale_max": rubric.scale_max,
                   "pass_score": rubric.pass_score, "checksum": rubric.checksum},
        "prompts": {"version": PROMPT_VERSION, "system": judge.PAIR_SYSTEM_PROMPT if pair else judge.SYSTEM_PROMPT,
                    "template": _template(pair, perturbation)},
        "parameters": {"max_input_tokens": judge.MAX_INPUT_TOKENS, "max_output_tokens": judge.MAX_OUTPUT_TOKENS,
                       "timeout_ms": judge.TIMEOUT_MS, "perturbation": perturbation,
                       "response_format_sent": "json_object" if live else None, "retries": 0},
        "scoring": {
            "version": SCORING_VERSION,
            "verdict_schema": (judge.PairVerdict if pair else judge.JudgeVerdict).model_json_schema(),
            "comparison_method": pairwise.METHOD_VERSION if pair else calibration.METHOD_VERSION,
            "logic_digest": _source_digest(judge._units, judge._document, judge._pair_document, judge.interpret,
                                           judge._judge_one, calibration.agreement, calibration.cohen_kappa, *gateway),
        },
        "presentation": (
            {"cases": "first repeat only", "orders_per_case": 2, "stored_preference": "candidate, not position"}
            if pair else {"cases": "every work item, by repeat index and case id", "orders_per_case": 1}),
        "adjudication": {
            "version": ADJUDICATION_VERSION, "judge_may_adjudicate": False,
            "rules": ["only a case with differing human labels", "adjudicator did not label that case",
                      "one adjudication per case, append only"],
            "logic_digest": _source_digest(pairwise_service.adjudicate, pairwise_service._reference),
        },
        "split": None if pair else {"method": SPLIT_METHOD, "seed": split_seed, "held_out_percent": held_out_percent,
                                    "logic_digest": _source_digest(calibration.split_of)},
    }


def _inputs(content: dict) -> dict:
    split = content["split"] or {"seed": 0, "held_out_percent": 0}
    return {"mode": content["mode"], "profile": content["profile"], "perturbation": content["parameters"]["perturbation"],
            "split_seed": split["seed"], "held_out_percent": split["held_out_percent"]}


def intact(config: JudgeConfig) -> None:
    """The stored snapshot is the one that was checksummed."""
    if digest(config.content) != config.checksum:
        raise DomainError(409, "judge_config_checksum_mismatch")


def verify(session: Session, config: JudgeConfig) -> None:
    """Before any evaluation: the snapshot is intact and the running code would build exactly the same one."""
    intact(config)
    rubric = session.get(RubricVersion, UUID(config.content["rubric"]["id"]))
    if rubric is None:
        raise DomainError(409, "judge_config_drift")
    try:
        current = snapshot(rubric, **_inputs(config.content))
    except (DomainError, ValidationError, KeyError):
        raise DomainError(409, "judge_config_drift") from None
    if digest(current) != config.checksum:
        raise DomainError(409, "judge_config_drift")


def check_run(session: Session, run: JudgeRun) -> None:
    """The worker calls this before it sends anything for a run that references a configuration."""
    config = required(session.get(JudgeConfig, run.judge_config_id))
    if run.config_checksum != config.checksum or config.state == "DRAFT":
        raise DomainError(409, "judge_config_checksum_mismatch")
    verify(session, config)
    if (run.profile != config.content["profile"] or str(run.rubric_id) != config.content["rubric"]["id"]
            or run.perturbation != config.content["parameters"]["perturbation"]):
        raise DomainError(409, "judge_config_drift")


def _audit(session: Session, actor: str, role: str, action: str, subject_type: str, subject_id, detail: dict) -> None:
    session.add(AuditEvent(actor=actor, role=role, action=action, subject_type=subject_type, subject_id=str(subject_id),
                           detail=detail))


def _rubric(session: Session, rubric_id: UUID) -> RubricVersion:
    rubric = session.get(RubricVersion, rubric_id)
    if rubric is None:
        raise DomainError(404, "rubric_not_found")
    return rubric


def _lock_key(session: Session, key: str) -> None:
    """Version numbering and freezing of one configuration key happen one transaction at a time."""
    session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"judge-config:{key}"})


def locked(session: Session, config_id: UUID, *, share: bool = False) -> JudgeConfig:
    config = session.scalar(select(JudgeConfig).where(JudgeConfig.id == config_id).with_for_update(read=share)
                            .execution_options(populate_existing=True))
    if config is None:
        raise DomainError(404, "judge_config_not_found")
    return config


def create(session: Session, *, config_key: str, rubric_id: UUID, actor: str, **inputs) -> JudgeConfig:
    content = snapshot(_rubric(session, rubric_id), **inputs)
    _lock_key(session, config_key)
    latest = session.scalar(select(func.max(JudgeConfig.version)).where(JudgeConfig.config_key == config_key)) or 0
    config = JudgeConfig(id=uuid4(), config_key=config_key, version=latest + 1, state="DRAFT", content=content,
                         checksum=digest(content), created_by=actor)
    session.add(config)
    session.flush()
    return config


def revise(session: Session, config_id: UUID, *, rubric_id: UUID, **inputs) -> JudgeConfig:
    config = locked(session, config_id)
    if config.state != "DRAFT":
        raise DomainError(409, "judge_config_is_immutable")
    content = snapshot(_rubric(session, rubric_id), **inputs)
    config.content, config.checksum = content, digest(content)
    session.flush()
    return config


def freeze(session: Session, config_id: UUID, *, expected_checksum: str, actor: str) -> JudgeConfig:
    """Freezes the reviewed draft and supersedes the previously frozen version of the key, in one transaction."""
    found = session.get(JudgeConfig, config_id)
    if found is None:
        raise DomainError(404, "judge_config_not_found")
    _lock_key(session, found.config_key)
    config = locked(session, config_id)
    if config.checksum != expected_checksum:
        raise DomainError(409, "judge_config_checksum_mismatch")
    if config.state == "FROZEN":
        return config  # a retry of the same freeze
    if config.state == "SUPERSEDED":
        raise DomainError(409, "judge_config_superseded")
    verify(session, config)  # a draft made by older code is revised first
    previous = session.scalar(select(JudgeConfig).where(JudgeConfig.config_key == config.config_key,
                                                        JudgeConfig.state == "FROZEN").with_for_update())
    if previous is not None:
        if previous.version > config.version:
            raise DomainError(409, "a_newer_version_is_already_frozen")
        previous.state, previous.superseded_by_id = "SUPERSEDED", config.id
        session.flush()
        _audit(session, actor, "owner", "supersede_judge_config", "judge_config", previous.id,
               {"superseded_by": str(config.id), "checksum": previous.checksum})
    config.state, config.frozen_by = "FROZEN", actor
    session.flush()
    session.refresh(config)  # frozen_at is set by the database
    _audit(session, actor, "owner", "freeze_judge_config", "judge_config", config.id,
           {"key": config.config_key, "version": config.version, "checksum": config.checksum})
    session.flush()
    return config


def returned_models(session: Session, config: JudgeConfig) -> list[str]:
    """The model names providers reported on runs of this configuration. More than one means the name moved."""
    rows = session.execute(text(
        "SELECT DISTINCT a.response_meta->>'returned_model' FROM judge_attempt a JOIN judge_run r ON r.id = a.judge_run_id "
        "WHERE r.judge_config_id = :c AND a.response_meta->>'returned_model' IS NOT NULL ORDER BY 1"), {"c": config.id})
    return [row[0] for row in rows]


def reference(config: JudgeConfig | None) -> dict | None:
    if config is None:
        return None
    return {"id": str(config.id), "key": config.config_key, "version": config.version, "state": config.state,
            "checksum": config.checksum, "frozen_by": config.frozen_by,
            "frozen_at": config.frozen_at.isoformat() if config.frozen_at else None}


# ---- held-out protection ---------------------------------------------------------------------------------------------
def revealed(study: CalibrationStudy, split: str) -> list[dict]:
    return [item for item in study.items if split == "all" or item["split"] == split]


def holds_held_out(session: Session, report: AnalysisReport) -> bool:
    if report.kind != "calibration":
        return False
    study = required(session.get(CalibrationStudy, UUID(report.config["study_id"])))
    return any(item["split"] == "held_out" for item in revealed(study, report.config["split"]))


def _case_keys(session: Session, work_item_ids: set[str]) -> dict[str, set[str]]:
    """Identity of the cases behind work items: their input text, and their source family within the dataset."""
    keys: dict[str, set[str]] = {}
    versions: dict[UUID, tuple[str, dict]] = {}
    rows = session.execute(select(WorkItem.id, WorkItem.case_id, Experiment.dataset_version_id)
                           .join(Experiment, Experiment.id == WorkItem.experiment_id)
                           .where(WorkItem.id.in_([UUID(i) for i in work_item_ids])))
    for item_id, case_id, version_id in rows:
        if version_id not in versions:
            version = required(session.get(DatasetVersion, version_id))
            versions[version_id] = (version.dataset_key, {c["id"]: c for c in version.manifest["cases"]})
        dataset, cases = versions[version_id]
        keys[str(item_id)] = case_identity(dataset, cases[case_id])
    return keys


def case_identity(dataset: str, case: dict) -> set[str]:
    keys = {"family:" + digest([dataset, case.get("source_family", case["id"])])}
    if not case.get("metadata", {}).get("erased"):  # every erased case holds the same placeholder text
        keys.add("input:" + digest(case["input"]))
    return keys


def _shown(session: Session) -> list[tuple[AnalysisReport, set[str]]]:
    """Every stored calibration report and the cases whose human labels it showed."""
    # ponytail: reads every calibration report on each held-out request. Add an exposure table if there are thousands.
    reports = session.scalars(select(AnalysisReport).where(AnalysisReport.kind == "calibration")
                              .order_by(AnalysisReport.created_at)).all()
    items = [{e["work_item_id"] for e in report.result.get("label_events", [])} for report in reports]
    keys = _case_keys(session, set().union(*items)) if any(items) else {}
    return [(report, set().union(*(keys.get(i, set()) for i in shown)) if shown else set())
            for report, shown in zip(reports, items, strict=True)]


def guard_calibration(session: Session, study: CalibrationStudy, run: JudgeRun, split: str) -> dict:
    """Refuses an invalid order of work and returns what the new report must record. Raises before anything is read."""
    config = session.get(JudgeConfig, run.judge_config_id) if run.judge_config_id else None
    held = [item for item in revealed(study, split) if item["split"] == "held_out"]
    block: dict = {"version": GUARD_VERSION, "judge_config": reference(config), "held_out_items": len(held)}
    if config is not None:
        intact(config)
        del block["judge_config"]["state"]  # it changes when a later version is frozen; a report must replay
    if not held:
        return block
    if config is None or run.config_checksum != config.checksum or config.frozen_at is None:
        raise DomainError(409, "held_out_requires_frozen_judge_config")
    planned = config.content["split"]
    if (study.seed, study.held_out_percent) != (planned["seed"], planned["held_out_percent"]):
        raise DomainError(409, "split_differs_from_frozen_config")
    # Concurrent held-out requests are serialised, so each one sees the reports before it.
    session.execute(text("SELECT pg_advisory_xact_lock(hashtext('judge-config:held-out'))"))
    keys = set().union(*_case_keys(session, {item["work_item_id"] for item in held}).values())
    others: set[str] = set()
    for report, seen in _shown(session):
        if not keys & seen:
            continue
        if report.created_at <= config.frozen_at:
            raise DomainError(409, "held_out_labels_seen_before_freeze")
        other = ((report.result.get("held_out_guard") or {}).get("judge_config") or {}).get("checksum")
        if other and other != config.checksum:
            others.add(other)
    block["other_configs_evaluated_on_these_cases"] = len(others)
    return block
