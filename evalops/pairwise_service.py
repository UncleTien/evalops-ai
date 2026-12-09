"""T08 blind pairwise studies: assignment, append-only labels, adjudication and the replayable report.

Reviewers see the input, the reference, two outputs in a per-reviewer balanced order and the criteria. Which run an
output came from, other people's labels and judge opinions are not part of what they are given."""

from itertools import combinations
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from evalops import calibration, pairwise
from evalops.database import (
    DatasetVersion,
    required,
)
from evalops.datasets import digest
from evalops.execution import Attempt, Experiment, Job, WorkItem
from evalops.experiments import DomainError, intact_cases
from evalops.feedback import redact
from evalops.research_models import PairAdjudication, PairLabel, PairStudy
from evalops.workspace_models import JudgeAttempt, JudgeRun, RubricVersion

FINISHED = ("COMPLETED", "CANCELLED", "INTERRUPTED", "FAILED")


def _outputs(session: Session, experiment_id: UUID) -> dict[str, UUID]:
    """case id -> first-repeat work item that produced an output."""
    rows = session.execute(select(WorkItem.case_id, WorkItem.id).join(Attempt, Attempt.id == WorkItem.final_attempt_id)
                           .where(WorkItem.experiment_id == experiment_id, WorkItem.repeat_index == 0,
                                  Attempt.output.is_not(None))).all()
    return {case_id: item_id for case_id, item_id in rows}


def create_study(session: Session, *, name: str, experiment_a: UUID, experiment_b: UUID, rubric_ids: list[UUID],
                 thresholds: dict, seed: int, actor: str) -> PairStudy:
    first, second = session.get(Experiment, experiment_a), session.get(Experiment, experiment_b)
    if first is None or second is None:
        raise DomainError(404, "experiment_not_found")
    if first.id == second.id or first.manifest["dataset"]["checksum"] != second.manifest["dataset"]["checksum"]:
        raise DomainError(409, "pair_runs_not_comparable")
    if any(required(session.get(Job, e.id)).state not in FINISHED for e in (first, second)):
        raise DomainError(409, "experiment_not_finished")
    criteria = []
    for rubric_id in rubric_ids:
        rubric = session.get(RubricVersion, rubric_id)
        if rubric is None:
            raise DomainError(404, "rubric_not_found")
        criteria.append({"rubric_id": str(rubric.id), "key": rubric.rubric_key, "version": rubric.version,
                         "criteria": rubric.criteria, "scale_min": rubric.scale_min, "scale_max": rubric.scale_max,
                         "checksum": rubric.checksum})
    if len({c["key"] for c in criteria}) != len(criteria):
        raise DomainError(422, "duplicate_criterion")
    cases = intact_cases(required(session.get(DatasetVersion, first.dataset_version_id)))
    left, right = _outputs(session, first.id), _outputs(session, second.id)
    items = [{"case_id": c, "family": cases[c].get("source_family", c), "work_item_a": str(left[c]),
              "work_item_b": str(right[c])} for c in sorted(cases) if c in left and c in right]
    if not items:
        raise DomainError(422, "nothing_to_label")
    study = PairStudy(id=uuid4(), name=name, experiment_a=first.id, experiment_b=second.id, criteria=criteria,
                      thresholds=thresholds, items=items, seed=seed, created_by=actor)
    session.add(study)
    session.flush()
    return study


def _study(session: Session, study_id: UUID) -> PairStudy:
    study = session.get(PairStudy, study_id)
    if study is None:
        raise DomainError(404, "study_not_found")
    return study


def _labels(session: Session, study_id: UUID, cutoff: int | None = None) -> list[PairLabel]:
    statement = select(PairLabel).where(PairLabel.study_id == study_id).order_by(PairLabel.id)
    if cutoff is not None:
        statement = statement.where(PairLabel.id <= cutoff)
    return list(session.scalars(statement))


def labelled_by(session: Session, study_id: UUID, reviewer: str) -> set[str]:
    return set(session.scalars(select(PairLabel.case_id).where(PairLabel.study_id == study_id,
                                                               PairLabel.reviewer == reviewer)))


def owes_labels(session: Session, study: PairStudy, reviewer: str) -> bool:
    return len(labelled_by(session, study.id, reviewer)) < len(study.items)


def _presented(session: Session, study: PairStudy, item: dict, cases: dict, swapped: bool) -> dict:
    outputs = []
    for key in ("work_item_a", "work_item_b"):
        work = required(session.get(WorkItem, UUID(item[key])))
        outputs.append(required(session.get(Attempt, work.final_attempt_id)).output)
    if swapped:
        outputs.reverse()
    case = cases[item["case_id"]]
    return {"case_id": item["case_id"], "input": case["input"], "reference": case["expected"],
            "left": outputs[0], "right": outputs[1]}


