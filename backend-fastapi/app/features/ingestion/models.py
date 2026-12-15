from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

EMBEDDING_DIMENSIONS = 384  # all-MiniLM-L6-v2


class Document(Base):
    """A book's extracted text. One per book, so the book's id is also its primary key."""

    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(
            "extraction_status IN ('PENDING', 'PROCESSING', 'COMPLETED', 'FAILED')",
            name="extraction_status",
        ),
    )

    book_id: Mapped[int] = mapped_column(
        ForeignKey("books.id", ondelete="CASCADE"), primary_key=True, autoincrement=False
    )
    markdown: Mapped[str] = mapped_column(Text, server_default="")
    word_count: Mapped[int] = mapped_column(server_default="0")
    extraction_status: Mapped[str] = mapped_column(String(20), server_default="PENDING")
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Chunk(Base):
    """A piece of a book with its vector, so a search reads one table and needs no joins."""

    __tablename__ = "chunks"
    # This constraint's index also serves "all chunks of a book".
    __table_args__ = (UniqueConstraint("book_id", "chunk_index"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("documents.book_id", ondelete="CASCADE"))
    chunk_index: Mapped[int]
    content: Mapped[str] = mapped_column(Text)
    heading: Mapped[str | None] = mapped_column(Text)  # with its parents: "Part One > Chapter 3"
    page: Mapped[int | None]  # where the chunk starts; only PDFs have pages
    word_count: Mapped[int]
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIMENSIONS))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
