# 001. Every question downloaded about 75 MB (retrieval over-fetch)

**Status:** Found and measured; fix planned (Phase 5, pgvector) | **Found:** Dec 2026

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

## Fix (planned)
Store the vector on the chunk in a pgvector column, and let Postgres return only the 5 closest chunks, without the book text:

```sql
SELECT id, content FROM chunks
WHERE book_id = :book_id
ORDER BY embedding <=> :question_vector   -- cosine distance, computed in the database
LIMIT 5;
```

## Result
Before: about 0.75 s locally / 6.1 s on the cloud, ~75 MB transferred, ~1.9 GB peak memory per question.
After: *fill in after Phase 5.*

## Concept
- **ORM over-fetching / N+1:** an ORM can quietly load far more data than you use. Check the SQL it generates.
- **Push computation to the data:** sort and filter in the database, not in Python.
- **Top-k:** to keep the best 5 of n, you don't need a full sort (O(n log n)). A heap (`heapq.nlargest`, O(n log k)) or a database `ORDER BY ... LIMIT` does it. A vector index (HNSW) avoids scanning every row.

## How I'd say it
"Answers were slow and memory ran over the free plan. I profiled each stage: 90–98 % of the time went to one ORM query, whose join pulled the whole book text once per chunk, about 75 MB per question. I moved the similarity search into Postgres with pgvector, so only the top 5 chunks come back."
