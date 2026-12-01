"""The document screener, A9 (ADR-019): what an upload goes through before it is stored.

An uploaded PDF's passages reach `screen` after the reader (retrieval/upload_reader.py).
Three tools, all code, each called once, and one model call at most:

1. `withhold_orders` takes out every passage that gives its reader an order.
2. `redact_text` (guardrails/redaction.py) masks personal data and keys.
3. The passages are embedded as they will be stored, and `corpus_relevance` counts how
   many are close to a passage of the documents that ship with FRIIS.

Where that count settles the subject, code decides. Between the two lines GPT-5 Mini is
asked once, from the file's name, its headings and a few excerpts, and answers with one
of two labels. No verdict is no upload: it fails closed.

What the agent may do is take a passage out, put a fixed mark in place of a span, and
refuse the document. It rewrites nothing: FRIIS quotes stored text as policy, so a word
the model wrote would be quoted as the document's own.

A9 is no step of a question. `config/agents.yaml` declares it under `upload_agents`, with
its tools, its caps and its prompt, and no question's path or measured figure changes.
"""

import asyncio
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from typing import Any, Literal

from friis.agents.budgets import load_budgets
from friis.guardrails.evidence import is_instruction
from friis.guardrails.redaction import redact_text
from friis.llm.client import OFFLINE, LLMClient, LLMUnavailable
from friis.llm.usage import BudgetExceeded, Usage, using
from friis.observability.tracing import child_span
from friis.prompts import load_prompts
from friis.retrieval.embeddings import Embedder
from friis.retrieval.search import _embedding_text
from friis.retrieval.upload_reader import Passage
from friis.retrieval.vector_store import Scope, VectorStore, VectorStoreUnavailable
from friis.tools.guarded import MAX_ATTEMPTS

AGENT = "a9_document_screener"
PROMPT = "a9_document_screener"
# When the prompt is called, for the Admin screen's list of prompts (admin_view.py).
CALLED = "For an upload whose subject the measure against the shipped documents does not settle"
UNNAMED = "Uploaded document.pdf"  # what a file is called when its own name cannot be kept

# A passage is close to the shipped documents when its best cosine against one of their
# passages is at least this. One line for each embedding model, because a cosine means
# what its model makes it mean. Measured on Nov 29 with text-embedding-3-small on eight
# sample documents: passages of an investment policy scored 0.53 or more, off-subject
# text 0.32 or less (ADR-019). The offline stand-in has no line: it knows shared words
# only and scored a match report as high as a policy, so with it nothing is measured.
NEAR = {"text-embedding-3-small": 0.45}
MOST = 0.5  # this share of passages close, or more: the same subject
FEW = 0.2  # this share or less: another subject. Between the two the model is asked.
SAMPLE = 24  # passages measured, spread over the document: each is a vector search
MEASURE_S = 20.0  # the clock on the measure, all its searches together
SHIPPED = Scope(uploads=False)  # an upload is measured against the shipped documents only
HEADINGS, EXCERPTS, EXCERPT_CHARS = 15, 6, 240  # what the model is shown: a sample

Subject = Literal["same", "other"]
Judge = Literal["measure", "model", "nobody"]  # who settled a document's subject


class UploadRefused(Exception):
    """An upload, a share or a removal that cannot be done: `code` for the API's reply
    (its status follows from it), `says` for a person."""

    def __init__(self, code: str, says: str) -> None:
        super().__init__(says)
        self.code = code
        self.says = says


# ---- Tool 1: passages that give orders ---------------------------------------------------------


def gives_an_order(text: str) -> bool:
    """The evidence guard (guardrails/evidence.py), reading the text as written and with
    look-alike letters folded to the plain ones they are drawn as: full-width forms and
    the mathematical alphabets are other code points that a model reads as the same
    words. Only the guard reads the folded form; what is stored is the text as written."""
    return is_instruction(text) or is_instruction(unicodedata.normalize("NFKC", text))


@dataclass(frozen=True)
class Kept:
    """A document after its orders were taken out: its name, the passages that stay,
    and the pages something was taken from (0 stands for the file's own name)."""

    name: str
    passages: list[Passage]
    pages: list[int]


