# 003. Uploads made one database INSERT per row

**Status:** Fixed in FastAPI (Phase 4), live since 21 Dec 2026 | **Found:** Dec 2026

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

## Fix
Embed all the chunks first, then write them with a single bulk insert. The vector sits on the same row, so there's no second table.

```python
# app/features/ingestion/pipeline.py (FastAPI, shortened)
vectors = embed(chunks)
db.execute(insert(Chunk), [                               # one bulk INSERT
    {"book_id": book_id, "chunk_index": i, "content": text, "embedding": vector}
    for i, (text, vector) in enumerate(zip(chunks, vectors))
])
```

## Result
Before: ~100 s per upload on the cloud, and 1.9 s of writes locally.
After: **0.2 s** of writes locally, with 1 INSERT for all the chunks (a test checks this). Not measured on a cloud database yet, where the gain should be bigger.

## Concept
- **Round-trip cost / N+1 writes:** network latency × number of queries. Batch them.
- **Measure before batching everything:** batching the database writes helped a lot. Batching the embedding model did not: on a CPU it was no faster and used more memory.

## How I'd say it
"Uploads took about 100 s. Timing each stage showed that most of it was 300+ single-row INSERTs, each one a network round-trip. I switched to one bulk insert, which cut the write time by about 90 % locally."
