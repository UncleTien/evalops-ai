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
import re
import time
from base64 import b64encode
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse
from uuid import UUID

import httpx
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from evalops.database import required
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


LOOPBACK = ("127.0.0.1", "localhost", "::1")
OBSERVATION_TYPES = {"experiment": "SPAN", "job": "SPAN", "work_item": "SPAN", "attempt": "SPAN", "evaluation": "EVALUATOR",
                     "event": "EVENT"}


def origin_of(url: str) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    host = f"[{host}]" if ":" in host else host  # IPv6 literals keep their brackets
    port = f":{parsed.port}" if parsed.port is not None else ""
    return f"{parsed.scheme}://{host}{port}"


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
    max_read_requests: int = 6
    poll_interval_s: float = 3.0
    destination: str = field(default="")  # exact approved origin, recorded with every delivered observation

    def __post_init__(self) -> None:
        if not self.destination:
            object.__setattr__(self, "destination", origin_of(self.base_url))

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
    try:
        parsed = urlparse(base)
        parsed.port  # noqa: B018 - raises ValueError for a malformed port
    except ValueError:
        raise ConfigError("invalid_langfuse_url") from None
    host = parsed.hostname or ""
    if (parsed.fragment or parsed.params or parsed.query or parsed.username is not None or parsed.password is not None
            or "\\" in base or parsed.path not in ("", "/") or host.endswith(".") or base != base.strip()
            or parsed.scheme not in ("https", "http") or not host or any(c in base for c in " \t\r\n@")):
        raise ConfigError("invalid_langfuse_url")  # no userinfo, path, query, fragment or odd characters: origin only
    loopback = host in LOOPBACK
    if parsed.scheme == "http" and not loopback:
        raise ConfigError("insecure_transport_refused")
    try:
        origin = origin_of(base)
    except ValueError:
        raise ConfigError("invalid_langfuse_url") from None
    project = env.get("EVALOPS_LANGFUSE_PROJECT_ID") or None
    if len(origin) > 255 or (project is not None and not re.fullmatch(r"[A-Za-z0-9_\-]{1,80}", project)):
        raise ConfigError("invalid_langfuse_project_or_destination")  # also keeps links and stored provenance well formed
    if not loopback:
        # A global on/off flag is not authorization. The user names the exact origin that may receive data.
        approved = env.get("EVALOPS_TELEMETRY_APPROVED_DESTINATION", "").strip()
        if not approved or approved != origin:
            raise ConfigError("destination_not_approved")
        if not project:
            raise ConfigError("project_id_required")  # provenance and links need the project the data goes to
    try:  # bounded read-back polling: 1 to 10 requests, 0 to 30 seconds apart
        polls = min(max(int(env.get("EVALOPS_TELEMETRY_READBACK_REQUESTS", "6")), 1), 10)
        interval = min(max(float(env.get("EVALOPS_TELEMETRY_READBACK_INTERVAL_S", "3")), 0.0), 30.0)
    except ValueError:
        raise ConfigError("invalid_readback_limits") from None
    return ExportConfig(origin, public, secret, project, max_read_requests=polls, poll_interval_s=interval)


def _ns(value: datetime) -> str:
    delta = value - datetime(1970, 1, 1, tzinfo=UTC)  # integer arithmetic: floats lose nanosecond precision
    return str((delta.days * 86_400 + delta.seconds) * 1_000_000_000 + delta.microseconds * 1000)


