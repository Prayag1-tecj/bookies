"""Password hashing (Argon2id) and login tokens (HS256 JWTs, same claims as simplejwt)."""
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import uuid4

import jwt
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

from app.core.config import get_settings

ALGORITHM = "HS256"
TokenType = Literal["access", "refresh"]
LIFETIMES: dict[TokenType, timedelta] = {
    "access": timedelta(minutes=60),
    "refresh": timedelta(days=7),
}

# OWASP's minimum for Argon2id: 19 MB per hash. The library default uses 64 MB, and a few
# logins at the same time would then fill a free server's 512 MB.
password_hasher = PasswordHash([Argon2Hasher(memory_cost=19456, time_cost=2, parallelism=1)])

# Checked when the username does not exist, so both failures take equally long and
# response times do not reveal who has an account.
UNKNOWN_USER_HASH = password_hasher.hash(uuid4().hex)


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    matches = password_hasher.verify(password, password_hash or UNKNOWN_USER_HASH)
    return matches and password_hash is not None


class TokenError(Exception):
    """The message is safe to show to the client."""


def create_token(user_id: int, token_type: TokenType) -> str:
    now = datetime.now(UTC)
    claims = {
        "token_type": token_type,
        "exp": now + LIFETIMES[token_type],
        "iat": now,
        "jti": uuid4().hex,
        "user_id": str(user_id),
    }
    return jwt.encode(claims, get_settings().secret_key, algorithm=ALGORITHM)


def read_token(token: str, expected_type: TokenType) -> int:
    """Return the user id, or raise TokenError."""
    try:
        claims = jwt.decode(
            token,
            get_settings().secret_key,
            algorithms=[ALGORITHM],
            options={"require": ["exp", "token_type", "user_id"]},
        )
        user_id = int(claims["user_id"])
    except jwt.ExpiredSignatureError:
        raise TokenError("Token is expired") from None
    except (jwt.InvalidTokenError, TypeError, ValueError):
        raise TokenError("Token is invalid") from None
    if claims["token_type"] != expected_type:
        raise TokenError("Token has wrong type")
    return user_id
