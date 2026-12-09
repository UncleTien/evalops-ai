"""Shared PostgreSQL fixtures for T02 tests. Every module gets a fresh, empty evalops_test_* database."""

import os
import re
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


def pytest_configure(config: pytest.Config) -> None:
    """Isolate the regression process before collection, including any child CLI calls."""
    patch = pytest.MonkeyPatch()
    config.add_cleanup(patch.undo)
    for name in tuple(os.environ):
        if name.startswith(("EVALOPS_LANGFUSE_", "EVALOPS_TELEMETRY_", "EVALOPS_HTTP_TARGET_", "EVALOPS_LLM_", "EVALOPS_REVIEWER_", "EVALOPS_ADDITIONAL_REVIEWERS", "EVALOPS_REQUIRE_")) or name.upper() in {
            "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY",
        }:
            patch.delenv(name)

    def check_destination(request: httpx.Request) -> None:
        if request.url.host not in {"127.0.0.1", "::1"}:
            raise RuntimeError("non-loopback HTTP is disabled in the regression suite")

    synchronous = httpx.HTTPTransport.handle_request
    asynchronous = httpx.AsyncHTTPTransport.handle_async_request

    def send(transport: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
        check_destination(request)
        return synchronous(transport, request)

    async def send_async(transport: httpx.AsyncHTTPTransport, request: httpx.Request) -> httpx.Response:
        check_destination(request)
        return await asynchronous(transport, request)

    patch.setattr(httpx.HTTPTransport, "handle_request", send)
    patch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", send_async)


def _admin_url() -> str:
    url = os.getenv("EVALOPS_TEST_ADMIN_URL") or os.getenv("EVALOPS_DATABASE_URL")
    if not url:
        pytest.fail("Set EVALOPS_DATABASE_URL (or EVALOPS_TEST_ADMIN_URL) to a server where test databases may be created")
    return make_url(url).set(database="postgres").render_as_string(hide_password=False)


@pytest.fixture(scope="module")
def fresh_database_url():
    name = f"evalops_test_t02_{uuid4().hex[:12]}"
    assert re.fullmatch(r"evalops_test_[a-z0-9_]+", name)
    admin = create_engine(_admin_url(), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    url = make_url(_admin_url()).set(database=name).render_as_string(hide_password=False)
    try:
        yield url
    finally:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture(scope="module")
def env(fresh_database_url):
    from tests.t02_helpers import Env
    environment = Env(fresh_database_url)
    try:
        yield environment
    finally:
        environment.close()
