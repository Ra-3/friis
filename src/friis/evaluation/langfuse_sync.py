"""Push evaluation items to a Langfuse dataset (evaluation datasets plan §4).

The JSON Lines files in eval/ are the source of truth; Langfuse holds a copy so
experiments can be compared there. Item IDs are stable ("friis-golden-v1:GQ-001"),
so pushing again updates items instead of duplicating them. Needs LANGFUSE_* keys;
without them nothing is sent and the command says why.
"""

import importlib
import os
from typing import Any, Protocol

from friis.evaluation.items import EvalItem


class DatasetClient(Protocol):
    def create_dataset(self, *, name: str, description: str, metadata: Any) -> Any: ...

    def create_dataset_item(
        self, *, dataset_name: str, id: str, input: Any, expected_output: Any, metadata: Any
    ) -> Any: ...


KEYS = ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL")


def push(items: list[EvalItem], dataset: str, client: DatasetClient) -> int:
    """Create (or update) the dataset and every item in it; returns the item count."""
    versions = sorted({i.metadata.data_version for i in items})
    client.create_dataset(
        name=dataset,
        description=f"FRIIS evaluation items ({len(items)}), source of truth: eval/",
        metadata={"data_versions": versions},
    )
    for item in items:
        client.create_dataset_item(
            dataset_name=dataset,
            id=f"{dataset}:{item.metadata.id}",
            input=item.input.model_dump(mode="json"),
            expected_output=item.expected_output.model_dump(mode="json"),
            metadata=item.metadata.model_dump(mode="json"),
        )
    return len(items)


def client_from_environment() -> DatasetClient:  # pragma: no cover - needs real keys
    missing = [k for k in KEYS if not os.environ.get(k)]
    if missing:
        raise RuntimeError(f"Langfuse keys are not set ({', '.join(missing)}); nothing sent")
    langfuse = importlib.import_module("langfuse")  # the optional "observability" extra
    client: DatasetClient = langfuse.Langfuse(host=os.environ["LANGFUSE_BASE_URL"])
    return client
