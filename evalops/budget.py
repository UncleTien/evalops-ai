"""Integer micro-USD accounting and ledger operations.

Cost classes kept apart:
- simulated: derived from scripted mock usage and a synthetic price table (SIMULATED provenance)
- estimated / reserved: the worst-case upper bound held before a dispatch
- actual billed: zero for mock and controlled accounted fixtures, unknown for evaluation-only HTTP
- unknown: usage not reported or outcome ambiguous. Held at the reserved worst case, never treated as zero
"""

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from evalops.database import required
from evalops.execution import Attempt, BudgetAccount, BudgetEvent, Experiment

MICRO_PER_USD = 1_000_000
TOKENS_PER_MILLION = 1_000_000


class BudgetExceeded(Exception):
    """Known required reservation exceeds available budget. Nothing was dispatched."""


@dataclass(frozen=True)
class PriceTable:
    version: str
    input_micro_per_mtok: int
    output_micro_per_mtok: int
    synthetic: bool = True

    def as_dict(self) -> dict:
        return {
            "version": self.version, "input_micro_usd_per_million_tokens": self.input_micro_per_mtok,
            "output_micro_usd_per_million_tokens": self.output_micro_per_mtok, "synthetic": self.synthetic,
        }


PRICE_TABLES = {"mock-price-v1": PriceTable("mock-price-v1", 500_000, 1_500_000)}


