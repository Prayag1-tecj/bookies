"""Chat endpoints. Expected bodies were captured from the real Django app. Gemini is faked."""
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import timedelta
from itertools import count
from threading import Event

import httpx
import pytest
from google.genai import errors, types
from sqlalchemy import delete, func, select

from app.core.limits import MAX_QUESTIONS_PER_DAY
from app.core.security import create_token
from app.features.auth.models import User, utc_today
from app.features.auth.service import claim_question, release_question
from app.features.books.models import Book
from app.features.chat import llm, service
from app.features.chat.models import ChatMessage, ChatSession
from app.features.retrieval.service import Passage

ASK = "/api/chat/ask/"
STREAM = "/api/chat/ask/stream/"
CREATE = "/api/chat/sessions/create/"
SESSIONS = "/api/chat/sessions/"
NO_SESSION = {"error": "Chat session not found"}
TRY_AGAIN = {"error": "Failed to generate an answer. Please try again."}
REAL_GET_CLIENT = llm.get_client  # the gemini fixture replaces it


class FakeGemini:
    """Stands in for the SDK's client, so llm.py itself is tested too."""

    def __init__(self):
        self.models = self
        self.prompts = []
        self.reply = reply("Because.")
        self.attempts = None  # for a stream that is asked again: the pieces of each attempt

    def generate_content(self, model, contents, config):
        self.prompts.append(contents)
        if callable(self.reply):
            return self.reply()
        return self.reply

    def generate_content_stream(self, model, contents, config):
        """reply is a list of pieces here; a callable piece runs when its turn comes."""
        self.prompts.append(contents)
        for piece in self.attempts.pop(0) if self.attempts else self.reply:
            yield piece() if callable(piece) else piece


def reply(text=None, finish="STOP", blocked=None):
    candidate = {"finish_reason": finish}
    if text is not None:
        candidate["content"] = {"parts": [{"text": text}]}
    return types.GenerateContentResponse.model_validate(
        {"prompt_feedback": {"block_reason": blocked}} if blocked else {"candidates": [candidate]}
    )


@pytest.fixture(autouse=True)
def gemini(monkeypatch):
    fake = FakeGemini()
    monkeypatch.setattr(llm, "get_client", lambda: fake)
    return fake


@pytest.fixture(autouse=True)
def searches(monkeypatch):
    """Retrieval has its own tests. Records which book was searched, and for what."""
    calls = []

    def search(db, book_id, question):
        calls.append((book_id, question))
        return [Passage(4, "Ch 1", "first {passage}", 0.9), Passage(2, None, "second", 0.8)]

    monkeypatch.setattr(service.retrieval, "search", search)
    return calls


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


@pytest.fixture
def book(db, user):
    book = Book(user_id=user.id, title="T", file_type="TXT", file_size_mb=1, status="READY")
    db.add(book)
    db.commit()
    return book


@pytest.fixture
def session_id(api, book):
    return api.post(CREATE, json={"book_id": book.id}).json()["id"]


def ask(api, session_id, question="Why?"):
    response = api.post(ASK, json={"session_id": session_id, "question": question})
    return response.status_code, response.json()


def history(api, session_id):
    return api.get(f"/api/chat/history/{session_id}/").json()


def questions_today(db, user):
    db.refresh(user)
    return user.questions_today


def test_create_list_delete(api, db, book):
    first = api.post(CREATE, json={"book_id": book.id})
    assert first.status_code == 200  # not 201, as in Django
    assert first.json() == {"id": first.json()["id"], "title": "New Chat", "book_id": book.id}
    second = api.post(CREATE, json={"book_id": f" {book.id} ", "title": "  hi  "}).json()
    assert second["title"] == "hi"

    listed = api.get(SESSIONS).json()
    assert all(item.pop("created_at").endswith("Z") for item in listed)
    assert listed == [second, first.json()]

    url = f"{SESSIONS}{second['id']}/"
    assert ask(api, second["id"])[0] == 200
    response = api.delete(url)
    assert (response.status_code, response.json()) == (
        200,
        {"message": "Session deleted successfully"},
    )
    assert db.scalar(select(func.count()).select_from(ChatMessage)) == 0
    response = api.delete(url)
    assert (response.status_code, response.json()) == (404, NO_SESSION)


