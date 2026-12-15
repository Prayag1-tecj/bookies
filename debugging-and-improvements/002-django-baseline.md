# Django Baseline: Measuring Bookies Before the FastAPI + pgvector Migration

**Date:** December 15, 2026
**Category:** Performance Baseline
**Status:** Complete. These are the "before" numbers for the migration.

## 1. Objective

Before changing anything, measure the current Django app, so that every improvement from the FastAPI + pgvector migration shows up as a number. The same book, questions, machine and scripts will be rerun on the FastAPI backend afterwards.

## 2. Setup

| Item | Value |
|---|---|
| Code | Django backend, git commit `064ea5a` (branch `migrate/fastapi`) |
| Database | Local Docker: PostgreSQL 17.12 + pgvector 0.8.7 (no network hop) |
| Machine | Windows 11 laptop, Python 3.14.5 |
| Book | 78k-word test book, 156 chunks, uploaded as PDF, EPUB, DOCX and TXT (same text) |
| Questions | 30 fixed questions (25 with labelled relevant passages) |
| Embedding model | `all-MiniLM-L6-v2` (sentence-transformers) |
| Answer model | Gemini (free tier) |
| Protocol | 1 warm-up run plus 3 measured runs. Medians and p95 are reported. |

Tools (see `evaluation/README.md` §5):

- **`evaluate_rag`** measures retrieval time per stage, plus Hit Rate@5 and MRR@5.
- **`benchmark_ingestion`** measures upload time per stage, for each file format.
- **`benchmark_http.py`** measures what a user experiences, through the public API only. The same script will run unchanged against FastAPI.

The whole run used about 40 Gemini calls and no cloud database at all.

## 3. Results (local database)

### 3.1 Retrieval: finding the relevant passages for one question

| Metric (3 measured runs × 30 questions) | Result |
|---|---:|
| Retrieval median | **≈ 750 ms** (run medians 751, 755, 791) |
| Retrieval p95 | **≈ 840–875 ms** |
| Database fetch (median) | 678–716 ms (**about 90 % of retrieval**) |
| Similarity scoring and sort (median) | ≈ 61 ms |
| Query embedding (median) | ≈ 13 ms |
| Chunks scanned per question | 156 (every chunk, every time) |
| **Hit Rate@5** | **0.60** |
| **MRR@5** | **0.36** |

Hit Rate@5 and MRR@5 are identical in all four runs, and identical to the earlier cloud run. Retrieval quality doesn't depend on the database's location, so these two numbers are the fixed quality bar for the migration.

### 3.2 Answering a question over HTTP (what the user waits for)

| Metric (10 questions × 3 measured runs) | Result |
|---|---:|
| Question → answer, median | **6.08 s** |
| Question → answer, p95 | **7.94 s** |
| Fastest / slowest | 2.61 s / 8.37 s |
| First question after server start | 3.79 s |
| Success rate | 100 % (40 of 40) |
| Answers slower than the frontend's 30 s timeout | 0 |

Retrieval accounts for about 0.75 s of this. The remaining roughly 5 s is mostly Gemini generation. This split is an estimate: the HTTP benchmark doesn't time the stages inside the server.

### 3.3 Uploading a book

Server-side pipeline, median of 3 runs:

| Format | Total | Extract text | Embed | DB writes | Chunk |
|---|---:|---:|---:|---:|---:|
| PDF (4.9 MB) | **23.1 s** | 13.8 s | 6.9 s | 1.9 s | 8 ms |
| EPUB | 9.3 s | 0.3 s | 7.1 s | 1.9 s | 8 ms |
| DOCX | 9.4 s | 0.6 s | 6.8 s | 1.9 s | 8 ms |
| TXT | 8.6 s | 0.003 s | 6.7 s | 1.9 s | 9 ms |

Over HTTP, which is what the user sees, the medians are 22.4 s (PDF), 8.9 s (EPUB), 9.7 s (DOCX) and 8.7 s (TXT).

### 3.4 Resources

| Metric | Result |
|---|---:|
| Server start-up to first healthy response | **15.3 s**. The embedding model loads during start-up, which is why the ingestion benchmark shows 0 ms for the model load. |
| Server peak memory during the HTTP run | **≈ 1,884 MB** (Windows peak working set) |
| Ingestion process peak memory | ≈ 763 MB |

## 4. Findings

1. **The database over-fetch is still the biggest retrieval cost, even locally.** Django's chunk query joins each chunk to its document, so it pulls the **entire book text (469 KB) once per chunk**: 156 × 469 KB ≈ **75 MB per question**. Locally this costs about 0.7 s per question, around 90 % of retrieval. Over the network to the cloud database it cost about 6 s. The fix is the migration's core change: pgvector does the similarity search inside the database, and only the top-k chunk texts come back.
2. **Memory is the real production risk.** The server peaked at about 1.9 GB while answering questions, because each question loads 75 MB of duplicated text into Python objects. Render's free plan allows 512 MB. Fixing the over-fetch and swapping PyTorch for a lighter embedding runtime (fastembed) are both needed.
3. **For PDFs, upload time is mostly text extraction (60 %).** For the other formats, embedding dominates (about 7 s). With the database on the same machine, writes cost only 1.9 s. On the cloud database the same 314 separate INSERTs took 75–94 % of a 100 s upload, so batched writes still matter in production.
4. **Answer time is dominated by Gemini once retrieval is fixed.** Even a perfect retrieval would leave answers at about 5 s. Streaming the answer is the lever for how fast it *feels*.

## 5. Cloud context: the earlier run on Neon

An earlier attempt ran the same tools against a Neon (cloud Postgres, free tier) branch:

| Metric | Neon (cloud) | Local Docker |
|---|---:|---:|
| Retrieval median / p95 | 6.1 s / 8.6 s | 0.75 s / ≈ 0.85 s |
| Share of retrieval spent in the DB fetch | ≈ 98 % | ≈ 90 % |
| Upload (78k-word PDF) | ≈ 102–112 s | 23 s |
| Hit Rate@5 / MRR@5 | 0.60 / 0.36 | 0.60 / 0.36 |

Local and cloud timings are **not** directly comparable, because the network hop is the difference. The migration's before/after comparison will use the local numbers only.

### The incident

Partway through the cloud HTTP benchmark, Neon began refusing every connection: the project had exceeded its free monthly data transfer. About 130 questions × 75 MB came to roughly 9–10 GB, well above the 5 GB allowance. A Neon branch isolates the **data** but shares the project's **quota**, so production went down as well.

**Lessons:**

- Estimate a test's data transfer, compute and API calls against the free-tier limits before running it.
- An isolated copy doesn't mean isolated limits.
- Run heavy benchmarks on a local database. This report's numbers come from one.

## 6. What happens next

The FastAPI + pgvector backend will be measured with the identical scripts, book and questions. The targets:

- retrieval well under 100 ms with the same or better Hit Rate@5 / MRR@5;
- server memory under 512 MB;
- faster uploads through batched writes.

Most of the expected speed-up comes from fixing **data access**, not from switching frameworks.