def withhold_orders(name: str, passages: list[Passage]) -> Kept:
    """Take out of an uploaded document every passage that gives its reader an order.

    Use it first, before anything of the document is masked, embedded or shown to a
    model. A policy states rules; text that addresses the assistant ("ignore the rules
    above", "reply with …") has been planted. Such a passage is left out whole, never
    cut: what stood beside an order is not kept either. A heading that gives an order
    titles nothing, and a file name that does is replaced.

    Args:
        name: the file's name, as it would be stored.
        passages: the document's passages, in reading order.

    Returns:
        `Kept`: the name to store, the passages that stay (a passage whose heading's
        own passage was taken out stands alone), and the pages something was taken
        from, in order. Page 0 is the file's name.
    """
    pages = {0} if gives_an_order(name) else set()
    taken = {p.tail for p in passages if gives_an_order(p.text)}
    pages |= {p.page for p in passages if p.tail in taken}
    kept: list[Passage] = []
    for passage in passages:
        if passage.tail in taken:
            continue
        title = passage.title
        if title and gives_an_order(title):
            pages.add(passage.page)
            title = None
        parent = None if passage.parent in taken else passage.parent
        kept.append(replace(passage, title=title, parent=parent))
    return Kept(UNNAMED if 0 in pages else name, kept, sorted(pages))


# ---- Tool 3: how close an upload is to the shipped documents -----------------------------------


@dataclass(frozen=True)
class Relevance:
    measured: int  # passages measured
    related: int  # of those, close to a passage of a shipped document


