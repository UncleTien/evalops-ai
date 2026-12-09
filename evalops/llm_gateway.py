"""Provider-aware LLM gateway. One adapter (OpenRouter chat completions) on top of the T05 egress layer.

Documented provider behavior is encoded as strictly as the contract allows. Everything else is an assumption and is
recorded as such in docs/research/openrouter_evaluation.md. No automatic retry, no provider fallback, no streaming.
"""

import asyncio
import json
import os
import re
import time
from collections.abc import Callable
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from typing import (
    Annotated,
    Literal,
    cast,
)
from urllib.parse import SplitResult

import httpx
from pydantic import Field, field_validator

from evalops.datasets import Case, Contract, Key, parse_json
from evalops.http_target import (
    MAX_REQUEST_BYTES,
    HttpTargetError,
    _contains_secret,
    _DispatchFenceError,
    _parse_endpoint,
    _read_body,
    _resolve,
    _status_class,
    _transport_error,
)
from evalops.targets import TargetRequest, TargetResponse, Usage
from evalops.telemetry import live_secrets

OPENROUTER_ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
MESSAGE_OVERHEAD_TOKENS = 16  # per message framing allowance in the conservative input bound
_APPROVED_ENDPOINTS = "EVALOPS_LLM_APPROVED_ENDPOINTS"
_APPROVED_MODELS = "EVALOPS_LLM_APPROVED_MODELS"
_ALLOW_LOOPBACK = "EVALOPS_LLM_ALLOW_LOOPBACK"
_KEY_PREFIX = "EVALOPS_LLM_API_KEY_"
_MODEL = r"^[a-z0-9][a-z0-9._-]{0,40}/[A-Za-z0-9][A-Za-z0-9._:-]{0,80}$"
_SAFE_META = re.compile(r"^[A-Za-z0-9_.:/@+=-]{1,100}$")
# Typed for diagnosis only. The provider documents no billing rule for these statuses and says an upstream provider
# may still charge prompt processing, so their cost stays unknown and the reservation is held until reconciled.
TYPED_STATUS = {400: "llm_invalid_request", 401: "llm_auth_failed", 402: "llm_insufficient_credits",
                403: "llm_forbidden", 404: "llm_invalid_request", 429: "llm_rate_limited"}
FINISH_ERRORS = {"length": "llm_output_truncated", "content_filter": "llm_content_filtered",
                 "error": "llm_provider_error", "tool_calls": "llm_unexpected_tool_call"}

_Decimal6 = Annotated[str, Field(pattern=r"^\d{1,6}(\.\d{1,6})?$")]


class Pricing(Contract):
    """Operator-supplied price snapshot. The adapter never looks prices up, so a price change cannot alter a run."""

    version: Key
    source: Annotated[str, Field(pattern=r"^https://[a-z0-9.\-]+/[A-Za-z0-9._~/\-?=&%]{0,200}$")]
    verified_on: Annotated[str, Field(pattern=r"^20\d\d-\d\d-\d\d$")]
    input_usd_per_million_tokens: _Decimal6
    output_usd_per_million_tokens: _Decimal6

    def micro_per_mtok(self) -> tuple[int, int]:
        return (int(Decimal(self.input_usd_per_million_tokens) * 1_000_000),
                int(Decimal(self.output_usd_per_million_tokens) * 1_000_000))


class LlmTargetSpec(Contract):
    adapter: Literal["llm-gateway"] = "llm-gateway"
    adapter_version: Literal["1"] = "1"
    provider: Literal["openrouter"] = "openrouter"
    model: Annotated[str, Field(pattern=_MODEL)]
    endpoint: str = Field(default=OPENROUTER_ENDPOINT, max_length=2048)
    credential_alias: Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]{0,63}$")]
    temperature: Annotated[float, Field(ge=0, le=2)] | None = None
    seed: Annotated[int, Field(ge=0, le=2**31 - 1)] | None = None
    response_format: Literal["text", "json_object"] = "text"
    zdr: bool = False
    pricing: Pricing

    @field_validator("endpoint")
    @classmethod
    def check_endpoint(cls, value: str) -> str:
        _parse_endpoint(value)
        return value


def routing(spec: LlmTargetSpec) -> dict:
    """Fixed, conservative provider routing. Fallback is off so the requested model is the model that runs."""
    # max_price makes the pinned price snapshot a provider-side limit: an endpoint priced above it is not used.
    chosen = {"allow_fallbacks": False, "require_parameters": True, "data_collection": "deny",
              "max_price": {"prompt": float(Decimal(spec.pricing.input_usd_per_million_tokens)),
                            "completion": float(Decimal(spec.pricing.output_usd_per_million_tokens))}}
    if spec.zdr:
        chosen["zdr"] = True
    return chosen


