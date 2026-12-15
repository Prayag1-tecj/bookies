# 004. The "daily" question limit never resets

**Status:** Found; fix planned (Phase 7) | **Found:** 15 Dec 2026, in code review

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

## Fix (planned)
Before checking, reset the counter if the stored date is not today:

```python
today = date.today()
if user.last_reset_date != today:
    user.questions_today = 0
    user.last_reset_date = today
```

(In FastAPI this is merged into the single atomic UPDATE from [005](005-question-limit-race-condition.md).)

## Concept
- **Dead field / incomplete feature:** a schema field with no code path that writes it is a warning sign.
- **Time-window counter:** the simplest form of rate limiting (a fixed window per day).

## How I'd say it
"While porting the usage limits I noticed the daily question counter was never reset. The reset-date column existed but was never used, so 'daily' really meant 'forever'. I added the reset to the same atomic update that enforces the limit."
