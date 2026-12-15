"""Request and response bodies. The rules and messages match Django's serializers."""
import re
import unicodedata
from typing import Annotated

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, StringConstraints

USERNAME = re.compile(r"[\w.@+-]+")
EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")  # the same check as the register page


def normalize(value):
    """One spelling per username: "ﬁona" (with a ligature) and "fiona" are the same."""
    return unicodedata.normalize("NFKC", value) if isinstance(value, str) else value


def no_null_characters(value: str) -> str:
    if "\x00" in value:  # Postgres cannot store them
        raise ValueError("Null characters are not allowed.")
    return value


def valid_username(value: str) -> str:
    if not USERNAME.fullmatch(value):
        raise ValueError(
            "Enter a valid username. This value may contain only letters, "
            "numbers, and @/./+/-/_ characters."
        )
    return value


def valid_email(value: str) -> str:
    if value and not EMAIL.fullmatch(value):  # blank is allowed, as in Django
        raise ValueError("Enter a valid email address.")
    return value


def text(min_length: int | None = None, max_length: int | None = None) -> StringConstraints:
    """Trims surrounding spaces, passwords included, as Django REST Framework does.

    Put it first: after a validator, Pydantic words its length errors differently.
    (A BeforeValidator still runs before it, wherever it is listed.)
    """
    return StringConstraints(strip_whitespace=True, min_length=min_length, max_length=max_length)


NoNulls = AfterValidator(no_null_characters)


class RegisterRequest(BaseModel):
    username: Annotated[
        str,
        text(min_length=1, max_length=150),
        AfterValidator(valid_username),  # also rules out null characters
        BeforeValidator(normalize),
    ]
    email: Annotated[str, text(max_length=254), NoNulls, AfterValidator(valid_email)]
    password: Annotated[str, text(min_length=8), NoNulls]


class RegisterResponse(BaseModel):
    message: str = "User registered successfully"


class LoginRequest(BaseModel):
    username: Annotated[str, text(min_length=1), NoNulls, BeforeValidator(normalize)]
    password: Annotated[str, text(min_length=1), NoNulls]


class TokenPair(BaseModel):
    refresh: str
    access: str


class RefreshRequest(BaseModel):
    refresh: Annotated[str, text(min_length=1)]


class AccessToken(BaseModel):
    access: str


class ProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: str
    plan: str
    books_uploaded: int
    questions_today: int
    storage_used_mb: float
