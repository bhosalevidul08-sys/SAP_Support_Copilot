"""Sentence embeddings: a lazy CPU model plus a disk cache.

The model is never loaded at import time, and never loaded at all when every text
asked for is already cached -- which is what makes a second ``app.ingest`` run fast.

**Cache layout.** One consolidated ``.npz`` per embedding model, rather than one
``.npy`` per text. With ~2,000 texts the per-file variant means ~2,000 file opens on
every run; on Windows, with antivirus in the path, that costs noticeably more than a
single read of a 3 MB archive. The consolidated file is written through a temporary
file and ``os.replace``, so a crash mid-write cannot corrupt it, and the model name is
part of the filename so vectors from two different models can never be mixed. The cost
is that two processes embedding new texts at the same time will have one overwrite the
other's additions -- harmless, since the loser is simply recomputed next time.
"""

from __future__ import annotations

import hashlib
import os
import re
import threading
from pathlib import Path
from typing import Iterable, Sequence, TYPE_CHECKING

import numpy as np

from .config import get_settings

if TYPE_CHECKING:  # pragma: no cover - import only for type checking
    from sentence_transformers import SentenceTransformer

#: Dimensionality of all-MiniLM-L6-v2.
EMBED_DIM = 384

#: Encode batch size, kept small for an 8 GB CPU-only machine.
BATCH_SIZE = 32

_model: "SentenceTransformer | None" = None
_model_lock = threading.Lock()

_cache: dict[str, np.ndarray] | None = None
_cache_lock = threading.Lock()


def text_key(text: str) -> str:
    """Return the cache key for ``text``: the SHA-1 of its UTF-8 bytes."""
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def _model_slug(name: str) -> str:
    """Turn a model name into something safe to use as a filename."""
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")


def cache_path() -> Path:
    """Path of the consolidated embedding cache for the configured model."""
    settings = get_settings()
    return settings.emb_cache_dir / f"{_model_slug(settings.embed_model)}.npz"


def get_model() -> "SentenceTransformer":
    """Return the process-wide CPU SentenceTransformer, loading it on first use."""
    global _model
    if _model is None:
        with _model_lock:
            if _model is None:
                from sentence_transformers import SentenceTransformer

                _model = SentenceTransformer(get_settings().embed_model, device="cpu")
    return _model


def _load_cache() -> dict[str, np.ndarray]:
    """Return the in-memory cache, reading it from disk on first use."""
    global _cache
    if _cache is None:
        with _cache_lock:
            if _cache is None:
                _cache = {}
                path = cache_path()
                if path.exists():
                    try:
                        with np.load(path, allow_pickle=False) as archive:
                            keys = archive["keys"]
                            vectors = archive["vectors"].astype(np.float32, copy=False)
                        _cache = {
                            str(key): vectors[position]
                            for position, key in enumerate(keys)
                        }
                    except (OSError, ValueError, KeyError):
                        # A truncated or stale cache is not worth failing over; it will
                        # simply be rebuilt.
                        _cache = {}
    return _cache


def _flush_cache() -> None:
    """Write the in-memory cache to disk atomically."""
    cache = _load_cache()
    if not cache:
        return
    path = cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    keys = list(cache)
    vectors = np.stack([cache[key] for key in keys]).astype(np.float32, copy=False)
    temporary = path.with_suffix(f".npz.tmp{os.getpid()}")
    with temporary.open("wb") as handle:
        np.savez(handle, keys=np.array(keys, dtype="U40"), vectors=vectors)
    os.replace(temporary, path)


def _normalise(matrix: np.ndarray) -> np.ndarray:
    """L2-normalise the rows of ``matrix`` in float32."""
    matrix = np.asarray(matrix, dtype=np.float32)
    if matrix.ndim == 1:
        matrix = matrix.reshape(1, -1)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (matrix / norms).astype(np.float32)


def embed(texts: Sequence[str] | Iterable[str], *, use_cache: bool = True) -> np.ndarray:
    """Embed ``texts`` into an ``(n, 384)`` L2-normalised float32 array.

    Cached vectors are reused, only the misses are encoded, and the cache is flushed
    once at the end. An empty input returns an empty ``(0, 384)`` array.
    """
    items = [str(text) for text in texts]
    if not items:
        return np.zeros((0, EMBED_DIM), dtype=np.float32)

    if not use_cache:
        raw = get_model().encode(
            items, batch_size=BATCH_SIZE, convert_to_numpy=True, show_progress_bar=False
        )
        return _normalise(raw)

    cache = _load_cache()
    keys = [text_key(text) for text in items]
    missing_positions = [
        position for position, key in enumerate(keys) if key not in cache
    ]

    if missing_positions:
        # Encode each distinct missing text once, even if it appears several times.
        unique: dict[str, str] = {}
        for position in missing_positions:
            unique.setdefault(keys[position], items[position])
        pending_keys = list(unique)
        raw = get_model().encode(
            [unique[key] for key in pending_keys],
            batch_size=BATCH_SIZE,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        vectors = _normalise(raw)
        with _cache_lock:
            for position, key in enumerate(pending_keys):
                cache[key] = vectors[position]
        _flush_cache()

    return np.stack([cache[key] for key in keys]).astype(np.float32)


def embed_one(text: str, *, use_cache: bool = True) -> np.ndarray:
    """Embed a single string into a ``(384,)`` L2-normalised float32 vector."""
    return embed([text], use_cache=use_cache)[0]


def cache_size() -> int:
    """Number of vectors currently held in the embedding cache."""
    return len(_load_cache())


def reset_caches() -> None:
    """Drop the in-memory model and cache. Used by tests; not used in the app."""
    global _model, _cache
    with _model_lock:
        _model = None
    with _cache_lock:
        _cache = None
