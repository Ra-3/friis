"""Explicit Langfuse experiments, using the same graph and code scorers as the CLI.

The SDK owns experiment/item roots; FRIIS joins those roots through its observer.
The graph and its database pool stay on their original event loop. Dataset items
must match the local version before any question runs. Nothing is uploaded unless
the caller selects --langfuse-dataset. Runtime prompts/answers are never exported;
the synthetic, versioned evaluation inputs already belong to the chosen dataset.
"""

import asyncio
import importlib
from typing import Any

from friis.evaluation.harness import BUDGET_REACHED, ItemResult, Observation, System, score
from friis.evaluation.items import EvalItem


async def experiment(
    items: list[EvalItem],
    system: System,
    client: Any,
    dataset: str,
    run_name: str,
    concurrency: int = 8,
    budget_usd: float | None = None,
) -> tuple[list[ItemResult], str, str]:
    """Run fresh items, attach only measured code scores, and return the cloud URL."""
    evaluation = importlib.import_module("langfuse").Evaluation
    hosted = await asyncio.to_thread(client.get_dataset, dataset)
    selected = {f"{dataset}:{item.metadata.id}": item for item in items}
    remote = {item.id: item for item in hosted.items}
    for key, item in selected.items():
        found = remote.get(key)
        if found is None or any(
            (
                found.input != item.input.model_dump(mode="json"),
                found.expected_output != item.expected_output.model_dump(mode="json"),
                found.metadata != item.metadata.model_dump(mode="json"),
            )
        ):
            raise ValueError(f"dataset item {key} differs from local data; push the dataset first")
    loop = asyncio.get_running_loop()
    results: dict[str, ItemResult] = {}
    spent = 0.0

    async def observe(key: str) -> dict[str, Any]:
        nonlocal spent
        item = selected[key]
        if budget_usd is not None and spent >= budget_usd:
            obs = Observation(error=BUDGET_REACHED)
        else:
            obs = await system.observe(item)
        spent += obs.cost_usd or 0.0
        results[key] = ItemResult(item, obs, score(item, obs), cached=False)
        # No answer, source text, row values or ticket packet in the remote output.
        return {
            "item_id": key,
            "request_id": obs.request_id,
            "route": obs.route,
            "risk_level": obs.risk_level,
            "triggers": obs.triggers,
            "writer": obs.writer,
            "error": obs.error,
        }

    async def task(*, item: Any, **_: Any) -> dict[str, Any]:
        # The SDK invokes this in its own loop/thread. Scheduling with the active
        # context carries its experiment span into our graph's original loop.
        future = asyncio.run_coroutine_threadsafe(observe(item.id), loop)
        return await asyncio.wrap_future(future)  # do not block the SDK's event loop

    def evaluate(*, output: dict[str, Any], **_: Any) -> list[Any]:
        result = results[output["item_id"]]
        if not result.item.scored or result.observation.error:
            return []  # missing/unrun is never a zero or a success
        scores = {
            **{f"code.{k}": v for k, v in result.scores.items()},
            "latency_ms": result.observation.latency_ms,
            "llm_cost_usd": result.observation.cost_usd,
        }
        return [
            evaluation(name=name, value=value, comment="FRIIS code check; no judge model")
            for name, value in scores.items()
            if value is not None
        ]

    result = await asyncio.to_thread(
        client.run_experiment,
        name=dataset,
        run_name=run_name,
        description="FRIIS graph; fresh executions; code scoring; reviewers pending",
        data=[remote[key] for key in selected],
        task=task,
        evaluators=[evaluate],
        max_concurrency=concurrency,
        metadata={"system": system.fingerprint, "scorer": "code", "cache": "off"},
    )
    if len(results) != len(items):
        raise RuntimeError("the experiment did not finish every item; inspect Langfuse errors")
    await asyncio.to_thread(client.flush)
    return [results[key] for key in selected], str(result.experiment_url), str(result.experiment_id)


def publish_repeatability(client: Any, experiment_ids: list[str], report: dict[str, Any]) -> None:
    """Attach the measured cross-run comparison to each participating experiment.

    This is a code measurement over the group, not an independent semantic judge
    score and not a claim that any individual answer is correct.
    """
    if not report["items"] or report["rate"] is None:
        return
    metadata = {
        "system": report["system"],
        "repetitions": report["repetitions"],
        "items": report["items"],
        "incomplete_items": report["incomplete_items"],
        "experiment_ids": experiment_ids,
        "answer_cache": "off",
    }
    values = {
        "code.factual_repeatability": report["rate"],
        "code.exact_answer_repeatability": report["exact_answer_stable_items"] / report["items"],
    }
    for experiment_id in experiment_ids:
        for name, value in values.items():
            client.create_score(
                dataset_run_id=experiment_id,
                name=name,
                value=value,
                comment="Cross-run code comparison; semantic equivalence not judged",
                metadata=metadata,
            )
    client.flush()
