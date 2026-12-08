from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

import evalops.execution  # noqa: F401  (registers T02 models on the shared metadata)
import evalops.release_models  # noqa: F401  (registers T03 models)
import evalops.research_models  # noqa: F401  (registers T07-T11 models)
import evalops.telemetry_models  # noqa: F401  (registers T04 models)
import evalops.workspace_models  # noqa: F401  (registers T12 models)
from evalops.database import Base, database_url


def migrate() -> None:
    url = database_url()
    if context.is_offline_mode():
        context.configure(url=url, target_metadata=Base.metadata, literal_binds=True)
        with context.begin_transaction():
            context.run_migrations()
        return
    engine = create_engine(url, poolclass=NullPool, hide_parameters=True)
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=Base.metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


migrate()
