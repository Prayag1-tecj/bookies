"""Time each stage of Bookies' upload pipeline (extract → chunk → embed → save).

It runs the same functions process_book() uses, in the same order (one INSERT
per chunk and per embedding, one encode() call per chunk), and only adds timers
around them. Each run creates a book for a benchmark user and deletes it
afterwards. Use only against a dev database.

    python manage.py benchmark_ingestion --files a.pdf b.txt --runs 3 --warmup 1 \
        --output ../evaluation/results/ingestion-django.json
"""
import ctypes
import json
import platform
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from django.contrib.auth.models import User
from django.core.files import File
from django.core.management.base import BaseCommand, CommandError

from apps.books.models import Book, Chunk, ChunkEmbedding, Document
from apps.books.services import extractors
from apps.books.services.chunker import CHUNK_SIZE, split_into_chunks

EXTRACTORS = {
    "PDF": extractors.extract_pdf_text,
    "TXT": extractors.extract_txt_text,
    "DOCX": extractors.extract_docx_text,
    "EPUB": extractors.extract_epub_text,
}


def peak_memory_mb():
    """Peak working set of this process (Windows); None elsewhere."""
    if sys.platform != "win32":
        return None
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in (
                "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
                "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")
        ]

    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE  # pseudo-handle (-1) must stay 64-bit
    psapi = ctypes.WinDLL("psapi")
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL

    counters = Counters()
    counters.cb = ctypes.sizeof(Counters)
    if not psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
        return None
    return round(counters.PeakWorkingSetSize / 1048576, 1)


def summarize(values):
    return {
        "median": round(statistics.median(values), 1),
        "min": round(min(values), 1),
        "max": round(max(values), 1),
    }


class Command(BaseCommand):
    help = "Benchmark the upload/ingestion pipeline stage by stage."

    def add_arguments(self, parser):
        parser.add_argument("--files", nargs="+", required=True)
        parser.add_argument("--runs", type=int, default=3)
        parser.add_argument("--warmup", type=int, default=1)
        parser.add_argument("--username", default="bench_ingest")
        parser.add_argument("--output", default="../evaluation/results/ingestion-django.json")

    def handle(self, *args, **opts):
        files = [Path(f).resolve() for f in opts["files"]]
        for path in files:
            if not path.exists():
                raise CommandError(f"File not found: {path}")
            if path.suffix[1:].upper() not in EXTRACTORS:
                raise CommandError(f"Unsupported type: {path.name}")

        # Loading the embedding model happens once per server process (cold start).
        load_start = time.perf_counter()
        from apps.books.services.embedding_service import generate_embedding
        model_load_ms = (time.perf_counter() - load_start) * 1000
        self.stdout.write(f"embedding model loaded in {model_load_ms:.0f} ms")

        user, _ = User.objects.get_or_create(username=opts["username"], defaults={"email": "bench@example.invalid"})
        rows = []

        for path in files:
            file_type = path.suffix[1:].upper()
            for run in range(opts["warmup"] + opts["runs"]):
                kind = "warmup" if run < opts["warmup"] else "measured"
                row = self.ingest_once(path, file_type, user, generate_embedding)
                row.update({"file": path.name, "file_type": file_type, "run": run + 1, "kind": kind})
                rows.append(row)
                self.stdout.write(
                    f"{path.name} run {run + 1} ({kind}): total={row['total_ms']:.0f} ms | "
                    f"extract={row['extract_ms']:.0f} | chunk={row['chunk_ms']:.0f} | "
                    f"embed={row['embed_ms']:.0f} | db_write={row['db_write_ms']:.0f} | chunks={row['chunks']}"
                )

        summary = {}
        for path in files:
            measured = [r for r in rows if r["file"] == path.name and r["kind"] == "measured"]
            if not measured:
                continue
            summary[path.name] = {
                "file_type": measured[0]["file_type"],
                "file_size_mb": measured[0]["file_size_mb"],
                "chunks": measured[0]["chunks"],
                **{key: summarize([r[key] for r in measured]) for key in
                   ("total_ms", "extract_ms", "chunk_ms", "embed_ms", "db_write_ms")},
            }

        result = {
            "benchmark": "bookies-ingestion",
            "backend": "django",
            "run_date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "git_commit": self.git_commit(),
            "python": platform.python_version(),
            "machine": platform.platform(),
            "chunk_size_words": CHUNK_SIZE,
            "chunk_overlap_words": 0,
            "embedding_model": "all-MiniLM-L6-v2 (sentence-transformers)",
            "model_load_ms": round(model_load_ms, 1),
            "peak_memory_mb": peak_memory_mb(),
            "warmup_runs": opts["warmup"],
            "measured_runs": opts["runs"],
            "summary": summary,
            "results": rows,
        }
        output = Path(opts["output"]).resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, indent=2), encoding="utf-8")
        self.stdout.write(self.style.SUCCESS(f"Saved {output}"))
        self.stdout.write(json.dumps({"model_load_ms": result["model_load_ms"],
                                      "peak_memory_mb": result["peak_memory_mb"], "summary": summary}, indent=2))

    def ingest_once(self, path, file_type, user, generate_embedding):
        total_start = time.perf_counter()
        db_write_ms = 0.0

        start = time.perf_counter()
        with path.open("rb") as handle:
            book = Book.objects.create(
                title=f"bench-{path.stem}", uploaded_by=user, file=File(handle, name=path.name),
                file_type=file_type, file_size_mb=round(path.stat().st_size / 1048576, 2),
            )
        document, _ = Document.objects.get_or_create(book=book)
        document.extraction_status = "PROCESSING"
        document.save()
        db_write_ms += (time.perf_counter() - start) * 1000

        try:
            start = time.perf_counter()
            text = EXTRACTORS[file_type](book.file.path)
            extract_ms = (time.perf_counter() - start) * 1000

            start = time.perf_counter()
            document.raw_text = text
            document.word_count = len(text.split())
            document.extraction_status = "COMPLETED"
            document.save()
            db_write_ms += (time.perf_counter() - start) * 1000

            start = time.perf_counter()
            chunk_texts = split_into_chunks(text)
            chunk_ms = (time.perf_counter() - start) * 1000

            embed_ms = 0.0
            for index, chunk_text in enumerate(chunk_texts):
                start = time.perf_counter()
                chunk = Chunk.objects.create(document=document, chunk_index=index, content=chunk_text,
                                             word_count=len(chunk_text.split()))
                db_write_ms += (time.perf_counter() - start) * 1000

                start = time.perf_counter()
                vector = generate_embedding(chunk.content)
                embed_ms += (time.perf_counter() - start) * 1000

                start = time.perf_counter()
                ChunkEmbedding.objects.create(chunk=chunk, embedding=vector)
                db_write_ms += (time.perf_counter() - start) * 1000

            start = time.perf_counter()
            book.status = "READY"
            book.save()
            db_write_ms += (time.perf_counter() - start) * 1000
            total_ms = (time.perf_counter() - total_start) * 1000

            return {
                "file_size_mb": book.file_size_mb,
                "words": document.word_count,
                "chunks": len(chunk_texts),
                "total_ms": round(total_ms, 1),
                "extract_ms": round(extract_ms, 1),
                "chunk_ms": round(chunk_ms, 1),
                "embed_ms": round(embed_ms, 1),
                "db_write_ms": round(db_write_ms, 1),
            }
        finally:
            book.file.delete(save=False)
            book.delete()

    @staticmethod
    def git_commit():
        try:
            return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], text=True).strip()
        except Exception:
            return None
