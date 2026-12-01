"""Command-line entry point."""

from __future__ import annotations

import argparse

from foothold import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="foothold",
        description="Attack paths across developer identities, GitHub Actions and AWS IAM.",
    )
    parser.add_argument("--version", action="version", version=f"foothold {__version__}")
    parser.add_subparsers(dest="command", metavar="<command>")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