@pytest.mark.parametrize(
    ("title", "saved"),
    [
        (None, "New Chat"),
        (" ", "New Chat"),
        (5, "New Chat"),
        ("x" * 300, "x" * 255),
        ("a\x00b", "ab"),  # Django: 500
        ("a\ud800b", "ab"),  # half an emoji
    ],
)
def test_session_titles(api, book, title, saved):
    # httpx cannot encode half an emoji itself.
    body = json.dumps({"book_id": book.id, "title": title})
    response = api.post(CREATE, content=body, headers={"Content-Type": "application/json"})
    assert response.json()["title"] == saved


@pytest.mark.parametrize(
    ("value", "status", "error"),
    [
        (None, 400, "{} is required"),
        ("", 400, "{} is required"),
        ("abc", 400, "{} must be a valid integer"),
        ("1.5", 400, "{} must be a valid integer"),
        ([1], 400, "{} must be a valid integer"),
        (0, 404, None),
        (-1, 404, None),
        (10**10, 404, None),
        (10**30, 404, None),
    ],
)
def test_bad_ids(api, user, value, status, error):
    for url, field, missing in (
        (CREATE, "book_id", "Book not found"),
        (ASK, "session_id", "Chat session not found"),
    ):
        response = api.post(url, json={field: value, "question": "q"})
        expected = {"error": error.format(field) if error else missing}
        assert (response.status_code, response.json()) == (status, expected)


def test_infinity_is_not_an_id(api, user):
    headers = {"Content-Type": "application/json"}
    response = api.post(CREATE, content='{"book_id": Infinity}', headers=headers)
    assert response.json() == {"error": "book_id must be a valid integer"}


def test_empty_and_odd_bodies(api, user):
    assert api.post(CREATE, json={}).json() == {"error": "book_id is required"}
    assert api.post(ASK, json={}).json() == {"error": "session_id is required"}
    assert api.post(ASK, json=[1]).status_code == 400  # Django: 500


def test_ask_saves_the_exchange(api, db, user, book, session_id, gemini, searches):
    question = "why " * 40
    assert ask(api, str(session_id), f"  {question}") == (200, {"answer": "Because."})

    assert searches == [(book.id, question.strip())]
    [prompt] = gemini.prompts
    assert "Ch 1\nfirst {passage}\n\nsecond" in prompt
    assert question.strip() in prompt

    gemini.reply = reply("Second answer.")
    ask(api, session_id, "And then?")
    messages = history(api, session_id)
    assert all(message.pop("created_at").endswith("Z") for message in messages)
    assert messages == [
        {"role": "USER", "content": question.strip()},
        {"role": "AI", "content": "Because."},
        {"role": "USER", "content": "And then?"},
        {"role": "AI", "content": "Second answer."},
    ]
    assert api.get(SESSIONS).json()[0]["title"] == question[:100]  # only the first one renames
    assert questions_today(db, user) == 2


def test_a_chosen_title_stays(api, book):
    session = api.post(CREATE, json={"book_id": book.id, "title": "Mine"}).json()
    ask(api, session["id"])
    assert api.get(SESSIONS).json()[0]["title"] == "Mine"


@pytest.mark.parametrize("question", [None, "", " ", 5, "\x00"])
def test_question_is_required(api, session_id, question, gemini):
    assert ask(api, session_id, question) == (400, {"error": "question is required"})
    assert gemini.prompts == []


def test_daily_limit(api, db, user, session_id, gemini):
    user.questions_today = MAX_QUESTIONS_PER_DAY - 1
    user.last_reset_date = utc_today()
    db.commit()
    assert ask(api, session_id)[0] == 200
    assert ask(api, session_id) == (403, {"error": "Daily question limit reached"})
    assert api.post(ASK, json={}).status_code == 403  # checked before the body
    assert len(gemini.prompts) == 1


