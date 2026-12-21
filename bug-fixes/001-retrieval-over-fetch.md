# 001. Every question downloaded about 75 MB (retrieval over-fetch)

**Status:** Fixed in FastAPI (Phase 5), live since 21 Dec 2026 | **Found:** Dec 2026

## Symptom
- One question took **6–8 s** just to find the relevant passages on the cloud database, and about 0.75 s locally.
- The server's memory peaked at about **1.9 GB**. Render's free plan allows 512 MB.

## Root cause
The query joined each chunk to its document. The document row holds the **whole book's text (469 KB)**, so it was downloaded once *per chunk*: 156 chunks × 469 KB ≈ **75 MB per question**. On top of that, all 156 vectors were compared one by one in Python.

```python
# apps/books/services/retrieval_service.py (Django)
embeddings = (ChunkEmbedding.objects
    .select_related("chunk", "chunk__document", "chunk__document__book")  # pulls document.raw_text
    .filter(chunk__document__book_id=book_id))

for item in embeddings:                                   # every chunk, every question
    similarity = cosine_similarity([question_vector], [item.embedding])[0][0]
    scores.append((similarity, item.chunk))
scores.sort(key=lambda x: x[0], reverse=True)             # sort all 156 to keep 5
```

## Fix
The vector sits on the chunk in a pgvector column, and Postgres returns only the 5 closest chunks, without the book text:

```python
# app/features/retrieval/service.py (FastAPI, shortened)
distance = Chunk.embedding.cosine_distance(question_vector)   # computed in the database
rows = db.execute(
    select(Chunk.chunk_index, Chunk.content, 1 - distance)
    .where(Chunk.book_id == book_id)
    .order_by(distance)
    .limit(5)
)
```

## Result
Same book, 30 questions, machine and local database (medians):

| Per question | Django | FastAPI |
|---|---:|---:|
| Finding the passages, total | ~750 ms | **11 ms** |
| Database, scoring and sorting | ~740 ms | **7 ms** |
| Embedding the question | 13 ms | 4 ms |
| Passage text and book text loaded | ~75 MB | **~15 KB** |
| Hit Rate@5 / MRR@5 | 0.60 / 0.36 | 0.60 / 0.36 |

All 30 questions return the same 5 passages in the same order. The server's peak memory fell from 1,884 MB to 374 MB in the full benchmark (Phase 8.5), where the later, smaller chunks put retrieval at about 15 ms. Not measured yet: the cloud database (6.1 s before).

## Concept
- **ORM over-fetching / N+1:** an ORM can quietly load far more data than you use. Check the SQL it generates.
- **Push computation to the data:** sort and filter in the database, not in Python.
- **Top-k:** to keep the best 5 of n, you don't need a full sort (O(n log n)). A heap (`heapq.nlargest`, O(n log k)) or a database `ORDER BY ... LIMIT` does it. A vector index (HNSW) avoids scanning every row, but it isn't always a win (013).

## How I'd say it
"Answers were slow and memory ran over the free plan. I profiled each stage: 90–98 % of the time went to one ORM query, whose join pulled the whole book text once per chunk, about 75 MB per question. I moved the similarity search into Postgres with pgvector, so only the top 5 chunks come back. Retrieval went from 750 ms to 11 ms locally, with identical results."
