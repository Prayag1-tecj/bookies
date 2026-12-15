"""Auth endpoints. Expected bodies were captured from the real Django app."""
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from sqlalchemy import delete, select

from app.core import security
from app.core.config import get_settings
from app.features.auth.models import User

ACCOUNT = {"username": "a@x.com", "email": "a@x.com", "password": "password123"}
LOGIN = {"username": "a@x.com", "password": "password123"}
REQUIRED = ["This field is required."]
BLANK = ["This field may not be blank."]
NULL = ["This field may not be null."]


@pytest.fixture
def tokens(api):
    assert api.post("/api/auth/register/", json=ACCOUNT).status_code == 201
    response = api.post("/api/auth/login/", json=LOGIN)
    assert response.status_code == 200
    return response.json()


def get_profile(api, token):
    return api.get("/api/auth/profile/", headers={"Authorization": f"Bearer {token}"})


def test_register_then_login_then_profile(api, tokens):
    assert set(tokens) == {"access", "refresh"}
    profile = get_profile(api, tokens["access"]).json()
    assert isinstance(profile.pop("id"), int)
    assert profile == {
        "username": "a@x.com",
        "email": "a@x.com",
        "plan": "FREE",
        "books_uploaded": 0,
        "questions_today": 0,
        "storage_used_mb": 0.0,
    }


def test_register_response(api):
    response = api.post("/api/auth/register/", json=ACCOUNT)
    assert response.status_code == 201
    assert response.json() == {"message": "User registered successfully"}


def test_password_is_stored_hashed(api, db, tokens):
    stored = db.scalar(select(User.password_hash))
    assert stored.startswith("$argon2id$v=19$m=19456,t=2,p=1$")


def test_duplicate_username(api, tokens):
    response = api.post("/api/auth/register/", json=ACCOUNT)
    assert response.status_code == 400
    assert response.json() == {"username": ["A user with that username already exists."]}


@pytest.mark.parametrize(
    ("changes", "errors"),
    [
        ({"email": "x", "password": "a"}, {
            "email": ["Enter a valid email address."],
            "password": ["Ensure this field has at least 8 characters."],
        }),
        ({"username": "", "password": None}, {"username": BLANK, "password": NULL}),
        ({"username": ["a"]}, {"username": ["Not a valid string."]}),
        ({"username": "a b!"}, {"username": [
            "Enter a valid username. This value may contain only letters, "
            "numbers, and @/./+/-/_ characters."
        ]}),
        ({"username": "a" * 151}, {"username": ["Ensure this field has no more than 150 characters."]}),
        # One character that normalizes to 18: the length is checked after normalizing.
        ({"username": "\ufdfa" * 100}, {"username": ["Ensure this field has no more than 150 characters."]}),
        ({"email": "a\x00@x.com"}, {"email": ["Null characters are not allowed."]}),
        ({"password": "   short   "}, {"password": ["Ensure this field has at least 8 characters."]}),
    ],
)
def test_register_rejects_bad_fields(client, changes, errors):
    response = client.post("/api/auth/register/", json=ACCOUNT | changes)
    assert response.status_code == 400
    assert response.json() == errors


def test_register_missing_fields(client):
    # Django crashed with a 500 when only the email was missing.
    response = client.post("/api/auth/register/", json={})
    assert response.status_code == 400
    assert response.json() == {"username": REQUIRED, "email": REQUIRED, "password": REQUIRED}


def test_blank_email_is_allowed(api):
    assert api.post("/api/auth/register/", json=ACCOUNT | {"email": ""}).status_code == 201


def test_username_is_normalized(api):
    api.post("/api/auth/register/", json=ACCOUNT | {"username": "\ufb01ona"})  # "fi" ligature
    for username in ("fiona", "\ufb01ona"):
        assert api.post("/api/auth/login/", json=LOGIN | {"username": username}).status_code == 200


