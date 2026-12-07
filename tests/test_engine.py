"""Unit tests for the Terminal Penalty Shootout core engine."""

from __future__ import annotations

import math
import random

import pytest

from engine import (
    AIShooter,
    BanditKeeper,
    MatchState,
    Outcome,
    RoundResult,
    ShotInput,
    ShotStyle,
    Zone,
    get_winner,
    is_match_over,
    resolve_round,
)


def _make_result(outcome: Outcome, zone: Zone = Zone.TL) -> RoundResult:
    return RoundResult(
        shooter_input=ShotInput(zone=zone, style=ShotStyle.PLACEMENT),
        keeper_zone=Zone.BR if outcome is Outcome.GOAL else zone,
        outcome=outcome,
        commentary_tag="test",
    )


class TestMatchProgression:
    def test_alternating_roles_and_history(self) -> None:
        state = MatchState()
        assert state.current_shooter == "player"
        assert state.current_keeper == "ai"
        assert state.round_number == 1
        assert not state.is_sudden_death

        r1 = _make_result(Outcome.GOAL, Zone.TL)
        state.record_result(r1)
        assert state.current_shooter == "ai"
        assert state.current_keeper == "player"
        assert state.score == (1, 0)
        assert state.round_number == 1

        r2 = _make_result(Outcome.SAVED, Zone.BR)
        state.record_result(r2)
        assert state.current_shooter == "player"
        assert state.score == (1, 0)
        assert state.round_number == 2
        assert state.history == [r1, r2]
        assert state.shooter_history == ["player", "ai"]

    def test_early_clinch_player_wins_3_0_after_3_rounds(self) -> None:
        state = MatchState()
        for _ in range(3):
            state.record_result(_make_result(Outcome.GOAL))  # player
            state.record_result(_make_result(Outcome.SAVED))  # ai

        assert state.score == (3, 0)
        assert is_match_over(state)
        assert get_winner(state) == "player"

    def test_no_early_clinch_when_trailing_team_can_still_tie(self) -> None:
        state = MatchState()
        # 3 rounds: 2-1
        for _ in range(2):
            state.record_result(_make_result(Outcome.GOAL))
            state.record_result(_make_result(Outcome.SAVED))
        state.record_result(_make_result(Outcome.SAVED))
        state.record_result(_make_result(Outcome.GOAL))
        # Round 4: player scores -> 3-1, AI has 2 kicks left (can reach 3)
        state.record_result(_make_result(Outcome.GOAL))
        assert state.score == (3, 1)
        assert state.player_kicks == 4
        assert state.ai_kicks == 3
        assert not is_match_over(state)
        assert get_winner(state) is None

        # AI misses 4th kick -> 3-1 with 1 kick left, now clinched!
        state.record_result(_make_result(Outcome.MISS_OVER))
        assert is_match_over(state)
        assert get_winner(state) == "player"

    def test_early_clinch_ai_wins(self) -> None:
        state = MatchState()
        for _ in range(3):
            state.record_result(_make_result(Outcome.POST))  # player
            state.record_result(_make_result(Outcome.GOAL))  # ai

        assert state.score == (0, 3)
        assert is_match_over(state)
        assert get_winner(state) == "ai"

    def test_sudden_death_progression(self) -> None:
        state = MatchState()
        # Tie 4-4 after 5 regulation rounds
        for i in range(5):
            outcome = Outcome.GOAL if i < 4 else Outcome.SAVED
            state.record_result(_make_result(outcome))
            state.record_result(_make_result(outcome))

        assert state.score == (4, 4)
        assert not is_match_over(state)
        assert state.is_sudden_death
        assert state.round_number == 6

        # Round 6: player scores -> AI still gets their kick
        state.record_result(_make_result(Outcome.GOAL))
        assert state.score == (5, 4)
        assert not is_match_over(state)
        assert state.is_sudden_death

        # Round 6: AI also scores -> still tied, continue to round 7
        state.record_result(_make_result(Outcome.GOAL))
        assert state.score == (5, 5)
        assert not is_match_over(state)
        assert state.round_number == 7

        # Round 7: player misses -> AI gets kick to win
        state.record_result(_make_result(Outcome.MISS_OVER))
        assert not is_match_over(state)

        # Round 7: AI scores -> AI wins in sudden death
        state.record_result(_make_result(Outcome.GOAL))
        assert state.score == (5, 6)
        assert is_match_over(state)
        assert get_winner(state) == "ai"


