# 004. The "daily" question limit never resets

**Status:** Fixed in FastAPI (Phase 7), live since 21 Dec 2026 | **Found:** 15 Dec 2026, in code review

## Symptom
The app promises 50 questions **a day**. After 50 questions a user is blocked **forever**.

## Root cause
The counter goes up, but nothing ever sets it back to 0. A `last_reset_date` field exists on the profile, and no code uses it.

```python
# apps/chat/views.py (Django)
if profile.questions_today >= 50:
    return Response({"error": "Daily question limit reached"}, status=403)
...
request.user.profile.questions_today += 1   # only ever goes up
```

## Fix
The reset happens inside the same `UPDATE` that counts the question ([005](005-question-limit-race-condition.md)), so no nightly job is needed:

```python
# app/features/auth/service.py (FastAPI)
.values(
    questions_today=case((same_day, User.questions_today + 1), else_=1),
    last_reset_date=today,
)
```
The stored number can be yesterday's until the next question, so the profile page shows 0 when the date is not today. A day starts at midnight UTC (5:30 AM in India).

## Result
A user who used all 50 questions yesterday: blocked forever → can ask again, and the count starts at 1. Covered by a test.

## Concept
- **Dead field / incomplete feature:** a schema field with no code path that writes it is a warning sign.
- **Time-window counter:** the simplest form of rate limiting (a fixed window per day).

## How I'd say it
"While porting the usage limits I noticed the daily question counter was never reset. The reset-date column existed but was never used, so 'daily' really meant 'forever'. I added the reset to the same atomic update that enforces the limit."