def _cases(session: Session, study: PairStudy) -> dict:
    experiment = required(session.get(Experiment, study.experiment_a))
    return intact_cases(required(session.get(DatasetVersion, experiment.dataset_version_id)))


def assignment(session: Session, study_id: UUID, reviewer: str) -> dict:
    study = _study(session, study_id)
    ids = [i["case_id"] for i in study.items]
    done = labelled_by(session, study_id, reviewer)
    swapped = pairwise.swapped_cases(ids, study.seed, reviewer)
    by_id = {i["case_id"]: i for i in study.items}
    pending = [c for c in calibration.blind_order(ids, study.seed, reviewer) if c not in done]
    cases = _cases(session, study)
    return {"study_id": study.id, "name": study.name, "total": len(ids), "labelled": len(done), "remaining": len(pending),
            "criteria": [{k: c[k] for k in ("key", "criteria", "scale_min", "scale_max")} for c in study.criteria],
            "items": [_presented(session, study, by_id[c], cases, c in swapped) for c in pending[:10]]}


def add_label(session: Session, study_id: UUID, *, case_id: str, preference: str, scores: dict, comment: str | None,
              reviewer: str) -> None:
    study = _study(session, study_id)
    ids = [i["case_id"] for i in study.items]
    if case_id not in ids:
        raise DomainError(404, "item_not_in_study")
    if case_id in labelled_by(session, study_id, reviewer):
        raise DomainError(409, "already_labelled")
    swapped = case_id in pairwise.swapped_cases(ids, study.seed, reviewer)
    stored: dict = {}
    if preference == "cannot_judge":
        if scores:
            raise DomainError(422, "abstention_has_no_scores")
        if not (comment or "").strip():
            raise DomainError(422, "abstention_needs_a_reason")
    else:
        if set(scores) != {c["key"] for c in study.criteria}:
            raise DomainError(422, "score_every_criterion")
        for criterion in study.criteria:
            values = scores[criterion["key"]]
            if any(not criterion["scale_min"] <= values[side] <= criterion["scale_max"] for side in ("left", "right")):
                raise DomainError(422, "score_outside_scale")
            stored[criterion["key"]] = {"a": values["right" if swapped else "left"],
                                        "b": values["left" if swapped else "right"]}
    session.add(PairLabel(study_id=study.id, case_id=case_id, reviewer=reviewer, swapped=swapped, scores=stored,
                          preference=pairwise.to_candidate(preference, swapped),
                          comment=redact(comment)[0] if comment else None))
    session.flush()


def _by_case(labels: list[PairLabel]) -> dict[str, list[PairLabel]]:
    grouped: dict[str, list[PairLabel]] = {}
    for label in labels:
        grouped.setdefault(label.case_id, []).append(label)
    return grouped


def disputes(session: Session, study_id: UUID, actor: str) -> dict:
    """Cases whose reviewers disagree and that `actor` may adjudicate: not one of the people who labelled them."""
    study = _study(session, study_id)
    done = set(session.scalars(select(PairAdjudication.case_id).where(PairAdjudication.study_id == study_id)))
    ids = [i["case_id"] for i in study.items]
    by_id = {i["case_id"]: i for i in study.items}
    swapped = pairwise.swapped_cases(ids, study.seed, actor)
    cases = _cases(session, study)
    found = []
    for case_id, rows in sorted(_by_case(_labels(session, study_id)).items()):
        if case_id in done or len({r.preference for r in rows}) < 2 or any(r.reviewer == actor for r in rows):
            continue
        found.append(_presented(session, study, by_id[case_id], cases, case_id in swapped))
    return {"study_id": study.id, "name": study.name, "disputes": found[:10], "total": len(found),
            "criteria": [{k: c[k] for k in ("key", "criteria", "scale_min", "scale_max")} for c in study.criteria]}


