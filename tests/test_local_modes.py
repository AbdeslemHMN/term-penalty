"""Tests for interactive local gameplay modes and CLI parser."""

from __future__ import annotations

import io
import random

import pytest
from rich.console import Console

from engine import ShotStyle, Zone
from main import build_parser
from modes.local import (
    prompt_style,
    prompt_zone,
    run_hotseat_mode,
    run_solo_mode,
)


def _make_console() -> tuple[Console, io.StringIO]:
    buf = io.StringIO()
    console = Console(file=buf, width=90, force_terminal=False, color_system=None)
    return console, buf


def test_zone_and_style_keybinds_ignore_invalid_keys() -> None:
    keys = iter(["x", "z", "Q", "w", "e", "a", "s", "d"])
    read_key = lambda: next(keys)  # noqa: E731
    assert prompt_zone(read_key) is Zone.TL
    assert prompt_zone(read_key) is Zone.TC
    assert prompt_zone(read_key) is Zone.TR
    assert prompt_zone(read_key) is Zone.BL
    assert prompt_zone(read_key) is Zone.BC
    assert prompt_zone(read_key) is Zone.BR

    style_keys = iter(["9", "x", "1", "2", "3"])
    read_style = lambda: next(style_keys)  # noqa: E731
    assert prompt_style(read_style) is ShotStyle.PLACEMENT
    assert prompt_style(read_style) is ShotStyle.POWER
    assert prompt_style(read_style) is ShotStyle.PANENKA


def test_ctrl_c_aborts_gracefully() -> None:
    console, buf = _make_console()
    run_solo_mode(
        console=console,
        player_name="YOU",
        read_key=lambda: "\x03",
        sleep_fn=lambda _: None,
        hold_seconds=0.0,
    )
    assert "Match aborted" in buf.getvalue()


def test_solo_mode_full_match_with_ai_brain_and_quit() -> None:
    console, buf = _make_console()
    # Provide plenty of inputs: alternate shooting (zone + style) and keeping (zone), then 'q' to quit
    pattern = ["q", "1", "d", "e", "2", "a", "w", "3", "s"] * 6
    idx = 0

    def fake_read_key() -> str:
        nonlocal idx
        # Once match ends, prompt_rematch asks for 'r' or 'q'
        if idx < len(pattern):
            k = pattern[idx]
            idx += 1
            return k
        return "q"

    # Use a deterministic stream where 'q' is returned after a match finishes
    # Note: 'q' is also a valid zone key, so feed explicit rematch 'q' via wrapper?
    # Actually, since 'q' is valid for both Zone.TL and Quit, feeding 'q' works for both!
    run_solo_mode(
        console=console,
        player_name="ACE",
        show_ai_brain=True,
        rng=random.Random(42),
        read_key=fake_read_key,
        sleep_fn=lambda _: None,
        hold_seconds=0.0,
    )
    out = buf.getvalue()
    assert "ACE" in out
    assert "KEEPER'S READ" in out
    assert "FULL TIME" in out
    assert "[R] Rematch" in out


def test_hotseat_mode_full_match_hidden_lockin() -> None:
    console, buf = _make_console()
    # Each kick consumes: shooter zone, shooter style, keeper zone.
    # Feed enough kicks for P1 to win 3-0 early clinch, then 'q' to quit.
    script = [
        # Round 1: P1 scores (q, 1 vs d), P2 saved (q, 1 vs q)
        "q", "1", "d",
        "q", "1", "q",
        # Round 2: P1 scores (e, 1 vs a), P2 saved (e, 1 vs e)
        "e", "1", "a",
        "e", "1", "e",
        # Round 3: P1 scores (d, 1 vs q), P2 saved (d, 1 vs d)
        "d", "1", "q",
        "d", "1", "d",
    ] + ["q", "1", "d"] * 10
    it = iter(script)

    def fake_read_key() -> str:
        return next(it, "q")

    run_hotseat_mode(
        console=console,
        p1_name="ALICE",
        p2_name="BOB",
        rng=random.Random(10),
        read_key=fake_read_key,
        sleep_fn=lambda _: None,
        hold_seconds=0.0,
    )
    out = buf.getvalue()
    assert "ALICE" in out
    assert "BOB" in out
    assert "locking in..." in out
    assert "FULL TIME" in out


def test_cli_parser_subcommands_and_flags() -> None:
    parser = build_parser()

    solo_args = parser.parse_args(["solo", "--show-ai-brain", "--name", "STRIKER"])
    assert solo_args.mode == "solo"
    assert solo_args.show_ai_brain is True
    assert solo_args.name == "STRIKER"

    solo_defaults = parser.parse_args(["solo"])
    assert solo_defaults.show_ai_brain is False
    assert solo_defaults.name == "YOU"

    hotseat_args = parser.parse_args(["hotseat", "--p1", "ALICE", "--p2", "BOB"])
    assert hotseat_args.mode == "hotseat"
    assert hotseat_args.p1 == "ALICE"
    assert hotseat_args.p2 == "BOB"