def _listed(name: str) -> set[str]:
    return {item.strip() for item in os.getenv(name, "").split(",")}


def _authorize(spec: LlmTargetSpec) -> tuple[SplitResult, str]:
    url = _parse_endpoint(spec.endpoint)
    if (
        spec.endpoint not in _listed(_APPROVED_ENDPOINTS)
        or (url.scheme == "http" and os.getenv(_ALLOW_LOOPBACK) != "1")
    ):
        raise HttpTargetError("llm_destination_denied")
    if spec.model not in _listed(_APPROVED_MODELS):
        raise HttpTargetError("llm_model_not_approved")
    key = os.getenv(f"{_KEY_PREFIX}{spec.credential_alias}", "")
    if not 8 <= len(key) <= 4096 or re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", key) is None:
        raise HttpTargetError("llm_credential_unavailable")
    return url, key


def authorize_llm(spec: LlmTargetSpec) -> None:
    _authorize(spec)


def validate_llm(spec: LlmTargetSpec) -> None:
    async def run() -> None:
        url, _ = _authorize(spec)
        async with asyncio.timeout(3):
            await _resolve(url)
        authorize_llm(spec)
    try:
        asyncio.run(run())
    except TimeoutError:
        raise HttpTargetError("timeout") from None


def input_upper_bound(system: str | None, prompt: str) -> int:
    """Conservative token bound. Assumes at least one byte per token, which holds for byte-level BPE vocabularies."""
    messages = [prompt] + ([system] if system else [])
    return sum(len(text.encode("utf-8")) + MESSAGE_OVERHEAD_TOKENS for text in messages) + MESSAGE_OVERHEAD_TOKENS


def build_body(spec: LlmTargetSpec, request: TargetRequest) -> bytes:
    secrets = live_secrets()
    if _contains_secret(request.prompt, secrets) or _contains_secret(request.system_prompt, secrets):
        raise HttpTargetError("llm_request_contract")
    if input_upper_bound(request.system_prompt, request.prompt) > request.max_input_tokens:
        raise HttpTargetError("llm_input_too_large")
    messages = ([{"role": "system", "content": request.system_prompt}] if request.system_prompt else [])
    messages.append({"role": "user", "content": request.prompt})
    body: dict = {"model": spec.model, "messages": messages, "max_tokens": request.max_output_tokens,
                  "stream": False, "provider": routing(spec)}
    if spec.temperature is not None:
        body["temperature"] = spec.temperature
    if spec.seed is not None:
        body["seed"] = spec.seed
    if spec.response_format == "json_object":
        body["response_format"] = {"type": "json_object"}
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    if len(data) > MAX_REQUEST_BYTES:
        raise HttpTargetError("llm_request_too_large")
    return data


