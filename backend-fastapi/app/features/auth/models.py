from datetime import UTC, date, datetime

from sqlalchemy import CheckConstraint, DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


def utc_today() -> date:
    """The day the question limit counts in. It starts at midnight UTC for everyone."""
    return datetime.now(UTC).date()


class User(Base):
    """An account, with its plan and usage counters (limits: app/core/limits.py)."""

    __tablename__ = "users"
    __table_args__ = (CheckConstraint("plan IN ('FREE', 'PREMIUM')", name="plan"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(150), unique=True)
    email: Mapped[str] = mapped_column(String(254), server_default="")  # not unique, as in Django
    password_hash: Mapped[str] = mapped_column(String(255))

    plan: Mapped[str] = mapped_column(String(20), server_default="FREE")
    books_uploaded: Mapped[int] = mapped_column(server_default="0")
    # Counts last_reset_date's questions. Read it through questions_used_today.
    questions_today: Mapped[int] = mapped_column(server_default="0")
    storage_used_mb: Mapped[float] = mapped_column(server_default="0")
    last_reset_date: Mapped[date | None]

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    @property
    def questions_used_today(self) -> int:
        return self.questions_today if self.last_reset_date == utc_today() else 0