def adjudicate(session: Session, study_id: UUID, *, case_id: str, preference: str, reason: str, actor: str) -> None:
    study = _study(session, study_id)
    rows = _by_case(_labels(session, study_id)).get(case_id, [])
    if len({r.preference for r in rows}) < 2:
        raise DomainError(409, "nothing_to_adjudicate")
    if any(r.reviewer == actor for r in rows):
        raise DomainError(403, "adjudicator_labelled_this_case")
    if session.scalar(select(PairAdjudication.id).where(PairAdjudication.study_id == study_id,
                                                        PairAdjudication.case_id == case_id)):
        raise DomainError(409, "already_adjudicated")
    swapped = case_id in pairwise.swapped_cases([i["case_id"] for i in study.items], study.seed, actor)
    session.add(PairAdjudication(study_id=study.id, case_id=case_id, adjudicator=actor,
                                 preference=pairwise.to_candidate(preference, swapped), reason=redact(reason)[0]))
    session.flush()


def events(session: Session, study_id: UUID) -> dict:
    """The full decision history, for the owner."""
    _study(session, study_id)
    adjudications = session.scalars(select(PairAdjudication).where(PairAdjudication.study_id == study_id)
                                    .order_by(PairAdjudication.id))
    return {
        "labels": [{"reviewer": r.reviewer, "case_id": r.case_id, "preference": r.preference, "scores": r.scores,
                    "shown_swapped": r.swapped, "comment": r.comment, "at": r.created_at.isoformat()}
                   for r in _labels(session, study_id)],
        "adjudications": [{"adjudicator": a.adjudicator, "case_id": a.case_id, "preference": a.preference,
                           "reason": a.reason, "at": a.created_at.isoformat()} for a in adjudications],
    }


def _reference(rows: list[PairLabel], adjudicated: str | None) -> tuple[str, str | None]:
    """The human reference of a case and how it was reached. A single opinion is never called agreement."""
    if adjudicated is not None:
        return "adjudicated", None if adjudicated == "cannot_judge" else adjudicated
    usable = [r.preference for r in rows if r.preference != "cannot_judge"]
    if not usable:
        return ("unlabelled" if not rows else "abstained"), None
    if len(set(usable)) > 1:
        return "unresolved", None
    return ("agreed" if len(usable) >= 2 else "single_reviewer"), usable[0]


def report(session: Session, config: dict) -> dict:
    study = _study(session, UUID(config["study_id"]))
    labels = _labels(session, study.id, config["label_cutoff"])
    grouped = _by_case(labels)
    adjudicated = {a.case_id: a.preference for a in session.scalars(select(PairAdjudication).where(
        PairAdjudication.study_id == study.id, PairAdjudication.id <= config["adjudication_cutoff"]))}
    family = {i["case_id"]: i["family"] for i in study.items}
    reviewers = sorted({r.reviewer for r in labels})
    by_reviewer = {name: {r.case_id: r for r in labels if r.reviewer == name} for name in reviewers}

    cases, reference = [], {}
    for item in study.items:
        rows = grouped.get(item["case_id"], [])
        basis, value = _reference(rows, adjudicated.get(item["case_id"]))
        cases.append({"case_id": item["case_id"], "labels": len(rows), "basis": basis, "reference": value})
        if value is not None and basis in ("agreed", "adjudicated"):
            reference[item["case_id"]] = value

    between, pooled = [], []
    for first, second in combinations(reviewers, 2):
        shared = sorted(set(by_reviewer[first]) & set(by_reviewer[second]))
        coded = [(family[c], pairwise.CODES[by_reviewer[first][c].preference], pairwise.CODES[by_reviewer[second][c].preference])
                 for c in shared if "cannot_judge" not in (by_reviewer[first][c].preference, by_reviewer[second][c].preference)]
        entry: dict = {"reviewers": [first, second], "shared": len(shared), "excluded_for_abstention": len(shared) - len(coded),
                 "preference": pairwise.agreement(coded, [0, 1, 2], weighted=False, seed=study.seed), "criteria": {}}
        for criterion in study.criteria:
            scale = list(range(criterion["scale_min"], criterion["scale_max"] + 1))
            scored = [(family[c], by_reviewer[first][c].scores[criterion["key"]][side],
                       by_reviewer[second][c].scores[criterion["key"]][side])
                      for c in shared for side in ("a", "b")
                      if by_reviewer[first][c].scores and by_reviewer[second][c].scores]
            entry["criteria"][criterion["key"]] = pairwise.agreement(scored, scale, weighted=True, seed=study.seed)
        between.append(entry)
        pooled.append(entry["preference"])

    # Thresholds are applied to the weakest reviewer pair, so one good pair cannot hide a poor one.
    two = sum(1 for rows in grouped.values() if len([r for r in rows if r.preference != "cannot_judge"]) >= 2)
    shared_pairs = [p for p in pooled if p["n"]]  # people with nothing in common say nothing either way
    exact = [p["exact_agreement"] for p in shared_pairs]
    kappas = [p["kappa"] for p in shared_pairs]
    verdict = pairwise.threshold_verdict(study.thresholds, items_with_two_labels=two,
                                         exact_agreement=min(exact) if exact else None,
                                         kappa=min(kappas) if kappas and None not in kappas else None)

    scores: dict[str, dict] = {}
    for criterion in study.criteria:
        for side in ("a", "b"):
            values = [r.scores[criterion["key"]][side] for r in labels if r.scores]
            scores.setdefault(criterion["key"], {})[side] = {"n": len(values),
                                                             "mean": sum(values) / len(values) if values else None}

    result = {
        "method": pairwise.METHOD_VERSION, "study_id": str(study.id), "items": len(study.items),
        "inputs": {"experiment_a": str(study.experiment_a), "experiment_b": str(study.experiment_b),
                   "criteria": [c["checksum"] for c in study.criteria],
                   "labels_digest": digest([[r.reviewer, r.case_id, r.preference, r.scores] for r in labels]),
                   "adjudications_digest": digest(sorted(adjudicated.items()))},
        "reviewers": [{"name": name, "labelled": len(by_reviewer[name]),
                       "abstained": sum(r.preference == "cannot_judge" for r in by_reviewer[name].values()),
                       "blinding_enforced": name != "owner"} for name in reviewers],
        "preference_counts": {p: sum(r.preference == p for r in labels) for p in (*pairwise.PREFERENCES, "cannot_judge")},
        "cases": cases,
        "reference_counts": {basis: sum(c["basis"] == basis for c in cases)
                             for basis in ("agreed", "adjudicated", "unresolved", "single_reviewer", "abstained", "unlabelled")},
        "criteria_means": scores, "between_reviewers": between, "thresholds": verdict,
        "judge": None,
        "limitations": [name for name, present in (
            ("fewer_than_two_reviewers", len(reviewers) < 2),
            ("small_sample", len(study.items) < pairwise.SMALL_SAMPLE),
            ("unresolved_disagreements", any(c["basis"] == "unresolved" for c in cases)),
            ("owner_labels_are_not_blind", "owner" in reviewers),
        ) if present],
        "claim": "Human preference between two recorded outputs. It does not decide a release and the judge stays advisory.",
    }
    if config.get("judge_run_id"):
        section = _judge_section(session, study, UUID(config["judge_run_id"]), reference, family,
                                 config.get("judge_family_candidate"))
        # The key is absent on older reports, so those replay unchanged.
        result["judge"] = section | ({"config": config["judge_config"]} if "judge_config" in config else {})
    return result


