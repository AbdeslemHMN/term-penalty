"""Lightweight local JSON match history stats and leaderboard."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from engine.models import MatchState, Outcome

DEFAULT_STATS_PATH = Path.home() / ".term_penalty_stats.json"


@dataclass
class PlayerStats:
    """Aggregated career statistics for a single player."""

    name: str
    wins: int = 0
    losses: int = 0
    goals: int = 0
    saves: int = 0
    zone_counts: dict[str, int] = field(default_factory=dict)

    @property
    def favorite_corner(self) -> str:
        """Return the player's most frequently targeted zone, or '-' if none."""
        if not self.zone_counts:
            return "-"
        return max(self.zone_counts.items(), key=lambda kv: (kv[1], kv[0]))[0]

    def to_dict(self) -> dict[str, Any]:
        return {
            "wins": self.wins,
            "losses": self.losses,
            "goals": self.goals,
            "saves": self.saves,
            "zone_counts": dict(self.zone_counts),
        }

    @classmethod
    def from_dict(cls, name: str, data: dict[str, Any]) -> PlayerStats:
        return cls(
            name=name,
            wins=int(data.get("wins", 0)),
            losses=int(data.get("losses", 0)),
            goals=int(data.get("goals", 0)),
            saves=int(data.get("saves", 0)),
            zone_counts={
                str(k): int(v)
                for k, v in dict(data.get("zone_counts", {})).items()
            },
        )


class StatsStore:
    """Persistent JSON stats store at ~/.term_penalty_stats.json."""

    def __init__(self, path: Path = DEFAULT_STATS_PATH) -> None:
        self.path = path

    def load(self) -> dict[str, PlayerStats]:
        """Load all player stats from disk, returning empty dict if missing/invalid."""
        if not self.path.exists():
            return {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        if not isinstance(raw, dict):
            return {}

        players_raw = raw.get("players", raw)
        if not isinstance(players_raw, dict):
            return {}

        result: dict[str, PlayerStats] = {}
        for name, entry in players_raw.items():
            if isinstance(entry, dict):
                result[str(name)] = PlayerStats.from_dict(str(name), entry)
        return result

    def save(self, stats: dict[str, PlayerStats]) -> None:
        """Persist all player stats to disk."""
        payload = {"players": {name: ps.to_dict() for name, ps in stats.items()}}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps(payload, indent=2, sort_keys=True),
                encoding="utf-8",
            )
        except OSError:
            pass

    def record_match(
        self,
        state: MatchState,
        player_name: str,
        opponent_name: str,
        winner: str | None,
        *,
        record_opponent: bool = False,
    ) -> None:
        """Record a completed match into the JSON stats store."""
        all_stats = self.load()

        def _update_side(display_name: str, side_key: str) -> None:
            key = display_name.strip().upper() or "PLAYER"
            ps = all_stats.get(key) or PlayerStats(name=key)
            if winner == side_key:
                ps.wins += 1
            elif winner is not None:
                ps.losses += 1

            for shooter, res in zip(state.shooter_history, state.history):
                if shooter == side_key:
                    if res.outcome is Outcome.GOAL:
                        ps.goals += 1
                    z_val = res.shooter_input.zone.value
                    ps.zone_counts[z_val] = ps.zone_counts.get(z_val, 0) + 1
                else:
                    if res.outcome is Outcome.SAVED:
                        ps.saves += 1

            all_stats[key] = ps

        _update_side(player_name, "player")
        if record_opponent:
            _update_side(opponent_name, "ai")

        self.save(all_stats)

    def get_leaderboard(self, limit: int = 5) -> list[PlayerStats]:
        """Return the top players sorted by wins, fewer losses, goals, and saves."""
        players = list(self.load().values())
        players.sort(
            key=lambda p: (p.wins, -p.losses, p.goals, p.saves),
            reverse=True,
        )
        return players[:limit]
