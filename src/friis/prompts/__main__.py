"""`python -m friis.prompts publish [--check]`: the prompt files' copy in Langfuse."""

import argparse
import sys

from friis.prompts.publish import client_from_environment, publish


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m friis.prompts")
    sub = parser.add_subparsers(dest="command", required=True)
    cmd = sub.add_parser("publish", help="publish every prompt version to Langfuse")
    cmd.add_argument("--check", action="store_true", help="say what differs; write nothing")
    args = parser.parse_args(argv)
    try:
        client = client_from_environment()
    except RuntimeError as no_keys:
        print(no_keys, file=sys.stderr)
        return 2
    outcome = publish(client, check=args.check)
    verb = "to publish" if args.check else "published"
    for key in outcome.published:
        print(f"{verb}: {key}")
    for key in outcome.labelled:
        print(f"{'to label' if args.check else 'labelled'} production: {key}")
    for problem in outcome.problems:
        print(f"PROBLEM  {problem}", file=sys.stderr)
    print(f"{outcome.current} versions already in Langfuse as their files")
    if not args.check:
        client.flush()
    return 1 if outcome.problems or (args.check and outcome.to_do) else 0


if __name__ == "__main__":
    sys.exit(main())
