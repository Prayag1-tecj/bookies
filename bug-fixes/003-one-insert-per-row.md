# 003. Uploads made one database INSERT per row

**Status:** Found and measured; fix planned (Phase 4) | **Found:** Dec 2026

## Symptom
Uploading one book took **~100 s** on the cloud database. **75–94 %** of that was database writes, while embedding took only ~16 s.

## Root cause
Each chunk and each embedding was saved with its own `INSERT`: 156 chunks × 2 = **312+ network round-trips**.

```python
# apps/books/services/chunk_processor.py (Django)
for index, chunk_text in enumerate(chunks):
    chunk = Chunk.objects.create(document=document, chunk_index=index, content=chunk_text, ...)  # 1 INSERT
    create_embedding(chunk)          # embeds one chunk + 1 more INSERT
```

## Fix (planned)
Embed all chunks in one batch, then write them with a single bulk insert. The vector sits on the same row, so there's no second table.

```python
vectors = model.embed(chunk_texts)                       # one batched call
session.execute(insert(Chunk), [                          # one bulk INSERT
    {"book_id": book.id, "chunk_index": i, "content": t, "embedding": v}
    for i, (t, v) in enumerate(zip(chunk_texts, vectors))
])
```

## Result
Before: ~100 s per upload on the cloud, and 1.9 s of writes locally.
After: *fill in after Phase 4.*

## Concept
- **Round-trip cost / N+1 writes:** network latency × number of queries. Batch them.
- **Batching:** both for the database (bulk insert) and for the ML model (batched embedding).

## How I'd say it
"Uploads took about 100 s. Timing each stage showed that most of it was 300+ single-row INSERTs, each one a network round-trip. I switched to batched embedding and one bulk insert."
