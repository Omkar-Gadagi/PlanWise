"""Command line helpers.

    python -m app.cli create-key --name alice --role analyst --days 90

Prints a new API key ONCE, plus the API_KEYS entry (only its hash) for the server.
"""

import argparse
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from app.security.auth import ApiKey, Role, format_entry, generate_key, hash_key, parse_api_keys


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create-key", help="create an API key")
    create.add_argument("--name", required=True, help="who or what uses it, e.g. alice, pgpulse")
    create.add_argument("--role", required=True, choices=[str(r) for r in Role])
    create.add_argument("--days", type=int, help="expire after this many days (default: never)")
    args = parser.parse_args(argv)

    expires = None
    if args.days is not None:
        if not 1 <= args.days <= 3650:
            parser.error("--days must be between 1 and 3650")
        expires = datetime.now(UTC).date() + timedelta(days=args.days)
    key = generate_key()
    entry = format_entry(ApiKey(args.name, Role(args.role), hash_key(key), expires))
    try:
        parse_api_keys(entry)  # the same checks the server makes at startup
    except ValueError:
        parser.error("--name may only contain letters, digits, '.', '_' and '-'")

    print(f"API key for {args.name} ({args.role}). It is shown only once:\n\n  {key}\n")
    print("Add this entry to API_KEYS on the server (separate several with commas):\n")
    print(f"  {entry}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
