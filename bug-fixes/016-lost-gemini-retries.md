# 016. The migration silently lost the retries when Gemini is busy

**Status:** Fixed in FastAPI (Phase 8.5), live since 21 Dec 2026 | **Found:** 15 Dec 2026, by the before/after benchmark

## Symptom
In the first full benchmark, **26 of 40 questions failed** with a 503 on FastAPI. Django had answered 40 of 40. All 180 tests passed.

Streamed answers had a second problem: they could stop after the first words.

## Root cause
Gemini was overloaded (`503 UNAVAILABLE: This model is currently experiencing high demand`). Django's old library, `google.generativeai`, has a built-in retry for exactly this error, for up to 600 s. Nobody wrote it, so nobody knew. The new `google-genai` library only retries if you ask for it.

The benchmark threw the server's log away, so the cause was invisible at first. It now keeps the log.

## Fix
**1. Ask again** (`features/chat/llm.py`), only for this error and only while there is time:

```python
pause = min(2**attempt, LONGEST_PAUSE_S)                      # 1, 2, 4, 4, ... seconds
overloaded = isinstance(error, errors.APIError) and error.code == 503
if not overloaded or time.monotonic() - start + pause > patience.retry_until:
    return False
time.sleep(pause)
return True
```

All attempts share one deadline, just under the time the page waits: 27 s for a normal answer and 55 s for a streamed one.

**2. Let a stream start over.** The reader already has the first words, and a second attempt writes a different answer. So the server sends `{"restart": true}` just before the new text, and the page replaces the old one:

```python
if response.text:
    if sent and not text:      # first words of a new attempt
        yield START_OVER
```

Only the complete answer is saved, and a failed question is not counted.

## Result
| Version | Questions answered |
|---|---:|
| No retries | 14 of 40, streamed 5 of 10 |
| Retries for up to 12 s | 35 of 40, streamed 6 of 10 |
| Longer retries and restarts | 10 of 10, streamed **30 of 30** |

In the last run Gemini really broke off in 5 of the 30 streamed answers, and all 5 recovered. Its load changes by the minute, so the runs are not exactly comparable. Also checked in the browser with a fake Gemini that breaks off, and one that never recovers (a clear error after 37 s).

## Concept
- **A library's defaults are part of your app's behaviour.** When replacing a library, compare its retries, timeouts and limits, not only its functions.
- **Exponential backoff with a deadline:** wait longer each time, but stop before the caller has given up.
- **Retry only what can succeed:** an overload is temporary, a refusal is not (014).
- **A stream can't be retried silently** once part of it has been delivered. The protocol needs a way to say "start over".

## How I'd say it
"My before/after benchmark showed the new backend failing 26 of 40 questions where the old one failed none, although every test passed. The old Gemini SDK had been retrying overload errors silently, and the new one doesn't. I added retries with exponential backoff and a deadline. Streamed answers could also break off halfway, so I added a restart event that makes the page replace the half answer. In the next run 5 of 30 answers broke off, and all 5 recovered."
