"""Request and response bodies.

Request fields accept anything: the router checks them itself, because these endpoints answer
{"error": "..."} and not the usual {"field": ["..."]}.
"""
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class CreateSessionRequest(BaseModel):
    book_id: Any = None
    title: Any = None


class SessionCreated(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    book_id: int


class SessionResponse(SessionCreated):
    created_at: datetime


class DeleteResponse(BaseModel):
    message: str = "Session deleted successfully"


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    role: str
    content: str
    created_at: datetime


class AskRequest(BaseModel):
    session_id: Any = None
    question: Any = None


class AskResponse(BaseModel):
    answer: str
