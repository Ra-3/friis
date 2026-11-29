"""Stand-ins for the document screener's tests (ADR-019): an embedder that separates
finance from everything else, and GPT-5 Mini's recorded replies."""

import hashlib
from typing import Any

from friis.llm.client import LLMReply
from friis.llm.usage import Usage
from friis.prompts import PromptTemplate
from friis.retrieval.embeddings import DIMENSIONS

FINANCE = ("risk", "portfolio", "limit", "investment", "exposure", "compliance")


class ByTopic:
    """A stand-in with the real model's name, so the screener measures with its line: a
    text that names a finance word lies on one axis, any other text on an axis of its own."""

    name = "text-embedding-3-small"
    dimensions = DIMENSIONS

    def __init__(self) -> None:
        self.embedded: list[str] = []

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.embedded += texts
        return [self._one(text) for text in texts]

    def _one(self, text: str) -> list[float]:
        vector = [0.0] * DIMENSIONS
        if any(word in text.lower() for word in FINANCE):
            vector[0] = 1.0
        else:
            digest = hashlib.blake2b(text.encode(), digest_size=4).digest()
            vector[1 + int.from_bytes(digest, "big") % (DIMENSIONS - 1)] = 1.0
        return vector


class Recorded:
    """GPT-5 Mini's replies, in the order they are asked for; an exception is raised."""

    model = "gpt-5-mini-2025-08-07"
    can_write = True

    def __init__(self, *replies: Any) -> None:
        self.replies = list(replies)
        self.asked: list[tuple[str, dict[str, str]]] = []

    async def complete(
        self,
        prompt: PromptTemplate,
        values: dict[str, str],
        usage: Usage | None = None,
        effort: str = "minimal",
    ) -> LLMReply:
        usage = usage or Usage()
        usage.reserve()
        self.asked.append((prompt.id, values))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        usage.record(self.model, 400, 10)
        return LLMReply(reply, self.model, 400, 10, 5.0)
