"""Embedding models behind one small interface (ADR-007).

- `OpenAIEmbedder`: text-embedding-3-small, 1536 dimensions. It needs OPENAI_API_KEY
  and is used only when the key is set.
- `HashingEmbedder`: the offline stand-in. It hashes words and word pairs into 1536
  signed buckets (feature hashing) and normalises the vector. It has no semantics
  beyond shared words, so retrieval numbers measured with it are labelled
  "stand-in embeddings" and are a floor for what the real model gives.

Both are deterministic for the same text, and both cache by text hash, so
re-embedding unchanged chunks costs nothing.
"""

import hashlib
import math
import os
import re
from typing import Protocol

import httpx

DIMENSIONS = 1536
_WORD = re.compile(r"[a-z0-9]+(?:[.%][0-9]+)?")


class Embedder(Protocol):
    name: str
    dimensions: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


def _key(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class HashingEmbedder:
    """Offline stand-in for text-embedding-3-small: same size, no network, no key."""

    name = "hashing-stand-in"
    dimensions = DIMENSIONS

    def __init__(self) -> None:
        self._cache: dict[str, list[float]] = {}

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._one(t) for t in texts]

    def _one(self, text: str) -> list[float]:
        key = _key(text)
        if key not in self._cache:
            words = _WORD.findall(text.lower())
            features = words + [f"{a} {b}" for a, b in zip(words, words[1:], strict=False)]
            vector = [0.0] * self.dimensions
            for feature in features:
                digest = hashlib.blake2b(feature.encode(), digest_size=8).digest()
                bucket = int.from_bytes(digest[:4], "big") % self.dimensions
                vector[bucket] += 1.0 if digest[4] & 1 else -1.0
            norm = math.sqrt(sum(v * v for v in vector)) or 1.0
            self._cache[key] = [v / norm for v in vector]
        return self._cache[key]


class OpenAIEmbedder:  # pragma: no cover - needs a key; tested under the external marker
    """text-embedding-3-small through the OpenAI API, batched, cached by text hash."""

    name = "text-embedding-3-small"
    dimensions = DIMENSIONS

    def __init__(self, api_key: str, base_url: str = "https://api.openai.com/v1") -> None:
        self._client = httpx.Client(
            base_url=base_url, headers={"Authorization": f"Bearer {api_key}"}, timeout=30
        )
        self._cache: dict[str, list[float]] = {}

    def embed(self, texts: list[str]) -> list[list[float]]:
        missing = [t for t in dict.fromkeys(texts) if _key(t) not in self._cache]
        for start in range(0, len(missing), 100):
            batch = missing[start : start + 100]
            response = self._client.post("/embeddings", json={"model": self.name, "input": batch})
            response.raise_for_status()
            for text, item in zip(batch, response.json()["data"], strict=True):
                self._cache[_key(text)] = item["embedding"]
        return [self._cache[_key(t)] for t in texts]


def embedder_from_environment() -> Embedder:
    """The real model when OPENAI_API_KEY is set, otherwise the offline stand-in."""
    key = os.environ.get("OPENAI_API_KEY")
    if key:  # pragma: no cover - needs a key
        return OpenAIEmbedder(key)
    return HashingEmbedder()


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norms = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norms if norms else 0.0
