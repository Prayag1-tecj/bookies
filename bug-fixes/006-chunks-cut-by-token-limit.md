# 006. Most of each chunk was never embedded

**Status:** Found; fix planned (Phase 7) | **Found:** Dec 2026, in code review

## Symptom
Retrieval quality is mediocre: **Hit Rate@5 0.60, MRR@5 0.36**. A passage can exist in a chunk and still not be found.

## Root cause
Chunks are 500 words long, but the embedding model (`all-MiniLM-L6-v2`) reads at most **256 tokens** (~190 words). It silently drops the rest, so most of each chunk never affects its vector.

```python
# apps/books/services/chunker.py (Django)
CHUNK_SIZE = 500   # words; ~650 tokens, but the model keeps only the first 256
```

## Fix (planned)
Chunks of about **200 words with a 40-word overlap**, so each one fits the model's window. The overlap means a sentence on a boundary is still fully inside one chunk. Then re-embed and rerun the evals.

## Result
Before: Hit Rate@5 0.60 / MRR@5 0.36.
After: *fill in after Phase 7.*

## Concept
- **Context window / truncation:** embedding models have a maximum input length and truncate silently.
- **Chunking with overlap (sliding window):** a classic RAG trade-off between precision and context.
- **Hit Rate@k / MRR@k:** is a relevant passage in the top k, and how high does it rank?

## How I'd say it
"Our chunks were 500 words, but the embedding model only reads 256 tokens, so most of each chunk was silently ignored. I resized the chunks to fit the model's window with an overlap, and measured the change with Hit Rate and MRR on a fixed question set."
