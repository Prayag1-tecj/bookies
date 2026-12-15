# 016. The migration silently lost the retries when Gemini is busy

**Status:** Partly fixed in FastAPI (Phase 8.5), not merged yet; broken-off streams are open | **Found:** 15 Dec 2026, by the before/after benchmark

## Symptom
In the first full benchmark, **26 of 40 questions failed** with a 503 on FastAPI. Django had answered 40 of 40. All 180 tests passed.

## Root cause
Gemini was overloaded (`503 UNAVAILABLE: This model is currently experiencing high demand`). Django's old library, `google.generativeai`, has a built-in retry for exactly this error, for up to 600 s. Nobody wrote it, so nobody knew. The new `google-genai` library only retries if you ask for it.

The benchmark threw the server's log away, so the cause was invisible at first. It now keeps the log.

## Fix
`features/chat/llm.py` asks again after 1, 2 and 4 s, only for this error and only while there is time:

```python
pause = 2**attempt
overloaded = isinstance(error, errors.APIError) and error.code == 503
if not overloaded or time.monotonic() - start + pause > RETRY_UNTIL_S:
    return False
time.sleep(pause)
return True
```

All attempts share one 25 s limit, because the frontend gives up after 30 s.

## Result
- Next run: 35 of 40 answered, with 19 retries. Django, right afterwards: 40 of 40. Gemini's load changes by the minute, so the runs are not exactly comparable.
- **Still open:** FastAPI stops retrying after 12 s; Django's slowest success took 19 s.
- **Still open:** 4 of 10 streamed answers broke off after the first words. A retry would start a different answer, so the reader's screen would have to be cleared first.

## Concept
- **A library's defaults are part of your app's behaviour.** When replacing a library, compare its retries, timeouts and limits, not only its functions.
- **Exponential backoff with a deadline:** wait longer each time, but stop before the caller has given up.
- **Retry only what can succeed:** an overload is temporary, a refusal is not (014).
- **A stream can't be retried transparently** once part of it has been delivered.

## How I'd say it
"My before/after benchmark showed the new backend failing 26 of 40 questions where the old one failed none, although every test passed. The old Gemini SDK had been retrying overload errors silently, and the new one doesn't. I added retries with exponential backoff and a deadline. It also showed me that streamed answers need their own recovery."
