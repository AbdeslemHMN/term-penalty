"""Core data models for the Terminal Penalty Shootout engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Zone(Enum):
    """Six target zones of the goal: Top/Bottom x Left/Center/Right."""

    TL = "TL"
    TC = "TC"
    TR = "TR"
    BL = "BL"
    BC = "BC"
    BR = "BR"

    @property
    def height(self) -> str:
        """Return 'T' for top zones or 'B' for bottom zones."""
        return self.value[0]

    @property
    def side(self) -> str:
        """Return 'L', 'C', or 'R' for left, center, or right."""
        return self.value[1]

    def to_center(self) -> Zone:
        """Return the center zone at the same height (TC or BC)."""
        return Zone.TC if self.height == "T" else Zone.BC


class ShotStyle(Enum):
    """Available penalty shot styles."""

    PLACEMENT = "PLACEMENT"
    POWER = "POWER"
    PANENKA = "PANENKA"


class Outcome(Enum):
    """Possible outcomes of a single penalty kick."""

    GOAL = "GOAL"
    SAVED = "SAVED"
    MISS_OVER = "MISS_OVER"
    POST = "POST"


@dataclass(frozen=True)
class ShotInput:
    """Shooter's chosen target zone and shot style."""

    zone: Zone
    style: ShotStyle


@dataclass(frozen=True)
class RoundResult:
    """Resolved outcome of a single penalty kick."""

    shooter_input: ShotInput
    keeper_zone: Zone
    outcome: Outcome
    commentary_tag: str


@dataclass
class MatchState:
    """Tracks a full penalty shootout: 5 regulation rounds + sudden death."""

    regulation_rounds: int = 5
    player_score: int = 0
    ai_score: int = 0
    player_kicks: int = 0
    ai_kicks: int = 0
    player_shooting: bool = True
    history: list[RoundResult] = field(default_factory=list)
    shooter_history: list[str] = field(default_factory=list)

    @property
    def round_number(self) -> int:
        """Current 1-indexed shootout round (1..5 regulation, 6+ sudden death)."""
        return min(self.player_kicks, self.ai_kicks) + 1

    @property
    def is_sudden_death(self) -> bool:
        """Return True once both sides have completed regulation rounds."""
        return (
            self.player_kicks >= self.regulation_rounds
            and self.ai_kicks >= self.regulation_rounds
            and (
                self.player_kicks > self.regulation_rounds
                or self.ai_kicks > self.regulation_rounds
                or self.player_score == self.ai_score
            )
        )

    @property
    def current_shooter(self) -> str:
        """Return 'player' or 'ai' for the current kick."""
        return "player" if self.player_shooting else "ai"

    @property
    def current_keeper(self) -> str:
        """Return 'ai' or 'player' for the current kick."""
        return "ai" if self.player_shooting else "player"

    @property
    def score(self) -> tuple[int, int]:
        """Return (player_score, ai_score)."""
        return (self.player_score, self.ai_score)

    def record_result(self, result: RoundResult) -> None:
        """Apply a resolved kick result and alternate shooter/keeper roles."""
        shooter = self.current_shooter
        if self.player_shooting:
            self.player_kicks += 1
            if result.outcome is Outcome.GOAL:
                self.player_score += 1
        else:
            self.ai_kicks += 1
            if result.outcome is Outcome.GOAL:
                self.ai_score += 1

        self.history.append(result)
        self.shooter_history.append(shooter)
        self.player_shooting = not self.player_shooting
