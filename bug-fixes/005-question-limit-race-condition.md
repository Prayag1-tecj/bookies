# 005. Parallel requests can get past the question limit

**Status:** Found; fix planned (Phase 7) | **Found:** 15 Dec 2026, in code review (never seen in production)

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

## Fix (planned)
One conditional `UPDATE`: the database checks and increments in a single step that nothing can interrupt.

```sql
UPDATE users SET questions_today = questions_today + 1
WHERE id = :user_id AND questions_today < 50
RETURNING questions_today;   -- no row returned → limit reached → 403
```
If Gemini then fails, the question is given back (decrement), so failed answers still don't count.

## Concept
- **Race condition:** the result depends on the timing of parallel requests.
- **Check-then-act anti-pattern:** read → decide → write in application code.
- **Atomic operation:** happens fully or not at all, with nothing in between. Alternatives: a row lock (`SELECT ... FOR UPDATE`) or a database constraint.

## How I'd say it
"Our limit check and increment were separate steps, so two parallel requests could both pass the check. I replaced them with one conditional UPDATE, so Postgres enforces the limit atomically."
