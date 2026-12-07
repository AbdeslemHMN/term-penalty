"""Tests for Phase 5: commentary vibes, JSON stats/leaderboard, and CLI flags."""

from __future__ import annotations

import asyncio
import io
import random
from pathlib import Path

from rich.console import Console

from engine import (
    MatchState,
    Outcome,
    RoundResult,
    ShotInput,
    ShotStyle,
    StatsStore,
    Zone,
)
from main import build_parser
from modes.ssh_server import Matchmaker, PlayerSession, build_leaderboard_panel, run_lobby_session
from ui.commentary import COMMENTARY_PACKS, VALID_VIBES, get_commentary
from ui.renderer import MatchRenderer


def test_commentary_packs_cover_all_vibes_and_roasts() -> None:
    required_tags = {
        "panenka_saved_embarrassing",
        "panenka_miss_over",
        "power_miss_over",
        "bandit_read_streak_3",
    }
    for vibe in VALID_VIBES:
        pack = COMMENTARY_PACKS[vibe]
        assert required_tags.issubset(pack.keys())

    # Vibes produce distinct commentary for the same tag
    classic_msg, _ = get_commentary("power_miss_over", vibe="classic")
    toxic_msg, _ = get_commentary("power_miss_over", vibe="toxic")
    dramatic_msg, _ = get_commentary("power_miss_over", vibe="dramatic")
    assert len({classic_msg, toxic_msg, dramatic_msg}) == 3

    # 3-in-a-row Bandit AI read streak overrides saved commentary
    streak_msg, _ = get_commentary(
        "placement_saved_exact",
        vibe="toxic",
        bandit_read_streak=3,
    )
    assert streak_msg == COMMENTARY_PACKS["toxic"]["bandit_read_streak_3"][0]

    # Does not override on a goal even if streak parameter is high
    goal_msg, _ = get_commentary("power_goal", vibe="toxic", bandit_read_streak=3)
    assert goal_msg == COMMENTARY_PACKS["toxic"]["power_goal"][0]


def test_renderer_uses_selected_vibe() -> None:
    buf = io.StringIO()
    console = Console(file=buf, width=90, force_terminal=False, color_system=None)
    renderer = MatchRenderer(console=console, vibe="toxic")

    panel = renderer.build_commentary("panenka_saved_embarrassing")
    console.print(panel)
    assert "PIRLO" in buf.getvalue()


def test_stats_store_persistence_favorite_corner_and_leaderboard(tmp_path: Path) -> None:
    stats_file = tmp_path / "stats.json"
    store = StatsStore(path=stats_file)

    assert store.load() == {}
    assert store.get_leaderboard() == []

    # Build a completed match: ALICE beats BOB 2-1, ALICE shoots TL twice & BR once
    state = MatchState()
    state.record_result(RoundResult(ShotInput(Zone.TL, ShotStyle.PLACEMENT), Zone.BR, Outcome.GOAL, "placement_goal"))
    state.record_result(RoundResult(ShotInput(Zone.BR, ShotStyle.POWER), Zone.BR, Outcome.SAVED, "power_saved"))
    state.record_result(RoundResult(ShotInput(Zone.TL, ShotStyle.POWER), Zone.BL, Outcome.GOAL, "power_goal"))
    state.record_result(RoundResult(ShotInput(Zone.TR, ShotStyle.PLACEMENT), Zone.BL, Outcome.GOAL, "placement_goal"))
    state.record_result(RoundResult(ShotInput(Zone.BR, ShotStyle.PLACEMENT), Zone.BR, Outcome.SAVED, "placement_saved_exact"))

    store.record_match(state, "alice", "bob", winner="player", record_opponent=True)
    assert stats_file.exists()

    board = store.get_leaderboard(limit=5)
    assert len(board) == 2
    assert board[0].name == "ALICE"
    assert board[0].wins == 1
    assert board[0].losses == 0
    assert board[0].goals == 2
    assert board[0].saves == 1
    assert board[0].favorite_corner == "TL"

    assert board[1].name == "BOB"
    assert board[1].wins == 0
    assert board[1].losses == 1
    assert board[1].goals == 1
    assert board[1].saves == 1


def test_stats_store_handles_corrupted_json(tmp_path: Path) -> None:
    bad_file = tmp_path / "corrupt.json"
    bad_file.write_text("{not valid json", encoding="utf-8")
    store = StatsStore(path=bad_file)
    assert store.load() == {}


def test_ssh_lobby_displays_leaderboard(tmp_path: Path) -> None:
    stats_file = tmp_path / "lobby_stats.json"
    store = StatsStore(path=stats_file)

    state = MatchState()
    state.record_result(RoundResult(ShotInput(Zone.TR, ShotStyle.POWER), Zone.BL, Outcome.GOAL, "power_goal"))
    store.record_match(state, "CHAMP", "AI", winner="player", record_opponent=False)

    buf = io.StringIO()
    console = Console(file=buf, width=90, force_terminal=False, color_system=None)
    console.print(build_leaderboard_panel(store.get_leaderboard()))
    out = buf.getvalue()
    assert "LEADERBOARD" in out
    assert "CHAMP" in out
    assert "TR" in out


def test_cli_vibe_flag_on_all_subcommands() -> None:
    parser = build_parser()
    assert parser.parse_args(["solo", "--vibe", "toxic"]).vibe == "toxic"
    assert parser.parse_args(["hotseat", "--vibe", "dramatic"]).vibe == "dramatic"
    assert parser.parse_args(["host", "--port", "2222", "--vibe", "classic"]).vibe == "classic"
