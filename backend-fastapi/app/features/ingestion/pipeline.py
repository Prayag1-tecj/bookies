"""The slice's public entry point: file → Markdown → chunks → vectors → database."""
from typing import BinaryIO

from sqlalchemy import func, insert
from sqlalchemy.orm import Session

from app.features.books.models import Book
from app.features.ingestion import extractors  # noqa: F401  (registers every format)
from app.features.ingestion.chunker import split_into_chunks, split_into_words
from app.features.ingestion.embedder import embed
from app.features.ingestion.extractors.registry import EXTRACTORS
from app.features.ingestion.models import Chunk, Document


class UnreadableFile(Exception):
    """The file is damaged, protected, or has no text (a scanned PDF, for example)."""


def is_supported(file_type: str) -> bool:
    return file_type in EXTRACTORS


def extract_markdown(file: BinaryIO, file_type: str) -> str:
    try:
        markdown = EXTRACTORS[file_type](file)
    except Exception as error:  # each library raises its own errors for a bad file
        raise UnreadableFile from error
    return markdown.replace("\x00", "")  # Postgres cannot store null characters


def ingest(db: Session, book: Book, file: BinaryIO) -> None:
    """Make a saved book searchable and mark it READY."""
    book_id, file_type = book.id, book.file_type
    db.commit()  # returns the database connection to the pool during the slow part

    markdown = extract_markdown(file, file_type)
    chunks = split_into_chunks(markdown)
    if not chunks:
        raise UnreadableFile
    vectors = embed([chunk.text for chunk in chunks])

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
    book.status = "READY"
    db.commit()
