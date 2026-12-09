"""Single background worker over a PostgreSQL job queue.

Guarantees (each verified by tests on PostgreSQL):
- A claim is one atomic UPDATE ... FOR UPDATE SKIP LOCKED. It returns a monotonically increasing fence token.
- Every state write except one re-checks the fence and a lease that has not expired, under the job row lock. A stale
  worker cannot settle, release, finalize or authorize a dispatch. The exception is a worker abandoning its own
  attempt before sending (`_abandon_unsent`), which is conditional on the attempt still being INTENT.
- Dispatch intent and its worst-case reservation commit in one transaction before the (out-of-transaction) send.
- Intent alone never proves a send or a non-send. Recovery reclaims work only with proof (mock provider receipt
  lookup says nothing was recorded). Otherwise the hold stays and the item is AMBIGUOUS. No automatic resend.

Not guaranteed: exactly-once external execution. The scripted mock models a provider that dedupes on attempt id
(ASSUMPTION). A real adapter needs its own idempotency contract before recovery may resend.
"""

import hashlib
import logging
import os
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, insert, select, text, update
from sqlalchemy.orm import Session, sessionmaker

from evalops import approvals, budget, feedback, judge
from evalops.database import (
    DatasetVersion,
    required,
)
from evalops.datasets import Case
from evalops.evaluation import VERSION as EVALUATOR_VERSION
from evalops.evaluation import Evidence, Result, evaluate
from evalops.execution import Attempt, DispatchCheckpoint, Experiment, Job, MockProviderReceipt, WorkItem
from evalops.experiments import DomainError, load_cases, render_prompt
from evalops.http_target import HttpTarget, HttpTargetSpec
from evalops.instrument import Trace, oid, trace_context
from evalops.llm_gateway import LlmTarget, LlmTargetSpec, resolve_cost
from evalops.targets import RETRYABLE, Scenario, ScriptedMock, Target, TargetRequest, TargetResponse
from evalops.telemetry import Recorder
from evalops.telemetry import now as utc_now

log = logging.getLogger("evalops.worker")


class StaleWorker(Exception):
    """The fence or lease is no longer current. The caller must stop writing for this job."""


class SimulatedCrash(BaseException):
    """Failure injection. BaseException so no worker error handling swallows it, like a killed process."""


class ProviderRefused(Exception):
    """The simulated provider no longer accepts this attempt (it was abandoned before the send)."""


@dataclass(frozen=True)
class Claim:
    experiment_id: UUID
    fence: int
    owner: str


FaultHook = Callable[[str, dict], None]
Evaluator = Callable[..., Result]

FAULT_POINTS = ("after_claim", "before_intent", "after_intent", "after_send", "in_settle_txn", "after_settle")