def _judge_section(session: Session, study: PairStudy, run_id: UUID, reference: dict, family: dict,
                   own: str | None) -> dict:
    run = session.get(JudgeRun, run_id)
    if run is None or (run.experiment_id, run.pair_experiment_id) != (study.experiment_a, study.experiment_b):
        raise DomainError(409, "judge_run_does_not_match_study")
    if run.state != "COMPLETED":
        raise DomainError(409, "judge_run_not_finished")
    case_of = {UUID(i["work_item_a"]): i["case_id"] for i in study.items}
    verdicts: dict[str, dict[bool, str | None]] = {}
    for attempt in session.scalars(select(JudgeAttempt).where(JudgeAttempt.judge_run_id == run.id)):
        if attempt.work_item_id in case_of:
            verdicts.setdefault(case_of[attempt.work_item_id], {})[attempt.swapped] = attempt.preference
    ordered = [(verdicts.get(c["case_id"], {}).get(False), verdicts.get(c["case_id"], {}).get(True)) for c in study.items]
    consistent = {case_id: v[False] for case_id, v in verdicts.items()
                  if v.get(False) is not None and v.get(False) == v.get(True)}
    shared = sorted(set(consistent) & set(reference))
    rows = [(family[c], pairwise.CODES[required(consistent[c])], pairwise.CODES[reference[c]]) for c in shared]
    return {
        "judge_run_id": str(run.id), "checksum": run.checksum,
        "evidence": "simulated judge" if run.profile.get("adapter") == "mock-judge" else "model judge",
        "position": pairwise.position_effect(ordered),
        "agreement_with_reference": pairwise.agreement(rows, [0, 1, 2], weighted=False, seed=study.seed),
        "self_preference": pairwise.self_preference([(family[c], required(consistent[c]), reference[c]) for c in shared], own,
                                                    seed=study.seed) if own else None,
        "note": "Only cases where the judge chose the same candidate in both orders are compared with the reference.",
    }
