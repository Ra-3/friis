"""`python -m friis.observability langfuse [--check] [--review EXPERIMENT]`.

Everything FRIIS keeps in Langfuse beside its traces and datasets, in one command: the
prompts (friis.prompts.publish), the specialists' skills (friis.skills.publish), what
each score means, the dashboard (langfuse_setup), and the code evaluators that run
inside Langfuse with their rules (langfuse_evaluators). `--review` also queues one
experiment's items for a person to read. It can be run again: what is there stays.

    uv run --env-file .env python -m friis.observability langfuse --check
    uv run --env-file .env python -m friis.observability langfuse --review live-golden-129-judged
"""

import argparse
import sys

from friis.observability import langfuse_evaluators as evaluators
from friis.observability import langfuse_setup as setup
from friis.prompts import publish as prompts
from friis.skills import publish as skills


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m friis.observability")
    sub = parser.add_subparsers(dest="command", required=True)
    cmd = sub.add_parser("langfuse", help="publish what FRIIS keeps in Langfuse")
    cmd.add_argument("--check", action="store_true", help="say what is missing; write nothing")
    cmd.add_argument("--review", metavar="EXPERIMENT", help="queue this experiment's items")
    args = parser.parse_args(argv)
    try:
        client = prompts.client_from_environment()
    except RuntimeError as no_keys:
        print(no_keys, file=sys.stderr)
        return 2
    written = prompts.publish(client, check=args.check)
    copied = skills.publish(client, check=args.check)
    # A score's definition first: the queue is made with the one a reader marks.
    steps = [setup.publish_score_configs(client, args.check)]
    steps.append(setup.publish_dashboard(client, args.check))
    # The code evaluators that run inside Langfuse, and the rules that attach them.
    steps.append(evaluators.publish_evaluators(client, args.check))
    if args.review:
        steps.append(setup.publish_review_queue(client, args.review, args.check))
    made = [
        *(f"prompt {version}" for version in written.published),
        *(f"label production on prompt {version}" for version in written.labelled),
        *(f"skill {version}" for version in copied.published),
        *(f"label production on skill {version}" for version in copied.labelled),
        *(what for step in steps for what in step.made),
    ]
    problems = [*written.problems, *(problem for step in steps for problem in step.problems)]
    there = written.current + copied.current + sum(step.there for step in steps)
    for what in made:
        print(f"{'to make' if args.check else 'made'}: {what}")
    for problem in problems:
        print(f"PROBLEM  {problem}", file=sys.stderr)
    print(f"{there} things already in Langfuse as FRIIS has them")
    if not args.check:
        client.flush()
    return 1 if problems or (args.check and made) else 0


if __name__ == "__main__":
    sys.exit(main())