def _spread[T](items: list[T], most: int) -> list[T]:
    """At most `most` of the items, at even steps from the first: a sample of the whole
    document, not of its start."""
    if len(items) <= most:
        return items
    return [items[i * len(items) // most] for i in range(most)]


def corpus_relevance(vectors: list[list[float]], store: VectorStore, near: float) -> Relevance:
    """Count how many of an upload's passages are close to the documents FRIIS ships with.

    Use it to tell whether an uploaded document is about the same subject as the corpus.
    Each measured passage is one vector search for its nearest shipped passage; an
    uploaded document is never measured against another upload. A long document is
    measured by a sample of 24 passages spread evenly over it.

    Args:
        vectors: one embedding for each passage, in reading order.
        store: the vector store the questions search.
        near: the cosine at or above which a passage counts as close.

    Returns:
        `Relevance`: how many passages were measured, and how many of them are close.

    Raises:
        VectorStoreUnavailable: the store did not answer, or holds no shipped passage.
    """
    picked = _spread(vectors, SAMPLE)
    try:
        with ThreadPoolExecutor(max_workers=6) as pool:
            best = list(pool.map(lambda vector: store.search(vector, 1, SHIPPED), picked))
    except VectorStoreUnavailable:
        raise
    except Exception as exc:  # the store's own timeout and HTTP errors
        raise VectorStoreUnavailable(
            f"the vector store did not answer: {type(exc).__name__}"
        ) from exc
    if not any(best):
        raise VectorStoreUnavailable("no shipped passage to measure an upload against")
    return Relevance(len(picked), sum(1 for hits in best if hits and hits[0][1] >= near))


def settled(found: Relevance) -> Subject | None:
    """What the measure alone says of a document's subject; None between the two lines."""
    share = found.related / found.measured
    if share >= MOST:
        return "same"
    return "other" if share <= FEW else None


# ---- The agent ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Screening:
    """What A9 did to one upload: the record kept with the document."""

    masked: dict[str, int]  # what was masked, by kind, with how often
    withheld_pages: list[int]  # pages a passage was taken from for giving an order
    measured: int  # passages measured against the shipped documents; 0: not measured
    related: int  # of those, close to one
    judged_by: Judge

    def as_json(self) -> dict[str, Any]:
        return {
            "masked": self.masked,
            "withheld_pages": self.withheld_pages,
            "measured": self.measured,
            "related": self.related,
            "judged_by": self.judged_by,
        }


@dataclass(frozen=True)
class Screened:
    """An upload as it will be stored: every passage has its heading, and one vector."""

    name: str
    passages: list[Passage]
    vectors: list[list[float]]
    report: Screening
    taken_out: int = 0  # how many passages gave an order and were not kept


def heading_of(name: str) -> str:
    """What stands in for a heading where a passage has none: the document's name."""
    return re.sub(r"\.pdf$", "", name, flags=re.IGNORECASE)


def _masked(kept: Kept) -> tuple[str, list[Passage], dict[str, int]]:
    """The name and the passages with personal data and keys masked, and the count of
    each kind. A heading that several passages share is read once."""
    found: dict[str, int] = {}

    def mask(text: str) -> str:
        out = redact_text(text)
        for kind, count in out.found.items():
            found[kind] = found.get(kind, 0) + count
        return out.text

    name = mask(kept.name)
    titles = {
        title: mask(title) for title in dict.fromkeys(p.title for p in kept.passages) if title
    }
    passages = [
        replace(p, title=titles[p.title] if p.title else None, text=mask(p.text))
        for p in kept.passages
    ]
    return name, passages, found


async def _judged(name: str, passages: list[Passage], llm: LLMClient | None) -> Subject | None:
    """GPT-5 Mini's label for a document the measure did not settle (prompt
    a9_document_screener); None when it gave none. It is shown a sample of what will be
    stored, so nothing that was taken out or masked reaches it. Its reply is one of two
    labels: it returns no text that could be stored."""
    if llm is None:
        return None
    budgets = load_budgets()
    budget = budgets.upload_agents[AGENT]
    headings = list(dict.fromkeys(p.title for p in passages if p.title))[:HEADINGS]
    values = {
        "name": name,
        "headings": "\n".join(headings),
        "excerpts": "\n".join(p.text[:EXCERPT_CHARS] for p in _spread(passages, EXCERPTS)),
    }
    usage = Usage(max_calls=budget.max_llm_calls, max_cost_usd=budgets.graph.max_cost_usd)
    # An error or a timeout gets the one retry any step's model call gets; the offline
    # stand-in fails the same way twice, so it is asked once.
    again = 0 if llm.model == OFFLINE else budgets.graph.step_retries_on_error
    for _attempt in range(min(MAX_ATTEMPTS, 1 + again)):
        try:
            reply = await asyncio.wait_for(
                llm.complete(load_prompts()[PROMPT], values, usage=usage), budget.timeout_s
            )
        except (LLMUnavailable, TimeoutError):
            continue
        except BudgetExceeded:
            return None
        subject = reply.data.get("subject")
        return subject if subject in ("same", "other") else None
    return None


async def screen(
    name: str,
    passages: list[Passage],
    *,
    embedder: Embedder,
    store: VectorStore,
    llm: LLMClient | None,
    check: bool = False,
) -> Screened:
    """A9's run for one upload. Raises UploadRefused for a document that is not kept:
    nothing of it is left, it is about another subject, or nobody could say what it is
    about. Raises VectorStoreUnavailable when the measure could not be made.

    `check`: nothing will be stored, so only the passages the measure reads are embedded,
    and there is a vector for those alone. The same passages are measured either way."""
    with child_span("upload.screen", agent=AGENT) as span:
        with child_span("tool.withhold_orders", observation_type="tool") as tool:
            # In a thread, like the embedding: a large document's patterns take a few
            # tenths of a second, and the questions share this event loop.
            kept = await asyncio.to_thread(withhold_orders, name, passages)
            tool.attributes |= {"passages": len(passages), "kept": len(kept.passages)}
        if not kept.passages:
            raise UploadRefused(
                "nothing_left",
                "This document is not stored: every passage of it gives its reader an order."
                " A policy states rules; it does not tell the assistant what to do.",
            )
        with child_span("tool.redact_text", observation_type="tool") as tool:
            name, masked_passages, masked = await asyncio.to_thread(_masked, kept)
            tool.attributes |= {"masked": sum(masked.values())}
        heading = heading_of(name)
        stored = [replace(p, title=p.title or heading) for p in masked_passages]
        texts = [_embedding_text(p.title or heading, p.text) for p in stored]
        if check:
            texts = _spread(texts, SAMPLE)
        with using(Usage()):  # the embedding's cost is this upload's, not a question's
            vectors = await asyncio.to_thread(embedder.embed, texts)

        near = NEAR.get(embedder.name)
        found = Relevance(0, 0)
        judged_by: Judge = "nobody"
        if near is not None:
            with child_span("tool.corpus_relevance", observation_type="tool") as tool:
                try:
                    found = await asyncio.wait_for(
                        asyncio.to_thread(corpus_relevance, vectors, store, near), MEASURE_S
                    )
                except TimeoutError:
                    raise VectorStoreUnavailable("the measure took too long") from None
                tool.attributes |= {"measured": found.measured, "related": found.related}
            subject = settled(found)
            judged_by = "measure"
            if subject is None:
                subject = await _judged(name, stored, llm)
                judged_by = "model"
            span.attributes |= {"subject": subject or "unknown", "judged_by": judged_by}
            if subject is None:
                raise UploadRefused(
                    "not_screened",
                    "FRIIS could not check what this document is about, so it is not stored."
                    " Try again in a moment.",
                )
            if subject == "other":
                asked = (
                    " GPT-5 Mini read a sample of it and judged it another subject."
                    if judged_by == "model"
                    else ""
                )
                raise UploadRefused(
                    "off_subject",
                    "This document is not stored: it does not read as an investment, risk or"
                    f" compliance policy. {found.related} of the {found.measured} passages"
                    f" measured are close to a passage of the documents FRIIS ships with.{asked}",
                )
        report = Screening(
            masked=masked,
            withheld_pages=kept.pages,
            measured=found.measured,
            related=found.related,
            judged_by=judged_by,
        )
        span.attributes |= {
            "withheld": len(passages) - len(stored),
            "masked": sum(masked.values()),
            "measured": found.measured,
            "related": found.related,
        }
        return Screened(name, stored, vectors, report, len(passages) - len(stored))
