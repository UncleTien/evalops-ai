"""Export of local trace evidence to Langfuse over OTLP/HTTP JSON, with honest delivery status.

Why OTLP and not the Langfuse Python SDK: the SDK hands spans to a background thread and cannot say which spans
were delivered. A synchronous POST gives a real HTTP outcome per batch, deterministic ids and timestamps, and no
global client state. Langfuse documents OTLP HTTP/JSON ingestion at /api/public/otel/v1/traces (ADR-02, ADR-12).

Guarantees: at-least-once handoff with deterministic span ids (Langfuse upserts by id), bounded retries with
exponential backoff, no unbounded queue (rows exist only for recorded observations, capped per experiment), terminal
failures stay visible. SUBMITTED means the endpoint answered 2xx. CONFIRMED means a read-back found the span. Neither
changes business state.
"""

import json
import logging
import os
from base64 import b64encode
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse
from uuid import UUID

import httpx
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from evalops.telemetry import sanitize, trace_id_for

log = logging.getLogger("evalops.telemetry.export")
TRANSIENT = {"timeout", "connection_error", "rate_limited", "server_error", "unavailable", "partial_rejected", "bad_response"}
TYPES = {"evaluation": "evaluator", "event": "event"}


class ConfigError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class SinkError(Exception):
    def __init__(self, error_class: str):
        super().__init__(error_class)
        self.error_class = error_class


@dataclass(frozen=True, repr=False)
class ExportConfig:
    base_url: str
    public_key: str
    secret_key: str
    project_id: str | None = None
    timeout_s: float = 5.0
    batch_size: int = 50
    max_attempts: int = 5
    backoff_base_s: float = 2.0

    def __repr__(self) -> str:  # never print keys
        return f"ExportConfig(base_url={self.base_url!r}, keys=<hidden>)"


def load_config(env: dict | None = None) -> ExportConfig | None:
    """None means local evidence only. A partial or unsafe configuration is an explicit error, never a silent export."""
    env = dict(os.environ if env is None else env)
    base, public, secret = (env.get(f"EVALOPS_LANGFUSE_{k}", "") for k in ("BASE_URL", "PUBLIC_KEY", "SECRET_KEY"))
    if not (base or public or secret):
        return None
    if not (base and public and secret):
        raise ConfigError("incomplete_langfuse_configuration")
    parsed = urlparse(base)
    try:
        parsed.port  # noqa: B018 - raises ValueError for a malformed port
    except ValueError:
        raise ConfigError("invalid_langfuse_url") from None
    if parsed.fragment or parsed.params or "\\" in base:
        raise ConfigError("invalid_langfuse_url")
    loopback = parsed.hostname in ("127.0.0.1", "localhost", "::1")
    if parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.username or parsed.query:
        raise ConfigError("invalid_langfuse_url")
    if parsed.scheme == "http" and not loopback:
        raise ConfigError("insecure_transport_refused")
    if not loopback and env.get("EVALOPS_TELEMETRY_EGRESS_APPROVED", "").lower() != "true":
        raise ConfigError("egress_not_approved")  # data leaves this machine only after the user approves the policy
    return ExportConfig(base.rstrip("/"), public, secret, env.get("EVALOPS_LANGFUSE_PROJECT_ID") or None)


def _ns(value: datetime) -> str:
    delta = value - datetime(1970, 1, 1, tzinfo=UTC)  # integer arithmetic: floats lose nanosecond precision
    return str((delta.days * 86_400 + delta.seconds) * 1_000_000_000 + delta.microseconds * 1000)


def _attr(key: str, value) -> dict:
    if isinstance(value, bool):
        body = {"boolValue": value}
    elif isinstance(value, int):
        body = {"intValue": str(value)}
    elif isinstance(value, float):
        body = {"doubleValue": value}
    else:
        body = {"stringValue": str(value)}
    return {"key": key, "value": body}


