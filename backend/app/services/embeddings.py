"""Text embeddings with fastembed (ONNX Runtime, CPU, no PyTorch). Model loads lazily once per process."""
from __future__ import annotations

import threading
from collections.abc import Iterable

from app.core.config import settings
from app.utils.logger import get_logger

logger = get_logger("embeddings")

_model = None
_lock = threading.Lock()

# bge models expect this instruction prefix on *queries* (not on passages) for retrieval.
_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


class EmbeddingError(Exception):
    pass


def _get_model():
    global _model
    if _model is None:
        with _lock:
            if _model is None:
                from fastembed import TextEmbedding

                logger.info("embedding_model_loading", model=settings.EMBEDDING_MODEL)
                _model = TextEmbedding(settings.EMBEDDING_MODEL, cache_dir=settings.EMBEDDING_CACHE_DIR)
                logger.info("embedding_model_ready")
    return _model


def is_loaded() -> bool:
    return _model is not None


def warm_up() -> None:
    embed_query("warm up")


def embed_query(text: str) -> list[float]:
    prefix = _QUERY_PREFIX if "bge" in settings.EMBEDDING_MODEL.lower() else ""
    try:
        vec = next(iter(_get_model().embed([prefix + text])))
    except Exception as e:  # noqa: BLE001 — surface as a typed error
        raise EmbeddingError(f"embedding failed: {type(e).__name__}") from e
    return vec.tolist()


def embed_passages(texts: Iterable[str], batch_size: int = 128) -> list[list[float]]:
    return [v.tolist() for v in _get_model().embed(list(texts), batch_size=batch_size)]
