import pytest
from pydantic import ValidationError
from sqlalchemy import text

from app.core.config import Settings


def make_settings(**values):
    return Settings(_env_file=None, **values)


@pytest.mark.parametrize("scheme", ["postgres", "postgresql"])
def test_database_url_gets_the_driver(scheme):
    settings = make_settings(database_url=f"{scheme}://u:p@host/db")
    assert settings.database_url == "postgresql+psycopg2://u:p@host/db"


def test_cors_origins_are_comma_separated(monkeypatch):
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "https://a.example, https://b.example,")
    assert make_settings().cors_allowed_origins == ["https://a.example", "https://b.example"]


def test_ssl_is_on_by_default(monkeypatch):
    monkeypatch.delenv("DB_SSL_REQUIRE", raising=False)
    assert make_settings().db_ssl_require is True


def test_missing_database_url_fails_at_startup(monkeypatch):
    monkeypatch.delenv("DATABASE_URL")
    with pytest.raises(ValidationError):
        make_settings()


def test_session_reaches_postgres_with_pgvector(migrated_database):
    from app.core.deps import get_db

    session = next(get_db())
    version = session.scalar(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'"))
    session.close()
    assert version
