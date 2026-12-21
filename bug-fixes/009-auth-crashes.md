# 009. Two auth requests crashed the server with a 500

**Status:** Fixed in FastAPI (Phase 3), live since 21 Dec 2026 | **Found:** 15 Dec 2026, while recording Django's responses

## Symptom
Two bad requests that should get a clear 4xx answer got a 500 HTML page:
1. `POST /api/auth/register/` without `email`.
2. `POST /api/auth/refresh/` with a valid token whose account has been deleted.

## Root cause
1. Django's `User.email` is optional, so the serializer accepted the request. The next line then assumed the field was there:
   ```python
   email=validated_data["email"]   # KeyError
   ```
2. A JWT stays valid until it expires, even after the account is gone. The refresh code looked the user up without handling "not found".

## Fix
1. `email` is a required field in the Pydantic schema, so the answer is `400 {"email": ["This field is required."]}`.
2. The refresh endpoint checks that the user still exists:
   ```python
   if db.get(User, user_id) is None:
       raise unauthorized({"detail": "User not found", "code": "user_not_found"})
   ```

## Result
500 → 400 and 500 → 401. Each has a test in `backend-fastapi/tests/test_auth.py`.

## Concept
- **Validate at the edge:** the schema and the code behind it must agree on what is required.
- **Stateless tokens:** a JWT proves who you *were* when it was issued, not that the account still exists.

## How I'd say it
"Before porting auth I recorded the old API's real answers to about 60 requests. Two of them were crashes: a missing email and a refresh token for a deleted user. The new version returns a proper 400 and 401, and tests cover both."