def _attr(key: str, value) -> dict:
    body: dict[str, Any]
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
        self.read_requests = 0
        self.write_requests = 0

    def _guard(self) -> None:
        if origin_of(self.config.base_url) != self.config.destination:
            raise SinkError("destination_mismatch")  # credentials never go anywhere but the approved origin

    def send(self, payload: dict) -> None:
        self._guard()
        self.write_requests += 1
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

    def observations(self, trace_id: str, start: datetime, end: datetime, budget: int = 3) -> tuple[list[dict] | None, bool]:
        """Read the trace back with the Observations API v2 (the legacy trace read API is deprecated). Bounded by time range,
        page size and an exact request budget. Returns (rows, truncated). rows None means the read failed, never that the
        trace is empty. truncated means the budget ended while a cursor was still open."""
        try:
            self._guard()
        except SinkError:
            return None, False
        found, cursor, window = [], None, (start - timedelta(minutes=2), end + timedelta(minutes=2))
        for _ in range(max(budget, 0)):
            params = {"traceId": trace_id, "fields": "core,basic,metadata", "limit": "1000",
                      "fromStartTime": window[0].strftime("%Y-%m-%dT%H:%M:%SZ"), "toStartTime": window[1].strftime("%Y-%m-%dT%H:%M:%SZ")}
            if cursor:
                params["cursor"] = cursor
            self.read_requests += 1  # counted before the call, so a timeout is counted too
            try:
                response = self._client.get(self.config.base_url + "/api/public/v2/observations", params=params,
                                            headers={"Authorization": self._headers["Authorization"]}, timeout=self.config.timeout_s)
                if response.status_code != 200:
                    return None, False
                body = response.json()
                if not isinstance(body["data"], list):
                    return None, False
                found += [o for o in body["data"] if isinstance(o, dict)]
                cursor = (body.get("meta") or {}).get("cursor")
            except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
                return None, False
            if not cursor:
                return found, False
        return found, bool(cursor)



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
            try:
                lock_session.execute(text("SELECT pg_advisory_unlock(hashtextextended(:k, 4))"), {"k": f"export:{experiment_id}"})
                lock_session.commit()
            except Exception:  # noqa: BLE001 - never leave a session-level lock on a pooled connection
                lock_session.invalidate()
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
        violations = payload_violations(sessions, experiment_id, build_payload(rows))
        if violations:
            summary["refused"] = violations  # the outgoing payload failed the data policy: nothing is sent
            return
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
                    UPDATE telemetry_export SET status = :s, attempts = :a, error_class = :c, next_attempt_at = :n, updated_at = now(),
                        destination = CASE WHEN :ok THEN :d ELSE destination END,
                        project_id = CASE WHEN :ok THEN :p ELSE project_id END,
                        trace_id = CASE WHEN :ok THEN :t ELSE trace_id END,
                        submitted_at = CASE WHEN :ok THEN :now ELSE submitted_at END
                    WHERE experiment_id = :e AND observation_id = :o AND status IN ('PENDING', 'RETRY')"""),
                    {"s": status, "a": attempts, "c": cls, "n": now + timedelta(seconds=delay) if delay else None,
                     "e": experiment_id, "o": row["observation_id"], "d": config.destination, "p": config.project_id,
                     "t": trace_id_for(experiment_id), "now": now, "ok": status == "SUBMITTED"})
        if error_class is not None:
            break  # one failed batch ends this pass: no hammering of an unhealthy endpoint


def _strings(value) -> list[str]:
    """Every string inside a JSON value, nested ones included."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [t for v in value.values() for t in _strings(v)]
    if isinstance(value, list):
        return [t for v in value for t in _strings(v)]
    return []


def _forbidden_texts(session, experiment_id: UUID) -> list[str]:
    """Content that must never appear in an outgoing payload: dataset inputs, answers, nested expected values, the prompt
    template, context and target outputs."""
    texts = set()
    manifest = session.execute(text("SELECT manifest FROM experiment WHERE id = :e"), {"e": experiment_id}).scalar()
    version = session.execute(text("SELECT d.manifest FROM dataset_version d JOIN experiment e ON e.dataset_version_id = d.id "
                                   "WHERE e.id = :e"), {"e": experiment_id}).scalar()
    texts.add(manifest["prompt"]["template"])
    for case in version["cases"]:
        texts.add(case["input"])
        texts.update(_strings(case.get("context")))
        expected = case["expected"]
        texts.update(_strings(expected.get("answers")))
        if "value" in expected:
            texts.add(json.dumps(expected["value"]))
            texts.update(_strings(expected["value"]))
    texts.update(o for (o,) in session.execute(text("SELECT output FROM attempt WHERE experiment_id = :e AND output IS NOT NULL"),
                                               {"e": experiment_id}))
    return [t for t in texts if t and len(t.strip()) >= 3]


def _contains(body: str, needle: str) -> bool:
    """Match the text itself, its JSON-escaped form, a whitespace-normalized form and, for long texts, a leading fragment.
    Short texts must match as whole tokens so that common words do not block an export without cause."""
    candidates = {needle, json.dumps(needle, ensure_ascii=False)[1:-1], json.dumps(needle)[1:-1], " ".join(needle.split())}
    if len(needle) >= 60:
        candidates.add(needle[:40])
    for candidate in candidates:
        if len(candidate) >= 8:
            if candidate.lower() in body:
                return True
        elif candidate and re.search(r"(?<![A-Za-z0-9])" + re.escape(candidate.lower()) + r"(?![A-Za-z0-9])", body):
            return True
    return False


