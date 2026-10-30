"""Loads the policy limits in config/policy_limits.yaml.

Every limit in that file carries the clause it comes from, so tools can cite it.
"""

from functools import lru_cache
from typing import Any

import yaml

from friis.settings import get_settings


@lru_cache
def load_policy() -> dict[str, Any]:
    with get_settings().policy_path.open(encoding="utf-8") as f:
        policy: dict[str, Any] = yaml.safe_load(f)
    return policy
