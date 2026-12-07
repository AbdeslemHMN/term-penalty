"""CLI entrypoint for Terminal Penalty Shootout."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Sequence

from rich.console import Console

from modes.local import run_hotseat_mode, run_solo_mode
from modes.ssh_server import DEFAULT_HOST_KEY_PATH, run_ssh_server_forever
from ui.commentary import VALID_VIBES


def _add_vibe_arg(subparser: argparse.ArgumentParser) -> None:
    subparser.add_argument(
        "--vibe",
        choices=VALID_VIBES,
        default="classic",
        help="Commentary style: classic, toxic, or dramatic (default: classic).",
    )


def build_parser() -> argparse.ArgumentParser:
    """Create the top-level CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="term-penalty",
        description="Terminal Penalty Shootout — play Solo vs adaptive AI or local 2-player Hotseat.",
    )
    subparsers = parser.add_subparsers(dest="mode", required=True)

    solo_parser = subparsers.add_parser(
        "solo",
        help="Play Solo against the adaptive BanditKeeper and AIShooter.",
    )
    solo_parser.add_argument(
        "--show-ai-brain",
        action="store_true",
        help="Display a live 'Keeper's Read' confidence bar between rounds.",
    )
    solo_parser.add_argument(
        "--name",
        default="YOU",
        help="Your player name (default: YOU).",
    )
    _add_vibe_arg(solo_parser)

    hotseat_parser = subparsers.add_parser(
        "hotseat",
        help="Play 2-player local Hotseat with hidden single-key inputs.",
    )
    hotseat_parser.add_argument(
        "--p1",
        default="P1",
        help="Player 1 name (default: P1).",
    )
    hotseat_parser.add_argument(
        "--p2",
        default="P2",
        help="Player 2 name (default: P2).",
    )
    _add_vibe_arg(hotseat_parser)

    host_parser = subparsers.add_parser(
        "host",
        help="Host an AsyncSSH multiplayer server.",
    )
    host_parser.add_argument(
        "--host",
        default="0.0.0.0",
        help="Bind address for the SSH server (default: 0.0.0.0).",
    )
    host_parser.add_argument(
        "--port",
        type=int,
        default=2222,
        help="Port to listen on (default: 2222).",
    )
    host_parser.add_argument(
        "--key",
        type=Path,
        default=DEFAULT_HOST_KEY_PATH,
        help="Path to the Ed25519 SSH host key (default: .ssh_host_key).",
    )
    _add_vibe_arg(host_parser)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Parse CLI arguments and launch the chosen game mode."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.mode == "host":
        run_ssh_server_forever(
            host=args.host,
            port=args.port,
            host_key_path=args.key,
            vibe=args.vibe,
        )
        return 0

    console = Console()

    if args.mode == "solo":
        run_solo_mode(
            console=console,
            player_name=args.name,
            show_ai_brain=args.show_ai_brain,
            vibe=args.vibe,
        )
    elif args.mode == "hotseat":
        run_hotseat_mode(
            console=console,
            p1_name=args.p1,
            p2_name=args.p2,
            vibe=args.vibe,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
