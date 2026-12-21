"""Books endpoints. Expected bodies were captured from the real Django app."""
import re
from contextlib import nullcontext

import numpy as np
import pytest
from sqlalchemy import event, func, select

from app.core.limits import MAX_BOOKS_PER_USER
from app.core.security import create_token
from app.features.auth.models import User
from app.features.auth.service import claim_book_slot, release_book_slot
from app.features.books import service, worker
from app.features.books.models import Book
from app.features.ingestion import pipeline
from app.features.ingestion.models import Chunk, Document
from tests import sample_files

UPLOAD = "/api/books/upload/"
MB = 1024 * 1024
NOT_FOUND = {"detail": "No Book matches the given query."}


@pytest.fixture(autouse=True)
def fake_embed(monkeypatch):
    """No test needs the real model."""
    monkeypatch.setattr(pipeline, "embed", lambda texts: [np.full(384, 0.5) for _ in texts])


@pytest.fixture(autouse=True)
def jobs(monkeypatch, request):
    """Background jobs run at once, in the test's own session. Returns the ones held back."""
    held = []
    if "db" in request.fixturenames:
        db = request.getfixturevalue("db")
        monkeypatch.setattr(service, "SessionLocal", lambda: nullcontext(db))
    hold = request.node.get_closest_marker("hold_jobs")
    submit = (lambda *job: held.append(job)) if hold else worker.run
    monkeypatch.setattr(worker, "submit", submit)
    return held


def make_user(db, name):
    user = User(username=name, password_hash="x")
    db.add(user)
    db.commit()
    return user


def login(api, user):
    api.headers["Authorization"] = f"Bearer {create_token(user.id, 'access')}"


@pytest.fixture
def user(api, db):
    user = make_user(db, "reader")
    login(api, user)
    return user


def upload(api, name="a.txt", data=b"hello world", **fields):
    return api.post(UPLOAD, files={"file": (name, data)}, data=fields)


def usage(db, user):
    db.refresh(user)
    return user.books_uploaded, user.storage_used_mb


def test_upload_list_detail_delete(api, db, user):
    response = upload(api, "my.book v2.txt", b"x " * MB)
    assert response.status_code == 201
    body = response.json()
    book_id = body["id"]
    assert body.pop("file") == ""  # the file is not kept
    expected = {
        "id": book_id,
        "title": "my.book v2",
        "file_type": "TXT",
        "file_size_mb": 2.0,
        "status": "PROCESSING",
    }
    assert body == expected
    expected |= {"status": "READY", "stage": None, "error": None}
    assert usage(db, user) == (1, 2.0)

    [listed] = api.get("/api/books/").json()
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z", listed.pop("created_at"))
    assert listed == expected
    assert api.get(f"/api/books/{book_id}/").json().items() >= expected.items()

    response = api.delete(f"/api/books/{book_id}/delete/")
    assert (response.status_code, response.json()) == (200, {"message": "Book deleted successfully"})
    assert usage(db, user) == (0, 0.0)
    assert db.scalar(select(func.count()).select_from(Chunk)) == 0

    again = api.delete(f"/api/books/{book_id}/delete/")
    assert (again.status_code, again.json()) == (404, NOT_FOUND)
    assert usage(db, user) == (0, 0.0)


def only_book(api):
    [book] = api.get("/api/books/").json()
    return book["status"], book["stage"], book["error"]


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("a.pdf", sample_files.pdf([["Some text"]])),
        ("a.docx", sample_files.docx()),
        ("a.EPUB", sample_files.epub()),
    ],
    ids=["pdf", "docx", "epub"],
)
def test_every_format(api, user, name, data):
    response = upload(api, name, data)
    assert response.status_code == 201
    assert response.json()["file_type"] == name[2:].upper()
    assert only_book(api) == ("READY", None, None)


def test_text_and_chunks_are_saved_in_few_statements(api, db, user):
    statements = []

    def record(connection, cursor, statement, *args):
        if "INSERT INTO chunks" in statement:
            statements.append(statement)

    connection = db.connection()
    event.listen(connection, "before_cursor_execute", record)
    try:
        book_id = upload(api, data=b"# Ch 1\n" + b"word " * 1000).json()["id"]
    finally:
        event.remove(connection, "before_cursor_execute", record)

    assert len(statements) == 1
    document = db.get(Document, book_id)
    assert (document.word_count, document.extraction_status) == (1003, "COMPLETED")
    assert document.processed_at is not None
    chunks = db.scalars(select(Chunk).where(Chunk.book_id == book_id).order_by(Chunk.chunk_index))
    assert [(c.chunk_index, c.word_count, c.heading) for c in chunks] == [
        (i, 200, "Ch 1") for i in range(6)
    ]


@pytest.mark.parametrize(
    ("sent", "saved"), [("  My Title  ", "My Title"), ("   ", "a"), ("", "a"), ("t" * 255, "t" * 255)]
)
def test_title(api, user, sent, saved):
    assert upload(api, title=sent).json()["title"] == saved


def test_bad_titles(api, db, user):
    response = upload(api, title="t" * 256)
    assert response.status_code == 400
    assert response.json() == {"title": ["Ensure this field has no more than 255 characters."]}
    assert upload(api, title="a\x00b").status_code == 400
    assert usage(db, user) == (0, 0.0)


def test_title_from_a_file_name_with_folders(api, user):
    assert upload(api, "../../x.txt").json()["title"] == "x"


def test_no_file(api, user):
    for response in (api.post(UPLOAD), api.post(UPLOAD, json={"a": 1}), upload(api, "")):
        assert (response.status_code, response.json()) == (400, {"error": "No file uploaded"})


