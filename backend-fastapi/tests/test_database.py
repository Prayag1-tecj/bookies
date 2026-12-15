"""The schema: migrations match the models, and the database enforces the rules."""
import pytest
from alembic import command
from sqlalchemy import delete, func, inspect, select
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.core.db import Base, engine
from app.features.auth.models import User
from app.features.books.models import Book
from app.features.chat.models import ChatMessage, ChatSession
from app.features.ingestion.models import EMBEDDING_DIMENSIONS, Chunk, Document


def vector(*leading):
    return list(leading) + [0.0] * (EMBEDDING_DIMENSIONS - len(leading))


def add(db, row):
    db.add(row)
    db.flush()
    return row


@pytest.fixture
def user(db):
    return add(db, User(username="reader", password_hash="x"))


@pytest.fixture
def book(db, user):
    book = add(
        db,
        Book(user_id=user.id, title="T", file_path="books/t.pdf", file_type="PDF", file_size_mb=1),
    )
    add(db, Document(book_id=book.id))
    return book


def chunk(book, index, embedding):
    return Chunk(
        book_id=book.id, chunk_index=index, content=f"c{index}", word_count=1, embedding=embedding
    )


def count(db, model):
    return db.scalar(select(func.count()).select_from(model))


def test_migrations_match_models(migrated_database, alembic_config):
    command.check(alembic_config)  # raises if a model changed without a migration


def test_migrations_can_be_undone_and_redone(migrated_database, alembic_config):
    command.downgrade(alembic_config, "base")
    assert inspect(engine).get_table_names() == ["alembic_version"]
    command.upgrade(alembic_config, "head")
    assert set(inspect(engine).get_table_names()) == {"alembic_version", *Base.metadata.tables}


def test_new_user_defaults(db, user):
    db.refresh(user)
    assert (user.plan, user.books_uploaded, user.questions_today) == ("FREE", 0, 0)
    assert user.storage_used_mb == 0
    assert user.last_reset_date is None
    assert user.created_at.tzinfo is not None


def test_username_is_unique(db, user):
    with pytest.raises(IntegrityError):
        add(db, User(username="reader", password_hash="y"))


def test_unknown_status_is_rejected(db, book):
    book.status = "LOST"
    with pytest.raises(IntegrityError):
        db.flush()


def test_chunk_index_is_unique_within_a_book(db, book):
    add(db, chunk(book, 0, vector(1)))
    with pytest.raises(IntegrityError):
        add(db, chunk(book, 0, vector(1)))


def test_wrong_vector_size_is_rejected(db, book):
    with pytest.raises(DBAPIError):
        add(db, chunk(book, 0, [1.0, 2.0]))


def test_nearest_chunk_comes_first(db, book):
    db.add_all([chunk(book, 0, vector(0, 1)), chunk(book, 1, vector(1, 0.1))])
    db.flush()
    order = Chunk.embedding.cosine_distance(vector(1))
    nearest = db.scalars(select(Chunk.chunk_index).where(Chunk.book_id == book.id).order_by(order))
    assert list(nearest) == [1, 0]


def test_deleting_a_user_deletes_everything_they_own(db, user, book):
    add(db, chunk(book, 0, vector(1)))
    session = add(db, ChatSession(user_id=user.id, book_id=book.id, title="New Chat"))
    add(db, ChatMessage(session_id=session.id, role="USER", content="Hi"))

    db.execute(delete(User).where(User.id == user.id))

    for model in (Book, Document, Chunk, ChatSession, ChatMessage):
        assert count(db, model) == 0
