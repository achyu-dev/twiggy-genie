"""Tells Alembic which database to migrate and which tables the code expects."""

from alembic import context
from sqlalchemy import create_engine

import app.models  # noqa: F401  (registers the tables on Base)
from app.config import Settings
from app.database import Base

# Tests pass the URL of their own database here
url = context.config.attributes.get("database_url") or Settings().database_url

if context.is_offline_mode():
    context.configure(url=url, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()
