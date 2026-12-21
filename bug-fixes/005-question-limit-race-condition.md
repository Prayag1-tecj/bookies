# 005. Parallel requests can get past the question limit

**Status:** Fixed in FastAPI (Phase 7), live since 21 Dec 2026 | **Found:** 15 Dec 2026, in code review (never seen in production)

## Symptom (in theory)
A user at 49 questions sends 2 questions at the same moment. Both are answered, and the count reaches 51.

## Root cause
The check and the update are separate steps, ~5 s apart (while Gemini answers):

```python
# apps/chat/views.py (Django)
if profile.questions_today >= 50:        # 1. read: both requests see 49
    return Response(..., status=403)
answer = ask_gemini(...)                 # ~5 s
profile.questions_today += 1             # 2. write: both write 50, or 50 then 51
profile.save()
```

## Fix
One conditional `UPDATE`, run before Gemini: the database checks and increments in a single step that nothing can interrupt. Simplified:

```sql
UPDATE users
SET questions_today = CASE WHEN last_reset_date = :today THEN questions_today + 1 ELSE 1 END,
    last_reset_date = :today
WHERE id = :user_id AND (last_reset_date IS DISTINCT FROM :today OR questions_today < 50)
RETURNING last_reset_date;   -- no row returned → limit reached → 403
```
If no answer comes out of it (refused, failed, or the chat was deleted), the question is given back. Only on the same day: a question that fails just after midnight must not lower the new day's count.

## Result
20 questions sent at the same moment by a user at 45 of 50, against the dev database with a fake Gemini that takes 1 s:

| | Answered | Final count |
|---|---|---|
| Before | 20 | 65 |
| After | 5 (the other 15 got a 403) | 50 |
| After, when every answer fails | 0 | 45 (all given back) |

## Concept
- **Race condition:** the result depends on the timing of parallel requests.
- **Check-then-act anti-pattern:** read → decide → write in application code.
- **Atomic operation:** happens fully or not at all, with nothing in between. Alternatives: a row lock (`SELECT ... FOR UPDATE`) or a database constraint.

## How I'd say it
"Our limit check and increment were separate steps, so two parallel requests could both pass the check. I replaced them with one conditional UPDATE, so Postgres enforces the limit atomically."
