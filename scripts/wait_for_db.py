"""Block until PostgreSQL accepts connections. Exit 1 on timeout so a missing service fails the workflow."""
import os
import sys
import time

import psycopg

url = os.environ["EVALOPS_DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://", 1)
deadline = time.time() + int(os.environ.get("WAIT_SECONDS", "60"))
while True:
    try:
        with psycopg.connect(url, connect_timeout=3) as connection:
            version = connection.execute("SHOW server_version").fetchone()[0]
            print(f"PostgreSQL ready: {version}")
            sys.exit(0)
    except psycopg.OperationalError as error:
        if time.time() > deadline:
            print(f"PostgreSQL not ready: {type(error).__name__}")
            sys.exit(1)
        time.sleep(2)
