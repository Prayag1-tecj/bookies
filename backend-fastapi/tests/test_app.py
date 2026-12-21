"""The parts working together: startup, the background queue, and one reader's whole visit."""
import re
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext

import numpy as np
import pytest
from fastapi.testclient import TestClient
from google.genai import types

from app import main
from app.core.db import SessionLocal
from app.features.auth.models import User
from app.features.books import service as books
from app.features.books import worker
from app.features.books.models import Book
from app.features.chat import llm
from app.features.ingestion import pipeline
from app.features.retrieval import service as retrieval


@pytest.fixture(autouse=True)
def queue(monkeypatch):
    """A queue per test, because stopping the app closes it for good."""
    with ThreadPoolExecutor(max_workers=1) as executor:
        monkeypatch.setattr(worker, "executor", executor)
        yield executor


def test_startup_fails_interrupted_books(db, monkeypatch):
    user = User(username="reader", password_hash="x")
    db.add(user)
    db.flush()
    book = Book(
        user_id=user.id, title="t", file_type="TXT", file_size_mb=1, status="PROCESSING"
    )
    db.add(book)
    db.commit()
    monkeypatch.setattr(main, "SessionLocal", lambda: nullcontext(db))
    with TestClient(main.app):  # "with" runs the startup and shutdown code
        db.refresh(book)
        assert (book.status, book.error) == ("FAILED", books.INTERRUPTED)


def test_app_starts_without_a_database(monkeypatch, caplog):
    from sqlalchemy import create_engine

    nothing_there = create_engine("postgresql+psycopg2://test:test@127.0.0.1:1/test")
    monkeypatch.setattr(main, "SessionLocal", lambda: SessionLocal(bind=nothing_there))
    with TestClient(main.app) as client:
        assert client.get("/api/health/").status_code == 200
    assert "Could not check for interrupted books" in caplog.text


def test_a_crashed_job_does_not_stop_the_queue(queue, caplog):
    done = []

    def crash():
        raise RuntimeError("job failed")

    worker.submit(crash)
    worker.submit(done.append, "next job")
    queue.shutdown(wait=True)
    assert done == ["next job"]
    assert "job failed" in caplog.text


def test_from_sign_up_to_an_answer(api, db, monkeypatch):
    """Only the embedding model, Gemini and the thread are faked."""

    def embed(texts):  # counts two words, so a question is closest to the text it is about
        counts = [[text.lower().count(word) for word in ("whale", "garden")] for text in texts]
        return [np.array([*pair, 0.01] + [0.0] * 381) for pair in counts]

    prompts = []

    class Gemini:
        def generate_content(self, model, contents, config):
            prompts.append(contents)
            answer = {"finish_reason": "STOP", "content": {"parts": [{"text": "It is white."}]}}
            return types.GenerateContentResponse.model_validate({"candidates": [answer]})

    Gemini.models = Gemini()
    monkeypatch.setattr(pipeline, "embed", embed)
    monkeypatch.setattr(retrieval, "embed", embed)
    monkeypatch.setattr(llm, "get_client", Gemini)
    monkeypatch.setattr(books, "SessionLocal", lambda: nullcontext(db))
    monkeypatch.setattr(worker, "submit", worker.run)

    account = {"username": "ishmael", "email": "i@example.com", "password": "call-me-9-times"}
    assert api.post("/api/auth/register/", json=account).status_code == 201
    token = api.post("/api/auth/login/", json=account).json()["access"]
    api.headers["Authorization"] = f"Bearer {token}"

    text = "The garden was quiet. " * 200 + "The whale was white. " * 200
    book = api.post("/api/books/upload/", files={"file": ("sea.txt", text.encode())}).json()
    assert api.get(f"/api/books/{book['id']}/").json()["status"] == "READY"

    chat = api.post("/api/chat/sessions/create/", json={"book_id": book["id"]}).json()
    question = {"session_id": chat["id"], "question": "What colour is the whale?"}
    assert api.post("/api/chat/ask/", json=question).json() == {"answer": "It is white."}

    [prompt] = prompts
    assert question["question"] in prompt
    assert re.search("whale was white|garden was quiet", prompt)[0] == "whale was white"
    history = api.get(f"/api/chat/history/{chat['id']}/").json()
    assert "It is white." in str(history)
