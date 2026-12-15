"""Pydantic building blocks for text fields, shared by the slices' schemas."""
from pydantic import AfterValidator, StringConstraints


def no_null_characters(value: str) -> str:
    if "\x00" in value:  # Postgres cannot store them
        raise ValueError("Null characters are not allowed.")
    return value


def text(min_length: int | None = None, max_length: int | None = None) -> StringConstraints:
    """Trims surrounding spaces, passwords included, as Django REST Framework does.

    Put it first: after a validator, Pydantic words its length errors differently.
    (A BeforeValidator still runs before it, wherever it is listed.)
    """
    return StringConstraints(strip_whitespace=True, min_length=min_length, max_length=max_length)


NoNulls = AfterValidator(no_null_characters)
