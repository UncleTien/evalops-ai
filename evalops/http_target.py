"""Versioned HTTP target with operator authorization and bounded, pinned egress."""

import asyncio
import ipaddress
import json
import os
import re
import socket
import ssl
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore
from typing import (
    Annotated,
    Literal,
    cast,
)
from urllib.parse import SplitResult, urlsplit

import httpx
from pydantic import Field, field_validator

from evalops.database import required
from evalops.datasets import Case, Contract, Key, parse_json
from evalops.targets import TargetRequest, TargetResponse, Usage
from evalops.telemetry import live_secrets

MAX_REQUEST_BYTES = 64 * 1024
MAX_RESPONSE_BYTES = 128 * 1024
VALIDATION_TIMEOUT_SECONDS = 3

_APPROVED_ENDPOINTS = "EVALOPS_HTTP_TARGET_APPROVED_ENDPOINTS"
_ALLOW_LOOPBACK = "EVALOPS_HTTP_TARGET_ALLOW_LOOPBACK"
_CREDENTIAL_ENV_PREFIX = "EVALOPS_HTTP_TARGET_TOKEN_"
_CREDENTIAL_ENDPOINT_ENV_PREFIX = "EVALOPS_HTTP_TARGET_TOKEN_ENDPOINTS_"
_FIXTURE_HOSTS = {"127.0.0.1", "::1"}
_DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")

# libc DNS lookups may outlive an attempt. Limit both running work and admission
# so a slow resolver cannot accumulate queued DNS operations after cancellation.
_DNS_WORKERS = 4
_DNS_POOL = ThreadPoolExecutor(max_workers=_DNS_WORKERS, thread_name_prefix="evalops-http-dns")
_DNS_SLOTS = BoundedSemaphore(_DNS_WORKERS)

_MappingField = Annotated[str, Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")]
_CredentialAlias = Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]{0,63}$")]
_StatusClass = Literal["2xx", "3xx", "4xx", "5xx", "other"]


class HttpTargetError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class _DispatchFenceError(Exception):
    """Carry caller errors through transport-specific exception mapping."""


def _parse_endpoint(endpoint: str) -> SplitResult:
    if re.fullmatch(r"https?://[a-z0-9.\-:\[\]]+/[A-Za-z0-9._~/-]*", endpoint) is None:
        raise ValueError("Endpoint requires a canonical scheme, authority and path")
    url = urlsplit(endpoint)
    hostname = url.hostname
    if not hostname or "//" in url.path or {".", ".."}.intersection(url.path.split("/")):
        raise ValueError("Endpoint contains an ambiguous authority or path")
    port = url.port
    authority_host = f"[{hostname}]" if ":" in hostname else hostname
    authority = authority_host if port is None else f"{authority_host}:{port}"
    if url.netloc != authority or port == 0:
        raise ValueError("Endpoint requires a canonical authority")
    if url.scheme == "http":
        if hostname not in _FIXTURE_HOSTS or port is None:
            raise ValueError("HTTP requires an explicit-port loopback fixture")
    else:
        labels = hostname.split(".")
        if (
            len(hostname) > 253 or len(labels) < 2 or not all(_DNS_LABEL.fullmatch(label) for label in labels)
            or not re.search(r"[a-z]", labels[-1]) or labels[-1].startswith("0x")
        ):
            raise ValueError("HTTPS requires a DNS hostname")
    return url


class HttpTargetSpec(Contract):
    adapter: Literal["external-http"] = "external-http"
    adapter_version: Literal["1"] = "1"
    target_id: Key
    revision: Key
    endpoint: str = Field(max_length=2048)
    request_field: _MappingField = "input"
    output_field: _MappingField = "output"
    credential_alias: _CredentialAlias | None = None
    idempotency_header: bool = False
    budget_mode: Literal["evaluation-only", "fixture-accounted"] = "evaluation-only"

    @field_validator("endpoint")
    @classmethod
    def check_endpoint(cls, value: str) -> str:
        _parse_endpoint(value)
        return value

    @field_validator("output_field")
    @classmethod
    def check_output_field(cls, value: str) -> str:
        if value == "usage":
            raise ValueError("The output mapping cannot use the reserved usage field")
        return value

    @field_validator("credential_alias")
    @classmethod
    def check_credential_alias(cls, value: str | None) -> str | None:
        if value is not None and value.startswith("ENDPOINTS_"):
            raise ValueError("The credential alias uses a reserved prefix")
        return value


def _configured_endpoints(name: str) -> set[str]:
    return {item.strip() for item in os.getenv(name, "").split(",")}


