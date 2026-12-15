"""Account logic, without any HTTP. The router turns these results into responses."""
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.limits import MAX_BOOKS_PER_USER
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


def claim_book_slot(db: Session, user_id: int, size_mb: float) -> bool:
    """Count one more book, unless the user is at the limit. The caller commits.

    The check and the increment are one statement, so parallel uploads cannot pass the limit.
    """
    result = db.execute(
        update(User)
        .where(User.id == user_id, User.books_uploaded < MAX_BOOKS_PER_USER)
        .values(
            books_uploaded=User.books_uploaded + 1,
            storage_used_mb=User.storage_used_mb + size_mb,
        )
    )
    return result.rowcount == 1


def release_book_slot(db: Session, user_id: int, size_mb: float) -> None:
    """Undo claim_book_slot. The caller commits."""
    db.execute(
        update(User)
        .where(User.id == user_id)
        .values(
            books_uploaded=func.greatest(User.books_uploaded - 1, 0),
            storage_used_mb=func.greatest(User.storage_used_mb - size_mb, 0),
        )
    )


def count_question(db: Session, user_id: int) -> None:
    """Count one answered question. The caller commits."""
    db.execute(
        update(User).where(User.id == user_id).values(questions_today=User.questions_today + 1)
    )
