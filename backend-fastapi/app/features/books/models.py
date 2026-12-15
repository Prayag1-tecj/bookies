from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Book(Base):
    __tablename__ = "books"
    __table_args__ = (
        CheckConstraint("status IN ('UPLOADED', 'PROCESSING', 'READY', 'FAILED')", name="status"),
        CheckConstraint("stage IN ('QUEUED', 'CONVERTING', 'EMBEDDING')", name="stage"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(255))
    # No CHECK here: the extractor registry decides which types are allowed.
    file_type: Mapped[str] = mapped_column(String(10))
    file_size_mb: Mapped[float]
    status: Mapped[str] = mapped_column(String(20), server_default="UPLOADED")
    stage: Mapped[str | None] = mapped_column(String(20))  # only while PROCESSING
    error: Mapped[str | None] = mapped_column(Text)  # only when FAILED; shown to the user

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
