from app.core.deps import get_db
from app.main import app

ORIGIN = "http://localhost:5173"


def test_crash_is_json_with_cors_headers(client):
    def broken_database():
        raise RuntimeError("secret detail")

    app.dependency_overrides[get_db] = broken_database
    try:
        response = client.post(
            "/api/auth/login/", json={"username": "a", "password": "b"}, headers={"Origin": ORIGIN}
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error."}
    assert response.headers["access-control-allow-origin"] == ORIGIN


def test_login_error_has_cors_headers(client):
    response = client.get("/api/auth/profile/", headers={"Origin": ORIGIN})
    assert response.status_code == 401
    assert response.headers["access-control-allow-origin"] == ORIGIN
