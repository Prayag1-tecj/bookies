# 018. The first visitor after a quiet spell could not log in

**Status:** Fixed in the frontend (Phase 9), live since 21 Dec 2026 | **Found:** 21 Dec 2026, checking the live site after the launch

## Symptom
The API's first answer after a quiet spell took **54 s**. The page gives up after 30 s, so logging in ended in an error. Someone who was already logged in was **logged out**.

## Root cause
Render's free plan stops the server after 15 minutes without visitors and starts it again on the next request. Two things in the frontend made that worse:
- every request had the same 30 s limit;
- when the profile could not be loaded at start-up, the login token was deleted, whatever the reason:

```ts
} catch {
  clearToken()   // also after a timeout, when the token is still valid
  return null
}
```

## Fix
- **Wake it early:** the page calls `/api/health/` as soon as it loads, so the server starts while the visitor is still typing (`services/serverWakeUp.ts`).
- **Wait longer, only here:** login, sign-up and the first profile request may take 90 s. Everything else keeps 30 s.
- **Say so:** after 3 s, "Waking up the server. This can take a minute."
- **Keep the token** unless the server refuses it (401).

A ping every few minutes would keep the server awake, but it would use nearly all of the 750 free hours a month.

## Result
Tested in the browser with a stand-in server that sleeps for 40 s:

| | Before (from the code) | After (measured) |
|---|---|---|
| Logging in | error after 30 s | logged in after 39 s |
| Opening `/books` while logged in | logged out after 30 s | page opens after 39 s, still logged in |

The server does not wake up faster; the wait no longer ends in an error.

## Concept
Cold starts, and telling "the server refused" apart from "the server did not answer".

## How I'd say it
"On the free plan the server sleeps, and waking it took 54 seconds, but the page gave up after 30. It even logged people out, because it treated a timeout like a rejected token. I wake the server when the page loads, allow more time for the first requests, show a message, and only drop the token on a real 401."
