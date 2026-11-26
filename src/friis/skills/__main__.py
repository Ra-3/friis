"""`python -m friis.skills publish [--check]`: the specialists' skills, copied to Langfuse."""

import argparse
import sys

from friis.skills.publish import client_from_environment, publish


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m friis.skills")
    sub = parser.add_subparsers(dest="command", required=True)
    cmd = sub.add_parser("publish", help="publish each specialist's skill to Langfuse")
    cmd.add_argument("--check", action="store_true", help="say what differs; write nothing")
    args = parser.parse_args(argv)
    try:
        client = client_from_environment()
    except RuntimeError as no_keys:
        print(no_keys, file=sys.stderr)
        return 2
    outcome = publish(client, check=args.check)
    for version in outcome.published:
        print(f"{'to publish' if args.check else 'published'}: {version}")
    for version in outcome.labelled:
        print(f"{'to label' if args.check else 'labelled'} production: {version}")
    print(f"{outcome.current} skills already in Langfuse as this code builds them")
    if not args.check:
        client.flush()
    return 1 if args.check and outcome.to_do else 0


if __name__ == "__main__":
    sys.exit(main())
