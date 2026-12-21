"""Shared FastAPI dependencies."""
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.core.errors import ApiError
from app.core.security import TokenError, read_token
from app.features.auth.models import User


def get_db() -> Iterator[Session]:
    """One session per request, always closed. Endpoints commit explicitly."""
    with SessionLocal() as session:
        yield session


DbSession = Annotated[Session, Depends(get_db)]

# auto_error=False: a missing header gets our own 401 below. Also adds "Authorize" to /docs.
bearer = HTTPBearer(auto_error=False)


def unauthorized(body: dict) -> ApiError:
    return ApiError(401, body, headers={"WWW-Authenticate": 'Bearer realm="api"'})


def get_current_user(
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    if credentials is None:
        raise unauthorized({"detail": "Authentication credentials were not provided."})
    try:
        user_id = read_token(credentials.credentials, "access")
    except TokenError as error:
        message = {"token_class": "AccessToken", "token_type": "access", "message": str(error)}
        raise unauthorized(
            {
                "detail": "Given token not valid for any token type",
                "code": "token_not_valid",
                "messages": [message],
            }
        ) from None
    user = db.get(User, user_id)
    if user is None:
        raise unauthorized({"detail": "User not found", "code": "user_not_found"})
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
