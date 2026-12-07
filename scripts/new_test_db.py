"""Create a fresh, empty evalops_test_* database on the server named by EVALOPS_DATABASE_URL and print its URL.

    export EVALOPS_TEST_DATABASE_URL=$(.venv/bin/python scripts/new_test_db.py)
"""
import os
import re
import sys
from uuid import uuid4

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

url = os.environ.get("EVALOPS_DATABASE_URL")
if not url:
    sys.exit("Set EVALOPS_DATABASE_URL (see .env.example)")
base = make_url(url)
name = f"evalops_test_{uuid4().hex[:12]}"
assert re.fullmatch(r"evalops_test_[a-f0-9]+", name)
engine = create_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")
with engine.connect() as connection:
    connection.execute(text(f'CREATE DATABASE "{name}"'))
engine.dispose()
print(base.set(database=name).render_as_string(hide_password=False))
