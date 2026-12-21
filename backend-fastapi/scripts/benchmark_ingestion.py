"""Time each stage of the upload pipeline, to compare with Django's benchmark_ingestion.

Uses the real pipeline functions, wrapped in timers. Each run deletes its book afterwards.
Run it only on the dev database, through with_env.py (see README.md):

    python scripts/benchmark_ingestion.py --files a.pdf b.txt --output results.json
"""
import argparse
import ctypes
import json
import platform
import statistics
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import func, select  # noqa: E402

from app import models  # noqa: E402, F401  (registers every table)
from app.core.db import SessionLocal  # noqa: E402
from app.features.auth.models import User  # noqa: E402
from app.features.books import service  # noqa: E402
from app.features.ingestion import embedder, pipeline  # noqa: E402
from app.features.ingestion.chunker import CHUNK_OVERLAP, CHUNK_SIZE  # noqa: E402
from app.features.ingestion.models import Chunk  # noqa: E402

USERNAME = "bench_ingest"
STAGES = {"extract_markdown": "extract_ms", "split_into_chunks": "chunk_ms", "embed": "embed_ms"}
timings: dict[str, float] = {}


def timed(function, key):
    def wrapper(*args):
        start = time.perf_counter()
        try:
            return function(*args)
        finally:
            timings[key] = (time.perf_counter() - start) * 1000

    return wrapper


def peak_memory_mb() -> float | None:
    """Peak working set of this process (Windows); None elsewhere."""
    if sys.platform != "win32":
        return None
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
            (f"field{i}", ctypes.c_size_t) for i in range(8)  # the first is PeakWorkingSetSize
        ]

    kernel32, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    counters = Counters()
    counters.cb = ctypes.sizeof(Counters)
    psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb)
    return round(counters.field0 / 1048576, 1)


def upload_once(db, user, path: Path) -> dict:
    timings.clear()
    start = time.perf_counter()
    with path.open("rb") as file:
        size = path.stat().st_size
        book = service.create_book(db, user, True, path.name, size, f"bench-{path.stem}")
        service.process_book(book.id, book.file_type, file)
    total = (time.perf_counter() - start) * 1000
    chunks = db.scalar(select(func.count()).select_from(Chunk).where(Chunk.book_id == book.id))
    row = {
        "total_ms": total,
        **timings,
        # What is left after the timed stages: database writes.
        "db_write_ms": total - sum(timings.values()),
        "file_size_mb": book.file_size_mb,
        "chunks": chunks,
    }
    service.delete_book(db, user.id, book.id)
    return row


def summarize(values: list[float]) -> dict[str, float]:
    return {
        "median": round(statistics.median(values), 1),
        "min": round(min(values), 1),
        "max": round(max(values), 1),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--files", nargs="+", type=Path, required=True)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--warmup", type=int, default=1)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    start = time.perf_counter()
    embedder.load_model()
    model_load_ms = round((time.perf_counter() - start) * 1000, 1)
    for name, key in STAGES.items():
        setattr(pipeline, name, timed(getattr(pipeline, name), key))

    rows = []
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == USERNAME))
        if user is None:
            user = User(username=USERNAME, password_hash="!")  # nobody can log in with this
            db.add(user)
            db.commit()
        for path in args.files:
            for run in range(args.warmup + args.runs):
                row = upload_once(db, user, path)
                row |= {"file": path.name, "kind": "warmup" if run < args.warmup else "measured"}
                rows.append(row)
        db.delete(user)
        db.commit()

    summary = {}
    for path in args.files:
        measured = [r for r in rows if r["file"] == path.name and r["kind"] == "measured"]
        summary[path.name] = {
            "file_type": path.suffix[1:].upper(),
            "file_size_mb": measured[0]["file_size_mb"],
            "chunks": measured[0]["chunks"],
            **{
                key: summarize([r[key] for r in measured])
                for key in ("total_ms", *STAGES.values(), "db_write_ms")
            },
        }
    commit = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=False
    )
    result = {
        "benchmark": "bookies-ingestion",
        "backend": "fastapi",
        "run_date": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_commit": commit.stdout.strip(),
        "python": platform.python_version(),
        "machine": platform.platform(),
        "chunk_size_words": CHUNK_SIZE,
        "chunk_overlap_words": CHUNK_OVERLAP,
        "embedding_model": "all-MiniLM-L6-v2 (fastembed)",
        "model_load_ms": model_load_ms,
        "peak_memory_mb": peak_memory_mb(),
        "warmup_runs": args.warmup,
        "measured_runs": args.runs,
        "summary": summary,
        "results": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"model load {model_load_ms} ms, peak memory {result['peak_memory_mb']} MB")
    for name, stats in summary.items():
        medians = {k: v["median"] for k, v in stats.items() if isinstance(v, dict)}
        print(f"{name[-12:]}: {stats['chunks']} chunks, {medians}")


if __name__ == "__main__":
    main()
