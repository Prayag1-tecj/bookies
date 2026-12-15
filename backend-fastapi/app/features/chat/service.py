"""Chat logic, without any HTTP. The router turns these results into responses."""
from sqlalchemy import case, delete, select, update
from sqlalchemy.orm import Session

from app.features.auth.service import claim_question, release_question
from app.features.books.models import Book
from app.features.books.service import get_book
from app.features.chat import llm
from app.features.chat.models import ChatMessage, ChatSession
from app.features.ingestion.chunker import with_heading
from app.features.retrieval import service as retrieval

DEFAULT_TITLE = "New Chat"  # replaced by the first question


class SessionNotFound(Exception):
    pass


class LimitReached(Exception):
    pass


class BookNotReady(Exception):
    pass


def create_session(db: Session, user_id: int, book_id: int, title: str) -> ChatSession | None:
    """None if the user has no such book."""
    if get_book(db, user_id, book_id) is None:
        return None
    session = ChatSession(user_id=user_id, book_id=book_id, title=title[:255] or DEFAULT_TITLE)
    db.add(session)
    db.commit()
    return session


def list_sessions(db: Session, user_id: int) -> list[ChatSession]:
    newest_first = (ChatSession.created_at.desc(), ChatSession.id.desc())
    return list(
        db.scalars(
            select(ChatSession).where(ChatSession.user_id == user_id).order_by(*newest_first)
        )
    )


def get_session(db: Session, user_id: int, session_id: int) -> ChatSession:
    session = db.scalar(
        select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user_id)
    )
    if session is None:
        raise SessionNotFound
    return session


def delete_session(db: Session, user_id: int, session_id: int) -> None:
    """Deletes the messages too, by cascade."""
    result = db.execute(
        delete(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user_id)
    )
    if result.rowcount == 0:
        raise SessionNotFound
    db.commit()


def get_messages(db: Session, user_id: int, session_id: int) -> list[ChatMessage]:
    session = get_session(db, user_id, session_id)
    return list(
        db.scalars(
            select(ChatMessage)
            .where(ChatMessage.session_id == session.id)
            .order_by(ChatMessage.id)
        )
    )


def ask(db: Session, user_id: int, session_id: int, question: str) -> str:
    """Only an answered question is saved and counted.

    It is counted before Gemini starts, so that parallel questions cannot pass the limit,
    and given back if no answer comes out of it.
    """
    session = get_session(db, user_id, session_id)
    if db.scalar(select(Book.status).where(Book.id == session.book_id)) != "READY":
        raise BookNotReady
    passages = retrieval.search(db, session.book_id, question)
    day = claim_question(db, user_id)
    if day is None:
        raise LimitReached
    db.commit()  # returns the database connection to the pool while Gemini writes

    try:
        context = "\n\n".join(with_heading(p.heading, p.content) for p in passages)
        answer = llm.generate_answer(question, context)
        save_exchange(db, session_id, question, answer)
    except Exception:
        db.rollback()
        release_question(db, user_id, day)
        db.commit()
        raise
    return answer


def save_exchange(db: Session, session_id: int, question: str, answer: str) -> None:
    # The UPDATE also locks the row, so the session cannot disappear before the messages are in.
    title = case((ChatSession.title == DEFAULT_TITLE, question[:100]), else_=ChatSession.title)
    result = db.execute(update(ChatSession).where(ChatSession.id == session_id).values(title=title))
    if result.rowcount == 0:  # deleted while Gemini was writing
        raise SessionNotFound
    db.add_all(
        [
            ChatMessage(session_id=session_id, role="USER", content=question),
            ChatMessage(session_id=session_id, role="AI", content=answer),
        ]
    )
    db.commit()
