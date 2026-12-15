# Bookies: Django → FastAPI + pgvector migration plan

**Started:** 14 December 2026
**Branch:** `migrate/fastapi` (merged into `main` only at the end)
**Budget:** $0. Every tool and service below is free.

---

## The ground rules

1. **The live site keeps working the whole time.** Render deploys from `main`, so all the work happens on the `migrate/fastapi` branch. `main` is only touched at cutover (Phase 9).
2. **The frontend is not rewritten.** The new backend keeps the same URLs and the same JSON shapes, so the React app works without changes. The only exception is optional and called out in Phase 7.
3. **Develop on a local database, launch on a fresh cloud one.**
   - All development and benchmarks run on a local PostgreSQL 18 with pgvector. Heavy tests then cost no cloud quota.
   - At go-live (Phase 9), the app gets a **brand-new** free cloud database: Supabase, or Neon under another account.
   - The old Neon data (5 test users, 6 test books) isn't carried over, so FastAPI gets a clean schema of its own.
4. **We push to GitHub after every real step.** Each step is a small commit, pushed straight away, with a clear message.
5. **We measure before and after.** The `evaluate_rag` harness and the 29-second baseline from `debugging-and-improvements/001` let us prove the speed-up.

6. **Never block the event loop.** Endpoints that touch the database, run embeddings or call Gemini synchronously are written as plain `def`, not `async def`. FastAPI runs `def` endpoints in a thread pool, so one slow call can't freeze the whole server. We only use `async def` where everything inside is truly async.

## Decisions made

- **One backend, one switch-over, not Django and FastAPI running side by side in production.** The backend is only about 1,000 lines with one developer. Running both would mean two Render services (twice the cold starts on the free plan), a frontend that calls two different base URLs, two ORMs writing the same tables, and shared login handling. Building on a branch with the same API, a staging service and a one-click rollback gives the same safety with much less work.
- **FastAPI, not Django Ninja.** Django Ninja (Django plus Pydantic) would be a smaller change. The goal here is a FastAPI backend with pgvector, though, and the whole backend is small enough to move.
- **Vertical slices (`features/<name>/`), not one folder per technical layer.** The goal is a codebase that scales: features are added or changed on their own, the slices have clear boundaries, and ingestion can later be split into its own worker. Because each slice keeps its own models, everything a feature needs is in one place.
- **Every upload is converted to Markdown.** The pipeline is "any file → Markdown → chunks → embeddings", so there's one chunker and the document's structure (headings, pages) is kept. A newer format is being researched; it can be swapped in at that one step if it beats Markdown on our evals.
- **Measure before and after.** Phase 0.5 takes a baseline of the Django app. Phase 8.5 reruns the identical suite on FastAPI and publishes the comparison.
- **Sync SQLAlchemy first.** It's simpler to learn and safe because of rule 6. If we ever need more concurrency, moving to async SQLAlchemy with asyncpg is a contained change.

## The free stack

| Need | Free choice | Free-tier limit to keep in mind |
|---|---|---|
| Dev database + vectors | **Local PostgreSQL 18** with **pgvector 0.8.7**, built from source with the free VS Build Tools | No limits, and no cloud traffic. |
| Production database | **Supabase** or **Neon** free plan, a fresh project, with pgvector enabled | About 0.5 GB of storage and **about 5 GB of data transfer a month**. Going over pauses the *whole project*, branches included. That happened once, in Phase 0.5. |
| Backend hosting | **Render free web service** (already used) | 512 MB RAM, sleeps after 15 minutes of no traffic, 750 hours a month. |
| Frontend hosting | **Vercel** (already used) | No change needed. |
| LLM | **Gemini 2.5 Flash, free tier** (already used) | Requests per minute and per day are rate-limited. |
| Embeddings | **fastembed** running the same `all-MiniLM-L6-v2` model | Runs on ONNX instead of PyTorch, so it needs far less RAM. Still 384 dimensions. |
| CI | **GitHub Actions** | Free for public repos, and 2,000 minutes a month for private ones. |

