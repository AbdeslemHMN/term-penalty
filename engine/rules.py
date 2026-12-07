"""Pure shootout resolution mechanics and match progression rules."""

from __future__ import annotations

import random

from engine.models import MatchState, Outcome, RoundResult, ShotInput, ShotStyle, Zone


def resolve_round(
    shot: ShotInput,
    keeper_zone: Zone,
    rng: random.Random,
) -> RoundResult:
    """Resolve a single penalty kick deterministically given an RNG instance."""
    if shot.style is ShotStyle.PLACEMENT:
        return _resolve_placement(shot, keeper_zone, rng)
    if shot.style is ShotStyle.POWER:
        return _resolve_power(shot, keeper_zone, rng)
    if shot.style is ShotStyle.PANENKA:
        return _resolve_panenka(shot, keeper_zone, rng)
    raise ValueError(f"Unsupported shot style: {shot.style}")


def _resolve_placement(
    shot: ShotInput,
    keeper_zone: Zone,
    rng: random.Random,
) -> RoundResult:
    """PLACEMENT: 95% on-target. Exact save, or 20% dive-save on same side."""
    accuracy_roll = rng.random()
    if accuracy_roll >= 0.95:
        if rng.random() < 0.5:
            return RoundResult(shot, keeper_zone, Outcome.POST, "placement_post")
        return RoundResult(shot, keeper_zone, Outcome.MISS_OVER, "placement_miss_over")

    if keeper_zone is shot.zone:
        return RoundResult(shot, keeper_zone, Outcome.SAVED, "placement_saved_exact")

    if keeper_zone.side == shot.zone.side:
        if rng.random() < 0.20:
            return RoundResult(shot, keeper_zone, Outcome.SAVED, "placement_saved_dive")
        return RoundResult(shot, keeper_zone, Outcome.GOAL, "placement_goal_beaten_height")

    return RoundResult(shot, keeper_zone, Outcome.GOAL, "placement_goal")


def _resolve_power(
    shot: ShotInput,
    keeper_zone: Zone,
    rng: random.Random,
) -> RoundResult:
    """POWER: 82% on-target (12% MISS_OVER, 6% POST). 35% beats exact keeper read."""
    accuracy_roll = rng.random()
    if accuracy_roll < 0.12:
        return RoundResult(shot, keeper_zone, Outcome.MISS_OVER, "power_miss_over")
    if accuracy_roll < 0.18:
        return RoundResult(shot, keeper_zone, Outcome.POST, "power_post")

    if keeper_zone is shot.zone:
        if rng.random() < 0.35:
            return RoundResult(shot, keeper_zone, Outcome.GOAL, "power_goal_overpowered")
        return RoundResult(shot, keeper_zone, Outcome.SAVED, "power_saved")

    return RoundResult(shot, keeper_zone, Outcome.GOAL, "power_goal")


def _resolve_panenka(
    shot: ShotInput,
    keeper_zone: Zone,
    rng: random.Random,
) -> RoundResult:
    """PANENKA: Always targets center (TC/BC). 98% on-target.
    Auto-GOAL if keeper dives Left or Right; 95% embarrassing SAVE if keeper stays Center.
    """
    center_zone = shot.zone.to_center()
    effective_shot = ShotInput(zone=center_zone, style=ShotStyle.PANENKA)

    accuracy_roll = rng.random()
    if accuracy_roll >= 0.98:
        if rng.random() < 0.5:
            return RoundResult(effective_shot, keeper_zone, Outcome.POST, "panenka_post")
        return RoundResult(effective_shot, keeper_zone, Outcome.MISS_OVER, "panenka_miss_over")

    if keeper_zone.side != "C":
        return RoundResult(effective_shot, keeper_zone, Outcome.GOAL, "panenka_goal_cheeky")

    if rng.random() < 0.95:
        return RoundResult(effective_shot, keeper_zone, Outcome.SAVED, "panenka_saved_embarrassing")
    return RoundResult(effective_shot, keeper_zone, Outcome.GOAL, "panenka_goal_lucky")


def is_match_over(state: MatchState) -> bool:
    """Determine if the shootout has ended (early clinch in regulation or sudden death)."""
    reg = state.regulation_rounds

    if state.player_kicks <= reg and state.ai_kicks <= reg:
        player_remaining = reg - state.player_kicks
        ai_remaining = reg - state.ai_kicks

        if state.player_score > state.ai_score + ai_remaining:
            return True
        if state.ai_score > state.player_score + player_remaining:
            return True
        return False

    # Sudden death: both teams must have taken an equal number of kicks
    return state.player_kicks == state.ai_kicks and state.player_score != state.ai_score


def get_winner(state: MatchState) -> str | None:
    """Return 'player' or 'ai' if the match is over, otherwise None."""
    if not is_match_over(state):
        return None
    return "player" if state.player_score > state.ai_score else "ai"
