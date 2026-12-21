# Bookies API (FastAPI)

The live backend since 21 December 2026. It replaced `backend/` (Django) with the same URLs and JSON.

- `app/main.py`: creates the app and mounts each feature's router
- `app/core/`: shared code only (settings, database, dependencies)
- `app/features/`: one folder per feature (auth, books, ingestion, retrieval, chat)
- `app/models.py`: imports every feature's tables; a new feature with tables adds a line here
- `alembic/versions/`: database migrations
- `scripts/`: command-line tools: the upload benchmark and the retrieval evaluation (`evaluate_rag.py`)

Uploads answer at once. `app/features/books/worker.py` then processes one book at a time in the same process; `stage` and `error` on the book tell the frontend how it goes. A restart marks unfinished books as failed.

`POST /api/chat/ask/stream/` sends an answer while Gemini writes it, as Server-Sent Events: `{"text": "..."}` pieces (`{"restart": true}` means: Gemini broke off, drop the text so far), then `{"done": true}` or `{"error": "..."}`. `POST /api/chat/ask/` still sends it in one go.

To support a new file format, add one file to `app/features/ingestion/extractors/`.

## Set up (PowerShell, from this folder)
```powershell
py -3.14 -m venv venv
$env:DISABLE_SQLALCHEMY_CEXT = "1"   # Windows with Smart App Control only
venv/Scripts/python.exe -m pip install --no-binary sqlalchemy -r requirements-dev.txt
```
Smart App Control blocks SQLAlchemy's compiled files, so this installs its pure-Python version.
On Linux (Render, CI), a plain `pip install -r requirements.txt` gets the faster compiled one.

## Database
FastAPI has its own database, `bookies_api`, on the same Docker server as Django's `bookies_dev`. One-time setup:
1. Create it: `docker exec bookies-dev-db createdb -U bookies bookies_api`
2. Create `backend-fastapi/.env.dev` (git-ignored) with `DATABASE_URL` and `DB_SSL_REQUIRE` copied from `backend/.env.dev`, but with the database name `bookies_api`. Add a `SECRET_KEY` too (`.env.example` shows how to make one), and a `GEMINI_API_KEY` to get answers in the chat.

Apply the migrations:
```powershell
../backend/venv/Scripts/python.exe ../evaluation/with_env.py --env .env.dev --guard-against ../backend/.env -- venv/Scripts/python.exe -m alembic upgrade head
```
After changing a model, generate a migration, then read it before applying it:
```powershell
../backend/venv/Scripts/python.exe ../evaluation/with_env.py --env .env.dev --guard-against ../backend/.env -- venv/Scripts/python.exe -m alembic revision --autogenerate -m "what changed"
```

## Run (dev database must be up)
```powershell
../backend/venv/Scripts/python.exe ../evaluation/with_env.py --env .env.dev --guard-against ../backend/.env -- venv/Scripts/python.exe -m uvicorn app.main:app --reload --port 8000
```
Then open http://127.0.0.1:8000/docs.

The first upload downloads the embedding model (87 MB) into `embedding-model/`. That folder is git-ignored. Uploaded files are not kept, only their text.

## Test
`venv/Scripts/python.exe -m pytest -q` skips the database tests. To include them, run pytest through `with_env.py` as above. They use a temporary `bookies_api_test` database, so your dev data is safe.

GitHub Actions runs every test on each push (`.github/workflows/api-tests.yml`), with its own empty database. Tests never reach Gemini: `tests/conftest.py` removes the key.

## Deploy
See [`docs/deployment.md`](../docs/deployment.md).
