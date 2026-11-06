"""Test depth for generated tests (Hypothesis properties and API fuzzing).

uv run pytest                              # quick: what CI runs on every push
FRIIS_TEST_DEPTH=deep uv run pytest        # long hunt before a release or a gate
"""

import os

from hypothesis import settings

DEPTH = os.environ.get("FRIIS_TEST_DEPTH", "quick")
settings.register_profile("quick", max_examples=100, deadline=None)
settings.register_profile("deep", max_examples=3000, deadline=None)
settings.load_profile(DEPTH)
