# 019. A wrong password showed no error

**Status:** Fixed in the frontend (Phase 9), live since 21 Dec 2026 | **Found:** 21 Dec 2026, while testing 018

## Symptom
After a wrong password, the login page reloaded with empty fields and no message.

## Root cause
`api.ts` handles every 401 in one place, as an expired login: delete the token and go to `/login`. A wrong password is a 401 too. The login page did set its error message, but the reload wiped it at once.

## Fix
The shared handler leaves the login request alone (`services/api.ts`):

```ts
if (error.response?.status === 401 && error.config?.url !== LOGIN_URL) {
```

## Result
Tested in the browser with a stand-in server: a wrong password shows "Invalid email or password. Please try again." and keeps the email. The right password then logs in, and a refused token still leads to the login page.

## Concept
A global error handler needs exceptions: the same status code can mean different things for different requests.

## How I'd say it
"A wrong password just reloaded the page. Our global handler treated every 401 as an expired session and redirected, which wiped the error message. I excluded the login request, because there a 401 means wrong credentials."
