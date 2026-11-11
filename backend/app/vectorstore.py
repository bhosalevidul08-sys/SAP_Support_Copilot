"""Vector storage behind one small interface, with two interchangeable backends.

``VectorStore`` is deliberately tiny: ``add``, ``query``, ``count``, ``get``. Embeddings
are always passed in explicitly -- no backend is ever allowed to embed anything itself,
so there is exactly one embedding code path (:mod:`app.embed`).

Two implementations:

* :class:`ChromaVectorStore` -- chromadb ``PersistentClient``, telemetry off, cosine
  space, no embedding function.
* :class:`NumpyVectorStore` -- the same interface over a single ``.npz`` file and a
  brute-force dot product. 1,800 vectors of 384 floats is 2.8 MB, so an exhaustive
  search is instant; this exists so the project still runs if chromadb will not install.

Scores are cosine similarity: ``1 - cosine_distance``, so 1.0 is identical and 0.0 is
orthogonal. Both backends return the same thing in the same order.
"""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Protocol, Sequence, runtime_checkable

import numpy as np

from .config import get_settings

#: Metadata value types both backends accept. Chroma rejects ``None``.
MetaValue = str | int | float | bool
Metadata = Mapping[str, MetaValue]

#: Equality-only filter on metadata keys, e.g. ``{"split": "train"}``.
Where = Mapping[str, MetaValue]