def test_the_limit_resets_the_next_day(api, db, user, session_id):
    user.questions_today = MAX_QUESTIONS_PER_DAY
    user.last_reset_date = utc_today() - timedelta(days=1)
    db.commit()
    profile = "/api/auth/profile/"
    assert api.get(profile).json()["questions_today"] == 0
    assert ask(api, session_id)[0] == 200
    assert api.get(profile).json()["questions_today"] == 1
    db.refresh(user)
    assert user.last_reset_date == utc_today()


def test_a_parallel_question_cannot_pass_the_limit(
    api, db, user, session_id, gemini, monkeypatch
):
    user.questions_today = MAX_QUESTIONS_PER_DAY - 1
    user.last_reset_date = utc_today()
    db.commit()

    def search(db, book_id, question):  # after the first check, another question gets in
        claim_question(db, user.id)
        return []

    monkeypatch.setattr(service.retrieval, "search", search)
    assert ask(api, session_id) == (403, {"error": "Daily question limit reached"})
    assert gemini.prompts == []


def test_yesterdays_failed_question_does_not_lower_todays_count(db, user):
    yesterday = utc_today() - timedelta(days=1)
    claim_question(db, user.id)
    release_question(db, user.id, yesterday)
    assert questions_today(db, user) == 1


def test_a_book_that_is_not_ready(api, db, user, book, session_id, gemini):
    book.status = "PROCESSING"
    db.commit()
    assert ask(api, session_id) == (409, {"error": "This book is not ready to chat yet."})
    assert gemini.prompts == []
    assert questions_today(db, user) == 0


def raise_timeout():
    raise httpx.ReadTimeout("too slow")


REFUSED = {"error": "The AI declined to answer this question. Please try rephrasing it."}
EMPTY = {"error": "The AI returned an empty answer. Please try again."}


@pytest.mark.parametrize(
    ("result", "expected"),
    [
        (raise_timeout, (503, TRY_AGAIN)),
        (reply(blocked="PROHIBITED_CONTENT"), (422, REFUSED)),
        (reply(finish="SAFETY"), (422, REFUSED)),
        (reply("Half an ans", finish="RECITATION"), (422, REFUSED)),
        (reply(), (503, EMPTY)),
        (reply("  \n"), (503, EMPTY)),
        (reply(finish="MAX_TOKENS"), (503, EMPTY)),
        (types.GenerateContentResponse(), (503, EMPTY)),
    ],
)
def test_no_answer_is_neither_saved_nor_counted(
    api, db, user, session_id, gemini, result, expected
):
    gemini.reply = result
    assert ask(api, session_id) == expected
    assert history(api, session_id) == []
    assert api.get(SESSIONS).json()[0]["title"] == "New Chat"
    assert questions_today(db, user) == 0


@pytest.fixture
def clock(monkeypatch):
    """Time passes only while waiting, so the retry tests are instant. Returns the pauses."""
    pauses = []
    monkeypatch.setattr(llm.time, "monotonic", lambda: sum(pauses))
    monkeypatch.setattr(llm.time, "sleep", pauses.append)
    return pauses


def overloaded_times(times, answer=None):
    """Fails that many times as Gemini does when it is busy, then answers."""
    calls = count()

    def result():
        if next(calls) < times:
            raise errors.ServerError(503, {"error": {"code": 503, "status": "UNAVAILABLE"}})
        return answer or reply("Because.")

    return result


def test_an_overloaded_gemini_is_asked_again(api, db, user, session_id, gemini, clock):
    gemini.reply = overloaded_times(2)
    assert ask(api, session_id) == (200, {"answer": "Because."})
    assert clock == [1, 2]
    assert questions_today(db, user) == 1


def test_retries_stop_before_the_reader_gives_up(api, db, user, session_id, gemini, clock):
    gemini.reply = overloaded_times(100)
    assert ask(api, session_id) == (503, TRY_AGAIN)
    assert clock == [1, 2, 4, 4, 4]
    assert questions_today(db, user) == 0


