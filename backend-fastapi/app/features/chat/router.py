from typing import Any

from fastapi import APIRouter

from app.core.deps import CurrentUser, DbSession
from app.core.errors import ApiError
from app.core.limits import MAX_QUESTIONS_PER_DAY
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


# Plain def: waiting for Gemini takes seconds, so it must run in the thread pool.
@router.post("/ask/")
def ask(body: AskRequest, user: CurrentUser, db: DbSession) -> AskResponse:
    if user.questions_used_today >= MAX_QUESTIONS_PER_DAY:
        raise limit_reached()
    session_id = required_int(body.session_id, "session_id")
    question = clean_text(body.question)
    if not question:
        raise ApiError(400, {"error": "question is required"})
    try:
        answer = service.ask(db, user.id, session_id, question)
    except service.SessionNotFound:
        raise session_not_found() from None
    except service.BookNotReady:
        raise ApiError(409, {"error": "This book is not ready to chat yet."}) from None
    except service.LimitReached:  # another question took the last one since the check above
        raise limit_reached() from None
    except llm.AnswerRefused as error:
        raise ApiError(422, {"error": str(error)}) from None
    except llm.AnswerFailed as error:
        raise ApiError(503, {"error": str(error)}) from None
    return AskResponse(answer=answer)
