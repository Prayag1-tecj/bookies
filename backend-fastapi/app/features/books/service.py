"""Book logic, without any HTTP. The router turns these results into responses."""
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.limits import MAX_BOOKS_PER_USER, MAX_FILE_SIZE_MB
from app.features.auth.models import User
from app.features.auth.service import claim_book_slot, release_book_slot
from app.features.books.models import Book
from app.features.ingestion import pipeline


class UploadRefused(Exception):
    """The message is safe to show to the client."""


LIMIT_REACHED = "Book upload limit reached"


def add_book(
    db: Session, user: User, file: BinaryIO | None, filename: str, size: int, title: str
) -> Book:
    """Only the extracted text is kept. The file itself is gone when the request ends."""
    if user.books_uploaded >= MAX_BOOKS_PER_USER:
        raise UploadRefused(LIMIT_REACHED)
    if file is None:
        raise UploadRefused("No file uploaded")
    size_mb = size / (1024 * 1024)
    if size_mb > MAX_FILE_SIZE_MB:
        raise UploadRefused(f"File exceeds {MAX_FILE_SIZE_MB} MB limit")
    file_type = filename.split(".")[-1].upper()
    if not pipeline.is_supported(file_type):
        raise UploadRefused("Unsupported file type")

    user_id = user.id
    book = Book(
        user_id=user_id,
        title=title or Path(filename).stem.replace("\x00", "")[:255],
        file_type=file_type,
        file_size_mb=round(size_mb, 2),
        status="PROCESSING",
    )
    # Checked again: another upload may have taken the last slot since the check above.
    if not claim_book_slot(db, user_id, book.file_size_mb):
        raise UploadRefused(LIMIT_REACHED)
    db.add(book)
    db.commit()

    book_id = book.id
    try:
        pipeline.ingest(db, book, file)
    except Exception as error:
        db.rollback()
        delete_book(db, user_id, book_id)
        if isinstance(error, pipeline.UnreadableFile):
            message = "We could not process this book. Please try another file."
            raise UploadRefused(message) from error
        raise
    return book


def list_books(db: Session, user_id: int) -> list[Book]:
    newest_first = (Book.created_at.desc(), Book.id.desc())
    return list(db.scalars(select(Book).where(Book.user_id == user_id).order_by(*newest_first)))


def get_book(db: Session, user_id: int, book_id: int) -> Book | None:
    return db.scalar(select(Book).where(Book.id == book_id, Book.user_id == user_id))


def delete_book(db: Session, user_id: int, book_id: int) -> bool:
    """Delete the book, and its text and chunks by cascade. False if not found.

    A single DELETE ... RETURNING, so a double click frees only one slot.
    """
    size_mb = db.scalar(
        delete(Book)
        .where(Book.id == book_id, Book.user_id == user_id)
        .returning(Book.file_size_mb)
    )
    if size_mb is None:
        return False
    release_book_slot(db, user_id, size_mb)
    db.commit()
    return True
