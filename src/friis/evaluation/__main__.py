"""`python -m friis.evaluation validate | run | push`.

    validate --items eval/golden_v1.jsonl                     # schema, IDs, counts
    run      --items eval/golden_v1.jsonl --system rules      # LLM-free, no server
    run      --items eval/golden_v1.jsonl --system api --url http://localhost:8000
    run      --items eval/golden_v1.jsonl --system graph --database-url postgresql://…
             --split dev --gate eval/baseline-dev.json       # the merge-request gate
    push     --items eval/golden_v1.jsonl --dataset friis-golden-v1   # needs Langfuse keys

`run` writes a Markdown report to eval/reports/. Every run asks the system every item:
nothing is cached. --split dev runs the dev split only: the quick check on every merge
request.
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
from typing import TYPE_CHECKING

import httpx

from friis.evaluation.harness import (
    BUDGET_REACHED,
    ApiSystem,
    GraphSystem,
    ItemResult,
    RulesSystem,
    System,
    code_fingerprint,
    run,
)
from friis.evaluation.items import EvalItem, load_items
from friis.evaluation.langfuse_sync import client_from_environment, push
from friis.evaluation.report import CHECKS, summary, write_report
from friis.observability.langfuse_trace import observer_from_environment
from friis.observability.tracing import Tracer
from friis.settings import REPO_ROOT, get_settings

if TYPE_CHECKING:
    from friis.evaluation.judge import Judge


class NoSearchIndex(RuntimeError):
    """The graph system cannot search the documents, so its run would mean nothing."""


VECTOR_STORE_WAKE_S = 180.0  # how long a run waits for a hibernated vector database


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
            cmd.add_argument("--repeat", type=int, default=1, help="1 or at least 3 graph runs")
            cmd.add_argument("--concurrency", type=int, default=8)
            cmd.add_argument(
                "--budget-usd", type=float, help="stop starting items once this much is spent"
            )
            cmd.add_argument("--note", help="a line for the report: where and how it was run")
            cmd.add_argument(
                "--langfuse-dataset", help="publish a fresh graph experiment to this dataset"
            )
            cmd.add_argument(
                "--trace",
                action="store_true",
                help="send each item's trace to Langfuse too (an experiment always does)",
            )
            cmd.add_argument(
                "--judge",
                action="store_true",
                help="score answers with the judge model too (SLOs 1, 2, 5, 7; costs money)",
            )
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
    args: argparse.Namespace, items: list[EvalItem]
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
    # A run is traced when it is asked to be: --trace, or an experiment, which is the
    # run a reader looks for in Langfuse (under its dataset). From Nov 24 to Nov 26 every
    # run was traced whenever the keys were set: one day's measuring left 867 traces and
    # their scores in the trace list, and the questions people asked were lost among
    # them (the owner's decision, review log F84). The report holds every score either way.
    wanted = args.trace or bool(args.langfuse_dataset)
    observer = observer_from_environment(environment="evaluation") if wanted else None
    try:
        if args.langfuse_dataset and observer is None:
            raise ValueError("Langfuse is unavailable; no experiment was run")
        async with pool.connection() as conn:
            cur = await conn.execute(
                "SELECT (SELECT version FROM dataset_versions ORDER BY loaded_at DESC LIMIT 1),"
                " (SELECT min(corpus_version) FROM document_chunks"
                " WHERE doc_id < 'FRIIS-DOC-100')"
            )
            data, corpus = await cur.fetchone() or (None, None)
        llm = llm_from_env(get_settings().writer_model)
        tickets = InMemoryEscalationRepository()  # an evaluation never writes a real ticket
        tracer = Tracer(sinks=[], observers=[observer] if observer else None)
        # An evaluation reads the shipped documents only, whatever has been uploaded
        # since: its figures describe the reviewed corpus (ADR-018).
        lazy = LazyRetriever(pool, scoped=get_settings().uploads == "on", uploads=False)
        deps = GraphDeps(llm=llm, escalations=tickets, pool=pool, retriever=lazy, tracer=tracer)
        system = GraphSystem(
            build_graph(deps),
            f"graph:{llm.model}:{code_fingerprint(REPO_ROOT)}:{data}:{corpus}",
            tickets,
            deps,
        )
        # Build the search index and run one search before the first item, as the API
        # does at startup, so no question is timed while the corpus is embedded or the
        # first connections open (F40). Without it every document question would
        # escalate, so the run stops here, before any spend.
        with tracer.span("retrieval.warmup", scope="evaluation_startup"):
            retriever = await lazy.warm(wait_s=VECTOR_STORE_WAKE_S)
        if retriever is None:
            raise NoSearchIndex(
                "no search index: the database holds no chunks (python -m friis.retrieval"
                " ingest), or the vector store or the embedding service did not answer."
                " Nothing was run."
            )
        runs, spent = [], 0.0
        run_name = args.report_name or datetime.now(UTC).strftime("friis-%Y%m%d-%H%M%S")
        for repetition in range(1, args.repeat + 1):
            remaining = None if args.budget_usd is None else max(0.0, args.budget_usd - spent)
            system.session = run_name if args.repeat == 1 else f"{run_name}-{repetition}"
            if observer is not None and args.langfuse_dataset:
                from friis.evaluation.experiments import experiment  # noqa: PLC0415

                results, url, experiment_id = await experiment(
                    items,
                    system,
                    observer.client,
                    args.langfuse_dataset,
                    run_name if args.repeat == 1 else f"{run_name}-{repetition}",
                    args.concurrency,
                    remaining,
                    judge=args.judge_model,
                    against=observer.against,
                )
                args.experiment_urls = [*getattr(args, "experiment_urls", []), url]
                args.experiment_ids = [*getattr(args, "experiment_ids", []), experiment_id]
            else:
                results = await run(
                    items,
                    system,
                    concurrency=args.concurrency,
                    budget_usd=remaining,
                    judge=args.judge_model,
                )
                if observer is not None:  # each trace carries what this run scored it
                    from friis.evaluation.experiments import score_name  # noqa: PLC0415

                    for result in results:
                        if result.observation.request_id:
                            observer.score(
                                result.observation.request_id,
                                {score_name(k): value for k, value in result.scores.items()},
                            )
            runs.append(results)
            spent += sum(r.observation.cost_usd or 0.0 for r in results)
        if args.repeat > 1:
            from friis.evaluation.repeatability import compare  # noqa: PLC0415

            args.repeatability = compare(runs, system.fingerprint)
            args.repeatability["llm_cost_usd_all_runs"] = spent
            # Only an experiment has runs to attach the comparison to. A plain run is
            # traced too since Nov 24, and has none (it crashed here on that day).
            if observer is not None and args.langfuse_dataset:
                from friis.evaluation.experiments import publish_repeatability  # noqa: PLC0415

                await asyncio.to_thread(
                    publish_repeatability,
                    observer.client,
                    args.experiment_ids,
                    args.repeatability,
                    observer.against,
                )
        return system, runs[0]  # the main score/latency report describes the first run
    finally:
        await pool.close()
        if observer is not None:
            await asyncio.to_thread(observer.shutdown)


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


def _judge() -> "Judge":
    """The judge model; it needs a model key (the offline stand-in cannot judge)."""
    from friis.evaluation.judge import Judge  # noqa: PLC0415
    from friis.llm.client import client_from_environment  # noqa: PLC0415

    llm = client_from_environment(get_settings().writer_model)
    if not llm.can_write:
        raise SystemExit("--judge needs a model key (AZURE_OPENAI_* or OPENAI_API_KEY)")
    return Judge(llm)


async def _run(args: argparse.Namespace, items: list[EvalItem]) -> tuple[Path, list[ItemResult]]:
    if args.split != "all":
        items = [i for i in items if i.metadata.split == args.split]
    if args.ids:
        items = [i for i in items if i.metadata.id in _ids(args.ids)]
    args.judge_model = _judge() if args.judge else None
    system: System
    if args.system == "graph":
        system, results = await _graph_run(args, items)
    else:
        async with httpx.AsyncClient(base_url=args.url, timeout=60) as client:
            if args.system == "api":
                version = (await client.get("/api/v1/version")).json()["version"]
                system = ApiSystem(client, version)
            else:
                system = RulesSystem()
            results = await run(
                items,
                system,
                concurrency=args.concurrency,
                budget_usd=args.budget_usd,
                judge=args.judge_model,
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
    if args.judge_model is not None:
        header["Judge"] = (
            f"{args.judge_model.model}, prompt eval_judge.v1, the writer's own model (D3);"
            f" judging cost ${args.judge_model.spent:.4f};"
            f" {len(args.judge_model.unusable)} unusable replies"
            + (f" ({'; '.join(args.judge_model.unusable)})" if args.judge_model.unusable else "")
        )
    for index, url in enumerate(getattr(args, "experiment_urls", []), 1):
        header[f"Langfuse experiment {index}"] = url
    if args.write_baseline:
        _write_baseline(results, args.write_baseline, header)
    if getattr(args, "repeatability", None):
        header["Repetitions"] = f"{args.repeat}; score/latency tables describe repetition 1"
        repeat = args.repeatability
        header["Factual repeatability (code)"] = (
            f"{repeat['stable_items']}/{repeat['items']}; "
            f"{len(repeat['incomplete_items'])} incomplete"
        )
        header["Exact answer text"] = (
            f"{repeat['exact_answer_stable_items']}/{repeat['items']} identical; "
            "semantic equivalence of changed wording not judged"
        )
    path = write_report(results, header, args.out, getattr(args, "repeatability", None))
    if getattr(args, "repeatability", None):
        path.with_suffix(".repeatability.json").write_text(
            json.dumps(args.repeatability, indent=2) + "\n", encoding="utf-8"
        )
    return path, results


def main(argv: list[str]) -> int:
    args = _parser().parse_args(argv)
    items = load_items(args.items)
    if args.command == "validate":
        print(_summary(items))
        return 0
    if args.command == "push":
        try:
            client = client_from_environment()
            try:
                count = push(items, args.dataset, client)
            finally:
                client.shutdown()
        except RuntimeError as exc:
            print(exc, file=sys.stderr)
            return 1
        print(f"pushed {count} items to Langfuse dataset {args.dataset}")
        return 0
    if args.system == "graph" and not args.database_url:
        print("--system graph needs --database-url or FRIIS_EVAL_DATABASE_URL", file=sys.stderr)
        return 2
    if args.langfuse_dataset and args.system != "graph":
        print("--langfuse-dataset requires --system graph", file=sys.stderr)
        return 2
    if args.repeat != 1 and (args.repeat < 3 or args.system != "graph"):
        print("--repeat needs at least 3 runs and --system graph", file=sys.stderr)
        return 2
    if args.ids:
        unknown = sorted(_ids(args.ids) - {i.metadata.id for i in items})
        if unknown:  # a typo must not quietly run fewer items
            print(f"unknown item IDs: {', '.join(unknown)}", file=sys.stderr)
            return 2
    try:
        path, results = asyncio.run(_run(args, items))
    except (NoSearchIndex, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 2
    print(f"report: {path}")
    repeatability = getattr(args, "repeatability", None)
    # _run receives the same Namespace, including the repeatability summary.
    if repeatability is not None:
        print(f"factual repeatability: {path.with_suffix('.repeatability.json')}")
        print(
            f"{repeatability['stable_items']}/{repeatability['items']} stable; "
            f"{len(repeatability['incomplete_items'])} incomplete; semantic equivalence unmeasured"
        )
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
    if repeatability is not None and (
        repeatability["rate"] is None or repeatability["rate"] < repeatability["target"]
    ):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
