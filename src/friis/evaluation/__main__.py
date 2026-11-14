"""`python -m friis.evaluation validate | run | push`.

    validate --items eval/golden_v1.jsonl                     # schema, IDs, counts
    run      --items eval/golden_v1.jsonl --system rules      # LLM-free, no server
    run      --items eval/golden_v1.jsonl --system api --url http://localhost:8000
    run      --items eval/golden_v1.jsonl --system graph --database-url postgresql://…
             --split dev --gate eval/baseline-dev.json       # the merge-request gate
    push     --items eval/golden_v1.jsonl --dataset friis-golden-v1   # needs Langfuse keys

`run` writes a Markdown report to eval/reports/ and caches observations in
eval/.cache/, so the next run only calls the system for what changed (--no-cache to
force). --split dev runs the dev split only: the quick check on every merge request.
--ids GQ-001,GQ-024 runs only those items: a live run costs money for every item.
--budget-usd 0.25 stops starting new items once the run has spent that much.

`--system graph` runs the agent graph in process against the database named by
--database-url (or FRIIS_EVAL_DATABASE_URL); there is no default, so an evaluation
never reaches production by accident, and its tickets stay in memory. `--gate`
fails (exit 1) when a code check falls below the committed baseline;
`--write-baseline` records the current values as the new baseline, by hand only.
"""

import argparse
import asyncio
import json
import math
import os
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import httpx

from friis.evaluation.harness import (
    BUDGET_REACHED,
    ApiSystem,
    GraphSystem,
    ItemResult,
    ResultCache,
    RulesSystem,
    System,
    code_fingerprint,
    run,
)
from friis.evaluation.items import EvalItem, load_items
from friis.evaluation.langfuse_sync import client_from_environment, push
from friis.evaluation.report import CHECKS, summary, write_report
from friis.settings import REPO_ROOT, get_settings

CACHE_DIR = REPO_ROOT / "eval" / ".cache"


class NoSearchIndex(RuntimeError):
    """The graph system cannot search the documents, so its run would mean nothing."""


REPORTS_DIR = REPO_ROOT / "eval" / "reports"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m friis.evaluation")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("validate", "run", "push"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--items", type=Path, required=True)
        if name == "run":
            cmd.add_argument("--system", choices=["rules", "api", "graph"], default="rules")
            cmd.add_argument("--url", default="http://localhost:8000")
            cmd.add_argument("--database-url", default=os.environ.get("FRIIS_EVAL_DATABASE_URL"))
            cmd.add_argument("--gate", type=Path, help="baseline JSON to compare against")
            cmd.add_argument("--write-baseline", type=Path, help="record this run as a baseline")
            cmd.add_argument("--report-name", help="file name for the report, without .md")
            cmd.add_argument("--split", choices=["all", "dev", "test"], default="all")
            cmd.add_argument("--ids", help="run only these items, e.g. GQ-001,GQ-024")
            cmd.add_argument("--out", type=Path, default=REPORTS_DIR)
            cmd.add_argument("--no-cache", action="store_true")
            cmd.add_argument("--concurrency", type=int, default=8)
            cmd.add_argument(
                "--budget-usd", type=float, help="stop starting items once this much is spent"
            )
            cmd.add_argument("--note", help="a line for the report: where and how it was run")
        if name == "push":
            cmd.add_argument("--dataset", required=True)
    return parser


def _ids(text: str) -> set[str]:
    return {part.strip() for part in text.split(",") if part.strip()}


def _summary(items: list[EvalItem]) -> str:
    by = Counter(i.metadata.category for i in items)
    splits = Counter(i.metadata.split for i in items)
    reviewed = sum(i.metadata.reviewer is not None for i in items)
    parts = ", ".join(f"{k} {v}" for k, v in sorted(by.items()))
    return (
        f"{len(items)} items ({parts}); dev {splits['dev']}, test {splits['test']}; "
        f"reviewed {reviewed}/{len(items)}"
    )


async def _graph_run(
    args: argparse.Namespace, items: list[EvalItem], cache: ResultCache | None
) -> tuple[System, list[ItemResult]]:
    # Imported here: the graph pulls in LangGraph, which the other systems never need.
    from psycopg_pool import AsyncConnectionPool  # noqa: PLC0415

    from friis.escalation.repository import InMemoryEscalationRepository  # noqa: PLC0415
    from friis.llm.client import client_from_environment as llm_from_env  # noqa: PLC0415
    from friis.orchestration.graph import GraphDeps, LazyRetriever, build_graph  # noqa: PLC0415

    pool = AsyncConnectionPool(
        args.database_url,
        open=False,
        min_size=1,
        max_size=args.concurrency,
        kwargs={"autocommit": True},
    )
    await pool.open(wait=True)
    try:
        async with pool.connection() as conn:
            cur = await conn.execute(
                "SELECT (SELECT version FROM dataset_versions ORDER BY loaded_at DESC LIMIT 1),"
                " (SELECT min(corpus_version) FROM document_chunks)"
            )
            data, corpus = await cur.fetchone() or (None, None)
        llm = llm_from_env(get_settings().writer_model)
        tickets = InMemoryEscalationRepository()  # an evaluation never writes a real ticket
        deps = GraphDeps(llm=llm, escalations=tickets, pool=pool, retriever=LazyRetriever(pool))
        system = GraphSystem(
            build_graph(deps),
            f"graph:{llm.model}:{code_fingerprint(REPO_ROOT)}:{data}:{corpus}",
            tickets,
            deps,
        )
        # Build the search index before the first item, as the API does at startup, so
        # no question is timed while the corpus is being embedded. Without it every
        # document question would escalate, so the run stops here, before any spend.
        if await deps.get_retriever() is None:
            raise NoSearchIndex(
                "no search index: the database holds no chunks (python -m friis.retrieval"
                " ingest), or the embedding service did not answer. Nothing was run."
            )
        results = await run(
            items, system, cache, concurrency=args.concurrency, budget_usd=args.budget_usd
        )
        return system, results
    finally:
        await pool.close()


