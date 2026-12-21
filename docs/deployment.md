# Deploying Bookies (free plans only)

Neon (database) → Render (FastAPI) → Vercel (React). The new API gets its **own** Render service and database. Nothing live changes until step 4, and the old Django service stays as the way back.

Never paste a secret into a chat, an issue or a commit. Secrets go straight into Render's dashboard.

## 1. Database: Neon
1. In the existing Neon account, create a **new project**, e.g. `bookies-api`. The limits (5 GB of traffic a month, 1 GB of storage) count per project, so the old project's used-up quota does not matter.
2. Choose Postgres 17 and the region nearest to the Render service of step 2. The API makes several queries per request, so the two should be close together.
3. Copy the **direct** connection string (connection pooling off).

No SQL to run: the first build turns on pgvector and creates the tables.

Why not Supabase: its free projects are paused after a week without use. Neon only sleeps, and wakes up on the next query.

## 2. API: a new Render web service
New → Web Service → this repository.

| Setting | Value |
|---|---|
| Name | `bookies-api` (it becomes the URL, and the service goes live later, so don't call it "staging") |
| Branch | `migrate/fastapi` (changed to `main` in step 4) |
| Region | nearest to the database; it cannot be changed later |
| Root directory | `backend-fastapi` |
| Runtime | Python 3 |
| Build command | `pip install -r requirements.txt && python -c "from app.features.ingestion.embedder import load_model; load_model()" && python -m alembic upgrade head` |
| Start command | `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1` |
| Instance type | Free |
| Health check path | `/api/health/` |
| Auto-deploy | After CI checks pass |

Environment variables:

| Name | Value |
|---|---|
| `PYTHON_VERSION` | `3.14.10` |
| `DATABASE_URL` | the string from step 1 |
| `SECRET_KEY` | Render's "Generate" button; not the old Django key |
| `GEMINI_API_KEY` | the Gemini key |
| `CORS_ALLOWED_ORIGINS` | `https://bookies-nu.vercel.app,<preview URL from step 3>`, without a slash at the end |

- **The build** also downloads the embedding model (87 MB) and updates the database. If a migration fails, the build fails and the running version stays up. Render's free plan has no separate step for migrations.
- **`--workers 1` matters.** The upload queue lives in the server process, and a second process would mark the first one's books as failed.

## 3. Test with the real frontend
1. In Vercel, set `VITE_API_BASE_URL` to the new Render URL for the **Preview** environment only.
2. Redeploy the `migrate/fastapi` preview (the variable is built into the page).
3. Put the preview's branch URL in `CORS_ALLOWED_ORIGINS` on Render.
4. Click through: register, log in, upload one small book, ask a question, delete the book. Check that:
   - the answer appears piece by piece (Render's proxy must not collect it);
   - refreshing a page keeps you on it;
   - Render's Events page shows no restart for running out of memory (the free plan does not show memory use);
   - the upload finishes. Expect minutes, see below.

## 4. Go live
The page and the API must change together, so the order matters.
1. Vercel: set `VITE_API_BASE_URL` to the new Render URL for **Production**. Nothing changes until the next build.
2. Merge the pull request into `main`. Vercel builds the new page, which uses the new API.
3. New Render service: change the branch to `main`.
4. Repeat the click-through on the live site.
5. Old Render service: **suspend** it, so it uses none of the free hours. Delete it once the new site has run well for a while.

Existing accounts and books are not moved: the database is new, so everyone signs up again. Keep the old Neon project until you are sure nobody needs that data.

## Going back
There is no quick way back to Django, and that was accepted (21 Dec 2026): the address the old page calls (`bookies-backend-91ab`) no longer answers, and its database was paused. So problems after the launch are fixed in the new app. For a bad release later on, Render and Vercel can both roll back to their previous deployment.

## What to expect on the free plan
Rehearsed on 15 Dec 2026 in a Linux container limited to Render's free size (512 MB, 0.1 CPU), with the 5 MB test book:

| | Result |
|---|---|
| Highest memory, six uploads in four formats | 326 MB (without Gemini calls) |
| Server start | 22 s, plus Render's own wake-up time |
| Processing the TXT book | **7.5 min** (about 15 s on the laptop) |
| Other requests during that time | median 0.2 s, at most 0.8 s |

On Render itself (21 Dec 2026), a 108,000-word EPUB took 6 to 7 minutes, faster than the rehearsal predicted (10 to 11).

- The upload time is the embedding model's own work, about 44 s of full CPU. Changing the number of threads or the batch size did not help.
- Render gives all free services together 750 hours a month, about one service that never sleeps. Don't keep both the old and the new service awake with an uptime monitor.
