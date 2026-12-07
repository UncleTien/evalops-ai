"""Trace shape of an experiment. One trace per experiment:

    experiment (root span)
    ├── job.claim (one span per lease owner, closed when it finishes, loses the lease or is superseded)
    ├── case:<id> (work item span, one per case and repeat)
    │   ├── target.dispatch (attempt span: one per attempt with its own identity)
    │   │   └── events: budget.reserve / settle / hold / release, target.timeout, target.error, recovery.*
    │   └── evaluate:<metric> (evaluator span per metric, exists only when the item was scored)
    └── events: cancel.requested, job.cancelled, budget.blocked

The scripted mock is a span with `evalops.simulated=true`, never a generation, and it carries no model name, usage
or cost that could be mistaken for real inference. Timestamps are the worker's wall clock taken while the stage's statements run, before its commit.
`evalops.duration_ms.wall` is end minus start of that span. `evalops.latency_ms.simulated` is the scripted latency.
Every helper swallows its own errors: instrumentation must never touch a business transaction.
"""

import functools
import logging
from uuid import UUID

from sqlalchemy.orm import Session

from evalops.telemetry import Recorder, observation_id

log = logging.getLogger("evalops.instrument")
BASE = {"evalops.evidence_class": "mock-simulated", "evalops.target.mode": "mock", "evalops.simulated": True}


def safe(function):
    @functools.wraps(function)
    def wrapper(self, *args, **kwargs):
        try:
            return function(self, *args, **kwargs)
        except Exception as error:  # noqa: BLE001
            self.recorder.failures += 1
            log.warning("instrumentation %s failed: %s", function.__name__, type(error).__name__)
            return None
    return wrapper


def oid(kind: str, experiment_id: UUID, *key: object) -> str:
    return observation_id(kind, experiment_id, *key)


