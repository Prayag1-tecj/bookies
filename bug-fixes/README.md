# Bookies: Bugs and Technical Issues Log

Real problems found in Bookies, what caused them and how they were fixed. Each entry is short, so it can be retold in an interview or a LinkedIn post.

**Honesty rule:** an entry only says **Fixed** when the fix is merged *and* measured. Until then it says **Found, fix planned (Phase X)**. In an interview, say "I found it and fixed it in the migration" only once the status here is Fixed.

| # | Issue | Type | Status |
|---|---|---|---|
| 001 | [Every question downloaded about 75 MB (retrieval over-fetch)](001-retrieval-over-fetch.md) | Performance / database | Fixed in FastAPI (Phase 5), live since 21 Dec 2026 |
| 002 | [A benchmark paused the production database](002-benchmark-paused-production-db.md) | Incident / cloud cost | Resolved (process change) |
| 003 | [Uploads made one database INSERT per row](003-one-insert-per-row.md) | Performance / database | Fixed in FastAPI (Phase 4), live since 21 Dec 2026 |
| 004 | [The "daily" question limit never resets](004-daily-limit-never-resets.md) | Logic bug | Fixed in FastAPI (Phase 7), live since 21 Dec 2026 |
| 005 | [Parallel requests can get past the question limit](005-question-limit-race-condition.md) | Concurrency | Fixed in FastAPI (Phase 7), live since 21 Dec 2026 |
| 006 | [Most of each chunk was never embedded](006-chunks-cut-by-token-limit.md) | RAG quality | Fixed in FastAPI (Phase 7), live since 21 Dec 2026 |
| 007 | [Windows blocked the local pgvector install](007-windows-blocked-pgvector.md) | Dev environment | Resolved (Docker) |
| 008 | [Windows blocked two Python database packages](008-windows-blocked-python-packages.md) | Dev environment | Resolved (Phase 1) |
| 009 | [Two auth requests crashed with a 500](009-auth-crashes.md) | Validation / API | Fixed in FastAPI (Phase 3), live since 21 Dec 2026 |
| 010 | [Some uploads crashed, and files without text were accepted](010-unusual-files-crashed-upload.md) | Validation / encoding | Fixed in FastAPI (Phase 4), live since 21 Dec 2026 |
| 011 | [Reading a PDF took longer than embedding it](011-slow-pdf-extraction.md) | Performance | Fixed in FastAPI (Phase 4), live since 21 Dec 2026 |
| 012 | [One evaluation run was too noisy to compare options](012-eval-noise.md) | Evaluation method | Found; new method used since Phase 4 |
| 013 | [The planned vector index would have lost results](013-vector-index-loses-results.md) | Database / RAG quality | Avoided (Phase 5) |
| 014 | [Refused and empty AI answers were not handled](014-blocked-and-empty-answers.md) | Error handling / LLM | Fixed in FastAPI (Phase 6), live since 21 Dec 2026 |
| 015 | [A late answer appeared in the wrong chat](015-answer-in-the-wrong-chat.md) | Frontend / async | Fixed in the frontend (Phase 7), live since 21 Dec 2026 |
| 016 | [The migration silently lost the retries when Gemini is busy](016-lost-gemini-retries.md) | Reliability / LLM | Fixed in FastAPI (Phase 8.5), live since 21 Dec 2026 |
| 017 | [Refreshing any page gave a 404](017-refresh-gives-404.md) | Frontend / hosting | Fixed (Phase 9), live since 21 Dec 2026 |
| 018 | [The first visitor after a quiet spell could not log in](018-sleeping-server-login-error.md) | Reliability / hosting | Fixed in the frontend (Phase 9), live since 21 Dec 2026 |
| 019 | [A wrong password showed no error](019-wrong-password-no-error.md) | Frontend / error handling | Fixed in the frontend (Phase 9), live since 21 Dec 2026 |

## Template for new entries

```
# NNN. Title
**Status:** ... | **Found:** date | **Fixed:** commit / phase
## Symptom       what you saw, with a number if possible
## Root cause    the actual reason, with the old code
## Fix           the new code or decision
## Result        before → after numbers
## Concept       the interview concept, in one line
## How I'd say it   2–3 sentences: problem → cause → fix → result
```
