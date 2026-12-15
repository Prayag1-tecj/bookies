import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.core.deps import CurrentUser, DbSession
from app.core.errors import ApiError
from app.core.limits import MAX_QUESTIONS_PER_DAY
from app.features.auth.models import User
from app.features.chat import llm, service
from app.features.chat.models import ChatMessage, ChatSession
from app.features.chat.schemas import (
    AskRequest,
    AskResponse,
    CreateSessionRequest,
    DeleteResponse,
    MessageResponse,
    SessionCreated,
    SessionResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/chat", tags=["chat"])


def session_not_found() -> ApiError:
    return ApiError(404, {"error": "Chat session not found"})


def limit_reached() -> ApiError:
    return ApiError(403, {"error": "Daily question limit reached"})


def required_int(value: Any, name: str) -> int:
    """Accepts what Python's int() accepts, "12" included, as Django does."""
    if value is None or value == "":
        raise ApiError(400, {"error": f"{name} is required"})
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        raise ApiError(400, {"error": f"{name} must be a valid integer"}) from None


def clean_text(value: Any) -> str:
    """Trimmed, without characters Postgres cannot store. Not a text: an empty string."""
    if not isinstance(value, str):
        return ""
    return value.encode("utf-8", "ignore").decode().replace("\x00", "").strip()


@router.post("/sessions/create/", response_model=SessionCreated)
def create_session(body: CreateSessionRequest, user: CurrentUser, db: DbSession) -> ChatSession:
    book_id = required_int(body.book_id, "book_id")
    session = service.create_session(db, user.id, book_id, clean_text(body.title))
    if session is None:
        raise ApiError(404, {"error": "Book not found"})
    return session


@router.get("/sessions/", response_model=list[SessionResponse])
def list_sessions(user: CurrentUser, db: DbSession) -> list[ChatSession]:
    return service.list_sessions(db, user.id)


@router.delete("/sessions/{session_id:int}/")
def delete_session(session_id: int, user: CurrentUser, db: DbSession) -> DeleteResponse:
    try:
        service.delete_session(db, user.id, session_id)
    except service.SessionNotFound:
        raise session_not_found() from None
    return DeleteResponse()


@router.get("/history/{session_id:int}/", response_model=list[MessageResponse])
def history(session_id: int, user: CurrentUser, db: DbSession) -> list[ChatMessage]:
    try:
        return service.get_messages(db, user.id, session_id)
    except service.SessionNotFound:
        raise session_not_found() from None


def read_question(body: AskRequest, user: User) -> tuple[int, str]:
    """The session id and the question."""
    if user.questions_used_today >= MAX_QUESTIONS_PER_DAY:
        raise limit_reached()
    session_id = required_int(body.session_id, "session_id")
    question = clean_text(body.question)
    if not question:
        raise ApiError(400, {"error": "question is required"})
    return session_id, question


@contextmanager
def expected_problems() -> Iterator[None]:
    """Turns what can go wrong with a question into an error the reader understands."""
    try:
        yield
    except service.SessionNotFound:
        raise session_not_found() from None
    except service.BookNotReady:
        raise ApiError(409, {"error": "This book is not ready to chat yet."}) from None
    except service.LimitReached:  # another question took the last one since read_question
        raise limit_reached() from None
    except llm.AnswerRefused as error:
        raise ApiError(422, {"error": str(error)}) from None
    except llm.AnswerFailed as error:
        raise ApiError(503, {"error": str(error)}) from None


# Plain def: waiting for Gemini takes seconds, so it must run in the thread pool.
@router.post("/ask/")
def ask(body: AskRequest, user: CurrentUser, db: DbSession) -> AskResponse:
    session_id, question = read_question(body, user)
    with expected_problems():
        return AskResponse(answer=service.ask(db, user.id, session_id, question))


@router.post("/ask/stream/", response_class=StreamingResponse)
def ask_stream(body: AskRequest, user: CurrentUser, db: DbSession) -> StreamingResponse:
    """The answer as Server-Sent Events: {"text": "..."} for each piece, then {"done": true}.

    If Gemini breaks off, {"restart": true} says that the text so far is replaced by what follows.

    Problems before Gemini starts are normal error responses. Later ones are an
    {"error": "..."} event, because the 200 is already sent; the text so far is then not saved.
    """
    session_id, question = read_question(body, user)
    with expected_problems():
        pieces = service.ask_stream(db, user.id, session_id, question)
    return StreamingResponse(
        answer_events(pieces),
        media_type="text/event-stream",
        # Proxies must pass each piece on at once instead of collecting them.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def answer_events(pieces: Iterator[str | llm.StartOver]) -> Iterator[str]:
    try:
        with expected_problems():
            for piece in pieces:
                yield event({"restart": True} if piece is llm.START_OVER else {"text": piece})
        yield event({"done": True})
    except ApiError as error:
        yield event(error.body)
    except Exception:
        logger.exception("Streaming an answer failed")
        yield event({"error": "Something went wrong. Please try again."})


def event(data: dict) -> str:
    return f"data: {json.dumps(data)}\n\n"
