"""Core engine package for Terminal Penalty Shootout."""

from engine.bandit import AIShooter, BanditKeeper
from engine.models import MatchState, Outcome, RoundResult, ShotInput, ShotStyle, Zone
from engine.rules import get_winner, is_match_over, resolve_round
from engine.stats import DEFAULT_STATS_PATH, PlayerStats, StatsStore

__all__ = [
    "AIShooter",
    "BanditKeeper",
    "DEFAULT_STATS_PATH",
    "MatchState",
    "Outcome",
    "PlayerStats",
    "RoundResult",
    "ShotInput",
    "ShotStyle",
    "StatsStore",
    "Zone",
    "get_winner",
    "is_match_over",
    "resolve_round",
]