def test_other_failures_are_not_retried(api, session_id, gemini, clock):
    gemini.reply = raise_timeout
    assert ask(api, session_id) == (503, TRY_AGAIN)
    assert len(gemini.prompts) == 1


@pytest.mark.parametrize("patience", [llm.PATIENCE, llm.STREAM_PATIENCE])
def test_all_attempts_share_one_timeout(monkeypatch, patience):
    def timeout_after(seconds):
        monkeypatch.setattr(llm.time, "monotonic", lambda: 100 + seconds)
        return llm.request("Why?", "", 100, patience)["config"].http_options.timeout

    assert timeout_after(0) == 25_000
    assert timeout_after(patience.give_up_after - 12) == 12_000
    assert timeout_after(patience.retry_until) > 10_000  # Gemini's minimum


def test_a_cut_off_answer_is_kept_and_logged(api, session_id, gemini, caplog):
    gemini.reply = reply("A long ans", finish="MAX_TOKENS")
    assert ask(api, session_id) == (200, {"answer": "A long ans"})
    assert "cut off" in caplog.text


def test_missing_key_is_a_503(api, session_id, monkeypatch):
    monkeypatch.setattr(llm, "get_client", REAL_GET_CLIENT)  # conftest.py removes the key
    assert ask(api, session_id) == (503, TRY_AGAIN)


def test_no_database_connection_while_gemini_writes(api, db, session_id, gemini):
    in_transaction = []

    def answer():
        in_transaction.append(db.in_transaction())
        return reply("ok")

    gemini.reply = answer
    assert ask(api, session_id)[0] == 200
    assert in_transaction == [False]


def test_session_deleted_while_gemini_writes(api, db, user, session_id, gemini):
    def answer():
        db.execute(delete(ChatSession).where(ChatSession.id == session_id))
        db.commit()
        return reply("too late")

    gemini.reply = answer
    assert ask(api, session_id) == (404, NO_SESSION)
    assert questions_today(db, user) == 0


def test_other_users_cannot_reach_a_session(api, db, book, session_id, gemini):
    login(api, make_user(db, "stranger"))
    assert api.get(SESSIONS).json() == []
    assert ask(api, session_id) == (404, NO_SESSION)
    assert history(api, session_id) == NO_SESSION
    assert api.delete(f"{SESSIONS}{session_id}/").status_code == 404
    response = api.post(CREATE, json={"book_id": book.id})
    assert (response.status_code, response.json()) == (404, {"error": "Book not found"})
    assert gemini.prompts == []


def test_login_is_required(api):
    for method, url in (
        ("GET", SESSIONS),
        ("POST", CREATE),
        ("POST", ASK),
        ("POST", STREAM),
        ("GET", "/api/chat/history/1/"),
        ("DELETE", f"{SESSIONS}1/"),
    ):
        assert api.request(method, url, json={}).status_code == 401


# --- Streaming ---


@pytest.fixture
def stream(api, db, session_id, monkeypatch):
    """Asks, and returns the status and the events. The writer thread uses the test's session."""
    monkeypatch.setattr(service, "SessionLocal", lambda: nullcontext(db))

    def ask_stream(question="Why?"):
        response = api.post(STREAM, json={"session_id": session_id, "question": question})
        if response.status_code != 200:
            return response.status_code, response.json()
        assert response.headers["content-type"].startswith("text/event-stream")
        lines = response.text.removesuffix("\n\n").split("\n\n")
        return 200, [json.loads(line.removeprefix("data: ")) for line in lines]

    return ask_stream


def test_stream_sends_pieces_and_saves_the_whole_answer(
    api, db, user, session_id, gemini, stream
):
    gemini.reply = [reply("Because\n\n", None), reply("it é", None), reply(finish="STOP")]
    events = [{"text": "Because\n\n"}, {"text": "it é"}, {"done": True}]
    assert stream() == (200, events)
    saved = [(message["role"], message["content"]) for message in history(api, session_id)]
    assert saved == [("USER", "Why?"), ("AI", "Because\n\nit é")]
    assert api.get(SESSIONS).json()[0]["title"] == "Why?"
    assert questions_today(db, user) == 1


