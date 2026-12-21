# 010. Some uploads crashed, and scanned PDFs looked fine but were empty

**Status:** Fixed in FastAPI (Phase 4), live since 21 Dec 2026 | **Found:** 15 Dec 2026, while recording Django's responses

## Symptom
1. A text file saved as UTF-16 (Notepad's "Unicode"), or one containing a null character, gave a 500.
2. A title over 255 characters, or with a null character in it, gave a 500.
3. A file with no text (a blank file, for example; a scanned PDF takes the same path) was accepted as `READY` with zero chunks. It used one of the user's 3 book slots and could never answer a question.

## Root cause
1. Every text file was read as UTF-8 with errors ignored. That turns UTF-16 into text full of null characters, which Postgres refuses to store. The `except` block then saved the same bad text again, so the error handler crashed too.
2. Nothing checked the title before the database did.
3. Nothing checked that any text came out.

## Fix
```python
if data.startswith((BOM_UTF16_LE, BOM_UTF16_BE)):      # txt.py
    return data.decode("utf-16", errors="ignore")
...
return markdown.replace("\x00", "")                    # pipeline.py, for every format
...
if not words:
    raise UnreadableFile                               # "We could not process this book..."
```
The title's rules are now part of the request schema. If anything fails during processing, the book, its file and the used slot are all undone.

## Result
UTF-16 files upload correctly, bad titles get a 400, and a file without text gets a clear error and costs no slot. Each case has a test in `backend-fastapi/tests/`.

## Concept
- **Text encodings:** bytes mean nothing until you know the encoding; a byte order mark (BOM) names it.
- **Error handlers can fail too:** repeating the failing action in `except` hides the first error.
- **Fail loudly:** "READY" with no content is worse than an error.

## How I'd say it
"A UTF-16 text file crashed the upload, and a file with no text was accepted but could never answer a question. I detect the encoding, reject files with no text, and undo everything when processing fails."