class Worker:
    def __init__(self, session_factory: sessionmaker, *, worker_id: str | None = None,
                 evaluator: Evaluator = evaluate, fault: FaultHook | None = None, recorder: Recorder | None = None):
        self.sessions = session_factory
        self.trace = Trace(recorder)
        self.worker_id = worker_id or f"worker-{os.getpid()}-{uuid4().hex[:8]}"
        self.evaluator = evaluator
        self.fault = fault or (lambda point, ctx: None)

    # ---- claim, lease, fence -------------------------------------------------------------------------------
    def claim(self, only: UUID | None = None) -> Claim | None:
        """Atomic claim. QUEUED jobs, or jobs whose lease expired, go to exactly one claimer.
        `only` restricts the claim to one experiment (tests and operators). The queue itself stays global."""
        with self.sessions() as session, session.begin():
            row = session.execute(text("""
                UPDATE job SET state = CASE WHEN state = 'CANCEL_REQUESTED' THEN state ELSE 'RUNNING' END,
                       fence = fence + 1, lease_owner = :owner, heartbeat_at = now(),
                       started_at = COALESCE(started_at, now()),
                       lease_expires_at = now() + make_interval(secs => (
                           SELECT (e.manifest #>> '{execution,lease_ttl_seconds}')::int FROM experiment e
                           WHERE e.id = job.experiment_id))
                WHERE experiment_id = (
                    SELECT experiment_id FROM job
                    WHERE (state = 'QUEUED' OR (state IN ('RUNNING','CANCEL_REQUESTED') AND lease_expires_at < now()))
                      AND (CAST(:only AS uuid) IS NULL OR experiment_id = CAST(:only AS uuid))
                    ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1)
                RETURNING experiment_id, fence"""), {"owner": self.worker_id, "only": only}).first()
        return Claim(row.experiment_id, row.fence, self.worker_id) if row else None

    def _lock_job(self, session: Session, claim: Claim, *, allow: tuple[str, ...] = ("RUNNING",)) -> Job:
        job = session.execute(select(Job).where(Job.experiment_id == claim.experiment_id)
                              .with_for_update().execution_options(populate_existing=True)).scalar_one()
        live = session.scalar(select(Job.lease_expires_at > func.now()).where(Job.experiment_id == claim.experiment_id))
        if job.fence != claim.fence or job.lease_owner != claim.owner or not live:
            raise StaleWorker
        if job.state not in allow:
            if job.state == "CANCEL_REQUESTED":
                raise _CancelRequested
            raise StaleWorker
        return job

    def heartbeat(self, claim: Claim) -> bool:
        """Extends only a current, unexpired lease. A stale worker gets False."""
        with self.sessions() as session, session.begin():
            ttl = session.scalar(select(Experiment.manifest["execution"]["lease_ttl_seconds"].as_integer())
                                 .where(Experiment.id == claim.experiment_id))
            result = session.execute(text("""
                UPDATE job SET heartbeat_at = now(), lease_expires_at = now() + make_interval(secs => :ttl)
                WHERE experiment_id = :id AND fence = :fence AND lease_owner = :owner
                  AND lease_expires_at > now() AND state IN ('RUNNING','CANCEL_REQUESTED')"""),
                {"ttl": ttl, "id": claim.experiment_id, "fence": claim.fence, "owner": claim.owner})
            return result.rowcount == 1

    # ---- driving a claimed job ----------------------------------------------------------------------------
    def run_once(self) -> Claim | None:
        claim = self.claim()
        if claim is None:
            return None
        try:
            self.run_claim(claim)
        except StaleWorker:
            log.warning("lost the lease for %s", claim.experiment_id)
        return claim

    def run_forever(self, stop: threading.Event, poll_seconds: float = 0.5) -> None:
        next_purge = 0.0
        while not stop.is_set():
            if time.monotonic() >= next_purge:
                next_purge = time.monotonic() + 60
                self.purge_feedback()
            if self.run_once() is None and not judge.run_once(self.sessions):
                stop.wait(poll_seconds)

    def purge_feedback(self) -> None:
        """Retention does not depend on somebody opening the feedback page."""
        try:
            with self.sessions() as session, session.begin():
                feedback.purge_expired(session)
        except Exception:  # noqa: BLE001 - retention is retried; it must never stop evaluation work
            log.exception("feedback purge failed")

    def run_claim(self, claim: Claim) -> None:
        self.fault("after_claim", {"claim": claim})
        with self.sessions() as session:
            experiment = session.get(Experiment, claim.experiment_id)
            manifest = experiment.manifest
            version = session.get(DatasetVersion, experiment.dataset_version_id)
            try:
                cases = {case.id: case for case in load_cases(version)}
            except DomainError as error:
                return self._fail(claim, error.code)
            if version.checksum != manifest["dataset"]["checksum"]:
                return self._fail(claim, "dataset_checksum_mismatch")
        with self.sessions() as session, session.begin():
            self._lock_job(session, claim, allow=("RUNNING", "CANCEL_REQUESTED"))  # a stale owner must not open spans
            self.trace.claim_open(session, claim.experiment_id, claim.fence, claim.owner, context=trace_context(manifest))
        stop_beat = threading.Event()
        beat = threading.Thread(target=self._beat, args=(claim, manifest, stop_beat), daemon=True)
        beat.start()
        try:
            self.recover(claim, manifest, cases)
            self._process_pending(claim, manifest, cases)
            self.finalize(claim, manifest, cases)
        finally:
            stop_beat.set()
            beat.join(timeout=2)

    def _beat(self, claim: Claim, manifest: dict, stop: threading.Event) -> None:
        interval = max(1.0, manifest["execution"]["lease_ttl_seconds"] / 3)
        while not stop.wait(interval):
            try:
                if not self.heartbeat(claim):
                    return
            except Exception:  # noqa: BLE001 - a missed beat is detected by the fence checks
                log.exception("heartbeat failed")

    def _process_pending(self, claim: Claim, manifest: dict, cases: dict[str, Case]) -> None:
        slots = manifest["execution"]["concurrency"]
        with self.sessions() as session:
            ids = list(session.scalars(select(WorkItem.id).where(
                WorkItem.experiment_id == claim.experiment_id, WorkItem.state == "PENDING")
                .order_by(WorkItem.repeat_index, WorkItem.case_id)))
        if slots == 1:
            for item_id in ids:
                if self.process_item(claim, manifest, cases, item_id) in ("stop", "pause"):
                    break
            return
        stop = threading.Event()

        def task(item_id: UUID) -> None:
            if not stop.is_set() and self.process_item(claim, manifest, cases, item_id) in ("stop", "pause"):
                stop.set()
        with ThreadPoolExecutor(max_workers=slots) as pool:
            for future in [pool.submit(task, item_id) for item_id in ids]:
                future.result()

    # ---- one work item -------------------------------------------------------------------------------------
    def process_item(self, claim: Claim, manifest: dict, cases: dict[str, Case], item_id: UUID) -> str:
        """Returns 'done', 'blocked' or 'stop' (cancel requested)."""
        while True:
            admitted = self._admit(claim, manifest, cases, item_id)
            if admitted == "wait":
                time.sleep(0.02)
                continue
            if isinstance(admitted, str):
                return admitted
            attempt_id, request = admitted
            self.fault("after_intent", {"attempt_id": attempt_id, "claim": claim})

            http = manifest["target"]["mode"] in ("http", "llm")

            def check_send(stop_on_cancel: bool = http) -> None:
                # An admitted mock attempt completes after a cancel request. An HTTP attempt is stopped
                # at the last point before the POST, where nothing has reached the target yet.
                if not self._send_allowed(claim, manifest, stop_on_cancel=stop_on_cancel):
                    raise StaleWorker

            try:
                check_send()
                target = self._target(manifest, before_post=check_send)
                response = target.send(request, cases[request.case_id])
            except _CancelRequested:
                self._abandon_unsent(claim, attempt_id, "cancelled_before_send", context=trace_context(manifest))
                return "stop"
            except StaleWorker:
                self._abandon_unsent(claim, attempt_id, "lease_too_short_to_send", context=trace_context(manifest))
                raise
            except ProviderRefused:
                raise StaleWorker from None  # recovery already proved this attempt unsent
            self.fault("after_send", {"attempt_id": attempt_id, "claim": claim})
            outcome = self._settle(claim, manifest, cases, item_id, attempt_id, response)
            self.fault("after_settle", {"attempt_id": attempt_id, "claim": claim})
            if outcome != "retry":
                return outcome

    def _target(self, manifest: dict, *, before_post=None) -> Target:
        if manifest["target"]["mode"] == "llm":
            return LlmTarget(LlmTargetSpec.model_validate(manifest["target"]["profile"]), before_post=before_post)
        if manifest["target"]["mode"] == "http":
            return HttpTarget(HttpTargetSpec.model_validate(manifest["target"]["profile"]), before_post=before_post)
        return ScriptedMock(Scenario.model_validate(manifest["target"]["scenario"]),
                            receipt_writer=self._write_receipt, receipt_reader=self._read_receipt)

    def _write_receipt(self, attempt_id: str, response: dict) -> None:
        """The simulated provider side. Accepts a request only while the attempt is still an open intent,
        which models a provider that dedupes on the attempt id."""
        with self.sessions() as session, session.begin():
            state = session.scalar(select(Attempt.state).where(Attempt.id == UUID(attempt_id)).with_for_update(read=True))
            if state != "INTENT":
                raise ProviderRefused
            session.execute(insert(MockProviderReceipt).values(attempt_id=UUID(attempt_id), response=response))

    def _read_receipt(self, attempt_id: str) -> dict | None:
        with self.sessions() as session:
            return session.scalar(select(MockProviderReceipt.response)
                                  .where(MockProviderReceipt.attempt_id == UUID(attempt_id)))

    def _send_allowed(self, claim: Claim, manifest: dict, *, stop_on_cancel: bool = False) -> bool:
        """Do not start a send that could outlive the lease: recovery assumes the old owner is silent."""
        timeout = manifest["execution"]["attempt_timeout_ms"]
        with self.sessions() as session:
            state = session.scalar(select(Job.state).where(
                Job.experiment_id == claim.experiment_id, Job.fence == claim.fence, Job.lease_owner == claim.owner,
                Job.lease_expires_at > func.now() + timedelta(milliseconds=timeout),
            ))
        if state == "CANCEL_REQUESTED" and stop_on_cancel:
            raise _CancelRequested
        return state in ("RUNNING", "CANCEL_REQUESTED")

    def _admit(self, claim: Claim, manifest: dict, cases: dict[str, Case], item_id: UUID):
        """Dispatch admission: fence check, budget compare-and-reserve and the durable intent in one transaction."""
        self.fault("before_intent", {"claim": claim, "item_id": item_id})
        execution, table = manifest["execution"], budget.table_for(manifest)
        context = trace_context(manifest)
        reservation = budget.worst_case_attempt_micro(table, execution["max_input_tokens"],
                                                      execution["max_output_tokens"])
        with self.sessions() as session, session.begin():
            try:
                self._lock_job(session, claim)
            except _CancelRequested:
                return "stop"
            item = session.execute(select(WorkItem).where(WorkItem.id == item_id).with_for_update()
                                   .execution_options(populate_existing=True)).scalar_one()
            if item.state != "PENDING":
                return "done"
            sent = session.scalar(select(func.count()).where(
                Attempt.work_item_id == item_id, Attempt.state != "ABANDONED_UNSENT"))
            if sent >= execution["max_attempts"]:
                item.state, item.updated_at = "SETTLED", func.now()  # defensive: never loop on a poisoned item
                item.evaluation = self._evaluation(cases[item.case_id], manifest, Evidence(status="TARGET_ERROR"))
                return "done"
            checkpoint = session.execute(select(DispatchCheckpoint).where(
                DispatchCheckpoint.experiment_id == claim.experiment_id).with_for_update()
                .execution_options(populate_existing=True)).scalar_one_or_none()
            if checkpoint is not None and session.scalar(select(func.count()).where(
                    Attempt.experiment_id == claim.experiment_id,
                    Attempt.state != "ABANDONED_UNSENT")) >= checkpoint.allowance:
                return "pause"  # the database trigger enforces the same bound if this check were ever bypassed
            number = (session.scalar(select(func.max(Attempt.attempt_no)).where(Attempt.work_item_id == item_id)) or 0) + 1
            case = cases[item.case_id]
            account = budget.snapshot(session, claim.experiment_id, lock=True)
            # ADR-14: a recorded overrun means the worst-case bound was wrong, so nothing new is admitted. Requests that
            # were already in flight still settle. Otherwise admit only if the reservation fits in the open budget.
            stale = approvals.dispatch_problem(session, manifest, claim.experiment_id)  # revoked or expired since admission of the run
            halted = account.overrun_micro > 0 or stale is not None
            if halted or budget.available(account) < reservation:
                if not halted and (account.cap_micro - account.spent_micro - account.held_micro
                                   - account.overrun_micro >= reservation):
                    return "wait"  # only other in-flight reservations are in the way: they settle or release soon
                # Known required reservation exceeds the budget that can ever be available: nothing is dispatched.
                item.state = "BUDGET_BLOCKED"
                item.evaluation, timings = self._evaluation_timed(case, manifest, Evidence(status="MISSING"))
                self.trace.item_open(session, claim.experiment_id, item, start=min(t[0] for t in timings.values()), context=context)
                self.trace.event(session, claim.experiment_id, "budget.blocked", item.id,
                                 parent=oid("work_item", claim.experiment_id, item.id),
                                 attrs={"evalops.work_item_id": str(item.id), "evalops.case_id": item.case_id,
                                        "evalops.budget.event": "BLOCKED", "evalops.budget.amount_micro": reservation},
                                 level="WARNING", status=(stale or "budget_exhausted")[:48], context=context)
                self.trace.evaluation(session, claim.experiment_id, item, item.evaluation, EVALUATOR_VERSION, timings,
                                      context=context)
                self.trace.item_close(session, claim.experiment_id, item, level="WARNING", status="budget_blocked")
                return "blocked"
            prompt = render_prompt(manifest["prompt"]["template"], case)
            attempt = Attempt(
                id=uuid4(), work_item_id=item_id, experiment_id=claim.experiment_id, attempt_no=number,
                fence=claim.fence, reserved_micro=reservation,
                request_digest=hashlib.sha256(
                    f"{item.case_id}|{item.repeat_index}|{number}|{manifest['prompt'].get('system') or ''}|{prompt}".encode()
                ).hexdigest(),
            )
            session.add(attempt)
            session.flush()
            budget.reserve(session, claim.experiment_id, attempt.id, reservation)
            item.state = "IN_FLIGHT"
            self.trace.attempt_open(session, claim.experiment_id, item, attempt, context=context)
            return attempt.id, TargetRequest(
                attempt_id=str(attempt.id), case_id=item.case_id, repeat_index=item.repeat_index, attempt_no=number,
                prompt=prompt, max_input_tokens=execution["max_input_tokens"],
                max_output_tokens=execution["max_output_tokens"], attempt_timeout_ms=execution["attempt_timeout_ms"],
                system_prompt=manifest["prompt"].get("system"))

    def _abandon_unsent(self, claim: Claim, attempt_id: UUID, note: str, *, context: dict) -> None:
        with self.sessions() as session, session.begin():
            attempt = session.execute(select(Attempt).where(Attempt.id == attempt_id).with_for_update()
                                      .execution_options(populate_existing=True)).scalar_one()
            if attempt.state != "INTENT":
                return
            self._abandon(session, attempt, note, context=context)

    def _abandon(self, session: Session, attempt: Attempt, note: str, *, context: dict | None = None) -> None:
        """Proven unsent: release the reservation and make the item dispatchable again."""
        attempt.state, attempt.settled_at = "ABANDONED_UNSENT", func.now()
        budget.release(session, attempt.experiment_id, attempt.id, attempt.reserved_micro, note)
        fields = {"context": context} if context is not None else {}
        self.trace.attempt_close(session, attempt.experiment_id, attempt, status="abandoned_unsent", level="WARNING",
                                 budget_event="RELEASE", budget_amount=attempt.reserved_micro, event=f"recovery.{note}"[:40],
                                 **fields)
        session.execute(update(WorkItem).where(WorkItem.id == attempt.work_item_id, WorkItem.state == "IN_FLIGHT")
                        .values(state="PENDING", updated_at=func.now()))

    # ---- settlement ----------------------------------------------------------------------------------------
    def _evaluation(self, case: Case, manifest: dict, evidence: Evidence) -> list[dict]:
        return self._evaluation_timed(case, manifest, evidence)[0]

    def _evaluation_timed(self, case: Case, manifest: dict, evidence: Evidence) -> tuple[list[dict], dict]:
        """Run the evaluator per metric and record its real wall-clock start and end (not the time to write the span)."""
        results, timings = [], {}
        for metric in manifest["scoring"]["metrics"]:
            started = utc_now()
            try:
                results.append(self.evaluator(metric, case, evidence).model_dump(mode="json"))
            except Exception:  # noqa: BLE001 - evaluator failures are evidence, not run failures
                results.append(Result(case_id=case.id, metric=metric, status="EVALUATOR_ERROR", denominator=0,
                                      reason="evaluator_exception").model_dump(mode="json"))
            timings[metric] = (started, utc_now())
        return results, timings

    def _settle(self, claim: Claim, manifest: dict, cases: dict[str, Case], item_id: UUID, attempt_id: UUID,
                response: TargetResponse, recovery: str | None = None) -> str:
        """One transaction: attempt outcome, ledger and item result. Stale workers write nothing."""
        context = trace_context(manifest)
        llm = manifest["target"]["mode"] == "llm"
        http = manifest["target"]["mode"] in ("http", "llm")
        with self.sessions() as session, session.begin():
            self._lock_job(session, claim, allow=("RUNNING", "CANCEL_REQUESTED"))
            attempt = session.execute(select(Attempt).where(Attempt.id == attempt_id).with_for_update()
                                      .execution_options(populate_existing=True)).scalar_one()
            if attempt.state != "INTENT":
                raise StaleWorker  # someone else already resolved this attempt
            item = session.execute(select(WorkItem).where(WorkItem.id == item_id).with_for_update()
                                   .execution_options(populate_existing=True)).scalar_one()
            case = cases[item.case_id]
            table = budget.table_for(manifest)
            attempt.settled_at = func.now()
            attempt.target_status = response.outcome
            attempt.error_class = response.error_class
            attempt.output = response.output
            attempt.latency_ms = response.latency_ms
            attempt.usage = response.usage.model_dump(mode="json") if response.usage else None
            unsent = http and response.dispatch_started is False
            if unsent:
                attempt.state = "SETTLED"
                budget.release(session, attempt.experiment_id, attempt.id, attempt.reserved_micro, "http_not_dispatched")
            elif response.outcome == "TIMEOUT":
                # No response: the provider may have processed and billed it. Keep the full hold.
                attempt.state, attempt.cost_provenance = "AMBIGUOUS", "UNKNOWN"
                budget.hold(session, attempt.experiment_id, attempt.id, attempt.reserved_micro, "timeout")
            elif llm:
                resolved = resolve_cost(response.meta, response.usage, table)
                attempt.response_meta = response.meta
                if resolved is None:
                    attempt.state, attempt.cost_provenance = "SETTLED", "UNKNOWN"
                    budget.hold(session, attempt.experiment_id, attempt.id, attempt.reserved_micro, "usage_not_reported")
                else:
                    actual, provenance, detail = resolved
                    excess = max(0, actual - attempt.reserved_micro)
                    if excess:
                        detail = detail | {"exceeds_reservation": True, "overrun_micro": excess}
                    attempt.response_meta = {**(response.meta or {}), "cost": detail}
                    attempt.state, attempt.cost_provenance, attempt.cost_micro = "SETTLED", provenance, actual
                    budget.settle_with_overrun(session, attempt.experiment_id, attempt.id, attempt.reserved_micro,
                                               actual, provenance=provenance)
            elif http and manifest["budget"]["cost_provenance"] == "unknown":
                attempt.state, attempt.cost_provenance = "SETTLED", "UNKNOWN"
                budget.hold(session, attempt.experiment_id, attempt.id, attempt.reserved_micro, "http_cost_unknown")
            elif response.usage is None:
                attempt.state, attempt.cost_provenance = "SETTLED", "UNKNOWN"
                budget.hold(session, attempt.experiment_id, attempt.id, attempt.reserved_micro, "usage_not_reported")
            else:
                actual = budget.cost_micro(table, response.usage.input_tokens, response.usage.output_tokens)
                if actual > attempt.reserved_micro:
                    attempt.state, attempt.cost_provenance = "SETTLED", "UNKNOWN"
                    budget.hold(session, attempt.experiment_id, attempt.id, attempt.reserved_micro,
                                "usage_exceeds_reservation")
                else:
                    attempt.state, attempt.cost_provenance, attempt.cost_micro = "SETTLED", "SIMULATED", actual
                    budget.settle(session, attempt.experiment_id, attempt.id, attempt.reserved_micro, actual)
            session.flush()
            observation = {"context": context, "http_status_class": response.http_status_class}
            if response.outcome == "TIMEOUT":
                self.trace.attempt_close(session, claim.experiment_id, attempt, status="timeout", level="WARNING",
                                         budget_event="RELEASE" if unsent else "HOLD",
                                         budget_amount=attempt.reserved_micro, event="target.timeout",
                                         **observation)
            elif response.outcome == "ERROR":
                held = attempt.cost_provenance == "UNKNOWN"
                released = attempt.cost_provenance is None
                self.trace.attempt_close(session, claim.experiment_id, attempt, status=response.error_class or "error",
                                         level="ERROR", budget_event="HOLD" if held else "RELEASE" if released else "SETTLE",
                                         budget_amount=attempt.reserved_micro if held or released else attempt.cost_micro,
                                         event="target.error", **observation)
            else:
                held = attempt.cost_provenance == "UNKNOWN"
                status = ("cost_unknown" if http and response.usage else "usage_unknown") if held else "ok"
                self.trace.attempt_close(session, claim.experiment_id, attempt, status=status,
                                         level="WARNING" if held else None, budget_event="HOLD" if held else "SETTLE",
                                         budget_amount=attempt.reserved_micro if held else attempt.cost_micro, **observation)
            if recovery:
                self.trace.event(session, claim.experiment_id, f"recovery.{recovery}", attempt.id,
                                 parent=oid("attempt", claim.experiment_id, attempt.id),
                                 attrs={"evalops.attempt_id": str(attempt.id), "evalops.recovery.action": recovery,
                                 "evalops.job.fence": claim.fence}, level="WARNING", status=recovery, context=context)
            attempts_made = session.scalar(select(func.count()).where(
                Attempt.work_item_id == item_id, Attempt.state != "ABANDONED_UNSENT"))
            retryable = not http and response.outcome != "OK" and response.error_class in RETRYABLE
            self.fault("in_settle_txn", {"attempt_id": attempt_id, "claim": claim})
            if retryable and attempts_made < manifest["execution"]["max_attempts"]:
                item.state = "PENDING"
                item.updated_at = func.now()
                self.trace.event(session, claim.experiment_id, "attempt.retry_scheduled", attempt.id,
                                 parent=oid("work_item", claim.experiment_id, item.id),
                                 attrs={"evalops.work_item_id": str(item.id), "evalops.attempt_no": attempt.attempt_no,
                                        "evalops.error_class": response.error_class or "unknown"}, context=context)
                return "retry"
            evidence = (Evidence(status="OBSERVED", output=response.output) if response.outcome == "OK"
                        else Evidence(status="TARGET_ERROR"))
            item.evaluation, timings = self._evaluation_timed(case, manifest, evidence)
            item.final_attempt_id = attempt.id
            item.state = "SETTLED"
            item.updated_at = func.now()
            self.trace.evaluation(session, claim.experiment_id, item, item.evaluation, EVALUATOR_VERSION, timings, context=context)
            self.trace.item_close(session, claim.experiment_id, item,
                                  level="WARNING" if response.outcome != "OK" else None,
                                  status=None if response.outcome == "OK" else "target_error")
            return "done"

    # ---- recovery and finalization -----------------------------------------------------------------------
    def recover(self, claim: Claim, manifest: dict, cases: dict[str, Case]) -> None:
        """After a takeover, resolve attempts left in INTENT by a dead owner. Never resend."""
        with self.sessions() as session:
            stale = session.execute(select(Attempt.id, Attempt.work_item_id).where(
                Attempt.experiment_id == claim.experiment_id, Attempt.state == "INTENT",
                Attempt.fence < claim.fence)).all()
        lookup = manifest["target"]["capabilities"]["receipt_lookup"]
        target = self._target(manifest)
        for attempt_id, item_id in stale:
            receipt = target.lookup_receipt(str(attempt_id)) if lookup else None
            if receipt is not None:
                # Crashed after the send. The outcome is on record: settle it exactly once.
                self._settle(claim, manifest, cases, item_id, attempt_id, receipt, recovery="settled_from_receipt")
            elif lookup:
                # No record at lookup time. The abandon re-checks under the attempt row lock, which the provider's
                # receipt write also takes, so a send racing with recovery is settled instead of resent.
                self.fault("recover_before_abandon", {"attempt_id": attempt_id, "claim": claim})
                late = self._abandon_unsent_fenced(claim, attempt_id, "recovered_unsent")
                if late is not None:
                    self._settle(claim, manifest, cases, item_id, attempt_id, late, recovery="settled_from_late_receipt")
            else:
                self._mark_ambiguous(claim, manifest, cases, item_id, attempt_id)

    def _abandon_unsent_fenced(self, claim: Claim, attempt_id: UUID, note: str) -> TargetResponse | None:
        """Returns the provider's response if a receipt appeared before the abandon could win the row lock."""
        with self.sessions() as session, session.begin():
            self._lock_job(session, claim, allow=("RUNNING", "CANCEL_REQUESTED"))
            attempt = session.execute(select(Attempt).where(Attempt.id == attempt_id).with_for_update()
                                      .execution_options(populate_existing=True)).scalar_one()
            if attempt.state != "INTENT":
                return None
            stored = session.scalar(select(MockProviderReceipt.response)
                                    .where(MockProviderReceipt.attempt_id == attempt_id))
            if stored is not None:
                return TargetResponse.model_validate(stored)
            self._abandon(session, attempt, note)
            return None

    def _mark_ambiguous(self, claim: Claim, manifest: dict, cases: dict[str, Case], item_id: UUID,
                        attempt_id: UUID) -> None:
        context = trace_context(manifest)
        with self.sessions() as session, session.begin():
            self._lock_job(session, claim, allow=("RUNNING", "CANCEL_REQUESTED"))
            attempt = session.execute(select(Attempt).where(Attempt.id == attempt_id).with_for_update()
                                      .execution_options(populate_existing=True)).scalar_one()
            if attempt.state != "INTENT":
                return
            attempt.state, attempt.cost_provenance, attempt.settled_at = "AMBIGUOUS", "UNKNOWN", func.now()
            attempt.error_class = "ambiguous_dispatch"
            budget.hold(session, attempt.experiment_id, attempt.id, attempt.reserved_micro, "ambiguous_dispatch")
            item = session.execute(select(WorkItem).where(WorkItem.id == item_id).with_for_update()
                                   .execution_options(populate_existing=True)).scalar_one()
            item.state, item.final_attempt_id = "AMBIGUOUS", attempt.id
            item.evaluation, timings = self._evaluation_timed(cases[item.case_id], manifest, Evidence(status="MISSING"))
            self.trace.attempt_close(session, claim.experiment_id, attempt, status="ambiguous_dispatch", level="ERROR",
                                     budget_event="HOLD", budget_amount=attempt.reserved_micro,
                                     event="recovery.marked_ambiguous", context=context)
            self.trace.evaluation(session, claim.experiment_id, item, item.evaluation, EVALUATOR_VERSION, timings, context=context)
            self.trace.item_close(session, claim.experiment_id, item, level="ERROR", status="ambiguous_dispatch")

    def finalize(self, claim: Claim, manifest: dict, cases: dict[str, Case]) -> None:
        context = trace_context(manifest)
        with self.sessions() as session, session.begin():
            job = self._lock_job(session, claim, allow=("RUNNING", "CANCEL_REQUESTED"))
            counts = {state: n for state, n in session.execute(
                select(WorkItem.state, func.count()).where(WorkItem.experiment_id == claim.experiment_id)
                .group_by(WorkItem.state))}
            if counts.get("IN_FLIGHT"):
                raise StaleWorker  # work is still outstanding: not ours to finalize
            cancelling = job.state == "CANCEL_REQUESTED"
            if counts.get("PENDING") and not cancelling and self._checkpoint_reached(session, claim.experiment_id):
                # Staged execution: persist the pause and release the lease. Pending cases are not failures.
                used = session.scalar(select(func.count()).where(
                    Attempt.experiment_id == claim.experiment_id, Attempt.state != "ABANDONED_UNSENT")) or 0
                job.state, job.lease_owner, job.lease_expires_at, job.heartbeat_at = "PAUSED", None, None, None
                session.flush()
                self.trace.pause(session, claim.experiment_id, claim.fence, dispatched=used)
                return
            if counts.get("PENDING"):
                if not cancelling:
                    return  # concurrency stop or retry leftover: another pass will pick it up
                for item in session.scalars(select(WorkItem).where(
                        WorkItem.experiment_id == claim.experiment_id, WorkItem.state == "PENDING").with_for_update()):
                    item.state = "CANCELLED"
                    item.evaluation, timings = self._evaluation_timed(cases[item.case_id], manifest, Evidence(status="MISSING"))
                    self.trace.item_open(session, claim.experiment_id, item, start=min(t[0] for t in timings.values()), context=context)
                    self.trace.evaluation(session, claim.experiment_id, item, item.evaluation, EVALUATOR_VERSION, timings,
                                          context=context)
                    self.trace.item_close(session, claim.experiment_id, item, level="WARNING", status="cancelled")
                session.flush()
            partial = bool(counts.get("BUDGET_BLOCKED") or counts.get("AMBIGUOUS") or counts.get("PENDING"))
            # Read before the job is modified: a query in between would flush a half-written terminal state.
            blocked_by = ((approvals.dispatch_problem(session, manifest, claim.experiment_id) or "budget_exhausted")
                          if counts.get("BUDGET_BLOCKED") else None)
            if cancelling:
                job.state, job.terminal_reason, job.completion = "CANCELLED", "cancel_requested", "PARTIAL"
            elif counts.get("AMBIGUOUS"):
                job.state, job.terminal_reason, job.completion = "INTERRUPTED", "ambiguous_dispatch", "PARTIAL"
            else:
                job.state, job.completion = "COMPLETED", "PARTIAL" if partial else "COMPLETE"
                job.terminal_reason = blocked_by or "all_items_settled"
            job.finished_at = func.now()
            bad = job.state in ("FAILED", "INTERRUPTED")
            self.trace.finish(session, claim.experiment_id, claim.fence, job_state=job.state, completion=job.completion,
                              level="ERROR" if bad else "WARNING" if job.state == "CANCELLED" or job.completion == "PARTIAL" else "DEFAULT",
                              status=job.terminal_reason or "done")

    @staticmethod
    def _checkpoint_reached(session: Session, experiment_id: UUID) -> bool:
        checkpoint = session.get(DispatchCheckpoint, experiment_id)
        if checkpoint is None:
            return False
        used = session.scalar(select(func.count()).where(
            Attempt.experiment_id == experiment_id, Attempt.state != "ABANDONED_UNSENT")) or 0
        return used >= checkpoint.allowance

    def _fail(self, claim: Claim, reason: str) -> None:
        with self.sessions() as session, session.begin():
            job = self._lock_job(session, claim, allow=("RUNNING",))
            job.state, job.terminal_reason, job.finished_at = "FAILED", reason, func.now()
            self.trace.finish(session, claim.experiment_id, claim.fence, job_state="FAILED", completion=None, level="ERROR",
                              status=reason[:48])