def test_stream_checks_come_before_the_stream(db, user, book, gemini, stream):
    assert stream(" ") == (400, {"error": "question is required"})
    book.status = "PROCESSING"
    db.commit()
    assert stream() == (409, {"error": "This book is not ready to chat yet."})
    user.questions_today = MAX_QUESTIONS_PER_DAY
    user.last_reset_date = utc_today()
    db.commit()
    assert stream() == (403, {"error": "Daily question limit reached"})
    assert gemini.prompts == []


@pytest.mark.parametrize(
    ("pieces", "error"),
    [
        ([raise_timeout], TRY_AGAIN),
        ([reply("Half", None), raise_timeout], TRY_AGAIN),
        ([reply("Half", None)], TRY_AGAIN),  # the connection to Gemini broke
        ([reply(blocked="PROHIBITED_CONTENT")], REFUSED),
        ([reply("Half", None), reply(finish="SAFETY")], REFUSED),
        ([reply(" ")], EMPTY),
        ([], EMPTY),
    ],
)
def test_a_failed_stream_is_neither_saved_nor_counted(
    api, db, user, session_id, gemini, stream, pieces, error
):
    gemini.reply = pieces
    status, events = stream()
    assert (status, events[-1]) == (200, error)
    assert {"done": True} not in events
    assert history(api, session_id) == []
    assert questions_today(db, user) == 0


def test_an_overloaded_stream_is_asked_again(db, user, gemini, stream, clock):
    gemini.reply = [overloaded_times(1, reply("Because."))]
    assert stream() == (200, [{"text": "Because."}, {"done": True}])
    assert clock == [1]
    assert questions_today(db, user) == 1


def test_a_broken_off_stream_starts_over(api, db, user, session_id, gemini, stream, clock):
    busy = overloaded_times(100)
    gemini.attempts = [
        [reply("Half", None), busy],
        [busy],  # nothing new to show, so no second restart
        [reply("Bec", None), reply("ause.")],
    ]
    events = [{"text": "Half"}, {"restart": True}, {"text": "Bec"}, {"text": "ause."}]
    assert stream() == (200, [*events, {"done": True}])
    assert clock == [1, 2]
    assert history(api, session_id)[1]["content"] == "Because."
    assert questions_today(db, user) == 1


def test_a_stream_gives_up_before_the_reader_does(
    api, db, user, session_id, gemini, stream, clock
):
    gemini.reply = [reply("Half", None), overloaded_times(100)]
    status, events = stream()
    assert (status, events[-1]) == (200, TRY_AGAIN)
    assert 30 < sum(clock) <= llm.STREAM_PATIENCE.retry_until
    assert history(api, session_id) == []
    assert questions_today(db, user) == 0


def test_stream_crash_hides_the_details(db, user, stream, gemini, monkeypatch, caplog):
    def broken(*args):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(service, "save_exchange", broken)
    gemini.reply = [reply("ok")]
    assert stream()[1][-1] == {"error": "Something went wrong. Please try again."}
    assert "secret detail" in caplog.text
    assert questions_today(db, user) == 0


def test_answer_is_saved_if_the_reader_leaves(api, db, user, session_id, gemini, monkeypatch):
    monkeypatch.setattr(service, "SessionLocal", lambda: nullcontext(db))
    reader_left = Event()

    def second_half():
        assert reader_left.wait(5)
        return reply("cause.")

    gemini.reply = [reply("Be", None), second_half]
    with ThreadPoolExecutor() as writers:  # leaving "with" waits for the writer
        monkeypatch.setattr(service, "writers", writers)
        pieces = service.ask_stream(db, user.id, session_id, "Why?")
        assert next(pieces) == "Be"
        pieces.close()
        reader_left.set()
    assert history(api, session_id)[1]["content"] == "Because."
    assert questions_today(db, user) == 1
