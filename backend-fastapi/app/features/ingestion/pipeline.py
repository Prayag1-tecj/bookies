"""The slice's public entry point: file → Markdown → chunks → vectors → database."""
from typing import BinaryIO

from sqlalchemy import func, insert, update
from sqlalchemy.orm import Session

from app.features.books.models import Book
from app.features.ingestion import extractors  # noqa: F401  (registers every format)
from app.features.ingestion.chunker import split_into_chunks, split_into_words
from app.features.ingestion.embedder import embed
from app.features.ingestion.extractors.registry import EXTRACTORS
from app.features.ingestion.models import Chunk, Document


class UnreadableFile(Exception):
    """The file is damaged, protected, or has no text (a scanned PDF, for example)."""


class BookDeleted(Exception):
    """The user deleted the book while it was being processed."""


def is_supported(file_type: str) -> bool:
    return file_type in EXTRACTORS


def extract_markdown(file: BinaryIO, file_type: str) -> str:
    try:
        markdown = EXTRACTORS[file_type](file)
    except Exception as error:  # each library raises its own errors for a bad file
        raise UnreadableFile from error
    return markdown.replace("\x00", "")  # Postgres cannot store null characters


def update_book(db: Session, book_id: int, **values) -> None:
    if db.execute(update(Book).where(Book.id == book_id).values(**values)).rowcount == 0:
        raise BookDeleted


def start_stage(db: Session, book_id: int, stage: str) -> None:
    """Shown to the waiting user. The commit also returns the database connection to the pool."""
    update_book(db, book_id, stage=stage)
    db.commit()


def ingest(db: Session, book_id: int, file_type: str, file: BinaryIO) -> None:
    """Make a saved book searchable and mark it READY."""
    start_stage(db, book_id, "CONVERTING")
    markdown = extract_markdown(file, file_type)
    chunks = split_into_chunks(markdown)
    if not chunks:
        raise UnreadableFile

    start_stage(db, book_id, "EMBEDDING")
    vectors = embed([chunk.text for chunk in chunks])

    # First, because it locks the row: the book cannot be deleted before its text is in.
    update_book(db, book_id, status="READY", stage=None, error=None)
    document = Document(
        book_id=book_id,
        markdown=markdown,
        word_count=len(split_into_words(markdown)),
        extraction_status="COMPLETED",
        processed_at=func.now(),
    )
    db.add(document)
    db.flush()
    db.execute(
        insert(Chunk),
        [
            {
                "book_id": book_id,
                "chunk_index": index,
                "content": chunk.content,
                "heading": chunk.heading,
                "page": chunk.page,
                "word_count": len(chunk.content.split()),
                "embedding": vector,
            }
            for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
        ],
    )
    db.commit()