@pytest.mark.parametrize(
    ("name", "size", "message"),
    [
        ("a.exe", 5 * MB, "Unsupported file type"),
        ("readme", 1, "Unsupported file type"),
        ("a.txt", 5 * MB + 1, "File exceeds 5 MB limit"),
        ("a.exe", 5 * MB + 1, "File exceeds 5 MB limit"),
    ],
)
def test_refused_files(api, db, user, name, size, message):
    response = upload(api, name, b"x" * size)
    assert (response.status_code, response.json()) == (400, {"error": message})
    assert usage(db, user) == (0, 0.0)


def test_file_of_exactly_the_limit_is_allowed(api, user):
    assert upload(api, data=b"x" * (5 * MB)).status_code == 201


@pytest.mark.parametrize(
    ("name", "data"),
    [("a.pdf", b"not a pdf"), ("a.txt", b" \n "), ("a.pdf", sample_files.pdf([[]]))],
    ids=["damaged", "no text", "scanned"],
)
def test_unreadable_file_fails_with_a_reason(api, db, user, name, data):
    response = upload(api, name, data)
    assert (response.status_code, response.json()["status"]) == (201, "PROCESSING")
    assert only_book(api) == ("FAILED", None, service.UNREADABLE)
    assert usage(db, user)[0] == 1  # until the user deletes it
    api.delete(f"/api/books/{response.json()['id']}/delete/")
    assert usage(db, user) == (0, 0.0)


def test_crash_during_ingestion(api, db, user, monkeypatch, caplog):
    def broken(texts):
        raise RuntimeError("model failed")

    monkeypatch.setattr(pipeline, "embed", broken)
    assert upload(api).status_code == 201
    assert only_book(api) == ("FAILED", None, service.CRASHED)
    assert "model failed" in caplog.text
    assert db.scalar(select(func.count()).select_from(Document)) == 0


def test_stages(api, user, monkeypatch):
    seen = []

    def spy(name, result):
        def step(*args):
            seen.append(only_book(api))
            return result

        monkeypatch.setattr(pipeline, name, step)

    spy("extract_markdown", "text")
    spy("embed", [np.full(384, 0.5)])
    upload(api)
    assert seen == [("PROCESSING", "CONVERTING", None), ("PROCESSING", "EMBEDDING", None)]


@pytest.mark.hold_jobs
def test_upload_answers_before_the_work_starts(api, user, jobs):
    upload(api)
    assert only_book(api) == ("PROCESSING", "QUEUED", None)
    worker.run(*jobs[0])
    assert only_book(api) == ("READY", None, None)


@pytest.mark.hold_jobs
def test_book_deleted_while_queued(api, db, user, jobs, caplog):
    book_id = upload(api).json()["id"]
    api.delete(f"/api/books/{book_id}/delete/")
    worker.run(*jobs[0])
    assert api.get("/api/books/").json() == []
    assert usage(db, user) == (0, 0.0)
    assert caplog.text == ""


@pytest.mark.hold_jobs
def test_restart_fails_only_unfinished_books(api, db, user, jobs):
    upload(api, "done.txt")
    worker.run(*jobs[0])
    upload(api, "waiting.txt")
    service.fail_interrupted_books(db)
    assert [(b["title"], b["status"], b["error"]) for b in api.get("/api/books/").json()] == [
        ("waiting", "FAILED", service.INTERRUPTED),
        ("done", "READY", None),
    ]


def test_book_limit(api, db, user):
    ids = [upload(api, f"{i}.txt").json()["id"] for i in range(MAX_BOOKS_PER_USER)]
    for response in (upload(api), api.post(UPLOAD)):  # checked before anything else
        assert (response.status_code, response.json()) == (400, {"error": "Book upload limit reached"})
    assert [book["id"] for book in api.get("/api/books/").json()] == ids[::-1]  # newest first

    api.delete(f"/api/books/{ids[0]}/delete/")
    assert upload(api).status_code == 201


def test_a_parallel_upload_cannot_pass_the_limit(api, db, user, monkeypatch):
    user.books_uploaded = MAX_BOOKS_PER_USER - 1
    db.commit()

    def claim(*args):  # after the first check, another upload gets in
        claim_book_slot(*args)
        return claim_book_slot(*args)

    monkeypatch.setattr(service, "claim_book_slot", claim)
    response = upload(api)
    assert (response.status_code, response.json()) == (400, {"error": service.LIMIT_REACHED})
    assert api.get("/api/books/").json() == []


def test_slot_counting_stops_at_the_limits(db, user):
    claims = [claim_book_slot(db, user.id, 1) for _ in range(MAX_BOOKS_PER_USER + 1)]
    assert claims == [True] * MAX_BOOKS_PER_USER + [False]
    for _ in range(MAX_BOOKS_PER_USER + 1):
        release_book_slot(db, user.id, 1)
    assert usage(db, user) == (0, 0.0)


def test_other_users_books_are_hidden(api, db, user):
    book_id = upload(api).json()["id"]
    login(api, make_user(db, "stranger"))
    assert api.get("/api/books/").json() == []
    for response in (api.get(f"/api/books/{book_id}/"), api.delete(f"/api/books/{book_id}/delete/")):
        assert (response.status_code, response.json()) == (404, NOT_FOUND)
    assert db.get(Book, book_id) is not None


@pytest.mark.parametrize("book_id", ["0", "99999999999", "99999999999999999999", "abc", "-1", "1.5"])
def test_unknown_ids(api, user, book_id):
    assert api.get(f"/api/books/{book_id}/").status_code == 404


def test_login_required(client):
    for response in (
        client.get("/api/books/"),
        client.get("/api/books/1/"),
        client.delete("/api/books/1/delete/"),
        client.post(UPLOAD, files={"file": ("a.txt", b"x")}),
    ):
        assert response.status_code == 401
        assert response.json() == {"detail": "Authentication credentials were not provided."}
