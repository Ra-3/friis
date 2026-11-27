"""Push evaluation items to a Langfuse dataset (evaluation datasets plan §4).

The JSON Lines files in eval/ are the source of truth; Langfuse holds a copy so
experiments can be compared there. Item IDs are stable ("friis-golden-v1:GQ-001"),
so pushing again updates items instead of duplicating them. Needs LANGFUSE_* keys;
without them nothing is sent and the command says why.
"""

import importlib
import os
from collections import Counter
from typing import Any, Protocol

from friis.evaluation.items import EvalItem
from friis.prompts import pinned_versions


class DatasetClient(Protocol):
    def create_dataset(self, *, name: str, description: str, metadata: Any) -> Any: ...

    def create_dataset_item(
        self, *, dataset_name: str, id: str, input: Any, expected_output: Any, metadata: Any
    ) -> Any: ...


KEYS = ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL")


# How each kind of item came to be, as a dataset says it of itself in Langfuse.
MADE = {
    "pack": "from the course's dataset package",
    "authored": "written for FRIIS from the documents and the data",
    "paraphrase": "reworded by the model from a golden question it was shown alone",
}


def describe(items: list[EvalItem]) -> tuple[str, dict[str, Any]]:
    """What a dataset says of itself in Langfuse: what it holds, where its ground truth
    comes from, and which prompt versions an experiment on it runs through.

    The prompts are FRIIS's own files, pinned in config/agents.yaml and published to
    Langfuse's prompt management: a dataset names the versions in force when it was
    pushed, so a score on it can be read against the prompts that produced it. After a
    pin moves, push the datasets again."""

    def counted(read: Any) -> dict[str, int]:
        return dict(sorted(Counter(str(read(item)) for item in items).items()))

    sources = counted(lambda item: item.metadata.source)
    held = "; ".join(f"{count} {MADE.get(source, source)}" for source, count in sources.items())
    description = (
        f"FRIIS evaluation items ({len(items)}): {held}. Expected outputs come from the"
        " policy documents and the portfolio data, never from FRIIS's own answers. The"
        " JSON Lines files in eval/ are the source of truth and each is built by a script"
        " (eval/build_*.py): change the builder, never this copy."
    )
    metadata = {
        "items": len(items),
        "data_versions": sorted({item.metadata.data_version for item in items}),
        "corpus_versions": sorted({str(item.metadata.corpus_version) for item in items}),
        "sources": sources,
        "splits": counted(lambda item: item.metadata.split),
        "use_cases": counted(lambda item: item.metadata.use_case),
        "categories": counted(lambda item: item.metadata.category),
        "needs_a_person": sum(1 for item in items if item.expected_output.escalation.required),
        "prompts_at_push": pinned_versions(),
    }
    return description, metadata


def push(items: list[EvalItem], dataset: str, client: DatasetClient) -> int:
    """Create (or update) the dataset and every item in it; returns the item count."""
    description, metadata = describe(items)
    client.create_dataset(name=dataset, description=description, metadata=metadata)
    for item in items:
        client.create_dataset_item(
            dataset_name=dataset,
            id=f"{dataset}:{item.metadata.id}",
            input=item.input.model_dump(mode="json"),
            expected_output=item.expected_output.model_dump(mode="json"),
            metadata=item.metadata.model_dump(mode="json"),
        )
    return len(items)


def client_from_environment() -> Any:  # pragma: no cover - needs real keys
    missing = [k for k in KEYS if not os.environ.get(k)]
    if missing:
        raise RuntimeError(f"Langfuse keys are not set ({', '.join(missing)}); nothing sent")
    langfuse = importlib.import_module("langfuse")  # the optional "observability" extra
    return langfuse.Langfuse(base_url=os.environ["LANGFUSE_BASE_URL"], timeout=10)