def build_span(row: dict) -> dict:
    """OTLP JSON span for one closed observation. Attributes are re-sanitized: defense in depth."""
    attrs, _ = sanitize(row["attributes"])
    kind = TYPES.get(row["kind"], "span")
    items = [_attr("langfuse.observation.type", kind), _attr("langfuse.observation.level", row["level"])]
    if row["status_code"]:
        items.append(_attr("langfuse.observation.status_message", row["status_code"]))
    if row["kind"] == "experiment":
        items += [_attr("langfuse.trace.name", "evalops experiment"),
                  _attr("langfuse.trace.metadata.experiment_id", attrs.get("evalops.experiment_id", "")),
                  _attr("langfuse.trace.metadata.evidence_class", "mock-simulated")]
    for key, value in sorted(attrs.items()):
        items.append(_attr("langfuse.observation.metadata." + key.removeprefix("evalops.").replace(".", "_"), value))
    span = {"traceId": row["trace_id"], "spanId": row["observation_id"], "name": row["name"], "kind": 1,
            "startTimeUnixNano": _ns(row["start_time"]), "endTimeUnixNano": _ns(row["end_time"]), "attributes": items,
            "status": {"code": 2 if row["level"] == "ERROR" else 0}}
    if row["status_code"] and row["level"] == "ERROR":
        span["status"]["message"] = row["status_code"]
    if row["parent_observation_id"]:
        span["parentSpanId"] = row["parent_observation_id"]
    return span


def build_payload(rows: list[dict]) -> dict:
    return {"resourceSpans": [{
        "resource": {"attributes": [_attr("service.name", "evalops-ai"), _attr("evalops.evidence_class", "mock-simulated")]},
        "scopeSpans": [{"scope": {"name": "evalops.telemetry", "version": "1"}, "spans": [build_span(r) for r in rows]}]}]}


class OtlpJsonSink:
    """Synchronous OTLP/HTTP JSON delivery. Error classes only: no URLs, bodies or messages leave this class."""

    def __init__(self, config: ExportConfig, client: httpx.Client | None = None):
        self.config = config
        token = b64encode(f"{config.public_key}:{config.secret_key}".encode()).decode()
        self._headers = {"Authorization": f"Basic {token}", "Content-Type": "application/json",
                         "x-langfuse-ingestion-version": "4"}
        # trust_env=False: proxy variables must never reroute credentials or data to a host that was not approved
        self._client = client or httpx.Client(timeout=config.timeout_s, follow_redirects=False, trust_env=False)

    def send(self, payload: dict) -> None:
        try:
            response = self._client.post(self.config.base_url + "/api/public/otel/v1/traces", headers=self._headers,
                                         content=json.dumps(payload), timeout=self.config.timeout_s)
        except httpx.TimeoutException:
            raise SinkError("timeout") from None
        except httpx.ConnectError:
            raise SinkError("connection_error") from None
        except httpx.HTTPError:
            raise SinkError("unavailable") from None
        status = response.status_code
        if status in (401, 403):
            raise SinkError("auth_failed")
        if status == 429:
            raise SinkError("rate_limited")
        if status >= 500:
            raise SinkError("server_error")
        if status >= 300:
            raise SinkError("rejected")
        if response.content.strip():
            try:
                body = response.json()
                if not isinstance(body, dict):
                    raise ValueError
                rejected = int((body.get("partialSuccess") or {}).get("rejectedSpans") or 0)
            except (ValueError, AttributeError, TypeError):
                raise SinkError("bad_response") from None  # a 2xx that is not an OTLP answer is not a delivery
        else:
            rejected = 0
        if rejected:
            raise SinkError("partial_rejected")

    def trace_exists(self, trace_id: str) -> set[str] | None:
        """Read-back. Returns the observation ids Langfuse reports, or None when it cannot say."""
        try:
            response = self._client.get(f"{self.config.base_url}/api/public/traces/{trace_id}", headers=self._headers,
                                        timeout=self.config.timeout_s)
            if response.status_code != 200:
                return None
            body = response.json()
            return {str(o["id"]) for o in body.get("observations", []) if isinstance(o, dict) and "id" in o}
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            return None

    def trace_url(self, trace_id: str) -> str | None:
        return (f"{self.config.base_url}/project/{self.config.project_id}/traces/{trace_id}"
                if self.config.project_id else None)


