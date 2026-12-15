"""Book logic, without any HTTP. The router turns these results into responses."""
import shutil
from pathlib import Path
from typing import BinaryIO
from uuid import uuid4

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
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
        file_path=f"books/{uuid4().hex}.{file_type.lower()}",  # never the user's file name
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
        save_file(book.file_path, file)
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
    """Delete the book, its text and chunks (by cascade) and its file. False if not found.

    A single DELETE ... RETURNING, so a double click frees only one slot.
    """
    deleted = db.execute(
        delete(Book)
        .where(Book.id == book_id, Book.user_id == user_id)
        .returning(Book.file_path, Book.file_size_mb)
    ).first()
    if deleted is None:
        return False
    release_book_slot(db, user_id, deleted.file_size_mb)
    db.commit()
    stored_file(deleted.file_path).unlink(missing_ok=True)
    return True


def stored_file(file_path: str) -> Path:
    return get_settings().media_dir / file_path


def save_file(file_path: str, file: BinaryIO) -> None:
    path = stored_file(file_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as target:
        shutil.copyfileobj(file, target)
    file.seek(0)
