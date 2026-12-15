"""Book logic, without any HTTP. The router turns these results into responses."""
import logging
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import ColumnElement, delete, select, update
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.core.limits import MAX_BOOKS_PER_USER, MAX_FILE_SIZE_MB
from app.features.auth.models import User
from app.features.auth.service import claim_book_slot, release_book_slot
from app.features.books.models import Book
from app.features.ingestion import pipeline

logger = logging.getLogger(__name__)


class UploadRefused(Exception):
    """The message is safe to show to the client."""


LIMIT_REACHED = "Book upload limit reached"
UNREADABLE = "We could not process this book. Please try another file."
CRASHED = "Something went wrong while processing this book. Please try again."
INTERRUPTED = "The server restarted while processing this book. Please upload it again."


def create_book(
    db: Session, user: User, has_file: bool, filename: str, size: int, title: str
) -> Book:
    """Check the upload and save the book as PROCESSING. process_book does the rest."""
    if user.books_uploaded >= MAX_BOOKS_PER_USER:
        raise UploadRefused(LIMIT_REACHED)
    if not has_file:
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
        stage="QUEUED",
    )
    # Checked again: another upload may have taken the last slot since the check above.
    if not claim_book_slot(db, user_id, book.file_size_mb):
        raise UploadRefused(LIMIT_REACHED)
    db.add(book)
    db.commit()

    return book


def process_book(book_id: int, file_type: str, file: BinaryIO) -> None:
    """Make the book READY, or FAILED with a reason. Runs outside any request.

    Only the extracted text is kept, not the file. A failed book keeps its slot until the user
    deletes it, so they can see what went wrong.
    """
    with SessionLocal() as db:
        try:
            pipeline.ingest(db, book_id, file_type, file)
        except pipeline.BookDeleted:
            db.rollback()
        except Exception as error:
            db.rollback()
            if isinstance(error, pipeline.UnreadableFile):
                message = UNREADABLE
            else:
                logger.exception("Processing book %s failed", book_id)
                message = CRASHED
            fail_books(db, Book.id == book_id, message)


def fail_interrupted_books(db: Session) -> None:
    """Run at startup. A restart loses the queue and its files, so these books cannot go on."""
    fail_books(db, Book.status == "PROCESSING", INTERRUPTED)


def fail_books(db: Session, which: ColumnElement[bool], message: str) -> None:
    db.execute(update(Book).where(which).values(status="FAILED", stage=None, error=message))
    db.commit()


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