def _count(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0 or value > 10_000_000:
        raise ValueError
    return value


def _reported_cost_micro(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError
    try:
        cost = Decimal(str(value))
    except InvalidOperation:
        raise ValueError from None
    if not cost.is_finite() or cost < 0 or cost > 1000:
        raise ValueError
    return int((cost * 1_000_000).to_integral_value(rounding=ROUND_CEILING))


def _safe(value: object) -> str | None:
    if not isinstance(value, str) or _SAFE_META.fullmatch(value) is None or _contains_secret(value, live_secrets()):
        return None
    return value


def parse_completion(spec: LlmTargetSpec, body: bytes, credential: str) -> tuple[str | None, Usage | None, dict, str | None]:
    """Returns (output, usage, meta, error_class). Raises ValueError for a malformed document."""
    document = parse_json(body.decode("utf-8"))
    if not isinstance(document, dict):
        raise ValueError
    serving = _safe(document.get("provider"))
    meta: dict = {"requested_model": spec.model, "returned_model": _safe(document.get("model")),
                  "generation_id": _safe(document.get("id")),
                  # Only what the response states. Never inferred from the catalog or the requested model.
                  "serving_provider": serving, "provider_identity": "reported" if serving else "unavailable"}
    if "error" in document:  # the provider documents errors inside a 200 body
        meta["finish_reason"] = None
        return None, None, meta, "llm_provider_error"
    choices = document.get("choices")
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        raise ValueError
    choice = choices[0]
    finish = choice.get("finish_reason")
    if not isinstance(finish, str) or finish not in {"stop", "length", "content_filter", "error", "tool_calls"}:
        raise ValueError
    meta["finish_reason"] = finish
    meta["native_finish_reason"] = _safe(choice.get("native_finish_reason"))
    message = choice.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    usage = None
    reported = document.get("usage")
    if reported is not None:
        if not isinstance(reported, dict):
            raise ValueError
        usage = Usage(input_tokens=_count(reported.get("prompt_tokens")), output_tokens=_count(reported.get("completion_tokens")),
                      provenance="reported")
        cost = _reported_cost_micro(reported.get("cost"))
        if cost is not None:
            meta["reported_cost_micro"] = cost
    secrets = live_secrets() + [credential]
    if content is not None and (not isinstance(content, str) or _contains_secret(content, secrets)):
        raise ValueError
    if finish in FINISH_ERRORS:
        return None, usage, meta, FINISH_ERRORS[finish]
    if not content or not content.strip():
        return None, usage, meta, "llm_empty_output"
    return content, usage, meta, None


class LlmTarget:
    def __init__(self, spec: LlmTargetSpec, *, before_post: Callable[[], None] | None = None):
        self.spec = spec
        self._before_post = before_post

    def send(self, request: TargetRequest, case: Case) -> TargetResponse:
        try:
            return asyncio.run(self._send(request, time.monotonic()))
        except _DispatchFenceError as exc:
            raise cast(BaseException, exc.__cause__) from None

    def lookup_receipt(self, attempt_id: str) -> TargetResponse | None:
        return None

    async def _send(self, request: TargetRequest, started: float) -> TargetResponse:
        deadline = started + request.attempt_timeout_ms / 1000
        status = code = output = usage = None
        meta: dict = {"requested_model": self.spec.model, "requested_routing": routing(self.spec)}
        outcome: Literal["OK", "ERROR", "TIMEOUT"] = "OK"
        dispatch_started = False
        try:
            async with asyncio.timeout(deadline - time.monotonic()):
                url, _ = _authorize(self.spec)
                body = build_body(self.spec, request)
                address = await _resolve(url)
                headers = {"Host": url.netloc, "Content-Type": "application/json", "Accept": "application/json",
                           "Accept-Encoding": "identity"}
                endpoint = httpx.URL(self.spec.endpoint).copy_with(host=address)
                extensions = {"sni_hostname": url.hostname} if url.scheme == "https" else {}
                async with httpx.AsyncClient(trust_env=False, follow_redirects=False,
                                             timeout=request.attempt_timeout_ms / 1000) as client:
                    if time.monotonic() >= deadline:
                        raise TimeoutError
                    if self._before_post is not None:
                        try:
                            self._before_post()
                        except (TimeoutError, HttpTargetError, httpx.RequestError) as exc:
                            raise _DispatchFenceError from exc
                    _, key = _authorize(self.spec)
                    headers["Authorization"] = f"Bearer {key}"
                    if time.monotonic() >= deadline:
                        raise TimeoutError
                    dispatch_started = True
                    async with client.stream("POST", endpoint, headers=headers, content=body,
                                             extensions=extensions) as response:
                        status = _status_class(response.status_code)
                        if response.status_code in TYPED_STATUS:
                            raise HttpTargetError(TYPED_STATUS[response.status_code])
                        if status == "3xx":
                            raise HttpTargetError("llm_redirect")
                        if status != "2xx":
                            raise HttpTargetError("llm_provider_error" if response.status_code != 408 else "llm_provider_timeout")
                        try:
                            output, usage, parsed, error = parse_completion(self.spec, bytes(await _read_body(response)), key)
                        except ValueError:
                            raise HttpTargetError("llm_response_contract") from None
                        meta |= parsed
                        if error is not None:
                            outcome, code = "ERROR", error
                    if time.monotonic() >= deadline:
                        raise TimeoutError
        except (TimeoutError, httpx.TimeoutException):
            outcome, code, output, usage = "TIMEOUT", "timeout", None, None
        except HttpTargetError as exc:
            outcome, code, output, usage = "ERROR", exc.code.replace("http_", "llm_", 1), None, None
        except httpx.RequestError as exc:
            outcome, code, output, usage = "ERROR", _transport_error(exc).replace("http_", "llm_", 1), None, None
        return TargetResponse(
            outcome=outcome, error_class=code, output=output if outcome == "OK" else None, usage=usage,
            latency_ms=int((time.monotonic() - started) * 1000), simulated=False, http_status_class=status,
            dispatch_started=dispatch_started, meta=meta,
        )


def resolve_cost(meta: dict | None, usage: Usage | None, table) -> tuple[int, str, dict] | None:
    """Actual spend in micro-USD and its provenance, or None when it cannot be known.

    The provider-reported cost is preferred. Otherwise cost is computed from reported usage and the price snapshot.
    The comparison between the two is kept as evidence and never silently reconciled.
    """
    from evalops import budget
    if usage is None:
        return None
    computed = budget.cost_micro(table, usage.input_tokens, usage.output_tokens)
    reported = meta.get("reported_cost_micro") if meta else None
    detail = {"computed_micro": computed, "reported_micro": reported}
    if reported is not None:
        detail["difference_micro"] = reported - computed
        return reported, "REPORTED", detail
    return computed, "COMPUTED", detail
