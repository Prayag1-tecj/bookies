# 006. Most of each chunk was never embedded

**Status:** Fixed in FastAPI (Phase 7), live since 21 Dec 2026 | **Found:** Dec 2026, in code review

## Symptom
Retrieval quality is mediocre: **Hit Rate@5 0.60, MRR@5 0.36**. A passage can exist in a chunk and still not be found.

## Root cause
Chunks are 500 words long, but the embedding model (`all-MiniLM-L6-v2`) reads at most **256 tokens** (~190 words). It silently drops the rest, so most of each chunk never affects its vector.

```python
# apps/books/services/chunker.py (Django)
CHUNK_SIZE = 500   # words; ~650 tokens, but the model keeps only the first 256
```

## Fix
- Chunks of **200 words with a 40-word overlap**, cut inside each heading's section, so no chunk crosses into another chapter. Each stores its heading path and page.
- Gemini now gets the best **12** chunks instead of 5: about 2,400 words, the same amount as before.

## Result
Averages over 10 cutting offsets ([012](012-eval-noise.md)), 25 labelled questions:

| Chunks | Hit Rate@5 TXT / PDF | MRR@5 TXT / PDF | Right passage within ~2,500 words, TXT / PDF |
|---|---|---|---|
| 500 words (before) | 0.63 / 0.63 | 0.42 / 0.43 | 0.63 / 0.63 |
| 200 words, 40 overlap | 0.70 / 0.73 | 0.47 / 0.50 | 0.89 / 0.91 |
| 200 / 40 + headings (**chosen**) | no headings / 0.69 | no headings / 0.48 | no headings / 0.89 |
| 254 *tokens*, 50 overlap | 0.65 / 0.66 | 0.46 / 0.46 | 0.82 / 0.88 |
| 150 words, 30 overlap | 0.72 / 0.71 | 0.49 / 0.52 | 0.88 / 0.89 |

- The last column is the fair comparison, because Gemini reads the same amount of text.
- The real pipeline, one run: the right passage is in what Gemini gets for **0.60 → 0.92** of the questions (TXT).
- The small-chunk options are too close to each other to rank with 25 questions. Headings did not raise the score; they are there for chapter and page references.
- **My first idea was wrong:** 32% of the 200-word chunks are still slightly over 256 tokens, so I expected exact token cuts to win. They did not.
- **The cost:** three times as much text is really embedded, so an upload takes about 5 → 15 s (PDF 5.7 → 15.2 s, local). The user no longer waits for it: books are now processed in the background, and the upload request answers in about 0.15 s.

## Concept
- **Context window / truncation:** embedding models have a maximum input length and truncate silently.
- **Chunking with overlap (sliding window):** a classic RAG trade-off between precision and context.
- **Hit Rate@k / MRR@k:** is a relevant passage in the top k, and how high does it rank?

## How I'd say it
"Our chunks were 500 words, but the embedding model only reads 256 tokens, so most of each chunk was silently ignored. I cut them to 200 words with an overlap and averaged the scores over ten offsets. With the same amount of text sent to the LLM, the right passage was included for about 89% of the questions instead of 63%. Uploads became three times slower, which is the price of embedding the whole book."
