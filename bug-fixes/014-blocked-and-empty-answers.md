# 014. Refused and empty AI answers were not handled

**Status:** Fixed in FastAPI (Phase 6), live since 21 Dec 2026 | **Found:** 15 Dec 2026, in code review and while recording Django's responses

## Symptom
1. When Gemini's safety filter blocks a question, the user gets "Failed to generate an answer. Please try again." Trying again cannot help.
2. An empty answer counted as a success: an empty chat bubble was saved, and it used one of the 50 daily questions.
3. A question or chat title containing a null character gave a 500, and so did a JSON list as the body.

## Root cause
The code assumed that a successful Gemini call always contains an answer, and one `except` treated every failure the same:

```python
# Django
    return response.text          # raises if blocked, may be empty
except Exception:                 # blocked, timeout, quota and bugs all look alike
    return Response({"error": "Failed to generate an answer. Please try again."}, status=503)
```

## Fix
`features/chat/llm.py` looks at *why* Gemini stopped, and raises one of two errors:

```python
if reason in REFUSALS:                       # safety, recitation, ...
    raise AnswerRefused                      # 422: please rephrase
if not response.text or not response.text.strip():
    raise AnswerFailed("The AI returned an empty answer. Please try again.")   # 503
```

The real reason goes to the server log. Neither case is saved or counted. Null characters are removed from questions and titles.

## Result
- Blocked: a generic 503 → 422 with its own message. Empty: a saved 200 → 503, not saved and not counted. Null character: 500 → accepted.
- Tested with faked Gemini replies in `backend-fastapi/tests/test_chat.py`. No real refusal was triggered.
- **Still open:** the React app shows its own general text for every error except the daily limit, so users don't see the new message yet.

## Concept
- **A 200 from an API is not the same as a usable result.** Check the content, not only the status.
- **Retryable and permanent errors need different answers:** 503 means "try again", 422 means "change your request".

## How I'd say it
"Our code treated every Gemini problem as 'try again', even when the safety filter had blocked the question and retrying was pointless. I now check the finish reason and separate refusals from temporary failures. Neither is saved or counted against the user's daily limit."