def _gate(results: list[ItemResult], baseline: Path) -> list[str]:
    """Every code check that fell below the baseline (a check it could not judge fails)."""
    expected = json.loads(baseline.read_text(encoding="utf-8"))["checks"]
    current = summary(results)
    failures = []
    for name, floor in expected.items():
        value, _ = current[name]
        if value is None or value + 1e-9 < floor:
            shown = "not measured" if value is None else f"{value:.3f}"
            failures.append(f"{CHECKS[name]}: {shown}, baseline {floor:.3f}")
    return failures


def _write_baseline(results: list[ItemResult], path: Path, header: dict[str, str]) -> None:
    # Rounded down, so the run that wrote the baseline always passes its own gate.
    checks = {
        name: math.floor(v * 10_000) / 10_000
        for name, (v, _) in summary(results).items()
        if v is not None
    }
    record = {"system": header["System"], "split": header["Split"], "checks": checks}
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")


async def _run(args: argparse.Namespace, items: list[EvalItem]) -> tuple[Path, list[ItemResult]]:
    if args.split != "all":
        items = [i for i in items if i.metadata.split == args.split]
    if args.ids:
        items = [i for i in items if i.metadata.id in _ids(args.ids)]
    cache = None if args.no_cache else ResultCache(CACHE_DIR / f"{args.system}.jsonl")
    system: System
    if args.system == "graph":
        system, results = await _graph_run(args, items, cache)
    else:
        async with httpx.AsyncClient(base_url=args.url, timeout=60) as client:
            if args.system == "api":
                version = (await client.get("/api/v1/version")).json()["version"]
                system = ApiSystem(client, version)
            else:
                system = RulesSystem()
            results = await run(
                items, system, cache, concurrency=args.concurrency, budget_usd=args.budget_usd
            )
    header = {
        "run": datetime.now(UTC).strftime("%Y-%m-%d %H%M%S") + f" {args.system}",
        "System": system.fingerprint,
        "Items file": str(args.items),
        "Split": args.split,
        **({"Item IDs": ", ".join(i.metadata.id for i in items)} if args.ids else {}),
        "Data versions": ", ".join(sorted({i.metadata.data_version for i in items})),
        "Commit": os.environ.get("CI_COMMIT_SHORT_SHA", "local"),
    }
    if args.report_name:
        header["run"] = args.report_name
    if args.note:
        header["Note"] = args.note
    if args.write_baseline:
        _write_baseline(results, args.write_baseline, header)
    return write_report(results, header, args.out), results


def main(argv: list[str]) -> int:
    args = _parser().parse_args(argv)
    items = load_items(args.items)
    if args.command == "validate":
        print(_summary(items))
        return 0
    if args.command == "push":
        try:
            count = push(items, args.dataset, client_from_environment())
        except RuntimeError as exc:
            print(exc, file=sys.stderr)
            return 1
        print(f"pushed {count} items to Langfuse dataset {args.dataset}")
        return 0
    if args.system == "graph" and not args.database_url:
        print("--system graph needs --database-url or FRIIS_EVAL_DATABASE_URL", file=sys.stderr)
        return 2
    if args.ids:
        unknown = sorted(_ids(args.ids) - {i.metadata.id for i in items})
        if unknown:  # a typo must not quietly run fewer items
            print(f"unknown item IDs: {', '.join(unknown)}", file=sys.stderr)
            return 2
    try:
        path, results = asyncio.run(_run(args, items))
    except NoSearchIndex as exc:
        print(exc, file=sys.stderr)
        return 2
    print(f"report: {path}")
    unpaid = sum(r.observation.error == BUDGET_REACHED for r in results)
    if unpaid:
        print(f"budget of ${args.budget_usd} reached: {unpaid} items not run", file=sys.stderr)
    if args.gate:
        failures = _gate(results, args.gate)
        for failure in failures:
            print(f"below baseline: {failure}", file=sys.stderr)
        if failures:
            return 1
        print(f"gate: every code check at or above {args.gate}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
