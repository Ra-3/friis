"""`python -m friis.retrieval ingest | validate` (Tracker Task 16).

    ingest                                   # parse the 7 PDFs, store chunks in PostgreSQL;
                                             # with Astra keys, embed and upsert the vectors
    validate --items eval/golden_v1.jsonl    # recall and precision of hybrid search

Without Astra keys the vectors live in memory and are built from the stored chunks
when needed, so `ingest` stores chunks only. Without an Azure OpenAI or OpenAI key
(llm.endpoint) the offline hashing embedder stands in for text-embedding-3-small, and
the report says so.
"""

import argparse
import asyncio
import sys
from datetime import UTC, datetime
from pathlib import Path

from friis.db.failover import choose_database
from friis.db.pool import make_pool
from friis.evaluation.items import load_items
from friis.retrieval.embeddings import embedder_from_environment
from friis.retrieval.ingest import parse_corpus
from friis.retrieval.search import HybridRetriever, build_index, write_chunks
from friis.retrieval.vector_store import InMemoryVectorStore, VectorRecord, store_from_environment
from friis.settings import REPO_ROOT, Settings, get_settings

REPORTS_DIR = REPO_ROOT / "eval" / "reports"


def ingest(settings: Settings) -> str:
    database = choose_database(settings)
    version, chunks = parse_corpus()
    stored = write_chunks(database.url, version, chunks)
    store = store_from_environment()
    if isinstance(store, InMemoryVectorStore):
        where = "vectors: in memory, built from these chunks when the API or validate starts"
    else:  # pragma: no cover - needs an Astra token
        embedder = embedder_from_environment()
        vectors = embedder.embed([f"{c.section_title}: {c.text}" for c in chunks])
        store.upsert(
            [
                VectorRecord(c.chunk_id, v, c.doc_id, c.section, version)
                for c, v in zip(chunks, vectors, strict=True)
            ]
        )
        where = f"vectors: {len(chunks)} upserted to {store.name} with {embedder.name}"
    return f"{version}: {stored} chunks stored in {database.summary}; {where}"


async def validate(settings: Settings, items_path: Path, k: int, out: Path) -> Path:
    items = [i for i in load_items(items_path) if i.expected_output.citations]
    database = choose_database(settings)
    pool = make_pool(settings, database.url)
    await pool.open(wait=True)
    try:
        store, embedder = store_from_environment(), embedder_from_environment()
        if isinstance(store, InMemoryVectorStore):
            await build_index(pool, store, embedder)
        retriever = HybridRetriever(pool, store, embedder)
        rows: list[tuple[str, str, float, float]] = []
        for item in items:
            hits = await retriever.search(item.input.question, k)
            expected = set(item.expected_output.citations)
            found = {h.citation for h in hits}
            recall = len(expected & found) / len(expected)
            precision = sum(h.citation in expected for h in hits) / len(hits) if hits else 0.0
            rows.append((item.metadata.id, str(item.metadata.category), recall, precision))
    finally:
        await pool.close()
    return _write(rows, k, embedder.name, store.name, items_path, out)


def _write(
    rows: list[tuple[str, str, float, float]],
    k: int,
    embedder: str,
    store: str,
    path: Path,
    out: Path,
) -> Path:
    def mean(values: list[float]) -> float:
        return sum(values) / len(values) if values else 0.0

    stamp = datetime.now(UTC).strftime("%Y-%m-%d_%H%M%S")
    lines = [
        "# FRIIS retrieval validation",
        "",
        f"- **Run:** {stamp} · items {path} ({len(rows)} with expected sections) · top {k}",
        f"- **Embeddings:** {embedder} · **Vector store:** {store} · keyword: PostgreSQL full-text",
        "- **Recall** (SLO 6, target 0.75): share of expected sections among the top-k citations.",
        "- **Context precision** (SLO 3, target 0.70): share of top-k chunks from an expected"
        " section.",
    ]
    if embedder != "text-embedding-3-small":
        lines.append(
            "- **Stand-in embeddings:** the dense half used the offline hashing embedder, so these"
            " numbers are a floor; rerun with an Azure OpenAI or OpenAI key for the real model."
        )
    lines += ["", "| Category | Items | Recall@k | Precision@k |", "| --- | --- | --- | --- |"]
    for category in sorted({r[1] for r in rows}):
        group = [r for r in rows if r[1] == category]
        lines.append(
            f"| {category} | {len(group)} | {mean([r[2] for r in group]):.3f} | "
            f"{mean([r[3] for r in group]):.3f} |"
        )
    lines.append(
        f"| **all** | {len(rows)} | {mean([r[2] for r in rows]):.3f} | "
        f"{mean([r[3] for r in rows]):.3f} |"
    )
    misses = [r[0] for r in rows if r[2] == 0]
    lines += ["", f"Items with no expected section in the top {k}: {', '.join(misses) or 'none'}."]
    out.mkdir(parents=True, exist_ok=True)
    report = out / f"retrieval-{stamp}.md"
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m friis.retrieval")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("ingest")
    check = sub.add_parser("validate")
    check.add_argument("--items", type=Path, required=True)
    check.add_argument("--k", type=int, default=5)
    check.add_argument("--out", type=Path, default=REPORTS_DIR)
    args = parser.parse_args(argv)
    settings = get_settings()
    if args.command == "ingest":
        print(ingest(settings))
    else:
        print(f"report: {asyncio.run(validate(settings, args.items, args.k, args.out))}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