def test_broken_json(client):
    response = client.post(
        "/api/auth/login/", content="{bad", headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 400
    assert response.json()["detail"].startswith("JSON parse error - ")


def test_body_that_is_not_an_object(client):
    response = client.post("/api/auth/login/", json=[])
    assert response.status_code == 400
    assert list(response.json()) == ["non_field_errors"]


@pytest.mark.parametrize("changes", [{"password": "wrong"}, {"username": "nobody"}])
def test_login_failure_does_not_say_which_part_was_wrong(api, tokens, changes):
    response = api.post("/api/auth/login/", json=LOGIN | changes)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == 'Bearer realm="api"'
    assert response.json() == {"detail": "No active account found with the given credentials"}


def test_unknown_username_still_checks_a_password(api, monkeypatch):
    checked = []
    real = security.password_hasher.verify
    monkeypatch.setattr(
        security.password_hasher, "verify", lambda *args: checked.append(1) or real(*args)
    )
    api.post("/api/auth/login/", json=LOGIN)
    assert checked


def test_token_claims(tokens):
    for token_type, lifetime in (("access", 3600), ("refresh", 7 * 24 * 3600)):
        claims = jwt.decode(tokens[token_type], options={"verify_signature": False})
        assert set(claims) == {"token_type", "exp", "iat", "jti", "user_id"}
        assert claims["token_type"] == token_type
        assert claims["exp"] - claims["iat"] == lifetime


def make_token(key=None, algorithm="HS256", **changes):
    claims = {
        "token_type": "access",
        "exp": datetime.now(UTC) + timedelta(minutes=5),
        "user_id": "1",
    } | changes
    claims = {name: value for name, value in claims.items() if value is not None}
    key = get_settings().secret_key if key is None else key
    return jwt.encode(claims, key, algorithm=algorithm)


@pytest.mark.parametrize(
    ("make", "message"),
    [
        (lambda: "bad", "Token is invalid"),
        (lambda: make_token(key="k" * 32), "Token is invalid"),
        (lambda: make_token(key="", algorithm="none"), "Token is invalid"),
        (lambda: make_token(exp=None), "Token is invalid"),
        (lambda: make_token(user_id=None), "Token is invalid"),
        (lambda: make_token(user_id="abc"), "Token is invalid"),
        (lambda: make_token(exp=datetime.now(UTC) - timedelta(seconds=5)), "Token is expired"),
        (lambda: make_token(token_type="refresh"), "Token has wrong type"),
    ],
)
def test_profile_rejects_bad_tokens(client, make, message):
    response = get_profile(client, make())
    assert response.status_code == 401
    assert response.json() == {
        "detail": "Given token not valid for any token type",
        "code": "token_not_valid",
        "messages": [{"token_class": "AccessToken", "token_type": "access", "message": message}],
    }


def test_profile_needs_a_token(client):
    response = client.get("/api/auth/profile/")
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == 'Bearer realm="api"'
    assert response.json() == {"detail": "Authentication credentials were not provided."}


def test_refresh_gives_a_working_access_token(api, tokens):
    response = api.post("/api/auth/refresh/", json={"refresh": tokens["refresh"]})
    assert response.status_code == 200
    assert set(response.json()) == {"access"}
    assert get_profile(api, response.json()["access"]).status_code == 200


def test_refresh_rejects_an_access_token(api, tokens):
    response = api.post("/api/auth/refresh/", json={"refresh": tokens["access"]})
    assert response.status_code == 401
    assert response.json() == {"detail": "Token has wrong type", "code": "token_not_valid"}


def test_tokens_of_a_deleted_user(api, db, tokens):
    db.execute(delete(User))
    expected = {"detail": "User not found", "code": "user_not_found"}
    profile = get_profile(api, tokens["access"])
    refresh = api.post("/api/auth/refresh/", json={"refresh": tokens["refresh"]})  # 500 in Django
    for response in (profile, refresh):
        assert response.status_code == 401
        assert response.json() == expected
