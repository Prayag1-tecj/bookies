# 013. The planned vector index would have lost results

**Status:** Avoided in Phase 5 (no index added) | **Found:** 15 Dec 2026, while testing the plan for pgvector search

## Symptom
The plan called for an HNSW index to speed up vector search. In a test with 200 books, forcing Postgres to use it found almost none of the right passages: **recall 0.01**, and some questions got **0 results** instead of 5.

## Root cause
The index covers the chunks of *all* books. Postgres asks it for the ~40 nearest chunks overall, and only then applies `WHERE book_id = ...`. With many books, most of those 40 belong to someone else's book. It gets worse when users upload the same book.

## Fix
No vector index. The ordinary `book_id` index already narrows a search to one book, about 156 chunks, and Postgres compares all of them exactly.

## Result
Top 5 of one book, 200 different books (31,200 chunks), local database, median of 90 searches:

| | Time | Recall@5 | Fewest results |
|---|---:|---:|---:|
| **Exact, `book_id` index only** | **2.1 ms** | **1.00** | **5** |
| HNSW forced | 2.5 ms | 0.01 | 0 |
| HNSW forced, with pgvector's `iterative_scan` | 8.8 ms | 0.64 | 5 |

Left to choose, Postgres never used the HNSW index. It still had a cost: writing one book's chunks took about 130 ms instead of 61 ms, and the index was a third of the table's 182 MB.

These were synthetic books (one real book plus random noise), so the exact recall will differ with real ones. The cause is the same.

**When to add one:** for searches across many books at once, or a book with tens of thousands of chunks.

## Concept
- **Pre-filter vs post-filter:** an approximate index that filters afterwards can return too few results.
- **Exact vs approximate search (ANN):** HNSW trades accuracy for speed. With 156 rows there is no speed to gain.
- **Every index has a price:** slower writes and more storage. Measure before adding one.

## How I'd say it
"I planned an HNSW index for vector search, but tested it first. Each search is limited to one book, and HNSW filters after searching, so with 200 books it lost nearly all the right results. An exact scan of one book takes 2 ms with perfect recall, so I left the index out."
