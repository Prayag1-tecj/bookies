"""Text to vectors, with the same model as Django (all-MiniLM-L6-v2) but without PyTorch."""
from functools import cache
from threading import Lock

import numpy as np
from fastembed import TextEmbedding

from app.core.config import get_settings

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
# Texts per model run. On a CPU, bigger batches were not faster and used more memory.
BATCH_SIZE = 1

load_lock = Lock()


@cache
def load_model() -> TextEmbedding:
    return TextEmbedding(MODEL, cache_dir=str(get_settings().embedding_cache_dir))


def embed(texts: list[str]) -> list[np.ndarray]:
    with load_lock:  # two first uploads at once must not load the model twice
        model = load_model()
    return list(model.embed(texts, batch_size=BATCH_SIZE))