**Why fastembed:** PyTorch alone uses hundreds of MB, and Render's free plan gives only 512 MB in total. fastembed runs the same MiniLM model without PyTorch, so the server is much less likely to crash from running out of memory. It also starts faster.

## The new backend layout: vertical slices

It goes in a new folder, `backend-fastapi/`, next to the old `backend/` so we can compare the two while we work. At cutover it gets renamed to `backend/`.

**What vertical slicing means here:** the code is grouped by **feature**, not by technical layer. Each feature (a "slice") holds its own endpoints, schemas, database models and logic. To change how chat works, you open `features/chat/` and nothing else.

```
backend-fastapi/
├── app/
│   ├── main.py                  # creates the app, mounts each slice's router
│   ├── core/                    # shared, feature-free code only
│   │   ├── config.py            # settings from .env
│   │   ├── db.py                # engine, session, Base
│   │   ├── security.py          # password hashing + JWT
│   │   └── deps.py              # get_db, get_current_user
│   └── features/
│       ├── auth/                # register, login, refresh, profile
│       │   ├── router.py  schemas.py  models.py  service.py
│       ├── books/               # upload, list, detail, delete
│       │   ├── router.py  schemas.py  models.py  service.py
│       ├── ingestion/           # file → text → chunks → embeddings
│       │   ├── pipeline.py      # runs the steps in order
│       │   ├── chunker.py
│       │   ├── embedder.py      # fastembed
│       │   ├── models.py        # Document, Chunk, ChunkEmbedding (pgvector)
│       │   └── extractors/      # one file per format, plus registry.py
│       │       ├── registry.py  pdf.py  epub.py  docx.py  txt.py
│       ├── retrieval/           # question → top-k chunks (pgvector)
│       │   └── service.py
│       └── chat/                # sessions, history, ask, ask/stream
│           ├── router.py  schemas.py  models.py  service.py  llm.py
├── alembic/
├── tests/                       # mirrors features/: tests/auth, tests/books, ...
└── requirements.txt
```

**Slice rules:**
1. **A slice exposes a small public interface and keeps the rest private.** Other slices call `retrieval.service.search(book_id, question, k)` or `ingestion.pipeline.ingest(book)`. They never reach into another slice's internals or query its tables directly.
2. **`core/` holds only shared, feature-free code:** config, the database session, security and dependencies. No business logic lives there.
3. **Dependencies go one way:** `chat → retrieval → ingestion's tables`, and `books → ingestion`. Nothing points back up that chain, so there are no import cycles.
4. **Each slice has its own tests.**

**Adding a new file format takes one file.** Every extractor registers itself for a file extension (`@register("pdf")`). Supporting a new format means adding `extractors/<format>.py` and putting its extension on the allowed list. A new format you're researching will plug in here.

**Why this helps the project scale:**
- **The codebase scales.** Features can be added, changed or deleted on their own, and several people could work on different slices without conflicts.
- **The system can scale later.** Slices already have clear boundaries, so the heavy one, `ingestion`, could move into a separate background worker (a queue plus a worker process) without touching auth, books or chat. That's how you'd handle many uploads at once.
- **Honest note:** slicing organises the code. Speed under load comes from the other parts of this plan: a stateless API that can run as several copies, searching inside Postgres, and moving ingestion off the request.

How Django pieces map to FastAPI:

| Django | FastAPI |
|---|---|
| Django app (`apps/books`) | a feature slice (`features/books`) |
| `models.py` | SQLAlchemy models in each slice's `models.py` |
| serializers | Pydantic schemas in each slice's `schemas.py` |
| `APIView` classes | functions in each slice's `router.py` |
| `urls.py` | the slice's `APIRouter`, with its own prefix |
| `IsAuthenticated` | a `get_current_user` dependency |
| `manage.py migrate` | `alembic upgrade head` |
| simplejwt | PyJWT plus our own small token code |
| management commands | plain Python scripts in `scripts/` |

