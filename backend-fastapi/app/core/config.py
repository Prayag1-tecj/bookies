"""Settings, read from environment variables or backend-fastapi/.env.

The variable names match the Django app's, so the same hosting config works.
"""
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        extra="ignore",
        hide_input_in_errors=True,  # a bad value must not print a password in the logs
    )

    database_url: str
    db_ssl_require: bool = True

    # Signs the login tokens. Changing it logs everyone out.
    secret_key: str = Field(min_length=32)

    # Without it the app runs, but questions get a 503.
    gemini_api_key: str | None = None

    media_dir: Path = BASE_DIR / "media"  # uploaded files
    # The embedding model (87 MB) is downloaded here on first use.
    embedding_cache_dir: Path = BASE_DIR / "embedding-model"

    # NoDecode: the value is "a,b,c", not the JSON list pydantic-settings expects.
    cors_allowed_origins: Annotated[list[str], NoDecode] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    @field_validator("cors_allowed_origins", mode="before")
    @classmethod
    def split_commas(cls, value):
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("database_url")
    @classmethod
    def use_sqlalchemy_scheme(cls, value: str) -> str:
        """Hosts hand out postgres:// URLs, which SQLAlchemy does not accept."""
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+psycopg2://" + value.removeprefix(prefix)
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
