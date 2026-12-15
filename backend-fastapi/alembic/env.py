"""Runs the migrations with the app's own engine and models."""
from logging.config import fileConfig

from alembic import context

from app import models  # noqa: F401  (registers every table on Base)
from app.core.db import Base, engine

if context.config.config_file_name:
    fileConfig(context.config.config_file_name, disable_existing_loggers=False)

if context.is_offline_mode():
    raise SystemExit("Offline mode (--sql) is not set up; run against a database.")

with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
