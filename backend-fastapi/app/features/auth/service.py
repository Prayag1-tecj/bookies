"""Account logic, without any HTTP. The router turns these results into responses."""
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.features.auth.models import User


class UsernameTaken(Exception):
    pass


def register(db: Session, username: str, email: str, password: str) -> None:
    """The plan and usage counters start from the column defaults."""
    db.add(User(username=username, email=email, password_hash=hash_password(password)))
    try:
        db.commit()
    except IntegrityError:
        # The unique constraint decides, not a SELECT first: two requests at the same
        # moment could both pass a SELECT.
        db.rollback()
        raise UsernameTaken from None


def authenticate(db: Session, username: str, password: str) -> User | None:
    user = db.scalar(select(User).where(User.username == username))
    return user if verify_password(password, user.password_hash if user else None) else None
