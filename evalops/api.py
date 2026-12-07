"""Private T01 registry and pure scoring endpoints."""

import hmac
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import Field, ValidationError, model_validator
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, defer, sessionmaker
from starlette.requests import ClientDisconnect

from evalops.database import Dataset, DatasetVersion, Settings, add_version, verify_integrity
from evalops.datasets import (
    SCORING_SPEC_VERSION, SUITE, Case, Contract, DatasetImport, Issue, Key,
    parse_json, prepare_import,
)
from evalops.evaluation import Evidence, Metric, aggregate, evaluate

MAX_REQUEST_BYTES = 6_000_000
PageLimit = Annotated[int, Query(ge=1, le=100)]


class ApiError(Exception):
    def __init__(self, status: int, code: str, issues: list[Issue] | None = None):
        self.status = status
        self.code = code
        self.issues = issues or []


class FreezeRequest(Contract):
    expected_checksum: str = Field(pattern=r"^[0-9a-f]{64}$")


class EvaluationRequest(Contract):
    dataset_version_id: UUID = Field(strict=False)
    metrics: list[Metric] = Field(min_length=1, max_length=4)
    evidence: dict[Key, Evidence] = Field(default_factory=dict, max_length=500)

    @model_validator(mode="after")
    def ensure_unique_metrics(self) -> "EvaluationRequest":
        if len(set(self.metrics)) != len(self.metrics):
            raise ValueError("Metrics must be unique")
        return self


def authorize(request: Request, authorization: Annotated[str | None, Header()] = None) -> None:
    scheme, _, value = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(value.encode(), request.app.state.operator_token):
        raise ApiError(401, "operator_token_required")


class BoundedJsonRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()
        if "POST" not in self.methods:
            return handler

        async def bounded(request: Request) -> Response:
            authorize(request, request.headers.get("authorization"))
            if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
                raise ApiError(415, "expected_json")
            body = bytearray()
            try:
                async for chunk in request.stream():
                    if len(body) + len(chunk) > MAX_REQUEST_BYTES:
                        raise ApiError(413, "request_too_large")
                    body.extend(chunk)
                parse_json(body.decode("utf-8"))
            except (ValueError, ClientDisconnect):
                raise ApiError(422, "invalid_json") from None

            async def receive():
                return {"type": "http.request", "body": bytes(body), "more_body": False}

            return await handler(Request(request.scope, receive))

        return bounded


def db_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session


Db = Annotated[Session, Depends(db_session)]
router = APIRouter(prefix="/v1", dependencies=[Depends(authorize)], route_class=BoundedJsonRoute)


def _revision(session: Session, version_id: UUID, *, lock: bool = False) -> DatasetVersion:
    statement = select(DatasetVersion).where(DatasetVersion.id == version_id)
    if lock:
        statement = statement.with_for_update()
    row = session.scalar(statement)
    if row is None:
        raise ApiError(404, "version_not_found")
    if not verify_integrity(row):
        raise ApiError(409, "integrity_mismatch")
    return row


def _version_output(row: DatasetVersion, *, include_manifest: bool = False) -> dict:
    data = {
        "id": row.id, "dataset_key": row.dataset_key, "version": row.version,
        "checksum": row.checksum, "state": row.state, "created_at": row.created_at.astimezone(UTC),
        "frozen_at": row.frozen_at.astimezone(UTC) if row.frozen_at else None,
    }
    if include_manifest:
        data.update(manifest=row.manifest, integrity_verified=verify_integrity(row))
    return data


@router.post("/datasets/imports", responses={201: {"description": "Draft created"}})
def import_dataset(body: DatasetImport, response: Response, session: Db) -> dict:
    prepared = prepare_import(body)
    if prepared.errors:
        raise ApiError(422, "dataset_invalid", prepared.errors)
    result = {
        "valid": True, "checksum": prepared.checksum, "warnings": prepared.warnings,
        "case_count": len(prepared.manifest["cases"]), "suite": SUITE,
    }
    if body.mode == "commit":
        with session.begin():
            row = add_version(session, body.dataset_key, prepared)
            result["version"] = _version_output(row, include_manifest=True)
        response.status_code = 201
        response.headers["Location"] = f"/v1/dataset-versions/{result['version']['id']}"
    return result