def _authorized(spec: HttpTargetSpec) -> tuple[SplitResult, str | None]:
    url = _parse_endpoint(spec.endpoint)
    if (
        spec.endpoint not in _configured_endpoints(_APPROVED_ENDPOINTS)
        or (url.scheme == "http" and os.getenv(_ALLOW_LOOPBACK) != "1")
        or (url.scheme != "http" and spec.budget_mode == "fixture-accounted")
    ):
        raise HttpTargetError("http_destination_denied")
    if spec.credential_alias is None:
        return url, None
    if spec.endpoint not in _configured_endpoints(f"{_CREDENTIAL_ENDPOINT_ENV_PREFIX}{spec.credential_alias}"):
        raise HttpTargetError("http_credential_unavailable")
    token = os.getenv(f"{_CREDENTIAL_ENV_PREFIX}{spec.credential_alias}", "")
    if not 8 <= len(token) <= 4096 or re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", token) is None:
        raise HttpTargetError("http_credential_unavailable")
    return url, token


def authorize_target(spec: HttpTargetSpec) -> None:
    """Check operator approval and credential availability without DNS or dispatch."""
    _authorized(spec)


async def _resolve(url: SplitResult) -> str:
    if url.scheme == "http":
        return required(url.hostname)
    if not _DNS_SLOTS.acquire(blocking=False):
        raise HttpTargetError("http_dns_failed")
    lookup = _DNS_POOL.submit(socket.getaddrinfo, url.hostname, url.port or 443, type=socket.SOCK_STREAM)
    lookup.add_done_callback(lambda _: _DNS_SLOTS.release())
    try:
        answers = await asyncio.wrap_future(lookup)
        addresses = [ipaddress.ip_address(address[0]) for _, _, _, _, address in answers]
    except (OSError, ValueError):
        raise HttpTargetError("http_dns_failed") from None
    if not addresses:
        raise HttpTargetError("http_dns_failed")
    if any(
        not (address.is_global and not address.is_multicast and not address.is_reserved)
        or (isinstance(address, ipaddress.IPv6Address) and (address.ipv4_mapped is not None or address.scope_id is not None))
        for address in addresses
    ) or any(len(address) == 4 and address[3] for _, _, _, _, address in answers):
        raise HttpTargetError("http_destination_denied")
    return addresses[0].compressed


async def _validate(spec: HttpTargetSpec) -> None:
    url, _ = _authorized(spec)
    async with asyncio.timeout(VALIDATION_TIMEOUT_SECONDS):
        await _resolve(url)
    authorize_target(spec)


def validate_target(spec: HttpTargetSpec) -> None:
    """Check the worker's destination boundary without opening a connection."""
    try:
        asyncio.run(_validate(spec))
    except TimeoutError:
        raise HttpTargetError("timeout") from None


def _contains_secret(value: object, secrets: list[str]) -> bool:
    """Scan decoded strings and mapping keys, so JSON escaping cannot hide a runtime secret."""
    if isinstance(value, str):
        return any(secret in value for secret in secrets)
    if isinstance(value, dict):
        return any(_contains_secret(key, secrets) or _contains_secret(item, secrets) for key, item in value.items())
    if isinstance(value, list):
        return any(_contains_secret(item, secrets) for item in value)
    return False


def _request_body(spec: HttpTargetSpec, request: TargetRequest) -> bytes:
    if _contains_secret(request.prompt, live_secrets()):
        raise HttpTargetError("http_request_contract")
    try:
        body = json.dumps({spec.request_field: request.prompt}, ensure_ascii=False).encode("utf-8")
    except UnicodeError:
        raise HttpTargetError("http_request_contract") from None
    if len(body) > MAX_REQUEST_BYTES:
        raise HttpTargetError("http_request_too_large")
    return body


