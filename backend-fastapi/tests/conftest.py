import os

import pytest
from sqlalchemy import create_engine, make_url, text

from app.core.config import Settings

os.environ["SECRET_KEY"] = "test-only-" + "x" * 32
# Without a key, a test that forgets to fake Gemini fails instead of using up the free quota.
os.environ["GEMINI_API_KEY"] = ""
os.environ.pop("GOOGLE_API_KEY", None)  # the SDK would fall back to it

# Tests never touch the database in DATABASE_URL. They get an empty one next to it,
# "<name>_test", created for each run. Without a DATABASE_URL, database tests skip.
DEV_URL = make_url(Settings(_env_file=None).database_url) if "DATABASE_URL" in os.environ else None
TEST_DB = f"{DEV_URL.database}_test" if DEV_URL else None

# Set before the app is imported. A real environment variable beats backend-fastapi/.env.
# The placeholder lets the app import without a database: nothing listens on port 1.
os.environ["DATABASE_URL"] = (
    DEV_URL.set(database=TEST_DB).render_as_string(hide_password=False)
    if DEV_URL
    else "postgresql://test:test@127.0.0.1:1/test"
)


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)


@pytest.fixture
def api(client, db):
    """The client, with requests using the test's own session, so they are undone too."""
    from app.core.deps import get_db
    from app.main import app

    app.dependency_overrides[get_db] = lambda: db
    yield client
    app.dependency_overrides.clear()


@pytest.fixture(scope="session")
def alembic_config():
    from alembic.config import Config

    from app.core.config import BASE_DIR

    return Config(BASE_DIR / "alembic.ini")


@pytest.fixture(scope="session")
def migrated_database(alembic_config):
    """A fresh test database, built by the real migrations."""
    if DEV_URL is None:
        pytest.skip("no DATABASE_URL; run through evaluation/with_env.py")

    from alembic import command

    from app.core.db import engine

    admin = create_engine(DEV_URL, isolation_level="AUTOCOMMIT")
    drop = text(f'DROP DATABASE IF EXISTS "{TEST_DB}" WITH (FORCE)')
    with admin.connect() as connection:
        connection.execute(drop)
        connection.execute(text(f'CREATE DATABASE "{TEST_DB}"'))
    command.upgrade(alembic_config, "head")
    yield
    engine.dispose()
    with admin.connect() as connection:
        connection.execute(drop)
    admin.dispose()


@pytest.fixture
def db(migrated_database):
    """A session whose changes are undone after the test, even if the code commits."""
    from sqlalchemy.orm import Session

    from app.core.db import engine

    with engine.connect() as connection:
        transaction = connection.begin()
        with Session(connection, join_transaction_mode="create_savepoint") as session:
            yield session
        transaction.rollback()