def _now() -> datetime:
    return datetime.now(UTC)


def export_pending(sessions: sessionmaker, experiment_id: UUID, sink, config: ExportConfig, *, now: datetime | None = None,
                   requeue_failed: bool = False) -> dict:
    """One bounded pass: at most one delivery attempt per eligible observation. Never raises for delivery problems."""
    now = now or _now()
    summary = {"submitted": 0, "retry": 0, "failed_terminal": 0, "batches": 0}
    with sessions() as lock_session:
        # One export pass per experiment at a time, so two operators cannot send the same rows or overwrite each other.
        if not lock_session.execute(text("SELECT pg_try_advisory_lock(hashtextextended(:k, 4))"),
                                    {"k": f"export:{experiment_id}"}).scalar():
            return {**summary, "skipped": "export_in_progress"}
        try:
            _export_locked(sessions, experiment_id, sink, config, now, requeue_failed, summary)
        finally:
            lock_session.execute(text("SELECT pg_advisory_unlock(hashtextextended(:k, 4))"), {"k": f"export:{experiment_id}"})
            lock_session.commit()
    return summary


def _export_locked(sessions, experiment_id, sink, config, now, requeue_failed, summary) -> None:
    with sessions() as session, session.begin():
        if requeue_failed:
            session.execute(text("UPDATE telemetry_export SET status = 'RETRY', attempts = 0, error_class = NULL, next_attempt_at = NULL, "
                                 "updated_at = now() WHERE experiment_id = :e AND status = 'FAILED_TERMINAL'"), {"e": experiment_id})
        session.execute(text("""
            INSERT INTO telemetry_export (experiment_id, observation_id, status, attempts)
            SELECT experiment_id, observation_id, 'PENDING', 0 FROM observation
            WHERE experiment_id = :e AND end_time IS NOT NULL
            ON CONFLICT DO NOTHING"""), {"e": experiment_id})  # every closed observation gets a row: nothing is silently capped
        total = session.execute(text("SELECT count(*) FROM telemetry_export WHERE experiment_id = :e"), {"e": experiment_id}).scalar()
    for _ in range(total // max(config.batch_size, 1) + 1):  # bounded: at most one pass over the rows
        with sessions() as session:
            rows = [dict(r._mapping) for r in session.execute(text("""
                SELECT o.experiment_id, o.observation_id, o.trace_id, o.parent_observation_id, o.kind, o.name, o.level,
                       o.status_code, o.start_time, o.end_time, o.attributes, e.attempts
                FROM telemetry_export e JOIN observation o USING (experiment_id, observation_id)
                WHERE e.experiment_id = :e AND e.status IN ('PENDING', 'RETRY')
                  AND (e.next_attempt_at IS NULL OR e.next_attempt_at <= :now)
                ORDER BY o.seq LIMIT :n"""), {"e": experiment_id, "now": now, "n": config.batch_size})]
        if not rows:
            break
        summary["batches"] += 1
        error_class = None
        try:
            sink.send(build_payload(rows))
        except SinkError as error:
            error_class = error.error_class
        except Exception:  # noqa: BLE001 - an unexpected sink bug is still only a telemetry failure
            error_class = "unavailable"
        with sessions() as session, session.begin():
            for row in rows:
                attempts = row["attempts"] + 1
                if error_class is None:
                    status, delay, cls = "SUBMITTED", None, None
                    summary["submitted"] += 1
                elif error_class in TRANSIENT and attempts < config.max_attempts:
                    status, cls = "RETRY", error_class
                    delay = min(300.0, config.backoff_base_s * 2 ** (attempts - 1))
                    summary["retry"] += 1
                else:
                    status, delay, cls = "FAILED_TERMINAL", None, error_class
                    summary["failed_terminal"] += 1
                session.execute(text("""
                    UPDATE telemetry_export SET status = :s, attempts = :a, error_class = :c, next_attempt_at = :n, updated_at = now()
                    WHERE experiment_id = :e AND observation_id = :o AND status IN ('PENDING', 'RETRY')"""),
                    {"s": status, "a": attempts, "c": cls, "n": now + timedelta(seconds=delay) if delay else None,
                     "e": experiment_id, "o": row["observation_id"]})
        if error_class is not None:
            break  # one failed batch ends this pass: no hammering of an unhealthy endpoint


def confirm(sessions: sessionmaker, experiment_id: UUID, sink: OtlpJsonSink) -> dict:
    """Read the trace back. Only spans Langfuse reports become CONFIRMED."""
    seen = sink.trace_exists(trace_id_for(experiment_id))
    if seen is None:
        return {"confirmed": 0, "read_back": "unavailable"}
    with sessions() as session, session.begin():
        result = session.execute(text("""
            UPDATE telemetry_export SET status = 'CONFIRMED', updated_at = now()
            WHERE experiment_id = :e AND status = 'SUBMITTED' AND observation_id = ANY(:ids)"""),
            {"e": experiment_id, "ids": sorted(seen)})
        return {"confirmed": result.rowcount, "read_back": "ok"}


def summary(session, experiment_id: UUID) -> dict:
    """Status with the environment's export configuration. A bad configuration is reported, never exported with."""
    try:
        return status(session, experiment_id, load_config())
    except ConfigError as error:
        return {**status(session, experiment_id, None), "configuration_error": error.code}


def status(session, experiment_id: UUID, config: ExportConfig | None) -> dict:
    """Trace availability and export state, reported separately from business state."""
    rows = session.execute(text("SELECT kind, count(*), count(*) FILTER (WHERE end_time IS NULL), coalesce(sum(redactions), 0), "
                                "count(*) FILTER (WHERE parent_observation_id IS NOT NULL AND parent_observation_id NOT IN "
                                "(SELECT observation_id FROM observation o2 WHERE o2.experiment_id = :e)) "
                                "FROM observation WHERE experiment_id = :e GROUP BY kind"), {"e": experiment_id}).all()
    total = sum(r[1] for r in rows)
    exports = {s: n for s, n in session.execute(text("SELECT status, count(*) FROM telemetry_export WHERE experiment_id = :e "
                                                    "GROUP BY status"), {"e": experiment_id})}
    errors = {c: n for c, n in session.execute(text("SELECT error_class, count(*) FROM telemetry_export WHERE experiment_id = :e "
                                                   "AND error_class IS NOT NULL GROUP BY error_class"), {"e": experiment_id})}
    delivered = exports.get("SUBMITTED", 0) + exports.get("CONFIRMED", 0)
    url = None
    complete = bool(total) and sum(r[2] for r in rows) == 0 and sum(exports.values()) == total and (
        exports.get("PENDING", 0) + exports.get("RETRY", 0) + exports.get("FAILED_TERMINAL", 0) == 0)
    if config and config.project_id and delivered and complete:  # a link to a partly delivered trace would mislead
        url = f"{config.base_url}/project/{config.project_id}/traces/{trace_id_for(experiment_id)}"
    return {
        "trace_id": trace_id_for(experiment_id),
        "availability": "available" if total else "missing",
        "local_evidence": {"observations": total, "open": sum(r[2] for r in rows), "by_kind": {r[0]: r[1] for r in rows},
                           "redactions": int(sum(r[3] for r in rows)), "orphan_parents": sum(r[4] for r in rows)},
        "export": {"configured": config is not None, "by_status": exports, "error_classes": errors,
                   # open spans are evidence that cannot be exported yet, so they count against full delivery
                   "all_delivered": complete, "delivered_partial": bool(delivered) and not complete},
        "langfuse_url": url, "langfuse_url_verified": bool(url) and exports.get("CONFIRMED", 0) > 0,
        "note": ("local trace evidence only: no Langfuse environment is configured" if config is None else
                 "SUBMITTED means the endpoint answered 2xx, CONFIRMED means a read-back found the span"),
    }