def _status_class(code: int) -> _StatusClass:
    classes: dict[int, _StatusClass] = {2: "2xx", 3: "3xx", 4: "4xx", 5: "5xx"}
    return classes.get(code // 100, "other")


async def _read_body(response: httpx.Response) -> bytearray:
    if response.headers.get("Content-Encoding", "identity").lower() != "identity":
        raise HttpTargetError("http_response_encoding")
    content_types = response.headers.get_list("Content-Type")
    if len(content_types) != 1 or content_types[0].split(";", 1)[0].strip().lower() != "application/json":
        raise HttpTargetError("http_response_contract")
    if response.is_stream_consumed:
        # HTTPX MockTransport may supply an already-buffered response.
        if len(response.content) > MAX_RESPONSE_BYTES:
            raise HttpTargetError("http_response_too_large")
        return bytearray(response.content)
    body = bytearray()
    async for chunk in response.aiter_raw():
        if len(body) + len(chunk) > MAX_RESPONSE_BYTES:
            raise HttpTargetError("http_response_too_large")
        body.extend(chunk)
    return body


def _normalize(
    spec: HttpTargetSpec, body: bytearray, credential: str | None, task_type: str,
) -> tuple[str, Usage | None]:
    try:
        document = parse_json(body.decode("utf-8"))
        if not isinstance(document, dict):
            raise ValueError
        output = document.get(spec.output_field)
        secrets = live_secrets() + ([credential] if credential is not None else [])
        if _contains_secret(output, secrets):
            raise ValueError
        if isinstance(output, dict) and task_type == "extraction":
            output = json.dumps(output, ensure_ascii=False, separators=(",", ":"))
        if not isinstance(output, str):
            raise ValueError
        usage = None
        if "usage" in document:
            reported = document["usage"]
            if not isinstance(reported, dict):
                raise ValueError
            usage = Usage(
                input_tokens=cast(int, reported.get("input_tokens")),  # Usage is strict and rejects anything else
                output_tokens=cast(int, reported.get("output_tokens")),
                provenance="simulated" if spec.budget_mode == "fixture-accounted" else "reported",
            )
        return output, usage
    except ValueError:
        raise HttpTargetError("http_response_contract") from None


def _transport_error(exc: httpx.RequestError) -> str:
    cause = exc.__cause__
    while cause is not None:
        if isinstance(cause, ssl.SSLError):
            return "http_tls_error"
        cause = cause.__cause__
    return "http_transport_error"


class HttpTarget:
    def __init__(self, spec: HttpTargetSpec, *, before_post: Callable[[], None] | None = None):
        self.spec = spec
        self._before_post = before_post

    def send(self, request: TargetRequest, case: Case) -> TargetResponse:
        try:
            return asyncio.run(self._send(request, case, time.monotonic()))
        except _DispatchFenceError as exc:
            raise cast(BaseException, exc.__cause__) from None

    async def _send(self, request: TargetRequest, case: Case, started: float) -> TargetResponse:
        deadline = started + request.attempt_timeout_ms / 1000
        status = None
        code = None
        output = None
        usage = None
        outcome: Literal["OK", "ERROR", "TIMEOUT"] = "OK"
        dispatch_started = False
        try:
            async with asyncio.timeout(deadline - time.monotonic()):
                url, _ = _authorized(self.spec)
                body = _request_body(self.spec, request)
                address = await _resolve(url)
                headers = {"Host": url.netloc, "Content-Type": "application/json",
                           "Accept": "application/json", "Accept-Encoding": "identity"}
                if self.spec.idempotency_header:
                    headers["Idempotency-Key"] = request.attempt_id
                endpoint = httpx.URL(self.spec.endpoint).copy_with(host=address)
                extensions = {"sni_hostname": url.hostname} if url.scheme == "https" else {}
                async with httpx.AsyncClient(
                    trust_env=False, follow_redirects=False, timeout=request.attempt_timeout_ms / 1000,
                ) as client:
                    if time.monotonic() >= deadline:
                        raise TimeoutError
                    if self._before_post is not None:
                        try:
                            self._before_post()
                        except (TimeoutError, HttpTargetError, httpx.RequestError) as exc:
                            raise _DispatchFenceError from exc
                    _, token = _authorized(self.spec)
                    if token is not None:
                        headers["Authorization"] = f"Bearer {token}"
                    if time.monotonic() >= deadline:
                        raise TimeoutError
                    dispatch_started = True
                    async with client.stream(
                        "POST", endpoint, headers=headers, content=body, extensions=extensions,
                    ) as response:
                        status = _status_class(response.status_code)
                        if status != "2xx":
                            raise HttpTargetError("http_redirect" if status == "3xx" else "http_status_error")
                        output, usage = _normalize(
                            self.spec, await _read_body(response), token, case.task_type)
                    if time.monotonic() >= deadline:
                        raise TimeoutError
        except (TimeoutError, httpx.TimeoutException):
            outcome, code = "TIMEOUT", "timeout"
        except HttpTargetError as exc:
            outcome, code = "ERROR", exc.code
        except httpx.RequestError as exc:
            outcome, code = "ERROR", _transport_error(exc)
        return TargetResponse(
            outcome=outcome, error_class=code, output=output if outcome == "OK" else None,
            usage=usage if outcome == "OK" else None, latency_ms=int((time.monotonic() - started) * 1000),
            simulated=False, http_status_class=status, dispatch_started=dispatch_started,
        )

    def lookup_receipt(self, attempt_id: str) -> TargetResponse | None:
        return None