class Trace:
    def __init__(self, recorder: Recorder | None = None):
        self.recorder = recorder or Recorder()

    def _root(self, experiment_id: UUID) -> str:
        return oid("experiment", experiment_id)

    @safe
    def claim_open(self, session: Session, experiment_id: UUID, fence: int, worker_id: str) -> None:
        r = self.recorder
        r.open(session, experiment_id=experiment_id, kind="experiment", key=(), name="experiment", parent=None, attrs=BASE)
        for older in range(1, fence):  # a previous owner that never closed its span lost the lease or crashed
            r.close(session, experiment_id=experiment_id, oid=oid("job", experiment_id, older), level="WARNING",
                    status="owner_lost_or_superseded")
        r.open(session, experiment_id=experiment_id, kind="job", key=(fence,), name="job.claim", parent=self._root(experiment_id),
               attrs={**BASE, "evalops.job.fence": fence, "evalops.worker_id": worker_id})

    @safe
    def item_open(self, session: Session, experiment_id: UUID, item, start=None) -> str:
        return self.recorder.open(
            session, experiment_id=experiment_id, kind="work_item", key=(item.id,), name=f"case:{item.case_id}"[:80],
            parent=self._root(experiment_id), start=start,
            attrs={**BASE, "evalops.work_item_id": str(item.id), "evalops.case_id": item.case_id,
                   "evalops.repeat_index": item.repeat_index, "evalops.stage": item.stage})

    @safe
    def item_close(self, session: Session, experiment_id: UUID, item, *, level: str | None = None, status: str | None = None) -> None:
        self.recorder.close(session, experiment_id=experiment_id, oid=oid("work_item", experiment_id, item.id), level=level,
                            status=status, attrs={"evalops.item.state": item.state})

    @safe
    def attempt_open(self, session: Session, experiment_id: UUID, item, attempt) -> None:
        r = self.recorder
        parent = self.item_open(session, experiment_id, item) or oid("work_item", experiment_id, item.id)
        span = r.open(session, experiment_id=experiment_id, kind="attempt", key=(attempt.id,), name="target.dispatch",
                      parent=parent, attrs={**BASE, "evalops.target.adapter": "scripted-mock",
                                            "evalops.work_item_id": str(item.id), "evalops.attempt_id": str(attempt.id),
                                            "evalops.case_id": item.case_id, "evalops.repeat_index": item.repeat_index,
                                            "evalops.attempt_no": attempt.attempt_no, "evalops.job.fence": attempt.fence,
                                            "evalops.reserved_micro": attempt.reserved_micro})
        r.event(session, experiment_id=experiment_id, name="budget.reserve", key=(attempt.id,), parent=span,
                attrs={**BASE, "evalops.attempt_id": str(attempt.id), "evalops.budget.event": "RESERVE",
                       "evalops.budget.amount_micro": attempt.reserved_micro})

    @safe
    def attempt_close(self, session: Session, experiment_id: UUID, attempt, *, status: str, level: str | None = None,
                      budget_event: str | None = None, budget_amount: int | None = None, event: str | None = None) -> None:
        r = self.recorder
        span = oid("attempt", experiment_id, attempt.id)
        attrs = {"evalops.attempt.state": attempt.state, "evalops.cost_provenance": attempt.cost_provenance or "NONE"}
        if attempt.target_status:
            attrs["evalops.target.status"] = attempt.target_status
        if attempt.error_class:
            attrs["evalops.error_class"] = attempt.error_class
        if attempt.latency_ms is not None:
            attrs["evalops.latency_ms.simulated"] = attempt.latency_ms
        if attempt.output is not None:
            attrs["evalops.output.chars"] = len(attempt.output)
        if attempt.usage:
            attrs["evalops.usage.input_tokens.simulated"] = attempt.usage["input_tokens"]
            attrs["evalops.usage.output_tokens.simulated"] = attempt.usage["output_tokens"]
        if attempt.cost_micro is not None:
            attrs["evalops.cost_micro.simulated"] = attempt.cost_micro
        r.close(session, experiment_id=experiment_id, oid=span, attrs=attrs, level=level, status=status)
        base = {**BASE, "evalops.attempt_id": str(attempt.id)}
        if budget_event:
            r.event(session, experiment_id=experiment_id, name=f"budget.{budget_event.lower()}", key=(attempt.id,), parent=span,
                    attrs={**base, "evalops.budget.event": budget_event, "evalops.budget.amount_micro": budget_amount or 0})
        if event:
            r.event(session, experiment_id=experiment_id, name=event, key=(attempt.id,), parent=span, attrs=base,
                    level=level or "DEFAULT", status=status)

    @safe
    def evaluation(self, session: Session, experiment_id: UUID, item, results: list[dict], evaluator_version: str,
                   timings: dict | None = None) -> None:
        parent = oid("work_item", experiment_id, item.id)
        for result in results:
            if result["status"] == "N/A":
                continue  # inapplicable metric: nothing was evaluated, so there is nothing to trace
            bad = result["status"] in ("EVALUATOR_ERROR",)
            warn = result["status"] in ("TARGET_ERROR", "MISSING")
            started, finished = (timings or {}).get(result["metric"], (None, None))
            self.recorder.open(
                session, experiment_id=experiment_id, kind="evaluation", key=(item.id, result["metric"]),
                name=f"evaluate:{result['metric']}"[:80], parent=parent, level="ERROR" if bad else "WARNING" if warn else "DEFAULT",
                status=result["status"].lower() if bad or warn else None, start=started, end=finished,
                attrs={**BASE, "evalops.work_item_id": str(item.id), "evalops.case_id": item.case_id,
                       "evalops.eval.metric": result["metric"], "evalops.eval.status": result["status"],
                       "evalops.eval.reason": result["reason"], "evalops.eval.evaluator_version": result["version"]})
            if finished is None:  # no timing available: close it now so no span is left open
                self.recorder.close(session, experiment_id=experiment_id,
                                    oid=oid("evaluation", experiment_id, item.id, result["metric"]))

    @safe
    def event(self, session: Session, experiment_id: UUID, name: str, *key: object, parent: str | None = None,
              attrs: dict | None = None, level: str = "DEFAULT", status: str | None = None) -> None:
        self.recorder.event(session, experiment_id=experiment_id, name=name, key=key, parent=parent or self._root(experiment_id),
                            attrs={**BASE, **(attrs or {})}, level=level, status=status)

    @safe
    def finish(self, session: Session, experiment_id: UUID, fence: int, *, job_state: str, completion: str | None,
               level: str, status: str) -> None:
        """Close every span still open for this experiment. An unclosed span is reported, never left dangling."""
        r = self.recorder
        r.close(session, experiment_id=experiment_id, oid=oid("job", experiment_id, fence), level=level, status=status)
        from sqlalchemy import text
        open_ids = session.execute(text("SELECT observation_id FROM observation WHERE experiment_id = :e AND end_time IS NULL "
                                        "AND kind <> 'experiment'"), {"e": experiment_id}).scalars().all()
        for open_id in open_ids:
            r.close(session, experiment_id=experiment_id, oid=open_id, level="WARNING", status="unclosed_at_finalize")
        attrs = {"evalops.job.state": job_state, "evalops.job.fence": fence}
        if completion:
            attrs["evalops.job.completion"] = completion
        r.close(session, experiment_id=experiment_id, oid=self._root(experiment_id), attrs=attrs, level=level, status=status)
