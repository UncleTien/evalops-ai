"""Trace evidence recording, redaction and deterministic identifiers.

Design rules (T04):
- PostgreSQL is the source of truth. Observations are local trace evidence written in the same transaction as the
  business change they describe, so a rollback or a crash cannot leave evidence of a success that never committed.
- Every recording is isolated in a savepoint and every failure is swallowed and counted. Telemetry cannot change a
  business outcome.
- No ambient context. Parentage comes from business ids, so concurrent cases cannot mix.
- Metadata only. An allowlist of typed keys, a charset rule and a secret scan decide what is stored. Prompt text,
  output text, exception messages, headers and URLs are never stored.
- Mock execution is labelled simulated everywhere. It is a span, never a generation, and carries no model usage.
"""

import hashlib
import logging
import math
import os
import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import (
    Any,
    cast,
)
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

log = logging.getLogger("evalops.telemetry")

ALLOWED: dict[str, type] = {
    "evalops.experiment_id": str, "evalops.work_item_id": str, "evalops.attempt_id": str, "evalops.case_id": str,
    "evalops.repeat_index": int, "evalops.attempt_no": int, "evalops.stage": str, "evalops.job.fence": int,
    "evalops.worker_id": str, "evalops.evidence_class": str, "evalops.target.mode": str, "evalops.target.adapter": str,
    "evalops.simulated": bool, "evalops.attempt.state": str, "evalops.item.state": str, "evalops.error_class": str,
    "evalops.target.status": str, "evalops.latency_ms.simulated": int, "evalops.duration_ms.wall": int, "evalops.duration_us.wall": int,
    "evalops.usage.input_tokens.simulated": int, "evalops.usage.output_tokens.simulated": int,
    "evalops.target.id": str, "evalops.target.revision": str, "evalops.http.status_class": str, "evalops.latency_ms.wall": int,
    "evalops.usage.input_tokens.reported": int, "evalops.usage.output_tokens.reported": int,
    "evalops.output.chars": int, "evalops.cost_micro.simulated": int, "evalops.cost_micro.reported": int, "evalops.cost_micro.computed": int,
    "evalops.target.model": str, "evalops.llm.finish_reason": str, "evalops.cost_provenance": str,
    "evalops.reserved_micro": int, "evalops.budget.event": str, "evalops.budget.amount_micro": int,
    "evalops.eval.metric": str, "evalops.eval.status": str, "evalops.eval.reason": str, "evalops.eval.evaluator_version": str,
    "evalops.recovery.action": str, "evalops.cancel.reason": str, "evalops.job.state": str, "evalops.job.completion": str,
    "evalops.items.total": int, "evalops.billed_usd": float, "evalops.timeout_ms": int,
}
SAFE_VALUE = re.compile(r"^[A-Za-z0-9_.:@+/=\-]{0,120}$")
SECRET_PATTERNS = [
    re.compile(r"://"), re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"), re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"), re.compile(r"(?<![A-Za-z0-9/+])[A-Za-z0-9/+]{40}(?![A-Za-z0-9/+])"),
    re.compile(r"bearer\s+\S+", re.I), re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}"), re.compile(r"\b[ps]k-lf-[A-Za-z0-9\-]{6,}"),
    re.compile(r"\b[a-z][a-z0-9+.\-]*://[^\s/]*:[^\s/@]*@"), re.compile(r"(password|passwd|secret|token|api[_-]?key)\s*[:=]\s*\S+", re.I),
    re.compile(r"AKIA[0-9A-Z]{16}"), re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), re.compile(r"authorization", re.I),
]
REDACTED = "[REDACTED]"


def trace_id_for(experiment_id: UUID | str) -> str:
    return hashlib.sha256(f"evalops:trace:{experiment_id}".encode()).hexdigest()[:32]


def observation_id(kind: str, *parts: object) -> str:
    return hashlib.sha256(":".join(["evalops", kind, *map(str, parts)]).encode()).hexdigest()[:16]


def live_secrets() -> list[str]:
    """Values that must never appear in telemetry, taken from the running process environment."""
    values = [os.environ.get(name, "") for name in ("EVALOPS_OPERATOR_TOKEN", "EVALOPS_POSTGRES_PASSWORD", "PGPASSWORD",
                                                    "EVALOPS_LANGFUSE_SECRET_KEY", "EVALOPS_LANGFUSE_PUBLIC_KEY", "EVALOPS_REVIEWER_TOKEN")]
    url = os.environ.get("EVALOPS_DATABASE_URL", "")
    match = re.search(r"://[^:/@]*:([^@]+)@", url)
    if match:
        values.append(match.group(1))
    values.extend(value for name, value in os.environ.items() if name.startswith("EVALOPS_HTTP_TARGET_TOKEN_")
                  and not name.startswith("EVALOPS_HTTP_TARGET_TOKEN_ENDPOINTS_"))
    values.extend(value for name, value in os.environ.items() if name.startswith("EVALOPS_LLM_API_KEY_"))
    return [v for v in values if len(v) >= 8]


