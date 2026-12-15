"""Question → the passages of one book that are closest in meaning."""
from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.features.ingestion.embedder import embed
from app.features.ingestion.models import Chunk

TOP_K = 5


class Passage(NamedTuple):
    chunk_index: int
    content: str
    similarity: float  # cosine: 1 means the same direction, 0 unrelated


def search(db: Session, book_id: int, question: str, top_k: int = TOP_K) -> list[Passage]:
    """The best passages first. The caller checks that the user may read this book."""
    question_vector = embed([question])[0]
    # There is no vector index on purpose. The book_id index narrows the search to one book
    # (about 150 chunks), so comparing them all is exact and takes about 2 ms. An HNSW index
    # searches every user's books first and filters later, which loses results (bug-fixes/013).
    distance = Chunk.embedding.cosine_distance(question_vector)
    rows = db.execute(
        select(Chunk.chunk_index, Chunk.content, 1 - distance)
        .where(Chunk.book_id == book_id)
        .order_by(distance)
        .limit(top_k)
    )
    return [Passage(*row) for row in rows]
