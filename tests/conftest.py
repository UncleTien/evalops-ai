"""Shared PostgreSQL fixtures for T02 tests. Every module gets a fresh, empty evalops_test_* database."""

import os
import re
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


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
