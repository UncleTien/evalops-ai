"""Create a local .env with freshly generated secrets. Refuses to overwrite."""
import secrets
import sys
from pathlib import Path

target = Path(__file__).resolve().parent.parent / ".env"
if target.exists():
    sys.exit(".env already exists; not overwriting")
pw = secrets.token_urlsafe(24)
tok = secrets.token_urlsafe(40)
target.write_text(
    f"EVALOPS_POSTGRES_USER=evalops\n"
    f"EVALOPS_POSTGRES_PASSWORD={pw}\n"
    f"EVALOPS_POSTGRES_PORT=55433\n"
    f"EVALOPS_DATABASE_URL=postgresql+psycopg://evalops:{pw}@127.0.0.1:55433/evalops_dev\n"
    f"EVALOPS_OPERATOR_TOKEN={tok}\n"
    f"EVALOPS_REVIEWER_TOKEN={secrets.token_urlsafe(40)}\n"
)
target.chmod(0o600)
print("wrote .env (mode 600)")