def _ceil_div(numerator: int, denominator: int) -> int:
    return -(-numerator // denominator)


def cost_micro(table: PriceTable, input_tokens: int, output_tokens: int) -> int:
    return (_ceil_div(input_tokens * table.input_micro_per_mtok, TOKENS_PER_MILLION)
            + _ceil_div(output_tokens * table.output_micro_per_mtok, TOKENS_PER_MILLION))


def worst_case_attempt_micro(table: PriceTable, max_input_tokens: int, max_output_tokens: int) -> int:
    return max(1, cost_micro(table, max_input_tokens, max_output_tokens))


def usd(micro: int | None) -> str | None:
    """Exact decimal USD string. Never a binary float."""
    if micro is None:
        return None
    return format(Decimal(micro) / MICRO_PER_USD, "f")


def snapshot(session: Session, experiment_id: UUID, *, lock: bool = False) -> BudgetAccount:
    statement = select(BudgetAccount).where(BudgetAccount.experiment_id == experiment_id)
    if lock:
        statement = statement.with_for_update()
    # The trigger changes balances in SQL, so never trust a cached ORM copy.
    return session.execute(statement.execution_options(populate_existing=True)).scalar_one()


def _event(session: Session, experiment_id: UUID, attempt_id: UUID | None, kind: str, *,
           reserved: int = 0, spent: int = 0, held: int = 0, overrun: int = 0, provenance: str,
           note: str | None = None) -> None:
    session.execute(insert(BudgetEvent).values(
        experiment_id=experiment_id, attempt_id=attempt_id, kind=kind, d_reserved=reserved, d_spent=spent,
        d_held=held, d_overrun=overrun, provenance=provenance, note=note,
    ))


def available(account: BudgetAccount) -> int:
    """Budget still open for a new reservation. Recorded overrun is liability and is never available."""
    return account.cap_micro - account.reserved_micro - account.spent_micro - account.held_micro - account.overrun_micro


def reserve(session: Session, experiment_id: UUID, attempt_id: UUID, amount: int) -> None:
    """Compare-and-reserve under the account row lock. The caller holds the same transaction as the intent."""
    account = snapshot(session, experiment_id, lock=True)
    if account.overrun_micro > 0 or amount > available(account):
        raise BudgetExceeded
    _event(session, experiment_id, attempt_id, "RESERVE", reserved=amount, provenance="NONE")


def settle(session: Session, experiment_id: UUID, attempt_id: UUID, reserved: int, actual: int, *,
           provenance: str = "SIMULATED") -> None:
    """Known cost: free the reservation, record spend. The unused remainder returns to available budget."""
    if actual > reserved:
        raise ValueError("actual_exceeds_reservation")
    _event(session, experiment_id, attempt_id, "SETTLE", reserved=-reserved, spent=actual, provenance=provenance)


def settle_with_overrun(session: Session, experiment_id: UUID, attempt_id: UUID, reserved: int, actual: int, *,
                        provenance: str) -> int:
    """Record the full provider liability. The part within the reservation is settled and the excess is an OVERRUN
    event, so spent plus overrun equals the actual cost and nothing is counted twice. Returns the overrun."""
    settled = min(actual, reserved)
    _event(session, experiment_id, attempt_id, "SETTLE", reserved=-reserved, spent=settled, provenance=provenance)
    excess = actual - settled
    if excess:
        _event(session, experiment_id, attempt_id, "OVERRUN", overrun=excess, provenance=provenance,
               note="actual_exceeds_reservation")
    return excess


def release(session: Session, experiment_id: UUID, attempt_id: UUID, reserved: int, note: str) -> None:
    """Only for work proven never sent."""
    _event(session, experiment_id, attempt_id, "RELEASE", reserved=-reserved, provenance="NONE", note=note)


def hold(session: Session, experiment_id: UUID, attempt_id: UUID, reserved: int, note: str) -> None:
    """Unknown or ambiguous cost: keep the full worst case reserved as a hold until reconciliation."""
    _event(session, experiment_id, attempt_id, "HOLD", reserved=-reserved, held=reserved,
           provenance="UNKNOWN", note=note)


def table_for(manifest: dict) -> "PriceTable":
    """The price table frozen in the manifest. A real-provider run carries its own snapshot, never a global lookup."""
    frozen = manifest["budget"]["price_table"]
    if manifest["target"]["mode"] == "llm":
        return PriceTable(frozen["version"], frozen["input_micro_usd_per_million_tokens"],
                          frozen["output_micro_usd_per_million_tokens"], synthetic=False)
    return PRICE_TABLES[frozen["version"]]


def resolve_hold(session: Session, experiment_id: UUID, attempt_id: UUID, reserved: int,
                 actual: int | None, note: str, *, provenance: str = "SIMULATED") -> int:
    """Audited reconciliation of a hold. actual=None means proven never billed. An actual above the hold records
    the excess as overrun (ADR-14). Returns the overrun."""
    if actual is None:
        _event(session, experiment_id, attempt_id, "HOLD_RELEASE", held=-reserved, provenance="NONE", note=note)
        return 0
    settled = min(actual, reserved)
    _event(session, experiment_id, attempt_id, "HOLD_SETTLE", held=-reserved, spent=settled,
           provenance=provenance, note=note)
    excess = actual - settled
    if excess:
        _event(session, experiment_id, attempt_id, "OVERRUN", overrun=excess, provenance=provenance, note=note)
    return excess


def ledger_view(session: Session, experiment_id: UUID) -> dict:
    account = snapshot(session, experiment_id)
    events = session.scalars(
        select(BudgetEvent).where(BudgetEvent.experiment_id == experiment_id).order_by(BudgetEvent.id)
    ).all()
    sums = {name: sum(getattr(event, name) for event in events)
            for name in ("d_reserved", "d_spent", "d_held", "d_overrun")}
    consistent = (sums["d_reserved"], sums["d_spent"], sums["d_held"], sums["d_overrun"]) == (
        account.reserved_micro, account.spent_micro, account.held_micro, account.overrun_micro)
    open_budget = available(account)
    liability = account.spent_micro + account.held_micro + account.overrun_micro
    unreconciled = session.scalar(select(func.count()).where(
        Attempt.experiment_id == experiment_id, Attempt.reconciliation.is_(None),
        (Attempt.state == "AMBIGUOUS") | ((Attempt.state == "SETTLED") & (Attempt.cost_provenance == "UNKNOWN"))))
    manifest = required(session.get(Experiment, experiment_id)).manifest
    evaluation_only = manifest["budget"]["cost_provenance"] == "unknown"
    fixture = manifest["target"]["mode"] == "http" and not evaluation_only
    llm = manifest["target"]["mode"] == "llm"
    by_provenance: dict[str, int] = {}
    for event in events:
        by_provenance[event.provenance] = by_provenance.get(event.provenance, 0) + event.d_spent
    extra = {}
    if llm:
        extra = {"spent_micro": account.spent_micro, "spent_usd": usd(account.spent_micro),
                 "spent_reported_micro": by_provenance.get("REPORTED", 0),
                 "spent_computed_micro": by_provenance.get("COMPUTED", 0),
                 "spent_reconciled_micro": by_provenance.get("RECONCILED", 0)}
    return extra | {
        "unreconciled_holds": unreconciled,
        "currency": "USD", "unit": "micro-usd", "cost_class": ("provider-metered" if llm else "evaluation-only" if evaluation_only else "simulated"),
        "cap_micro": account.cap_micro, "reserved_micro": account.reserved_micro,
        "simulated_spent_micro": 0 if llm else account.spent_micro, "held_unknown_micro": account.held_micro,
        "available_micro": open_budget,
        "overrun_micro": account.overrun_micro, "liability_micro": liability,
        "reservation_overrun": account.overrun_micro > 0, "budget_breach": liability > account.cap_micro,
        "dispatch_halted": account.overrun_micro > 0,
        "cap_usd": usd(account.cap_micro), "simulated_spent_usd": "0" if llm else usd(account.spent_micro),
        "reserved_usd": usd(account.reserved_micro), "held_unknown_usd": usd(account.held_micro),
        "available_usd": usd(open_budget), "overrun_usd": usd(account.overrun_micro),
        "liability_usd": usd(liability),
        "actual_billed_micro": None if evaluation_only or llm else 0,
        "actual_billed_usd": None if evaluation_only or llm else "0",
        "billing": ("provider-metered: spend is provider-reported or computed from the price snapshot, "
                    "not independently verified against an invoice" if llm
                    else "unknown: external billing is outside the evaluation-only contract" if evaluation_only
                    else "none: controlled HTTP fixture" if fixture else "none: no provider was called"),
        "ledger_consistent": consistent,
        "events": [
            {"id": e.id, "attempt_id": e.attempt_id, "kind": e.kind, "d_reserved_micro": e.d_reserved,
             "d_spent_micro": e.d_spent, "d_held_micro": e.d_held, "d_overrun_micro": e.d_overrun, "provenance": e.provenance,
             "note": e.note, "created_at": e.created_at}
            for e in events
        ],
    }
