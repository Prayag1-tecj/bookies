# 017. Refreshing any page gave a 404

**Status:** Fix written (Phase 9), not checked on Vercel or merged yet | **Found:** 21 Dec 2026, testing the preview by hand

## Symptom
Refreshing a chat showed Vercel's "This page doesn't exist". The live Django version has it too: `/` answers 200, but `/login` and `/books` answer 404.

It also hits people who never refresh: when a login expires, `api.ts` reloads the browser at `/login`.

## Root cause
The app is one file, `index.html`, and React Router shows the right page inside the browser. Clicking a link never asks the server. A refresh does: Vercel looked for a file called `/books`, and there is none.

It never showed up in development, because Vite's dev server already sends unknown addresses to `index.html`.

## Fix
`frontend/vercel.json` does the same on Vercel. Real files (JavaScript, images) are still served first:

```json
{ "rewrites": [{ "source": "/(.*)", "destination": "/index.html" }] }
```

## Result
To be checked on the preview: `/login` and a refreshed chat should open.

## Concept
Client-side routing in a single-page app needs a fallback to `index.html` on the server.

## How I'd say it
"Refreshing any page except the home page gave a 404 in production. React Router handles the addresses in the browser, but on a refresh the server gets asked, and it had no such file. The dev server hides this. I added a rewrite to `index.html`."