---

## The phases

### Phase 0: Preparation and safety
**What:** Set up a safe place to work. Nothing in the app changes yet.
- Create the `migrate/fastapi` branch and commit this plan.
- Set up a dev database:
  - *First attempt:* a Neon `dev` branch. It was abandoned after the benchmark used up the project's free data transfer (see Phase 0.5).
  - *Now:* a local `bookies_dev` database on PostgreSQL 18, with pgvector built from source.
  - Its address goes in the git-ignored `backend/.env.dev`, with `DB_SSL_REQUIRE=False`.
- Convert `backend/requirements.txt` from UTF-16 to normal UTF-8.

**Why:** experiments never touch production, and on a local database they cost nothing.
**Push:** `docs: add FastAPI migration plan`, then `chore: convert requirements.txt to UTF-8`.

### Phase 0.5: Baseline evals of the current Django app
**What:** Measure today's product before changing anything, so every later improvement is a number and not a feeling. Everything runs against the local `bookies_dev` database, on the same machine, with the same book and the same questions. That is exactly how it will be rerun after the migration.

> **Lesson learned:** the first attempt ran against a Neon branch. Every question downloaded about 75 MB (the over-fetch bug), and about 130 questions used up the project's free 5 GB a month of data transfer. Neon then paused the whole project, *production included*. Rule from now on: **estimate the cloud cost of a test (data transfer, compute, API calls) before running it**, and run heavy tests locally.

