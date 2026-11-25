"""Evaluation harness (Tracker Task 12): item schema, code scorers, systems, SLO report.

    uv run python -m friis.evaluation run --items eval/golden_v1.jsonl --system rules
    uv run python -m friis.evaluation run --items eval/golden_v1.jsonl --system api

Code scorers are deterministic and free, so they run on every item. Scorers that need
an LLM (faithfulness, relevance, the judge) report "not measured" until a key exists;
no number is ever estimated in their place. Nothing is cached: every run asks the
system every item, so a report's numbers always come from that run's own calls.
"""