@dataclass(frozen=True, slots=True)
class SearchHit:
    """One retrieval result."""

    id: str
    score: float
    document: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Return the hit as a plain JSON-serialisable dict."""
        return {
            "id": self.id,
            "score": self.score,
            "document": self.document,
            "metadata": dict(self.metadata),
        }


@runtime_checkable
class VectorStore(Protocol):
    """The storage contract every backend implements."""

    name: str

    def add(
        self,
        ids: Sequence[str],
        embeddings: np.ndarray,
        documents: Sequence[str],
        metadatas: Sequence[Metadata],
    ) -> None:
        """Insert or replace ``ids`` with their vectors, text and metadata."""

    def query(
        self,
        embedding: np.ndarray,
        k: int = 5,
        where: Where | None = None,
        exclude_ids: Iterable[str] | None = None,
    ) -> list[SearchHit]:
        """Return the ``k`` nearest hits, best first."""

    def get(self, ids: Sequence[str]) -> list[SearchHit]:
        """Return the stored records for ``ids``, with ``score`` 1.0."""

    def all(self) -> list[SearchHit]:
        """Return every stored record, with ``score`` 1.0.

        Only sensible for the small collections -- the 90 messages and the 90 SOPs --
        where something needs the whole set rather than a search over it.
        """

    def count(self) -> int:
        """Number of stored vectors."""


def _as_matrix(embeddings: np.ndarray) -> np.ndarray:
    """Coerce embeddings to a 2-D float32 array."""
    matrix = np.asarray(embeddings, dtype=np.float32)
    if matrix.ndim == 1:
        matrix = matrix.reshape(1, -1)
    return matrix


def _chroma_where(where: Where | None) -> dict[str, Any] | None:
    """Translate a flat equality mapping into Chroma's filter syntax.

    Chroma accepts exactly one operator per filter, so ``{"module": "FICO",
    "split": "train"}`` has to become ``{"$and": [{"module": ...}, {"split": ...}]}``.
    """
    if not where:
        return None
    clauses = [{key: value} for key, value in where.items()]
    if len(clauses) == 1:
        return clauses[0]
    return {"$and": clauses}


def _overfetch(k: int, exclude: set[str]) -> int:
    """How many raw hits to ask the backend for.

    Excluded ids are dropped after the search, so ask for enough of them that the
    exclusions cannot empty the result.
    """
    return k + len(exclude)


# --------------------------------------------------------------------------- chroma


class ChromaVectorStore:
    """chromadb-backed store, cosine space, one collection per ``name``."""

    def __init__(self, name: str, *, path: Path | None = None, rebuild: bool = False) -> None:
        import chromadb
        from chromadb.config import Settings as ChromaSettings

        self.name = name
        self._path = path or get_settings().chroma_dir
        self._path.mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(
            path=str(self._path),
            settings=ChromaSettings(anonymized_telemetry=False, is_persistent=True),
        )
        if rebuild:
            try:
                self._client.delete_collection(name)
            except Exception:  # noqa: BLE001 - absent collection, nothing to delete
                pass
        self._collection = self._create_collection()

    def _create_collection(self) -> Any:
        """Get or create the collection with cosine space and no embedding function.

        chromadb moved the distance metric from ``metadata["hnsw:space"]`` to
        ``configuration["hnsw"]["space"]``; try the current API first and fall back so
        the project works across both.
        """
        try:
            return self._client.get_or_create_collection(
                name=self.name,
                configuration={"hnsw": {"space": "cosine"}},
                embedding_function=None,
            )
        except (TypeError, ValueError):
            return self._client.get_or_create_collection(
                name=self.name,
                metadata={"hnsw:space": "cosine"},
                embedding_function=None,
            )

    def add(
        self,
        ids: Sequence[str],
        embeddings: np.ndarray,
        documents: Sequence[str],
        metadatas: Sequence[Metadata],
    ) -> None:
        matrix = _as_matrix(embeddings)
        if not (len(ids) == len(matrix) == len(documents) == len(metadatas)):
            raise ValueError("ids, embeddings, documents and metadatas must be the same length")
        if not ids:
            return
        # Chroma's SQLite writer is happiest in moderate batches.
        step = 500
        for start in range(0, len(ids), step):
            stop = start + step
            self._collection.upsert(
                ids=list(ids[start:stop]),
                embeddings=matrix[start:stop].tolist(),
                documents=list(documents[start:stop]),
                metadatas=[dict(meta) for meta in metadatas[start:stop]],
            )

    def query(
        self,
        embedding: np.ndarray,
        k: int = 5,
        where: Where | None = None,
        exclude_ids: Iterable[str] | None = None,
    ) -> list[SearchHit]:
        exclude = set(exclude_ids or ())
        total = self.count()
        if total == 0 or k <= 0:
            return []
        wanted = min(_overfetch(k, exclude), total)
        result = self._collection.query(
            query_embeddings=_as_matrix(embedding)[:1].tolist(),
            n_results=wanted,
            where=_chroma_where(where),
            include=["documents", "metadatas", "distances"],
        )
        hits: list[SearchHit] = []
        ids = (result.get("ids") or [[]])[0]
        documents = (result.get("documents") or [[]])[0] or [""] * len(ids)
        metadatas = (result.get("metadatas") or [[]])[0] or [{}] * len(ids)
        distances = (result.get("distances") or [[]])[0] or [1.0] * len(ids)
        for identifier, document, metadata, distance in zip(
            ids, documents, metadatas, distances
        ):
            if identifier in exclude:
                continue
            hits.append(
                SearchHit(
                    id=str(identifier),
                    score=float(1.0 - float(distance)),
                    document=document or "",
                    metadata=dict(metadata or {}),
                )
            )
            if len(hits) == k:
                break
        return hits

    def get(self, ids: Sequence[str]) -> list[SearchHit]:
        if not ids:
            return []
        # Chroma rejects a duplicated id, but callers legitimately pass repeats (many
        # messages link to the same SOP), so look each one up once and fan out after.
        result = self._collection.get(
            ids=list(dict.fromkeys(str(identifier) for identifier in ids)),
            include=["documents", "metadatas"],
        )
        found = {
            str(identifier): (document, metadata)
            for identifier, document, metadata in zip(
                result.get("ids") or [],
                result.get("documents") or [],
                result.get("metadatas") or [],
            )
        }
        return [
            SearchHit(
                id=identifier,
                score=1.0,
                document=found[identifier][0] or "",
                metadata=dict(found[identifier][1] or {}),
            )
            for identifier in ids
            if identifier in found
        ]

    def all(self) -> list[SearchHit]:
        result = self._collection.get(include=["documents", "metadatas"])
        ids = result.get("ids") or []
        documents = result.get("documents") or [""] * len(ids)
        metadatas = result.get("metadatas") or [{}] * len(ids)
        return [
            SearchHit(
                id=str(identifier),
                score=1.0,
                document=document or "",
                metadata=dict(metadata or {}),
            )
            for identifier, document, metadata in zip(ids, documents, metadatas)
        ]

    def count(self) -> int:
        return int(self._collection.count())

    @property
    def distance_metric(self) -> str:
        """The configured distance metric, read back from the live collection."""
        configuration = getattr(self._collection, "configuration_json", None) or {}
        hnsw = configuration.get("hnsw") or {}
        space = hnsw.get("space")
        if space:
            return str(space)
        return str((self._collection.metadata or {}).get("hnsw:space", "unknown"))


# ---------------------------------------------------------------------------- numpy


class NumpyVectorStore:
    """Brute-force store over one ``.npz`` file. Same interface as Chroma."""

    def __init__(self, name: str, *, path: Path | None = None, rebuild: bool = False) -> None:
        self.name = name
        base = path or (get_settings().index_dir / "numpy")
        base.mkdir(parents=True, exist_ok=True)
        self._path = base / f"{name}.npz"
        self._ids: list[str] = []
        self._documents: list[str] = []
        self._metadatas: list[dict[str, Any]] = []
        self._vectors = np.zeros((0, 0), dtype=np.float32)
        if rebuild:
            self._path.unlink(missing_ok=True)
        else:
            self._load()

    def _load(self) -> None:
        if not self._path.exists():
            return
        with np.load(self._path, allow_pickle=False) as archive:
            self._ids = [str(value) for value in archive["ids"]]
            self._documents = [str(value) for value in archive["documents"]]
            self._metadatas = [json.loads(str(value)) for value in archive["metadatas"]]
            self._vectors = archive["vectors"].astype(np.float32, copy=False)

    def _save(self) -> None:
        temporary = self._path.with_suffix(f".npz.tmp{os.getpid()}")
        with temporary.open("wb") as handle:
            np.savez(
                handle,
                ids=np.array(self._ids, dtype=np.str_),
                documents=np.array(self._documents, dtype=np.str_),
                metadatas=np.array(
                    [json.dumps(meta) for meta in self._metadatas], dtype=np.str_
                ),
                vectors=self._vectors,
            )
        os.replace(temporary, self._path)

    def add(
        self,
        ids: Sequence[str],
        embeddings: np.ndarray,
        documents: Sequence[str],
        metadatas: Sequence[Metadata],
    ) -> None:
        matrix = _as_matrix(embeddings)
        if not (len(ids) == len(matrix) == len(documents) == len(metadatas)):
            raise ValueError("ids, embeddings, documents and metadatas must be the same length")
        if not ids:
            return
        position_of = {identifier: index for index, identifier in enumerate(self._ids)}
        fresh_rows: list[np.ndarray] = []
        for offset, identifier in enumerate(ids):
            identifier = str(identifier)
            document = documents[offset]
            metadata = dict(metadatas[offset])
            vector = matrix[offset]
            existing = position_of.get(identifier)
            if existing is None:
                position_of[identifier] = len(self._ids)
                self._ids.append(identifier)
                self._documents.append(document)
                self._metadatas.append(metadata)
                fresh_rows.append(vector)
            else:
                self._documents[existing] = document
                self._metadatas[existing] = metadata
                self._vectors[existing] = vector
        if fresh_rows:
            block = np.stack(fresh_rows).astype(np.float32)
            if self._vectors.size == 0:
                self._vectors = block
            else:
                self._vectors = np.vstack([self._vectors, block])
        self._save()

    def query(
        self,
        embedding: np.ndarray,
        k: int = 5,
        where: Where | None = None,
        exclude_ids: Iterable[str] | None = None,
    ) -> list[SearchHit]:
        if not self._ids or k <= 0:
            return []
        exclude = set(exclude_ids or ())
        vector = _as_matrix(embedding)[0]
        norm = float(np.linalg.norm(vector))
        if norm:
            vector = vector / norm

        candidates = np.arange(len(self._ids))
        if where:
            keep = [
                index
                for index in candidates
                if all(self._metadatas[index].get(key) == value for key, value in where.items())
            ]
            candidates = np.array(keep, dtype=int)
        if exclude:
            candidates = np.array(
                [index for index in candidates if self._ids[index] not in exclude], dtype=int
            )
        if candidates.size == 0:
            return []

        similarities = self._vectors[candidates] @ vector
        hits: list[SearchHit] = []
        for position in np.argsort(-similarities)[:k]:
            row = int(candidates[int(position)])
            hits.append(
                SearchHit(
                    id=self._ids[row],
                    score=float(similarities[int(position)]),
                    document=self._documents[row],
                    metadata=dict(self._metadatas[row]),
                )
            )
        return hits

    def get(self, ids: Sequence[str]) -> list[SearchHit]:
        position_of = {identifier: index for index, identifier in enumerate(self._ids)}
        return [
            SearchHit(
                id=identifier,
                score=1.0,
                document=self._documents[position_of[identifier]],
                metadata=dict(self._metadatas[position_of[identifier]]),
            )
            for identifier in ids
            if identifier in position_of
        ]

    def all(self) -> list[SearchHit]:
        return [
            SearchHit(
                id=identifier,
                score=1.0,
                document=self._documents[index],
                metadata=dict(self._metadatas[index]),
            )
            for index, identifier in enumerate(self._ids)
        ]

    def count(self) -> int:
        return len(self._ids)

    @property
    def distance_metric(self) -> str:
        """Always cosine: vectors are normalised and compared with a dot product."""
        return "cosine"


# --------------------------------------------------------------------------- factory

#: Collection names used by :mod:`app.ingest`.
INCIDENTS = "incidents"
SOPS = "sops"
MESSAGES = "messages"
COLLECTIONS = (INCIDENTS, SOPS, MESSAGES)


def chromadb_available() -> bool:
    """Whether chromadb can be imported in this environment."""
    try:
        import chromadb  # noqa: F401
    except Exception:  # noqa: BLE001 - any import failure means "use the fallback"
        return False
    return True


def open_store(
    name: str, *, rebuild: bool = False, backend: str | None = None
) -> VectorStore:
    """Open the store called ``name``.

    ``backend`` forces ``"chroma"`` or ``"numpy"``; by default Chroma is used when it
    imports and the NumPy fallback otherwise.
    """
    choice = backend or os.environ.get("VECTOR_BACKEND", "").strip().lower() or None
    if choice is None:
        choice = "chroma" if chromadb_available() else "numpy"
    if choice == "numpy":
        return NumpyVectorStore(name, rebuild=rebuild)
    if choice != "chroma":
        raise ValueError(f"unknown vector backend: {choice!r}")
    return ChromaVectorStore(name, rebuild=rebuild)


def drop_all(backend: str | None = None) -> None:
    """Delete every persisted collection. Used by ``app.ingest --rebuild``."""
    settings = get_settings()
    choice = backend or os.environ.get("VECTOR_BACKEND", "").strip().lower() or None
    if choice is None:
        choice = "chroma" if chromadb_available() else "numpy"
    if choice == "chroma":
        shutil.rmtree(settings.chroma_dir, ignore_errors=True)
    else:
        shutil.rmtree(settings.index_dir / "numpy", ignore_errors=True)
