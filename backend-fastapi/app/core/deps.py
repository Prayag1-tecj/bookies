"""Shared FastAPI dependencies."""
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.db import SessionLocal


def get_db() -> Iterator[Session]:
    """One session per request, always closed. Endpoints commit explicitly."""
    with SessionLocal() as session:
        yield session


DbSession = Annotated[Session, Depends(get_db)]