def payload_violations(sessions: sessionmaker, experiment_id: UUID, payload: dict) -> list[str]:
    """Scan the serialized payload before it leaves: secrets, credential shapes, URLs and any dataset or output text."""
    from evalops.telemetry import SECRET_PATTERNS, live_secrets
    body = json.dumps(payload, ensure_ascii=False)
    problems = []
    if any(secret in body for secret in live_secrets()):
        problems.append("live_secret_in_payload")
    if any(p.search(body) for p in SECRET_PATTERNS if p.pattern != r"authorization"):
        problems.append("credential_pattern_in_payload")
    with sessions() as session:
        mode = session.scalar(text("SELECT manifest->'target'->>'mode' FROM experiment WHERE id = :e"), {"e": experiment_id})
        if mode in ("http", "llm"):
            return [*problems, f"{mode}_target_telemetry_local_only"]
        forbidden = _forbidden_texts(session, experiment_id)
    lowered = body.lower()
    if any(_contains(lowered, t) for t in forbidden):
        problems.append("dataset_or_output_text_in_payload")
    return problems


def preflight(sessions: sessionmaker, experiment_id: UUID, config: ExportConfig) -> dict:
    """Dry run: what would be sent, to where, and whether the payload passes the data policy. Sends nothing."""
    with sessions() as session:
        rows = [dict(r._mapping) for r in session.execute(text("""
            SELECT experiment_id, observation_id, trace_id, parent_observation_id, kind, name, level, status_code, start_time,
                   end_time, attributes FROM observation WHERE experiment_id = :e AND end_time IS NOT NULL ORDER BY seq"""),
                                                          {"e": experiment_id})]
    payload = build_payload(rows)
    return {"destination": config.destination, "project_id": config.project_id, "trace_id": trace_id_for(experiment_id),
            "observations": len(rows), "payload_bytes": len(json.dumps(payload)), "post_requests": -(-len(rows) // config.batch_size),
            "violations": payload_violations(sessions, experiment_id, payload)}


def _remote_matches(local: dict, remote: dict, experiment_id: UUID, config: ExportConfig, trace_id: str) -> str | None:
    """None when the remote observation agrees with the local evidence, otherwise a short reason code."""
    if remote.get("traceId") != trace_id:
        return "trace_mismatch"  # a remote row must state its trace
    if config.project_id is not None and remote.get("projectId") not in (None, config.project_id):
        return "project_mismatch"
    if str(remote.get("type", "")).upper() != OBSERVATION_TYPES[local["kind"]]:
        return "type_mismatch"
    if remote.get("name") != local["name"]:
        return "name_mismatch"
    if (remote.get("parentObservationId") or None) != local["parent_observation_id"]:
        return "parent_mismatch"
    if str(remote.get("level", local["level"])).upper() != local["level"]:
        return "level_mismatch"
    metadata = remote.get("metadata")
    if isinstance(metadata, dict) and metadata.get("experiment_id") not in (None, str(experiment_id)):
        return "metadata_mismatch"
    return None


def confirm(sessions: sessionmaker, experiment_id: UUID, sink: OtlpJsonSink, config: ExportConfig, *, sleep=time.sleep) -> dict:
    """Read the trace back (bounded polling) and compare it with the local evidence. A 2xx on export proves nothing about
    storage. Only a remote observation that matches id, project, type, name, parent and level becomes CONFIRMED."""
    trace_id = trace_id_for(experiment_id)
    with sessions() as session:
        locals_ = {r["observation_id"]: dict(r) for r in (x._mapping for x in session.execute(text(
            "SELECT o.observation_id, o.kind, o.name, o.level, o.parent_observation_id, o.start_time, o.end_time "
            "FROM telemetry_export e JOIN observation o USING (experiment_id, observation_id) WHERE e.experiment_id = :e "
            "AND e.status IN ('SUBMITTED', 'CONFIRMED', 'MISMATCH') AND e.destination = :d"), {"e": experiment_id, "d": config.destination}))}
    if not locals_:
        return {"read_back": "nothing_to_confirm", "expected": 0, "confirmed": 0, "missing": 0, "mismatched": {}, "polls": 0,
                "requests": 0}
    start = min(r["start_time"] for r in locals_.values())
    end = max(r["end_time"] for r in locals_.values())
    remote: dict[str, dict] = {}
    duplicates: set[str] = set()
    polls, before, truncated = 0, sink.read_requests, False
    while sink.read_requests - before < max(config.max_read_requests, 1):  # exact total request budget, pages included
        polls += 1
        got, truncated = sink.observations(trace_id, start, end, budget=max(config.max_read_requests, 1) - (sink.read_requests - before))
        if got is None:
            if not remote:
                return {"read_back": "unavailable", "expected": len(locals_), "confirmed": 0, "missing": len(locals_),
                        "mismatched": {}, "polls": polls, "requests": sink.read_requests - before}
            break
        remote, duplicates = {}, set()
        for o in got:
            if "id" in o:
                (duplicates.add(str(o["id"])) if str(o["id"]) in remote else None)
                remote[str(o["id"])] = o
        if set(locals_) <= set(remote) or sink.read_requests - before >= max(config.max_read_requests, 1):
            break
        sleep(config.poll_interval_s)
    confirmed: list[str] = []
    mismatched: dict[str, str] = {}
    for oid, local in locals_.items():
        if oid in remote:
            reason = "duplicate_remote_id" if oid in duplicates else _remote_matches(local, remote[oid], experiment_id, config, trace_id)
            (mismatched.__setitem__(oid, reason) if reason else confirmed.append(oid))
    with sessions() as session, session.begin():
        if confirmed:
            session.execute(text("UPDATE telemetry_export SET status = 'CONFIRMED', confirmed_at = now(), readback_detail = NULL, "
                                 "updated_at = now() WHERE experiment_id = :e AND observation_id = ANY(:ids) AND destination = :d "
                                 "AND status IN ('SUBMITTED', 'CONFIRMED', 'MISMATCH')"),
                            {"e": experiment_id, "ids": confirmed, "d": config.destination})
        for oid, reason in mismatched.items():
            session.execute(text("UPDATE telemetry_export SET status = 'MISMATCH', readback_detail = :r, updated_at = now() "
                                 "WHERE experiment_id = :e AND observation_id = :o AND destination = :d AND status IN ('SUBMITTED', 'CONFIRMED', "
                                 "'MISMATCH')"), {"e": experiment_id, "o": oid, "r": reason, "d": config.destination})
    missing = len(locals_) - len(confirmed) - len(mismatched)
    return {"read_back": "ok", "expected": len(locals_), "found_remote": len(set(locals_) & set(remote)), "confirmed": len(confirmed),
            "missing": missing, "mismatched": dict(sorted({r: list(mismatched.values()).count(r) for r in set(mismatched.values())}.items())),
            "polls": polls, "requests": sink.read_requests - before, "extra_remote": len(set(remote) - set(locals_)),
            "truncated": truncated}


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
    destinations = [{"destination": d, "project_id": p, "observations": n} for d, p, n in session.execute(text(
        "SELECT destination, project_id, count(*) FROM telemetry_export WHERE experiment_id = :e AND destination IS NOT NULL "
        "GROUP BY destination, project_id ORDER BY 3 DESC"), {"e": experiment_id})]
    closed = total - sum(r[2] for r in rows)
    complete = bool(total) and closed == total and sum(exports.values()) == total and (
        exports.get("PENDING", 0) + exports.get("RETRY", 0) + exports.get("FAILED_TERMINAL", 0) + exports.get("MISMATCH", 0) == 0)
    if exports.get("MISMATCH"):
        overall = "MISMATCH"
    elif complete and exports.get("CONFIRMED", 0) == total:
        overall = "CONFIRMED"
    elif complete and exports.get("CONFIRMED", 0) == 0:
        overall = "SUBMITTED"
    elif delivered:
        overall = "PARTIAL"
    elif exports.get("FAILED_TERMINAL", 0):
        overall = "FAILED"
    elif exports.get("RETRY", 0):
        overall = "RETRYING"
    else:
        overall = "NOT_EXPORTED"
    url = None
    # The link comes from where the data was actually delivered (stored per observation), never from today's configuration.
    if complete and len(destinations) == 1 and destinations[0]["project_id"]:
        url = f"{destinations[0]['destination']}/project/{destinations[0]['project_id']}/traces/{trace_id_for(experiment_id)}"
    return {
        "trace_id": trace_id_for(experiment_id),
        "availability": "available" if total else "missing",
        "local_evidence": {"observations": total, "open": sum(r[2] for r in rows), "by_kind": {r[0]: r[1] for r in rows},
                           "redactions": int(sum(r[3] for r in rows)), "orphan_parents": sum(r[4] for r in rows)},
        "export": {"configured": config is not None, "overall": overall, "by_status": exports, "error_classes": errors,
                   "destinations": destinations,
                   "destination_matches_config": (bool(config) and all(d["destination"] == required(config).destination for d in destinations))
                   if destinations else None,
                   # open spans are evidence that cannot be exported yet, so they count against full delivery
                   "all_delivered": complete, "delivered_partial": bool(delivered) and not complete},
        "langfuse_url": url, "langfuse_url_verified": bool(url) and overall == "CONFIRMED",
        "note": ("local trace evidence only: no Langfuse environment is configured" if config is None else
                 "SUBMITTED means the endpoint answered 2xx, CONFIRMED means a read-back found the span"),
    }
