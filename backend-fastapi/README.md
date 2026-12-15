# Bookies API (FastAPI)

Replaces `backend/` (Django) at cutover. Same URLs and JSON, so the frontend doesn't change.

- `app/main.py`: creates the app and mounts each feature's router
- `app/core/`: shared code only (settings, database, dependencies)
- `app/features/`: one folder per feature (auth, books, ingestion, retrieval, chat)

## Set up (PowerShell, from this folder)
```powershell
py -3.14 -m venv venv
$env:DISABLE_SQLALCHEMY_CEXT = "1"   # Windows with Smart App Control only
venv/Scripts/python.exe -m pip install --no-binary sqlalchemy -r requirements-dev.txt
```
Smart App Control blocks SQLAlchemy's compiled files, so this installs its pure-Python version.
On Linux (Render, CI), a plain `pip install -r requirements.txt` gets the faster compiled one.

## Run (dev database must be up)
```powershell
../backend/venv/Scripts/python.exe ../evaluation/with_env.py --env ../backend/.env.dev --guard-against ../backend/.env -- venv/Scripts/python.exe -m uvicorn app.main:app --reload --port 8000
```
Then open http://127.0.0.1:8000/docs.

## Test
`venv/Scripts/python.exe -m pytest -q` skips the database test. To include it, run pytest through `with_env.py` as above.
