from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Iterable, List, Optional, Protocol

from app.core.config import get_settings


class EmbeddingBackend(Protocol):
    def encode(self, texts: List[str], batch_size: int = 16) -> List[List[float]]:
        ...

    def get_dimension(self) -> int:
        ...


@dataclass
class EmbeddingInfo:
    model_name: str
    dimension: int


class SentenceTransformerBackend:
    def __init__(self, model_name: str):
        from sentence_transformers import SentenceTransformer  # lazy import

        self.model_name = model_name
        self._model = SentenceTransformer(model_name)
        # determine dim
        try:
            self._dim = int(self._model.get_sentence_embedding_dimension())
        except Exception:
            vec = self._model.encode(["dimension probe"], normalize_embeddings=True)[0]
            self._dim = len(vec)

    def encode(self, texts: List[str], batch_size: int = 16) -> List[List[float]]:
        if not texts:
            return []
        vectors = self._model.encode(
            texts,
            batch_size=batch_size,
            show_progress_bar=False,
            normalize_embeddings=True,
        )
        return [v.astype(float).tolist() for v in vectors]

    def get_dimension(self) -> int:
        return self._dim


class EmbeddingProvider:
    """Lazy, cached embedding provider. Supports injectable backend for tests."""

    _instance: Optional["EmbeddingProvider"] = None
    _lock = threading.Lock()

    def __init__(self, backend: Optional[EmbeddingBackend] = None, model_name: Optional[str] = None):
        self._backend = backend
        self._model_name = model_name or get_settings().embedding_model
        self._backend_lock = threading.Lock()

    @classmethod
    def get_instance(cls, backend: Optional[EmbeddingBackend] = None) -> "EmbeddingProvider":
        if backend is not None:
            return cls(backend=backend)
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    @classmethod
    def reset_instance(cls) -> None:
        with cls._lock:
            cls._instance = None

    def _ensure_backend(self) -> EmbeddingBackend:
        if self._backend is not None:
            return self._backend
        with self._backend_lock:
            if self._backend is None:
                self._backend = SentenceTransformerBackend(self._model_name)
        return self._backend

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def is_loaded(self) -> bool:
        return self._backend is not None

    def info(self) -> EmbeddingInfo:
        b = self._ensure_backend()
        return EmbeddingInfo(model_name=self._model_name, dimension=b.get_dimension())

    def embed_texts(self, texts: List[str], batch_size: Optional[int] = None) -> List[List[float]]:
        b = self._ensure_backend()
        bs = batch_size or get_settings().embedding_batch_size
        return b.encode(texts, batch_size=bs)

    def embed_query(self, text: str) -> List[float]:
        return self.embed_texts([text])[0]
