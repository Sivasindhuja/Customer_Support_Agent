"""Portable binary encoding for embedding vectors (durable DB storage).

Format: float32 little-endian numpy bytes.
Metadata (stored separately in DB): model name/version, dim, format, config hash.
"""
from __future__ import annotations

import hashlib
import json
from typing import Iterable, List

import numpy as np

EMBEDDING_FORMAT = "float32-npy-bytes-v1"


def encode_embedding(vector: Iterable[float]) -> bytes:
    arr = np.asarray(list(vector), dtype=np.float32)
    return arr.tobytes()


def decode_embedding(blob: bytes, dim: int | None = None) -> List[float]:
    arr = np.frombuffer(blob, dtype=np.float32)
    if dim is not None and arr.size != dim:
        # tolerate mismatch by trunc/pad? no - better raise
        raise ValueError(f"Embedding dim mismatch: expected {dim}, got {arr.size}")
    return arr.astype(float).tolist()


def embedding_config_hash(model_name: str, dim: int, chunk_size: int, chunk_overlap: int) -> str:
    payload = json.dumps({
        "model": model_name,
        "dim": dim,
        "chunk_size": chunk_size,
        "chunk_overlap": chunk_overlap,
        "format": EMBEDDING_FORMAT,
    }, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]