def sanitize(attributes: dict, secrets: list[str] | None = None) -> tuple[dict, int]:
    """Returns (safe attributes, number of redactions). Unknown keys, nested values and wrong types are dropped."""
    secrets = live_secrets() if secrets is None else secrets
    safe: dict[str, Any] = {}
    redactions = 0
    for key, value in attributes.items():
        expected = ALLOWED.get(key)
        if expected is None or isinstance(value, (dict, list, tuple, set)) or value is None:
            redactions += 1
            continue
        if expected is bool and isinstance(value, bool):
            safe[key] = value
        elif expected is int and isinstance(value, int) and not isinstance(value, bool):
            safe[key] = value
        elif expected is float and isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
            safe[key] = float(value)
        elif expected is str and isinstance(value, str):
            leaked = any(s in value for s in secrets) or any(p.search(value) for p in SECRET_PATTERNS)
            if leaked or not SAFE_VALUE.fullmatch(value):
                safe[key] = REDACTED
                redactions += 1
            else:
                safe[key] = value
        else:
            redactions += 1
    return safe, redactions


def clean_text(value: str | None, limit: int, secrets: list[str] | None = None) -> str | None:
    """Names and status messages get the same rules as attribute values, plus truncation to the column width."""
    if value is None:
        return None
    secrets = live_secrets() if secrets is None else secrets
    value = value[:limit]
    if any(s in value for s in secrets) or any(p.search(value) for p in SECRET_PATTERNS) or not SAFE_VALUE.fullmatch(value):
        return REDACTED
    return value


def now() -> datetime:
    return datetime.now(UTC)


class Recorder:
    """Writes local trace evidence through the caller's session. Failures never propagate."""

    def __init__(self, *, enabled: bool = True, fault: Callable[[str], None] | None = None):
        self.enabled = enabled
        self.fault = fault
        self.failures = 0

    def _guard(self, session: Session, action: str, work: Callable[[], None]) -> None:
        if not self.enabled:
            return
        try:
            with session.begin_nested():
                if self.fault:
                    self.fault(action)
                work()
        except Exception as error:  # noqa: BLE001 - telemetry must not affect the business transaction
            self.failures += 1
            log.warning("telemetry %s failed: %s", action, type(error).__name__)

    def open(self, session: Session, *, experiment_id: UUID, kind: str, key: tuple, name: str, parent: str | None,
             attrs: dict, start: datetime | None = None, end: datetime | None = None, level: str = "DEFAULT",
             status: str | None = None) -> str:
        """Create an observation (idempotent) and return its id. Passing `end` records a closed span or an event."""
        oid = observation_id(kind, experiment_id, *key)
        name, status = cast(str, clean_text(name, 80)), clean_text(status, 48)  # a given name stays a string
        start = start or now()
        if end is not None:  # a span recorded with both ends carries its real measured duration
            micros = max(int((end - start).total_seconds() * 1_000_000), 0)
            attrs = {**attrs, "evalops.duration_ms.wall": micros // 1000, "evalops.duration_us.wall": micros}
        safe, redactions = sanitize({"evalops.experiment_id": str(experiment_id), **attrs})

        def work() -> None:
            session.execute(text("""
                INSERT INTO observation (experiment_id, observation_id, trace_id, parent_observation_id, kind, name, level,
                                         status_code, start_time, end_time, attributes, redactions)
                VALUES (:e, :o, :t, :p, :k, :n, :l, :s, :st, :en, CAST(:a AS jsonb), :r)
                ON CONFLICT (experiment_id, observation_id) DO NOTHING"""),
                {"e": experiment_id, "o": oid, "t": trace_id_for(experiment_id), "p": parent, "k": kind, "n": name, "l": level,
                 "s": status, "st": start, "en": end, "a": _json(safe), "r": redactions})
        self._guard(session, f"open:{kind}", work)
        return oid

    def close(self, session: Session, *, experiment_id: UUID, oid: str, attrs: dict | None = None, level: str | None = None,
              status: str | None = None, end: datetime | None = None) -> None:
        safe, redactions = sanitize(attrs or {})
        status = clean_text(status, 48)

        def work() -> None:
            session.execute(text("""
                UPDATE observation SET end_time = GREATEST(:en, start_time), level = COALESCE(:l, level),
                       status_code = COALESCE(:s, status_code),
                       attributes = attributes || CAST(:a AS jsonb) || jsonb_build_object('evalops.duration_ms.wall',
                           (EXTRACT(EPOCH FROM (GREATEST(:en, start_time) - start_time)) * 1000)::bigint),
                       redactions = redactions + :r
                WHERE experiment_id = :e AND observation_id = :o AND end_time IS NULL"""),
                {"e": experiment_id, "o": oid, "en": end or now(), "l": level, "s": status, "a": _json(safe), "r": redactions})
        self._guard(session, "close", work)

    def event(self, session: Session, *, experiment_id: UUID, name: str, key: tuple, parent: str | None, attrs: dict,
              level: str = "DEFAULT", status: str | None = None) -> None:
        stamp = now()
        self.open(session, experiment_id=experiment_id, kind="event", key=(name, *key), name=name, parent=parent, attrs=attrs,
                  start=stamp, end=stamp, level=level, status=status)


def _json(value: dict) -> str:
    import json
    return json.dumps(value, sort_keys=True)
