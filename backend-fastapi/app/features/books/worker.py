"""Runs slow work after the request has been answered, one job at a time.

One at a time keeps the memory low, and a queue of uploads never blocks the request threads.
The queue lives in this process: a restart loses it (see service.fail_interrupted_books).
"""
import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

logger = logging.getLogger(__name__)

executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ingestion")


def submit(job: Callable[..., None], *args) -> None:
    executor.submit(run, job, *args)


def run(job: Callable[..., None], *args) -> None:
    try:
        job(*args)
    except Exception:  # the executor would swallow it
        logger.exception("Background job failed")
