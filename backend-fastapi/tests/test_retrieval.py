"""Vector search: the right passages, from the right book, without loading more than needed."""
import numpy as np
import pytest
from sqlalchemy import event

from app.core.db import engine
from app.features.auth.models import User
from app.features.books.models import Book
from app.features.ingestion.models import EMBEDDING_DIMENSIONS, Chunk, Document
from app.features.retrieval import service
from app.features.retrieval.service import TOP_K


def unit(vector):
    return vector / np.linalg.norm(vector)


@pytest.fixture
def question(monkeypatch):
    """A fixed question vector, so no test needs the real model."""
    vector = unit(np.random.default_rng(1).normal(size=EMBEDDING_DIMENSIONS))
    monkeypatch.setattr(service, "embed", lambda texts: [vector for _ in texts])
    return vector


@pytest.fixture
def user(db):
    user = User(username="reader", password_hash="x")
    db.add(user)
    db.flush()
    return user


def add_book(db, user, vectors):
    book = Book(user_id=user.id, title="T", file_type="TXT", file_size_mb=1)
    db.add(book)
    db.flush()
    db.add(Document(book_id=book.id, markdown="the whole book"))
    db.flush()
    db.add_all(
        Chunk(book_id=book.id, chunk_index=i, content=f"c{i}", word_count=1, embedding=vector)
        for i, vector in enumerate(vectors)
    )
    db.flush()
    return book


def test_matches_django_ranking(db, user, question):
    """Same passages, order and scores as comparing every vector in Python, as Django did."""
    vectors = np.random.default_rng(2).normal(size=(60, EMBEDDING_DIMENSIONS))
    book = add_book(db, user, vectors)
    scores = [float(unit(vector) @ question) for vector in vectors]
    expected = sorted(range(60), key=lambda i: scores[i], reverse=True)[:TOP_K]

    found = service.search(db, book.id, "Why?")

    assert [passage.chunk_index for passage in found] == expected
    assert [passage.content for passage in found] == [f"c{i}" for i in expected]
    assert [p.similarity for p in found] == pytest.approx([scores[i] for i in expected], abs=1e-5)


def test_other_books_never_crowd_out_results(db, user, question):
    """Closer passages in many other books must not shrink this book's result."""
    book = add_book(db, user, [-question] * (TOP_K + 2))
    for _ in range(3):
        add_book(db, user, [question] * 50)

    found = service.search(db, book.id, "Why?")

    assert len(found) == TOP_K
    assert all(passage.similarity == pytest.approx(-1, abs=1e-5) for passage in found)


def test_top_k_and_short_or_unknown_books(db, user, question):
    book = add_book(db, user, [question] * 3)
    assert len(service.search(db, book.id, "Why?", top_k=2)) == 2
    assert len(service.search(db, book.id, "Why?")) == 3
    assert service.search(db, book.id + 1, "Why?") == []


def test_one_query_that_leaves_the_book_text_alone(db, user, question):
    """Django joined the whole book's text to every chunk: 75 MB per question (bug-fixes/001)."""
    book = add_book(db, user, [question] * (TOP_K + 5))
    book_id = book.id
    statements = []

    def record(connection, cursor, statement, *args):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        service.search(db, book_id, "Why?")
    finally:
        event.remove(engine, "before_cursor_execute", record)

    assert len(statements) == 1
    assert "documents" not in statements[0]
    assert "LIMIT" in statements[0]