| Area | What we measure | Tool |
|---|---|---|
| **Upload** | Total upload time per file. Time for each stage: extract text, chunk, embed, write to the database. Number of chunks produced. Done for PDF, EPUB, DOCX and TXT. | New `evaluation/benchmark_ingestion` script |
| **Answering** | Time from sending a question to receiving the answer, as the user experiences it over HTTP (median and p95). Split into question embedding, database fetch, scoring, and Gemini time. | New `evaluation/benchmark_http.py`, plus the existing `evaluate_rag` |
| **Retrieval quality** | Hit Rate@5 and MRR@5, on the existing private set of 30 questions (25 with labels). | Existing `evaluate_rag` |
| **Resources** | Peak server memory (Render's free plan allows 512 MB), and cold start: time from starting the server to its first answer, including loading the model. | Measured during the runs above |

- **`benchmark_http.py` is the key tool.** It only talks to the API, so the *same script* runs against Django now and FastAPI later. That works because the API stays identical, so the comparison is fair. It uses a dedicated test account on the `dev` database only.
- **Run protocol** (from `evaluation/README.md`): one warm-up run, then 3 measured runs. Report the median and p95. Record cold (first) requests separately. Save the git commit and the environment with each result.
- **Gemini free tier:** each full run is about 30 Gemini calls, which fits within the daily free quota.
- **Result files** go in `evaluation/results/` (git-ignored). Only the summary numbers get published.

**Why:** it makes the before/after comparison trustworthy, and it gives you real numbers for your profile.
**Push:** `test(eval): ingestion and HTTP benchmarks`, `docs: Django baseline results` (written to `debugging-and-improvements/002-django-baseline.md`)

### Phase 1: FastAPI skeleton
**What:** A minimal FastAPI app with the `core/` folder (config, database setup, dependencies) and an empty `features/` folder. It answers `GET /api/health/` exactly as Django does today and allows CORS for the Vercel and localhost origins.
**Why:** it proves the foundation runs, and fixes the slice structure before any feature code exists.
**You'll learn:** how a FastAPI app starts, what uvicorn is, and the automatic docs page at `/docs`.
**Push:** `feat(api): FastAPI skeleton with health check`

### Phase 2: Database layer (fresh schema)
**What:** A clean schema of our own, created by Alembic from the first migration. Each table lives in the `models.py` of the slice that owns it:

| Slice | Tables |
|---|---|
| `auth` | `users` (plan and usage counters included, so no separate profile table) |
| `books` | `books` |
| `ingestion` | `documents`, and `chunks` with the embedding as a `vector(384)` column right on the chunk |
| `chat` | `chat_sessions`, `chat_messages` |

The first Alembic migration also runs `CREATE EXTENSION IF NOT EXISTS vector`.

**Usage limits must carry over unchanged.** They let many people try the app on free tiers. Keep them in one place, `app/core/limits.py`, and give each one a test in Phase 8. The `users` table keeps `plan`, `books_uploaded`, `questions_today`, `storage_used_mb` and `last_reset_date`.

| Limit | Value | Checked in | Response when exceeded (keep it identical) |
|---|---|---|---|
| Books per user (deleting a book frees a slot) | 3 | books upload | 400 `{"error": "Book upload limit reached"}` |
| File size | 5 MB | books upload | 400 `{"error": "File exceeds 5 MB limit"}` |
| Questions per day | 50 | chat ask, checked before calling Gemini | 403 `{"error": "Daily question limit reached"}` |

A failed answer doesn't count against the limit, as today (Phase 7 makes the counting race-free). The profile endpoint keeps returning `plan`, `books_uploaded`, `questions_today` and `storage_used_mb`.
**Why:** production starts on a fresh database, so we don't have to copy Django's table layout. Storing the embedding directly on the chunk removes a join and a whole table.
**You'll learn:** ORM models, database sessions, and what Alembic migrations are.
**Push:** `feat(db): SQLAlchemy models + initial Alembic migration`

### Phase 3: Authentication (`features/auth`)
**What:** Rebuild register, login, refresh and profile:
- Login returns `{access, refresh}` exactly as simplejwt did.
- A `get_current_user` dependency protects private routes.
- New users start with the default plan and zeroed counters (this replaces the Django signal).
- Passwords are hashed with a standard, well-tested algorithm (`pwdlib` with Argon2, or bcrypt). Tokens are HS256 JWTs signed with PyJWT, with `exp` and `token_type`.
- The production database is fresh, so there are no old Django passwords or tokens to stay compatible with. Everyone registers on the new app.

**Why:** every other endpoint needs to know who is calling it.
**Push:** `feat(auth): register/login/refresh/profile`

### Phase 4: Ingestion and books (`features/ingestion`, `features/books`)
**What:**
- **Ingestion slice:**
  - **Convert every upload to Markdown.** Each format gets a converter in the registry that turns the file into Markdown, keeping its structure:
    - headings and chapters become `#` and `##`;
    - page numbers are kept as `<!-- page 12 -->` markers;
    - lists and tables stay as Markdown.

    The rest of the pipeline only ever sees Markdown. Candidate tools, all free:
    - **markitdown** (Microsoft, MIT license; handles PDF, DOCX, EPUB and more);
    - or small converters of our own using pypdf, python-docx, and ebooklib with markdownify.

    We pick whichever scores better on the eval set. **Decided in Phase 4:** our own small converters, with `pypdfium2` for PDFs. Quality is level with markitdown, it is about 55 times faster on the test PDF, and it keeps chapters and page numbers (`bug-fixes/011`). Ruled out:
    - `ebooklib`: also AGPL, so the EPUB converter reads the zip file itself;
    - `pymupdf4llm`: its AGPL license clashes with this project's MIT license;
    - `docling`: needs PyTorch models, which won't fit in 512 MB of RAM.
  - The Markdown text is stored in `documents.markdown`.
  - The new format being researched can later become one more converter, or replace Markdown at this single step.
  - Port the chunker (it's made Markdown-aware in Phase 7).
  - Switch embeddings to fastembed (same model, same 384 dimensions).
  - `pipeline.ingest(book)` is the slice's one public entry point.
- **Books slice:** rebuild upload, list, detail and delete with the same limits (3 books, 5 MB). The allowed file types come from the extractor registry instead of a hard-coded list. Upload calls `ingestion.pipeline.ingest(book)`.

**Why:** this is the "feed a book into the system" half of RAG. Keeping ingestion as its own slice is what later lets it become a separate worker and lets a new file format drop in.
**Push:** `feat(ingestion): extractor registry, chunker, fastembed pipeline` and `feat(books): upload/list/detail/delete`

### Phase 5: pgvector, the main speed-up (`features/retrieval`)
**What:**
- Ingestion writes chunks and their vectors in **batches**, not one INSERT per row. The baseline spent 75–94% of upload time on one-by-one writes.
- **No HNSW index** (changed in Phase 5; the plan first included one). Each search covers one book, about 156 chunks. Comparing them all takes 2 ms and is exact, while HNSW filters by book only after searching and loses results. Measured in `bug-fixes/013`.
- Retrieval becomes a single SQL query that returns only the 5 best chunks, and never the book text:
```sql
SELECT id, chunk_index, content FROM chunks WHERE book_id = :id
ORDER BY embedding <=> :question_vector LIMIT 5;
```
**Why:** today Django downloads every vector *and the whole book's text once per chunk*, about 75 MB per question, and compares the vectors one by one in Python. Postgres can find the closest five itself.
**Measure:** rerun the Phase 0.5 retrieval eval. This is checkpoint 1 in Phase 8.5.
**Push:** `perf(ingestion): batch chunk and vector writes`, `feat(rag): SQL vector search`

### Phase 6: Chat and Gemini (`features/chat`)
**What:** The chat slice gets answers only through `retrieval.service.search()` and its own `llm.py`. It never queries chunks directly.
- Rebuild sessions (create, list, delete), history, and `ask`, with the same 50-questions-a-day limit.
- Move from the deprecated `google-generativeai` library to the new `google-genai` (free, and the same Gemini 2.5 Flash model).
- Handle an empty or safety-blocked Gemini reply explicitly with a clear message, instead of letting it fall into the generic 503 error.

**Checkpoint:** run the React frontend locally against the FastAPI backend and click through everything: register, upload, chat and delete.
**Push:** `feat(chat): sessions, history and ask endpoints`, `refactor(llm): migrate to google-genai SDK`

### Phase 7: Fixes found during the review
One small commit each, measured where that makes sense:
1. **Better, Markdown-aware chunks** (done; results in `bug-fixes/006`; Gemini now gets 12 chunks instead of 5, the same amount of text)**:**
   - Split at headings first, so a chunk never straddles two chapters.
   - Then cut into pieces of about 200 words with a 40-word overlap. Today's 500-word chunks are cut off at the model's 256-token limit, so most of each chunk is never embedded.
   - Each chunk keeps its heading path and page number in new nullable columns, added with an Alembic migration. These make answers like "Chapter 3, p. 41" possible later.
   - Re-embed the existing books, then rerun the Hit Rate and MRR evals. Compare averages over several chunk offsets, not single runs (`bug-fixes/012`).
2. **Daily limit reset** (done)**:** reset `questions_today` when the date changes, using the `last_reset_date` field that exists but is never used. (Today the "daily" limit never resets, so it is really 50 questions per account, ever.) Make the check and the increment one atomic SQL `UPDATE ... WHERE questions_today < 50`, run before Gemini, so two questions sent at the same moment can't get past the limit. If the answer then fails, give the question back (decrement), so a failed answer still doesn't count.
3. **Stop storing uploaded files** (done; `file` in the upload response is now an empty string)**:** extract the text from a temporary file, then discard the file. Render's free disk is wiped on every restart anyway, and the text is already safe in Postgres.
4. **Streaming answers** (done, with one change: the answer is written in its own thread, so it is saved and counted even if the reader leaves)**:** a new `POST /api/chat/ask/stream/` endpoint using Server-Sent Events. Gemini's words appear as they are generated instead of after the full wait. The old `/ask/` endpoint stays, and the full answer is still saved to the database when the stream ends. This is free and already on the README roadmap.
5. **Background processing with a progress screen** (done, with three changes: our own one-at-a-time worker instead of FastAPI's background tasks; the stage is a separate field, so `status` keeps its old values; no `CHUNKING` stage, because it takes 0.03 s)**:**
   - The upload returns immediately with status `PROCESSING`.
   - Ingestion runs in a FastAPI background task, which is free and needs no extra service.
   - It records its current stage on the book: `CONVERTING`, then `CHUNKING`, then `EMBEDDING`, then `READY`.
   - The frontend polls `GET /api/books/<id>/` every few seconds and shows "Processing your document: converting to Markdown…" and so on.
   - Because ingestion is a separate slice, this background task can later become a real queue and worker without other changes.
6. *(Moved to Phase 11)* **Conversation memory:** Mentor mode needs it, so it's built there.

**Push:** one commit per fix.

### Phase 8: Tests and CI
**What:** pytest tests per slice (one file each, such as `tests/test_auth.py`, plus `tests/test_app.py` for the parts working together), with Gemini mocked so tests cost nothing, plus a GitHub Actions workflow that runs them on every push.
**Why:** it catches breakage before it reaches the live site.
**Push:** `test: API tests`, `ci: GitHub Actions workflow`

### Phase 8.5: After evals and the before/after comparison
**What:**
- Rerun **exactly** the Phase 0.5 suite against FastAPI: same machine, same local Postgres, same book, same 30 questions, same run protocol.
- To attribute each gain to the change that caused it, also run the suite at three checkpoints along the way:
  1. after pgvector (Phase 5);
  2. after Markdown and the new chunking (Phase 7.1);
  3. after streaming (Phase 7.4), where we add time-to-first-word.
- Write `debugging-and-improvements/003-django-vs-fastapi-results.md` with a before/after table and a short explanation of each change. Add a short "Results" table to the README for your profile.
- After going live (Phase 9), take one quick measurement on the real deployment too, reported separately, because free-tier cold starts make cloud numbers noisy.

**Why:** a claim like "Retrieval went from 29 s to X ms, and Hit Rate went from A to B" is credible only when it's measured the same way twice.
**Push:** `docs: before/after eval results`

### Phase 9: Deployment and cutover
**What:** the exact settings are in [`deployment.md`](deployment.md).
1. Create the **fresh production database**: a new Neon project. The first build turns on pgvector and creates the tables.
2. Create a second free Render service that deploys `migrate/fastapi` against that database. Test it with the real frontend (a Vercel preview).
3. Go live: point Vercel's production build at the new service, then merge `migrate/fastapi` into `main`.
4. Smoke-test the live site.

The tested service *becomes* production, instead of changing the settings of the old one. What was tested is what goes live, and the old service stays untouched.

**Rollback:** Vercel's Instant Rollback to the previous page, which still calls the old Django service. Its old Neon database works again once Neon's monthly quota resets.
**Why:** the switch is short, and the live site is never left broken.
**Push:** the PR, then the merge.

### Phase 10: Clean-up
**What:**
- Delete the old `backend/` folder and rename `backend-fastapi/` to `backend/`.
- Once the new site has been stable for a while, delete the old Neon project. If you want to keep anything from it, export it first.
- Update `README.md` with the new stack and run instructions, and remove the links to docs that don't exist.

**Push:** `chore: remove Django backend`, `docs: update README for FastAPI`

---

## After the migration: new features

These come only after cutover and clean-up. Each one builds on the migrated pipeline and gets measured with the same eval suite.

### Phase 11: Mentor and Character modes (the original Bookies vision)
**What:** a chat session gets a **mode**:
- **Study:** today's factual Q&A about the book. This stays the default, so the existing API keeps working.
- **Mentor:** you describe a problem in your life, and the book's ideas get applied to *your* situation, with the passages they come from.
- **Character** (fiction only): talk to a character from the book, who answers in their own voice and with their own wisdom, based on what they say and do in the story.

**How:**
1. **A book profile, built once at upload** (a new step in the ingestion slice):
   - Gemini reads the book, chapter by chapter so it stays within the free-tier token limits.
   - It records: fiction or non-fiction; a summary; the key themes and lessons; and, for fiction, the main characters with their personality, way of speaking, key moments and real quotes.
   - This is stored in a new `book_profiles` table.
   - **Why:** life lessons come from the whole book, and five passages aren't enough to capture them.
2. **Query rewriting before retrieval:**
   - Someone writing "I keep giving up on the gym" won't match the book's wording.
   - So one extra Gemini call turns the problem into search queries by theme ("motivation", "identity-based habits", "consistency").
   - Then pgvector retrieves passages for each query.
3. **One prompt template per mode**, in `chat/llm.py`. Each template combines the book profile, the retrieved passages, recent conversation, and rules for the persona. Answers stay grounded: they quote or cite the book and don't invent events.
4. **Conversation memory** (moved up from the optional item in Phase 7): the last few messages, plus a running summary, because mentoring is a conversation, not single questions.
5. **API:**
   - `POST /api/chat/sessions/create/` takes optional `mode` and `character` fields, with `study` as the default.
   - New: `GET /api/books/<id>/profile/` returns the themes and characters.
   - The frontend gets a mode picker and, for fiction, a character picker.
6. **Safety and privacy:** these are required, because people will share personal problems.
   - The prompt says it's a reading companion, not a therapist.
   - If someone mentions self-harm or a crisis, it steps out of the persona, responds with care, and points to helplines (in India: Tele-MANAS, 14416).
   - The UI tells users that messages go to Gemini's free tier, and that they can delete a session at any time (that already exists).
7. **Evaluation:** there's no single right answer here, so we use an LLM judge (Gemini, free) with a fixed rubric, plus your own review of a sample:
   - Grounded in the book?
   - Applies the book to the user's problem?
   - Stays in character?
   - Safe?

**Slices:** no new slice is needed. The book profile goes in `ingestion`, and modes, prompts and memory go in `chat`.

### Phase 12: Multimodal RAG (figures, charts, tables, scanned pages)
**What:**
1. During ingestion, pull the images out of PDF, EPUB and DOCX files and skip tiny ones such as icons.
2. Gemini (free tier, and it understands images) describes each remaining image, and the description goes into the Markdown where the image was. Scanned pages get read into Markdown the same way, which doubles as OCR.
3. The normal pipeline then chunks, embeds and retrieves those descriptions like any other text.
4. When answering, if a retrieved chunk came from a figure, the image itself goes to Gemini along with the text.

**Rejected for $0 and 512 MB:**
- CLIP image embeddings: a second model won't fit in memory, and it handles diagrams poorly.
- ColPali page-image retrieval: it needs a GPU.

**Limits:**
- At most about 25 images per book, described in the background because of Gemini rate limits.
- Store descriptions only at first, with no image files, because the free database plans give about 0.5 GB.

**Slices:** one new file, `ingestion/vision.py`.
**Measure:** add figure questions to the eval set. They score 0% today.

## Risks and how we handle them

| Risk | What we do |
|---|---|
| Render free RAM (512 MB) runs out | fastembed instead of PyTorch, and the model is loaded once at startup. |
| Gemini free-tier rate limit | Keep the same polite error message, and mock Gemini in tests. |
| The cloud database sleeps and the first query is slow | Expected on the free tier. Measure warm requests separately, as `evaluation/README.md` already says. |
| A test uses up the free cloud quota and pauses production (it happened once) | Benchmarks run on the local database. Estimate the data transfer, compute and API calls before any cloud test. |
| A sync call inside `async def` freezes the server | Rule 6: blocking work goes in `def` endpoints. |
| Breaking the frontend | Same URLs and same response shapes, and a full click-through in Phase 6 before deploying. |