class TestResolveRound:
    def test_panenka_vs_center_keeper_embarrassing_save(self) -> None:
        rng = random.Random(42)
        trials = 2000
        outcomes = {o: 0 for o in Outcome}

        for _ in range(trials):
            res = resolve_round(
                ShotInput(zone=Zone.TL, style=ShotStyle.PANENKA),
                keeper_zone=Zone.BC,
                rng=rng,
            )
            # Panenka always redirects to center
            assert res.shooter_input.zone in (Zone.TC, Zone.BC)
            outcomes[res.outcome] += 1

        on_target = outcomes[Outcome.SAVED] + outcomes[Outcome.GOAL]
        assert 0.96 <= on_target / trials <= 0.995
        # ~95% of on-target Panenkas vs center keeper are saved
        save_rate = outcomes[Outcome.SAVED] / on_target
        assert 0.92 <= save_rate <= 0.98

    def test_panenka_vs_diving_keeper_auto_goal(self) -> None:
        rng = random.Random(123)
        trials = 1000
        goals = 0
        saves = 0

        for _ in range(trials):
            res = resolve_round(
                ShotInput(zone=Zone.TC, style=ShotStyle.PANENKA),
                keeper_zone=Zone.BL,
                rng=rng,
            )
            if res.outcome is Outcome.GOAL:
                goals += 1
            elif res.outcome is Outcome.SAVED:
                saves += 1

        assert saves == 0
        assert 0.96 <= goals / trials <= 0.995

    def test_placement_exact_and_dive_save_rates(self) -> None:
        rng = random.Random(7)
        trials = 2000

        # Exact keeper match: 95% saved, 5% off-target, 0% goals
        exact_outcomes = {o: 0 for o in Outcome}
        for _ in range(trials):
            res = resolve_round(
                ShotInput(zone=Zone.TR, style=ShotStyle.PLACEMENT),
                keeper_zone=Zone.TR,
                rng=rng,
            )
            exact_outcomes[res.outcome] += 1
        assert exact_outcomes[Outcome.GOAL] == 0
        assert 0.92 <= exact_outcomes[Outcome.SAVED] / trials <= 0.98

        # Same side, wrong height: ~20% dive-save of on-target shots
        dive_outcomes = {o: 0 for o in Outcome}
        for _ in range(trials):
            res = resolve_round(
                ShotInput(zone=Zone.TR, style=ShotStyle.PLACEMENT),
                keeper_zone=Zone.BR,
                rng=rng,
            )
            dive_outcomes[res.outcome] += 1
        on_target = dive_outcomes[Outcome.SAVED] + dive_outcomes[Outcome.GOAL]
        dive_save_rate = dive_outcomes[Outcome.SAVED] / on_target
        assert 0.16 <= dive_save_rate <= 0.24

    def test_power_accuracy_and_overpower_rate(self) -> None:
        rng = random.Random(99)
        trials = 3000
        outcomes = {o: 0 for o in Outcome}

        for _ in range(trials):
            res = resolve_round(
                ShotInput(zone=Zone.BL, style=ShotStyle.POWER),
                keeper_zone=Zone.BL,
                rng=rng,
            )
            outcomes[res.outcome] += 1

        assert 0.09 <= outcomes[Outcome.MISS_OVER] / trials <= 0.15
        assert 0.04 <= outcomes[Outcome.POST] / trials <= 0.08
        on_target = outcomes[Outcome.GOAL] + outcomes[Outcome.SAVED]
        assert 0.79 <= on_target / trials <= 0.85
        # 35% chance power shot beats exact keeper
        overpower_rate = outcomes[Outcome.GOAL] / on_target
        assert 0.31 <= overpower_rate <= 0.39


class TestBanditKeeper:
    def test_initial_confidence_is_uniform(self) -> None:
        keeper = BanditKeeper(rng=random.Random(1))
        conf = keeper.get_confidence_map()
        assert len(conf) == 6
        assert math.isclose(sum(conf.values()), 1.0, rel_tol=1e-9)
        for prob in conf.values():
            assert math.isclose(prob, 1.0 / 6.0, rel_tol=1e-9)

    def test_shifts_prediction_within_4_shots_after_habit_switch(self) -> None:
        keeper = BanditKeeper(gamma=0.75, rng=random.Random(42))

        # Player repeatedly shoots TL
        for _ in range(6):
            keeper.update(Zone.TL)

        assert keeper.choose_zone() is Zone.TL
        conf_before = keeper.get_confidence_map()
        assert max(conf_before, key=conf_before.get) is Zone.TL
        # Same-side zone (BL) should receive partial reward (0.25) > opposite side
        assert conf_before[Zone.BL] > conf_before[Zone.BR]

        # Player switches to BR; keeper must adapt within 4 shots
        adapted_shot = None
        for shot_idx in range(1, 5):
            keeper.update(Zone.BR)
            if keeper.choose_zone() is Zone.BR:
                adapted_shot = shot_idx
                break

        assert adapted_shot is not None and adapted_shot <= 4
        assert keeper.choose_zone() is Zone.BR
        conf_after = keeper.get_confidence_map()
        assert max(conf_after, key=conf_after.get) is Zone.BR
        assert math.isclose(sum(conf_after.values()), 1.0, rel_tol=1e-9)

    def test_shifts_within_4_shots_even_after_long_streak(self) -> None:
        keeper = BanditKeeper(gamma=0.75, rng=random.Random(7))
        for _ in range(25):
            keeper.update(Zone.TL)

        assert keeper.choose_zone() is Zone.TL

        for _ in range(4):
            keeper.update(Zone.BR)

        assert keeper.choose_zone() is Zone.BR


class TestAIShooter:
    def test_mixes_zones_and_uses_riskier_styles_when_behind(self) -> None:
        rng = random.Random(2026)
        shooter = AIShooter(rng=rng)

        behind_state = MatchState(player_score=3, ai_score=1, player_kicks=3, ai_kicks=3)
        ahead_state = MatchState(player_score=1, ai_score=3, player_kicks=3, ai_kicks=3)

        trials = 1000
        behind_shots = [shooter.choose_shot(behind_state) for _ in range(trials)]
        ahead_shots = [shooter.choose_shot(ahead_state) for _ in range(trials)]

        # Uses all 6 zones
        assert len({s.zone for s in behind_shots}) == 6

        # Every Panenka targets center
        for s in behind_shots + ahead_shots:
            if s.style is ShotStyle.PANENKA:
                assert s.zone in (Zone.TC, Zone.BC)

        # More Power + Panenka shots when behind than when ahead
        behind_aggressive = sum(
            1 for s in behind_shots if s.style in (ShotStyle.POWER, ShotStyle.PANENKA)
        )
        ahead_aggressive = sum(
            1 for s in ahead_shots if s.style in (ShotStyle.POWER, ShotStyle.PANENKA)
        )
        assert behind_aggressive > ahead_aggressive
