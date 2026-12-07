"""Tests for the Rich ASCII MatchRenderer."""

from __future__ import annotations

import io
import math

from rich.console import Console

from engine import BanditKeeper, MatchState, Outcome, RoundResult, ShotInput, ShotStyle, Zone
from ui.renderer import ANIMATION_FRAMES, KEEPER_SPRITES, MatchRenderer


def _make_console() -> tuple[Console, io.StringIO]:
    buf = io.StringIO()
    console = Console(file=buf, width=90, force_terminal=False, color_system=None)
    return console, buf


def test_prompt_screen_shows_all_six_zones_and_uses_injected_console() -> None:
    console, buf = _make_console()
    renderer = MatchRenderer(console=console, player_name="ALICE", opponent_name="BOT")
    state = MatchState()

    renderer.render_prompt_screen(state)
    out = buf.getvalue()

    assert "ALICE" in out
    assert "BOT" in out
    assert "ROUND 1 / 5" in out
    for idx, zone in enumerate(Zone, start=1):
        assert f"[{idx}] {zone.value}" in out


def test_all_seven_keeper_sprites_exist_and_render() -> None:
    expected = {"IDLE", "DIVE_TL", "DIVE_TC", "DIVE_TR", "DIVE_BL", "DIVE_BC", "DIVE_BR"}
    assert set(KEEPER_SPRITES.keys()) == expected

    console, buf = _make_console()
    renderer = MatchRenderer(console=console)
    for pose in expected:
        panel = renderer.build_pitch_frame(show_zones=False, keeper_pose=pose)
        console.print(panel)
    assert len(buf.getvalue()) > 0


def test_animation_cadence_and_frame_count_per_style() -> None:
    expected_durations = {
        ShotStyle.POWER: 0.60,
        ShotStyle.PLACEMENT: 0.90,
        ShotStyle.PANENKA: 1.40,
    }
    for style, expected_total in expected_durations.items():
        sleeps: list[float] = []
        console, buf = _make_console()
        renderer = MatchRenderer(console=console, sleep_fn=sleeps.append)

        state = MatchState()
        result = RoundResult(
            shooter_input=ShotInput(zone=Zone.TC, style=style),
            keeper_zone=Zone.BR,
            outcome=Outcome.GOAL,
            commentary_tag="panenka_goal_cheeky" if style is ShotStyle.PANENKA else "power_goal",
        )
        renderer.animate_round(state, result, hold_seconds=0.0)

        assert len(sleeps) == ANIMATION_FRAMES
        assert math.isclose(sum(sleeps), expected_total, rel_tol=1e-6)
        assert len(buf.getvalue()) > 0


def test_sudden_death_hud_and_post_match_heatmaps() -> None:
    console, buf = _make_console()
    renderer = MatchRenderer(console=console, player_name="HERO", opponent_name="CPU")

    state = MatchState()
    keeper = BanditKeeper()
    for _ in range(5):
        r_p = RoundResult(ShotInput(Zone.TL, ShotStyle.PLACEMENT), Zone.BR, Outcome.GOAL, "placement_goal")
        state.record_result(r_p)
        keeper.update(Zone.TL)
        r_a = RoundResult(ShotInput(Zone.BR, ShotStyle.POWER), Zone.TL, Outcome.GOAL, "power_goal")
        state.record_result(r_a)

    assert state.is_sudden_death
    renderer.render_prompt_screen(state)
    hud_out = buf.getvalue()
    assert "SUDDEN DEATH" in hud_out
    assert "●" in hud_out

    buf.truncate(0)
    buf.seek(0)
    renderer.render_post_match(state, keeper.get_confidence_map(), winner="player")
    post_out = buf.getvalue()
    assert "HERO SHOT HEATMAP" in post_out
    assert "BANDIT KEEPER FINAL READS" in post_out
    assert "100.0%" in post_out
