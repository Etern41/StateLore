"""Lightweight dispatch for the CLI and the installed lifecycle command."""

from __future__ import annotations

import os
import sys
from typing import TYPE_CHECKING

from statelore import __version__

if TYPE_CHECKING:
    import argparse


def configure_hook_parser(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--app", required=True, choices=("codex", "cursor", "claude", "antigravity"))
    parser.add_argument("--event", required=True, choices=("recover", "stop", "end", "mark", "invalidate", "interrupt"))
    parser.add_argument("--integration-id", default="", help="Identifies StateLore's hook command. It does not grant access.")


def run_hook(args: argparse.Namespace) -> int:
    from statelore.lifecycle import MAX_STDIN_BYTES, handle_hook

    data = sys.stdin.buffer.read(MAX_STDIN_BYTES + 1)
    try:
        raw = data.decode("utf-8") if len(data) <= MAX_STDIN_BYTES else ""
    except UnicodeDecodeError:
        raw = ""
    sys.stdout.write(handle_hook(args.app, args.event, raw))
    return 0


def _dispatch() -> int:
    args = sys.argv[1:]
    if args == ["--version"]:
        print(f"statelore {__version__}")
        return 0
    if args[:1] == ["hook"]:
        import argparse

        parser = argparse.ArgumentParser(prog="statelore hook")
        configure_hook_parser(parser)
        return run_hook(parser.parse_args(args[1:]))

    from statelore.cli import main as cli_main

    return cli_main(args)


def main() -> int:
    try:
        try:
            return _dispatch()
        finally:
            sys.stdout.flush()
    except BrokenPipeError:
        # Prevent a second flush failure during Python shutdown.
        with open(os.devnull, "wb") as sink:
            os.dup2(sink.fileno(), sys.stdout.fileno())
        return 1