@router.get("/datasets")
def list_datasets(session: Db, limit: PageLimit = 50, offset: Annotated[int, Query(ge=0)] = 0) -> dict:
    statement = (
        select(Dataset.key, Dataset.created_at, func.max(DatasetVersion.version).label("latest_version"))
        .join(DatasetVersion).group_by(Dataset.key, Dataset.created_at)
        .order_by(Dataset.key).limit(limit).offset(offset)
    )
    return {"datasets": [
        {"dataset_key": key, "created_at": created.astimezone(UTC), "latest_version": version}
        for key, created, version in session.execute(statement)
    ], "limit": limit, "offset": offset}


@router.get("/datasets/{dataset_key}")
def get_dataset(dataset_key: Key, session: Db, limit: PageLimit = 50, offset: Annotated[int, Query(ge=0)] = 0) -> dict:
    dataset = session.get(Dataset, dataset_key)
    if dataset is None:
        raise ApiError(404, "dataset_not_found")
    statement = (select(DatasetVersion).options(defer(DatasetVersion.manifest)).where(DatasetVersion.dataset_key == dataset_key)
                 .order_by(DatasetVersion.version).limit(limit).offset(offset))
    return {"dataset_key": dataset.key, "created_at": dataset.created_at.astimezone(UTC),
            "versions": [_version_output(row) for row in session.scalars(statement)],
            "limit": limit, "offset": offset}


@router.get("/dataset-versions/{version_id}")
def get_version(version_id: UUID, session: Db) -> dict:
    return _version_output(_revision(session, version_id), include_manifest=True)


@router.post("/dataset-versions/{version_id}/freeze")
def freeze_version(version_id: UUID, body: FreezeRequest, session: Db) -> dict:
    with session.begin():
        row = _revision(session, version_id, lock=True)
        if not hmac.compare_digest(row.checksum, body.expected_checksum):
            raise ApiError(409, "checksum_conflict")
        if row.state == "DRAFT":
            row.state, row.frozen_at = "FROZEN", datetime.now(UTC)
            session.flush()
        return _version_output(row, include_manifest=True)


@router.post("/evaluations/deterministic")
def evaluate_dataset(body: EvaluationRequest, session: Db) -> dict:
    row = _revision(session, body.dataset_version_id)
    if row.state != "FROZEN":
        raise ApiError(409, "freeze_required")
    if row.manifest.get("scoring_spec_version") != SCORING_SPEC_VERSION:
        raise ApiError(409, "unsupported_scoring_spec")
    try:
        cases = [Case.model_validate({k: v for k, v in item.items() if k != "content_digest"})
                 for item in row.manifest["cases"]]
    except (AttributeError, TypeError, ValidationError):
        raise ApiError(409, "invalid_stored_manifest") from None
    if not cases or len({case.id for case in cases}) != len(cases):
        raise ApiError(409, "invalid_stored_manifest")
    if body.evidence.keys() - {case.id for case in cases}:
        raise ApiError(422, "unknown_case_id")
    results = []
    reports = []
    for metric in body.metrics:
        scored = [evaluate(metric, case, body.evidence.get(case.id) or Evidence()) for case in cases]
        results.extend(scored)
        reports.append(aggregate(metric, scored))
    return {
        "suite": SUITE, "evidence_class": "fixture-oracle", "dataset_version_id": row.id,
        "dataset_checksum": row.checksum, "scoring_spec_version": SCORING_SPEC_VERSION,
        "results": results, "aggregates": reports,
    }


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    engine = create_engine(settings.database_url, hide_parameters=True, pool_pre_ping=True)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(title="EvalOps AI · T01", version="0.1.0", lifespan=lifespan)
    app.state.session_factory = sessionmaker(engine)
    app.state.operator_token = settings.operator_token.encode()

    @app.exception_handler(ApiError)
    async def api_error(_: Request, exc: ApiError) -> JSONResponse:
        request_id = str(uuid4())
        headers = {"X-Request-ID": request_id}
        if exc.status == 401:
            headers["WWW-Authenticate"] = "Bearer"
        return JSONResponse(
            {"error": {
                "code": exc.code, "message": HTTPStatus(exc.status).phrase, "request_id": request_id,
                "issues": [item.model_dump(exclude_none=True) for item in exc.issues],
            }},
            status_code=exc.status, headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, _: RequestValidationError) -> JSONResponse:
        return await api_error(request, ApiError(422, "invalid_request"))

    @app.exception_handler(IntegrityError)
    async def integrity_error(request: Request, _: IntegrityError) -> JSONResponse:
        return await api_error(request, ApiError(409, "database_constraint"))

    @app.exception_handler(OperationalError)
    async def database_error(request: Request, _: OperationalError) -> JSONResponse:
        return await api_error(request, ApiError(503, "database_unavailable"))

    app.include_router(router)
    return app
