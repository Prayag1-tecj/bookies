# 011. Reading a PDF took longer than embedding it

**Status:** Fixed in FastAPI (Phase 4), live since 21 Dec 2026 | **Found:** Dec 2026, in the Django baseline

## Symptom
Uploading the 256-page test PDF took **23 s**, and **13.8 s** of that was only getting the text out.

## Root cause
`pypdf` is written in pure Python, so it interprets every drawing instruction on every page slowly.

## Fix
I compared three free converters on the same PDF and the same 25 labelled questions:

| Converter | Time | Hit Rate@5 (mean of 10 chunk offsets) | Chapters and pages |
|---|---:|---:|---|
| pypdf (Django) | 12.3 s | 0.59 | not used |
| markitdown (Microsoft) | 61 s | 0.62 | no |
| **pypdfium2 + our small converter** | **1.1 s** | **0.63** | **yes** |

`pypdfium2` uses PDFium, the PDF engine in Chrome. The quality differences are within the noise (see [012](012-eval-noise.md)), so speed and structure decided it.

PDFium must not be used by two threads at once, and uploads run in threads, so a lock guards it:
```python
with pdfium_lock, pypdfium2.PdfDocument(file.read()) as pdf:
```

## Result
Extraction: **13.8 s → 1.1 s**. The whole PDF upload: **23.1 s → 5.7 s** (with [003](003-one-insert-per-row.md) and the lighter embedding runtime).
Six parallel PDF uploads to a live server ran without a crash.

## Concept
- **Profile first:** the slow part was not the AI model.
- **Native vs interpreted code**, and **thread safety** when calling C libraries.
- **Check licenses:** PyMuPDF and EbookLib are AGPL, which clashes with this project's MIT license.

## How I'd say it
"Profiling showed that 60 % of a PDF upload was text extraction. I benchmarked three libraries on speed and retrieval quality, and moved to PDFium. Extraction went from 14 s to 1 s, with a lock because PDFium isn't thread-safe."
