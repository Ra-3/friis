"""`python -m friis.evaluation validate | run | push`.

    validate --items eval/golden_v1.jsonl                     # schema, IDs, counts
    run      --items eval/golden_v1.jsonl --system rules      # LLM-free, no server
    run      --items eval/golden_v1.jsonl --system api --url http://localhost:8000
    push     --items eval/golden_v1.jsonl --dataset friis-golden-v1   # needs Langfuse keys

`run` writes a Markdown report to eval/reports/ and caches observations in
eval/.cache/, so the next run only calls the system for what changed (--no-cache to
force). --split dev runs the dev split only: the quick check on every merge request.
"""

import argparse
import asyncio
import os
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import httpx

from friis.evaluation.harness import ApiSystem, ResultCache, RulesSystem, System, run
from friis.evaluation.items import EvalItem, load_items
from friis.evaluation.langfuse_sync import client_from_environment, push
from friis.evaluation.report import write_report
from friis.settings import REPO_ROOT

CACHE_DIR = REPO_ROOT / "eval" / ".cache"
REPORTS_DIR = REPO_ROOT / "eval" / "reports"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m friis.evaluation")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("validate", "run", "push"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--items", type=Path, required=True)
        if name == "run":
            cmd.add_argument("--system", choices=["rules", "api"], default="rules")
            cmd.add_argument("--url", default="http://localhost:8000")
            cmd.add_argument("--split", choices=["all", "dev", "test"], default="all")
            cmd.add_argument("--out", type=Path, default=REPORTS_DIR)
            cmd.add_argument("--no-cache", action="store_true")
            cmd.add_argument("--concurrency", type=int, default=8)
        if name == "push":
            cmd.add_argument("--dataset", required=True)
    return parser


def _summary(items: list[EvalItem]) -> str:
    by = Counter(i.metadata.category for i in items)
    splits = Counter(i.metadata.split for i in items)
    reviewed = sum(i.metadata.reviewer is not None for i in items)
    parts = ", ".join(f"{k} {v}" for k, v in sorted(by.items()))
    return (
        f"{len(items)} items ({parts}); dev {splits['dev']}, test {splits['test']}; "
        f"reviewed {reviewed}/{len(items)}"
    )


async def _run(args: argparse.Namespace, items: list[EvalItem]) -> Path:
    if args.split != "all":
        items = [i for i in items if i.metadata.split == args.split]
    cache = None if args.no_cache else ResultCache(CACHE_DIR / f"{args.system}.jsonl")
    async with httpx.AsyncClient(base_url=args.url, timeout=60) as client:
        system: System
        if args.system == "api":
            version = (await client.get("/api/v1/version")).json()["version"]
            system = ApiSystem(client, version)
        else:
            system = RulesSystem()
        results = await run(items, system, cache, concurrency=args.concurrency)
    header = {
        "run": datetime.now(UTC).strftime("%Y-%m-%d %H%M%S") + f" {args.system}",
        "System": system.fingerprint,
        "Items file": str(args.items),
        "Split": args.split,
        "Data versions": ", ".join(sorted({i.metadata.data_version for i in items})),
        "Commit": os.environ.get("CI_COMMIT_SHORT_SHA", "local"),
    }
    return write_report(results, header, args.out)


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
    path = asyncio.run(_run(args, items))
    print(f"report: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