class _CancelRequested(Exception):
    """Dispatch admission refused because cancellation was requested."""


def reconcile_hold(session: Session, attempt_id: UUID, *, actual_micro: int | None, reason: str) -> Attempt:
    """Audited operator reconciliation of one held attempt. actual_micro=None: proven never billed."""
    attempt = session.execute(select(Attempt).where(Attempt.id == attempt_id).with_for_update()
                              .execution_options(populate_existing=True)).scalar_one_or_none()
    if attempt is None:
        raise LookupError("attempt")
    experiment = required(session.get(Experiment, attempt.experiment_id))
    if experiment.manifest["budget"]["cost_provenance"] == "unknown":
        raise ValueError("evaluation_only_reconciliation_unsupported")
    held = attempt.state == "AMBIGUOUS" or (attempt.state == "SETTLED" and attempt.cost_provenance == "UNKNOWN")
    if not held:
        raise ValueError("not_held")
    if attempt.reconciliation is not None:
        # Idempotent: the identical request returns the recorded result without a second ledger event.
        if (attempt.reconciliation.get("actual_micro"), attempt.reconciliation.get("reason")) == (actual_micro, reason):
            return attempt
        raise ValueError("already_reconciled")
    llm = experiment.manifest["target"]["mode"] == "llm"
    if actual_micro is not None and actual_micro > attempt.reserved_micro and not llm:
        raise ValueError("actual_exceeds_hold")  # only provider-metered runs record an overrun
    overrun = budget.resolve_hold(session, attempt.experiment_id, attempt.id, attempt.reserved_micro, actual_micro,
                                  reason[:80], provenance="RECONCILED" if llm else "SIMULATED")
    attempt.reconciliation = {"resolution": "SETTLED" if actual_micro is not None else "NOT_BILLED",
                              "actual_micro": actual_micro, "reason": reason, "provenance": "operator-declared",
                              **({"overrun_micro": overrun} if overrun else {})}
    session.flush()
    return attempt


def main() -> None:  # pragma: no cover - process entry point
    """`python -m evalops.worker`: one worker process. The queue tolerates more, production runs one."""
    from sqlalchemy import create_engine

    from evalops.database import Settings

    logging.basicConfig(level=logging.INFO)
    settings = Settings.from_env()
    engine = create_engine(settings.database_url, hide_parameters=True, pool_pre_ping=True)
    stop = threading.Event()
    Worker(sessionmaker(engine)).run_forever(stop)


if __name__ == "__main__":  # pragma: no cover
    main()
