# Django vs FastAPI + pgvector: the Results

**Date:** December 15, 2026
**Category:** Performance Comparison
**Status:** Measured on a local database. The FastAPI backend is live since December 21, 2026. The comparison uncovered a reliability problem, which is fixed (section 4).

## 1. How it was measured

The "before" numbers are the [Django baseline](002-django-baseline.md). The "after" numbers use the same laptop, the same local PostgreSQL 17 server, the same 78k-word book and the same 30 questions, with one warm-up and three measured runs. Uploads and answers were timed by the same script, `evaluation/benchmark_http.py`, through the public API.

Two differences from the baseline:
- **Answer times were measured again for Django too**, right after FastAPI. Gemini's speed changes a lot during a day, so the morning's numbers would not be a fair comparison.
- **Retrieval is shown for 5 and for 12 passages.** FastAPI uses 12 small passages, which is about as much text as Django's 5 large ones.

Code: Django `064ea5a` (rerun from `e86744b`, same Django code). FastAPI `4ac8c65` for retrieval, uploads and memory, `e86744b` for full answers, and `0f0b483` for streamed ones.

## 2. Results

| | Django | FastAPI | |
|---|---:|---:|---|
| **Finding the passages**, median | ≈ 750 ms | **≈ 15 ms** | about 50 × faster |
| Finding the passages, p95 | 840–875 ms | **16–18 ms** | |
| **Right passage found** (same amount of text) | 0.60 | **0.92** | see the note on noise |
| Right passage found, top 5 of each | 0.60 | 0.64 | about the same |
| MRR@5 | 0.36 | 0.37 | about the same |
| **Server peak memory** | 1,884 MB | **374 MB** | Render's free plan has 512 MB |
| Server start-up | 15.3 s | **2.8 s** | the model now loads on first use |
| **Upload until ready**, PDF | 22.4 s | **15.7 s** | 30 % faster |
| Upload until ready, EPUB | **8.9 s** | 14.9 s | **slower** |
| Upload until ready, DOCX | **9.7 s** | 14.9 s | **slower** |
| Upload until ready, TXT | **8.7 s** | 14.3 s | **slower** |
| **Question → full answer**, median | 3.8 s | 2.9 s | answered questions only; mostly Gemini's time |
| **Question → first words**, median | no streaming | **1.3 s** | 30 questions |
| **Questions answered** while Gemini was busy | 60 of 60 | 40 of 40 | after the fixes in section 4; 30 of the 40 streamed |

**Noise:** with only 25 labelled questions, shifting where the text is cut moves the first score a lot. Averaged over 10 different cuts it went from 0.63 to about 0.89, which is the safer claim ([details](../bug-fixes/012-eval-noise.md)).

**Answer time is weak evidence.** FastAPI saves about 0.7 s of retrieval per question, and the measured gap is about 0.9 s. But single answers took between 1.5 and 19 s that hour. Django's own median was 6.1 s in the morning, then 3.8 s and 3.3 s in the afternoon, with the same code.

## 3. Which change did what

| Step | Finding passages | PDF upload (pipeline) | TXT upload (pipeline) | Right passage found |
|---|---:|---:|---:|---:|
| Django baseline | ≈ 750 ms | 23.1 s | 8.6 s | 0.60 (top 5) |
| New ingestion: pypdfium2, fastembed, batched inserts (Phase 4) | not measured | 5.7 s | 4.8 s | not measured |
| Search inside Postgres with pgvector (Phase 5) | 11 ms | unchanged | unchanged | 0.60 (top 5) |
| Smaller chunks that follow headings (Phase 7) | 16 ms | 15.2 s | 16.2 s | 0.92 (top 12) |
| **Final run** (Phase 8.5) | **15 ms** | **14.6 s** | **13.0 s** | **0.92 (top 12)** |

1. **Retrieval and memory:** Django loaded every chunk, and the whole book text once per chunk, about 75 MB per question. Now Postgres compares the vectors and returns only the best passages.
2. **Uploads:** Phase 4 made every format faster. Phase 7 gave most of that back on purpose: the old chunks were longer than the embedding model can read, so much of each chunk was never searchable. Three times as many chunks take three times as long to embed. Uploads now run in the background with a progress display, so the reader doesn't wait on the request.
3. **Streaming** doesn't make the answer finish sooner. It shows the first words after about 1.3 s instead of nothing for about 3 s.

Most of the gain comes from **how the data is accessed**, not from replacing Django by FastAPI.

## 4. What the comparison uncovered

Gemini was overloaded that afternoon and often replied `503 UNAVAILABLE`. In the first run, 26 of FastAPI's 40 questions failed.

**Cause:** Django's old Gemini library repeats such requests by itself, for up to 10 minutes. The new `google-genai` library doesn't unless you ask for it. The migration had silently lost the retries.

**Fixed in two steps:**

| FastAPI version | Questions answered |
|---|---:|
| No retries | 14 of 40, streamed 5 of 10 |
| Retries for up to 12 s | 35 of 40, streamed 6 of 10 |
| Longer retries, and a streamed answer can start over | **10 of 10, streamed 30 of 30** |

The second step matters most, because the React app uses streaming. Gemini can also break off **after the first words**, when a plain retry is not possible: the reader already has the beginning of another answer. The server now asks again and sends a `restart` event, and the page replaces the old text. In the last run this happened to 5 of the 30 streamed questions. All 5 were completed, in 5 to 7 s instead of about 3.

Gemini's load changes by the minute, so the three runs did not meet the same conditions. The 5 recovered answers are the direct evidence: without the fix, each would have been an error. The 10 unstreamed questions needed no retry that time, so their longer retry window is covered by tests only.

Details: [bug-fixes/016](../bug-fixes/016-lost-gemini-retries.md).

## 5. Limits of these numbers

- One laptop, one book, a local database and one user at a time. The cloud numbers will differ and are measured after going live.
- Memory is the Windows peak of the server process. Linux on Render may differ.
- For the 5 answers that started over, the first-words time is that of the first attempt.
- The scores say whether the right passage was *found*, not whether the answer was *good*.
