# Bookies RAG Baseline Benchmark

This is a baseline harness for the existing Django RAG implementation. It records embedding time, database fetch time, similarity-scoring/sorting time, retrieval total, number of stored chunks scanned, and (optionally) Gemini generation and end-to-end pipeline time. It can also calculate Hit Rate@K and MRR@K when you label relevant passages.

## 1. Prepare a fixed evaluation set

1. Run Bookies locally with its existing database and a book already uploaded and processed.
2. Copy `questions.template.json` to `questions.json`.
3. Set `book_title` to the exact title in your database (or use `book_id`).
4. Add 20–30 questions from that book. Include factual questions, questions requiring multiple passages, details that are easy to confuse, and questions whose answer is not in the book.
5. For each answerable question, add one or more short, distinctive, exact quotes in `relevant_passages`. These labels are used to compute retrieval Hit Rate@K and MRR@K. For unanswerable questions, use an empty array. Keep this exact dataset unchanged for later comparisons.
6. Add a `gold_answer` to each item for later manual answer evaluation; the current script does not automatically score answer correctness or groundedness.

Avoid using private or copyrighted content you do not have permission to test. Do not commit real user data or API keys.

## 2. Run retrieval-only benchmark

From the `backend` directory with the same environment used by Bookies:

```powershell
python manage.py evaluate_rag --dataset ../evaluation/questions.json --output ../evaluation/baseline-retrieval.json --top-k 5
```

This does not call Gemini. It measures embedding and retrieval work inside the Django process.

## 3. Run full RAG timing (Gemini calls)

```powershell
python manage.py evaluate_rag --dataset ../evaluation/questions.json --output ../evaluation/baseline-full.json --top-k 5 --include-generation
```

This sends one Gemini request per question and may consume API quota or incur cost. Use a small set first. Check your API quota before running.

## 4. Repeatability protocol

- Run the same dataset on the same machine, database, Python environment, and model version.
- Run once as a warm-up, then run at least three measured times; retain all output JSON files.
- Compare medians and p95, not only averages. Treat the first request separately if it is much slower.
- Record date, git commit, dataset version/hash, hardware, Python/dependency versions, database location, and whether generation was enabled.
- Don't compare local timings against cloud timings as if they were equivalent.

## 5. Migration baseline tools (Django → FastAPI)

These tools take the "before" numbers for the FastAPI migration (`docs/fastapi-migration-plan.md`, Phase 0.5). After the migration, the identical runs give the "after" numbers.

| Tool | What it measures | Works on |
|---|---|---|
| `with_env.py` | Runs any command with the dev database's env file. It refuses to run if that file points at the production host. | any |
| `make_fixtures.py` | Makes TXT, DOCX and EPUB copies of one PDF, so every upload format is tested with the same text. | any |
| `manage.py benchmark_ingestion` | Upload pipeline time per stage: extract, chunk, embed, database writes. Also model load time and peak memory. | Django. The FastAPI version is `backend-fastapi/scripts/benchmark_ingestion.py`. |
| `backend-fastapi/scripts/evaluate_rag.py` | Retrieval time, Hit Rate and MRR. It uploads the test book itself and deletes it afterwards. | FastAPI. The Django version is `manage.py evaluate_rag`. |
| `benchmark_http.py` | What the user experiences over HTTP: server start-up, upload time per format, question → answer latency, success rate, answers slower than the frontend's 30 s timeout, and server peak memory. | **any backend with the same API** |

Dev-only setup. Run benchmarks only on a local database: one baseline run on a cloud free tier (Neon) used up its 5 GB/month data transfer and paused production.
- `backend/.env.dev` holds `DATABASE_URL` for the **local** dev database (and `DB_SSL_REQUIRE=False`), plus `BENCH_USERNAME` and `BENCH_PASSWORD` for a test account. This file is git-ignored.
- Results go to `evaluation/results/` and fixtures to `evaluation/fixtures/`. Both are git-ignored.

```powershell
# from the repo root
backend/venv/Scripts/python.exe evaluation/make_fixtures.py backend/media/books/<book>.pdf
backend/venv/Scripts/python.exe evaluation/with_env.py --env backend/.env.dev --guard-against backend/.env -- `
  backend/venv/Scripts/python.exe evaluation/benchmark_http.py --label django `
  --server-cmd "venv/Scripts/python.exe manage.py runserver 8010 --noreload" --server-cwd backend `
  --files evaluation/fixtures/<book>.pdf evaluation/fixtures/<book>.txt --qa-file evaluation/fixtures/<book>.pdf `
  --questions 10 --runs 3 --warmup 1 --delay 6
```

For FastAPI, use `--server-cmd "venv/Scripts/python.exe -m uvicorn app.main:app --port 8010" --server-cwd backend-fastapi`, and wrap the command in a second `with_env.py --env backend-fastapi/.env.dev`: the outer one supplies the test account, the inner one FastAPI's own database and key. Add `--stream` to ask through `/api/chat/ask/stream/`, which also times the first words.

Keep `--questions × (warmup + runs)` at or below 50: that's the daily question limit for each user. `--delay` keeps the run inside the Gemini free-tier rate limit, and it's left out of all timings.

## Metrics

- `embedding_ms`: time to encode the question.
- `database_fetch_ms`: time to fetch all embeddings for the book.
- `scoring_and_sort_ms`: cosine similarity calculations and ranking.
- `retrieval_total_ms`: question embedding + DB fetch + scoring/ranking.
- `generation_ms`: Gemini generation only (only with `--include-generation`).
- `end_to_end_ms`: retrieval plus generation, inside the Django process (only with `--include-generation`). This excludes browser/network/middleware overhead.
- `hit_rate_at_k`: fraction of labelled questions where at least one retrieved top-k chunk contains a labelled passage.
- `mrr_at_k`: mean reciprocal rank of the first retrieved chunk containing a labelled passage.

Passage matching is transparent exact normalized substring matching, not a semantic evaluator. If the chunking strategy changes, review labels carefully so they still identify the same relevant source passage.
