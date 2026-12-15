import os

import pytest

# Remembered before the placeholder below is set: database tests need a real one.
HAS_DATABASE = "DATABASE_URL" in os.environ

# Lets the app import without a database. Nothing listens on port 1. Being a real
# environment variable, it also beats backend-fastapi/.env, so tests never use that.
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@127.0.0.1:1/test")


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)


@pytest.fixture
def needs_database():
    if not HAS_DATABASE:
        pytest.skip("no DATABASE_URL; run through evaluation/with_env.py")
