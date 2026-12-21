"""Measure retrieval speed and quality, to compare with Django's `manage.py evaluate_rag`.

Same questions, same scoring and same JSON fields. It uploads the test book for a temporary
user, asks every question, and deletes both afterwards. It never calls Gemini.
Run it only on the dev database, through with_env.py (see README.md):

    python scripts/evaluate_rag.py --book book.txt --dataset questions.json --output results.json
"""
import argparse
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from sqlalchemy import func, select  # noqa: E402

from app import models  # noqa: E402, F401  (registers every table)
from app.core.db import SessionLocal  # noqa: E402
from app.features.auth.models import User  # noqa: E402
from app.features.books import service as books  # noqa: E402
from app.features.ingestion.models import Chunk  # noqa: E402
from app.features.retrieval import service as retrieval  # noqa: E402

USERNAME = "bench_retrieval"


def normalize(text: str) -> str:
    return " ".join(text.lower().split())


def contains_any(content: str, gold_passages: list[str]) -> bool:
    content = normalize(content)
    return any(normalize(gold) and normalize(gold) in content for gold in gold_passages)


def ask(book_id: int, item: dict, top_k: int) -> dict:
    embed_ms = 0.0
    real_embed = retrieval.embed

    def timed_embed(texts):
        nonlocal embed_ms
        start = time.perf_counter()
        vectors = real_embed(texts)
        embed_ms = (time.perf_counter() - start) * 1000
        return vectors

    retrieval.embed = timed_embed
    try:
        start = time.perf_counter()
        with SessionLocal() as db:  # a new session per question, like a real request
            passages = retrieval.search(db, book_id, item["question"], top_k)
        total_ms = (time.perf_counter() - start) * 1000
    finally:
        retrieval.embed = real_embed

    gold = item.get("relevant_passages", [])
    ranks = [n for n, p in enumerate(passages, start=1) if contains_any(p.content, gold)]
    return {
        "case_id": item["id"],
        "question": item["question"],
        "embedding_ms": round(embed_ms, 2),
        "database_ms": round(total_ms - embed_ms, 2),  # fetch, scoring and sort in one query
        "retrieval_total_ms": round(total_ms, 2),
        "first_relevant_rank": ranks[0] if ranks else None,
        "retrieval_hit": bool(ranks) if gold else None,
        "top_chunks": [
            {
                "chunk_index": p.chunk_index,
                "similarity": round(p.similarity, 4),
                "text_preview": p.content[:240],
            }
            for p in passages
        ],
    }


def summarize(rows: list[dict], chunk_count: int, top_k: int) -> dict:
    times = [row["retrieval_total_ms"] for row in rows]
    labelled = [row for row in rows if row["retrieval_hit"] is not None]
    ranks = [row["first_relevant_rank"] for row in labelled]
    metrics = {
        "retrieval_ms_mean": round(statistics.mean(times), 2),
        "retrieval_ms_median": round(statistics.median(times), 2),
        "retrieval_ms_p95": round(float(np.percentile(times, 95)), 2),
        "retrieval_ms_min": min(times),
        "retrieval_ms_max": max(times),
        "embedding_ms_median": round(statistics.median(r["embedding_ms"] for r in rows), 2),
        "database_ms_median": round(statistics.median(r["database_ms"] for r in rows), 2),
        "chunks_in_book": chunk_count,
    }
    if labelled:
        metrics |= {
            f"hit_rate_at_{top_k}": round(statistics.mean(r is not None for r in ranks), 4),
            f"mrr_at_{top_k}": round(statistics.mean(1 / r if r else 0 for r in ranks), 4),
            "labelled_question_count": len(labelled),
        }
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--book", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--top-k", type=int, default=retrieval.TOP_K)
    args = parser.parse_args()
    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))

    with SessionLocal() as db:
        user = User(username=USERNAME, password_hash="!")  # nobody can log in with this
        db.add(user)
        db.commit()
        book_id = None
        try:
            size = args.book.stat().st_size
            book = books.create_book(db, user, True, args.book.name, size, "eval book")
            book_id = book.id
            # Also loads the embedding model, so no question pays for that.
            with args.book.open("rb") as file:
                books.process_book(book_id, book.file_type, file)
            chunk_count = db.scalar(
                select(func.count()).select_from(Chunk).where(Chunk.book_id == book_id)
            )
            db.commit()
            rows = [ask(book_id, item, args.top_k) for item in dataset]
        finally:
            db.rollback()
            if book_id is not None:
                books.delete_book(db, user.id, book_id)
            db.delete(user)
            db.commit()

    metrics = summarize(rows, chunk_count, args.top_k)
    result = {
        "benchmark_name": "bookies-rag-fastapi",
        "book": args.book.name,
        "question_count": len(rows),
        "top_k": args.top_k,
        "metrics": metrics,
        "results": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
