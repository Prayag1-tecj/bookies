# Bookies: working notes for Claude

RAG book mentor. React/Vite frontend (Vercel) + **FastAPI + pgvector backend** (Render + Neon), live since 21 Dec 2026.
Work happens on branch `migrate/fastapi`. Never commit to `main`: merging into it deploys the live site (Vercel and Render).

## Start of every session
1. Read the **"Handoff"** section at the bottom of `MIGRATION-JOURNAL.md` (it's private and never committed). Don't read the whole journal.
2. Read **only the section of `docs/fastapi-migration-plan.md` for the current phase**, never the whole plan (it's about 7k tokens).
3. Open specific files. Don't sweep the whole repo; use a subagent for wide searches.

## Ground rules
- **$0 budget:** free tiers and open-source only. Before any cloud test, estimate data transfer, compute and API calls. A benchmark once used up Neon's 5 GB/month and paused production.
- **Ask before every `git push`.** Commit small and often on `migrate/fastapi`.
- `MIGRATION-JOURNAL.md` is excluded through `.git/info/exclude`. Never `git add -A` or `-f` it.
- Explain each step to the user in short, plain language. Log plan changes and new inputs in the journal.
- The API contract (URLs and JSON shapes) must stay identical, because the frontend isn't being rewritten.

## Layout
- `backend/`: old Django app, no longer live (removed in Phase 10) (`apps/users|books|chat|rag`, `config/`). Python venv: `backend/venv`.
- `backend-fastapi/`: the live app. Vertical slices `app/features/{auth,books,ingestion,retrieval,chat}` (added phase by phase), plus `app/core/`. Own venv: `backend-fastapi/venv`; setup, run and test commands are in its `README.md`.
- `evaluation/`: benchmarks (`benchmark_http.py`, `with_env.py`, `make_fixtures.py`). The private question set and results are git-ignored.
- `docker-compose.dev.yml`: dev database, Postgres 17 + pgvector 0.8.7 on `127.0.0.1:5433`.

## Commands (PowerShell, from the repo root)
```powershell
docker compose --env-file backend/.env.dev -f docker-compose.dev.yml up -d   # start dev DB
# Run anything against the dev DB (refuses the production DB):
backend/venv/Scripts/python.exe evaluation/with_env.py --env backend/.env.dev --guard-against backend/.env -- <command>
```
- Django commands run from `backend/` through `with_env.py`: `manage.py migrate`, `evaluate_rag`, `benchmark_ingestion`.
- Keep output small: `pytest -q`, and use `| tail` or `grep` on logs. Never dump full benchmark JSON into the chat.

## Secrets
- `backend/.env` holds the old Neon production database (paused).
- `backend/.env.dev` holds the Docker dev database (Django: `bookies_dev`) and the benchmark account.
- `backend-fastapi/.env.dev` points at FastAPI's own database, `bookies_api`, on the same server.
- All are git-ignored. Never print their values.
