ORIGIN = "http://localhost:5173"


def test_health_matches_django(client):
    response = client.get("/api/health/")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {"status": "success", "message": "Bookies API is running"}


def test_health_answers_head(client):
    assert client.head("/api/health/").status_code == 200


def test_missing_slash_redirects(client):
    response = client.get("/api/health", follow_redirects=False)
    assert response.is_redirect
    assert response.headers["location"].endswith("/api/health/")


def test_cors_allows_known_origin(client):
    response = client.get("/api/health/", headers={"Origin": ORIGIN})
    assert response.headers["access-control-allow-origin"] == ORIGIN


def test_cors_ignores_unknown_origin(client):
    response = client.get("/api/health/", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in response.headers


def test_cors_preflight_allows_login_header(client):
    response = client.options(
        "/api/health/",
        headers={
            "Origin": ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ORIGIN
    assert "authorization" in response.headers["access-control-allow-headers"].lower()


def test_docs_page(client):
    assert client.get("/docs").status_code == 200
