"""Embedding models behind one small interface (ADR-007).

- `OpenAIEmbedder`: text-embedding-3-small, 1536 dimensions, on Azure OpenAI or
  OpenAI. It is used only when one of them is configured (llm.endpoint).
- `HashingEmbedder`: the offline stand-in. It hashes words and word pairs into 1536
  signed buckets (feature hashing) and normalises the vector. It has no semantics
  beyond shared words, so retrieval numbers measured with it are labelled
  "stand-in embeddings" and are a floor for what the real model gives.

Both are deterministic for the same text. Neither keeps a vector: every `embed` call
computes it again (owner decision, Nov 24: nothing is cached), so a question asked
twice calls the embedding model twice.
"""

import hashlib
import math
import re
from typing import Protocol

import httpx
import numpy as np

from friis.llm.endpoint import KEEP_ALIVE_S, OPENAI_URL, endpoint_from_environment
from friis.llm.usage import current_usage
from friis.observability.tracing import child_span

DIMENSIONS = 1536
# Texts per embedding request. A request of 100 took 11 s from a laptop to another
# continent and, once, more than the 30 s limit; 50 finish well inside it.
BATCH = 50
_WORD = re.compile(r"[a-z0-9]+(?:[.%][0-9]+)?")


class Embedder(Protocol):
    name: str
    dimensions: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class HashingEmbedder:
    """Offline stand-in for text-embedding-3-small: same size, no network, no key."""

    name = "hashing-stand-in"
    dimensions = DIMENSIONS

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._one(t) for t in texts]

    def _one(self, text: str) -> list[float]:
        words = _WORD.findall(text.lower())
        features = words + [f"{a} {b}" for a, b in zip(words, words[1:], strict=False)]
        vector = [0.0] * self.dimensions
        for feature in features:
            digest = hashlib.blake2b(feature.encode(), digest_size=8).digest()
            bucket = int.from_bytes(digest[:4], "big") % self.dimensions
            vector[bucket] += 1.0 if digest[4] & 1 else -1.0
        norm = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / norm for v in vector]


class OpenAIEmbedder:
    """text-embedding-3-small on OpenAI or Azure OpenAI, in batches of 50 texts.

    `name` is FRIIS's label for the model; on Azure the request names the deployment.
    Every call asks the model: no vector is kept. A text repeated inside one call is
    sent once, which is not a cache, only one request not carrying it twice.
    """

    name = "text-embedding-3-small"
    dimensions = DIMENSIONS

    def __init__(
        self, api_key: str, base_url: str = OPENAI_URL, deployment: str | None = None
    ) -> None:
        self._send_as = deployment or self.name
        # Where the calls go, for the trace: only Azure names a deployment (llm.endpoint).
        self.service = "azure_openai" if deployment else "openai"
        self._client = httpx.Client(
            base_url=base_url,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=30,
            limits=httpx.Limits(keepalive_expiry=KEEP_ALIVE_S),
        )

    def embed(self, texts: list[str]) -> list[list[float]]:
        distinct = list(dict.fromkeys(texts))
        vectors: dict[str, list[float]] = {}  # this call's only
        for start in range(0, len(distinct), BATCH):
            batch = distinct[start : start + BATCH]
            with child_span(
                "embedding.batch",
                observation_type="embedding",
                model=self.name,
                service=self.service,
                texts=len(batch),
                usage_known=False,
            ) as span:
                span.content["input"] = batch  # the texts embedded (dashboard only)
                response = self._post({"model": self._send_as, "input": batch})
                response.raise_for_status()
                body = response.json()
                span.content["output"] = {
                    "vectors": len(body.get("data", [])),
                    "dimensions": DIMENSIONS,
                }
                tokens = body.get("usage", {}).get("prompt_tokens")
                if tokens is not None:
                    # The question's own usage (SLO 17): its cost is the model's and
                    # the embeddings'. Outside a question this lands on a throwaway.
                    spent = current_usage().record_embedding(self.name, tokens)
                    span.attributes.update(
                        usage_known=True,
                        usage_details={"input": tokens},
                        cost_details={"total": spent},
                    )
                for text, item in zip(batch, body["data"], strict=True):
                    vectors[text] = item["embedding"]
        return [vectors[t] for t in texts]

    def _post(self, body: dict[str, object]) -> httpx.Response:
        """One embedding request; a failure in transit (a stall, a dropped connection)
        is repeated once. Embedding the same text twice gives the same vector."""
        try:
            return self._client.post("/embeddings", json=body)
        except httpx.TransportError:
            return self._client.post("/embeddings", json=body)


def embedder_from_environment() -> Embedder:
    """The real model on Azure OpenAI or OpenAI (llm.endpoint), else the stand-in."""
    endpoint = endpoint_from_environment()
    if endpoint is None:
        return HashingEmbedder()
    return OpenAIEmbedder(endpoint.api_key, endpoint.base_url, endpoint.embedding_deployment)


def cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b):
        raise ValueError(f"vectors of different sizes: {len(a)} and {len(b)}")
    va, vb = np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)
    norms = float(np.linalg.norm(va) * np.linalg.norm(vb))
    return float(va @ vb) / norms if norms else 0.0
