"""Adaptive AI goalkeeper (Discounted UCB1) and strategic AI shooter."""

from __future__ import annotations

import math
import random

from engine.models import MatchState, ShotInput, ShotStyle, Zone

_ALL_ZONES: tuple[Zone, ...] = tuple(Zone)
_CENTER_ZONES: tuple[Zone, ...] = (Zone.TC, Zone.BC)


class BanditKeeper:
    """Discounted UCB1 multi-armed bandit goalkeeper over the 6 goal zones.

    Applies exponential decay (gamma) to past counts and rewards on every shot
    so the keeper quickly adapts if the shooter switches patterns mid-shootout.
    """

    def __init__(
        self,
        gamma: float = 0.75,
        exploration_c: float = 0.5,
        rng: random.Random | None = None,
    ) -> None:
        if not 0.0 < gamma <= 1.0:
            raise ValueError("gamma must be in (0.0, 1.0]")
        self.gamma = gamma
        self.exploration_c = exploration_c
        self._rng = rng or random.Random()
        self._counts: dict[Zone, float] = {z: 0.0 for z in _ALL_ZONES}
        self._rewards: dict[Zone, float] = {z: 0.0 for z in _ALL_ZONES}

    def _ucb_score(self, zone: Zone, total_count: float) -> float:
        count = self._counts[zone]
        if count <= 0.0:
            return float("inf")
        mean_reward = self._rewards[zone] / count
        exploration = self.exploration_c * math.sqrt(
            math.log(max(1.0, total_count)) / count
        )
        return mean_reward + exploration

    def choose_zone(self) -> Zone:
        """Select the zone with the highest discounted UCB1 score."""
        total_count = sum(self._counts.values())
        if total_count <= 0.0:
            return self._rng.choice(_ALL_ZONES)

        scores = {z: self._ucb_score(z, total_count) for z in _ALL_ZONES}
        best_score = max(scores.values())
        best_zones = [
            z for z, score in scores.items() if math.isclose(score, best_score, rel_tol=1e-9, abs_tol=1e-12)
        ]
        return self._rng.choice(best_zones)

    def update(self, actual_zone: Zone) -> None:
        """Decay past observations and update counts/rewards from the shooter's target."""
        for zone in _ALL_ZONES:
            self._counts[zone] *= self.gamma
            self._rewards[zone] *= self.gamma

            if zone is actual_zone:
                reward = 1.0
            elif zone.side == actual_zone.side:
                reward = 0.25
            else:
                reward = 0.0

            self._counts[zone] += 1.0
            self._rewards[zone] += reward

    def get_confidence_map(self) -> dict[Zone, float]:
        """Return normalized probabilities across all 6 zones for post-match stats."""
        total_reward = sum(self._rewards.values())
        if total_reward <= 0.0:
            uniform = 1.0 / len(_ALL_ZONES)
            return {z: uniform for z in _ALL_ZONES}
        return {z: self._rewards[z] / total_reward for z in _ALL_ZONES}


class AIShooter:
    """Mildly strategic AI shooter that mixes zones and varies style by match state."""

    def __init__(self, rng: random.Random | None = None) -> None:
        self._rng = rng or random.Random()
        self._last_zone: Zone | None = None

    def choose_shot(self, state: MatchState) -> ShotInput:
        """Pick a shot style and target zone based on score differential and recent shots."""
        score_diff = state.ai_score - state.player_score

        if score_diff < 0:
            # Behind: more aggressive with Power and occasional Panenka
            style_weights = (0.50, 0.35, 0.15)
        elif score_diff == 0:
            # Level: balanced mix
            style_weights = (0.65, 0.25, 0.10)
        else:
            # Ahead: favor reliable placement
            style_weights = (0.75, 0.20, 0.05)

        style = self._rng.choices(
            (ShotStyle.PLACEMENT, ShotStyle.POWER, ShotStyle.PANENKA),
            weights=style_weights,
            k=1,
        )[0]

        if style is ShotStyle.PANENKA:
            zone = self._rng.choice(_CENTER_ZONES)
        else:
            zone_weights = [
                0.35 if z is self._last_zone else 1.0 for z in _ALL_ZONES
            ]
            zone = self._rng.choices(_ALL_ZONES, weights=zone_weights, k=1)[0]

        self._last_zone = zone
        return ShotInput(zone=zone, style=style)
