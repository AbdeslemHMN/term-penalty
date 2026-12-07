"""Standalone demo script showcasing 3 scripted penalty shootout animations."""

from __future__ import annotations

import copy
import sys
import time

from rich.console import Console

from engine import BanditKeeper, MatchState, Outcome, RoundResult, ShotInput, ShotStyle, Zone
from ui.renderer import MatchRenderer


def main() -> None:
    fast = "--fast" in sys.argv
    sleep_fn = (lambda _: None) if fast else time.sleep
    hold = 0.0 if fast else 1.2

    console = Console()
    renderer = MatchRenderer(
        console=console,
        player_name="STRIKER",
        opponent_name="BANDIT GK",
        sleep_fn=sleep_fn,
    )

    state = MatchState()
    keeper = BanditKeeper()

    scripted_rounds: list[tuple[str, RoundResult]] = [
        (
            "Demo 1/3 — POWER GOAL (Top-Right rocket, ~0.6s)",
            RoundResult(
                shooter_input=ShotInput(zone=Zone.TR, style=ShotStyle.POWER),
                keeper_zone=Zone.BL,
                outcome=Outcome.GOAL,
                commentary_tag="power_goal",
            ),
        ),
        (
            "Demo 2/3 — SAVED PLACEMENT (Top-Left exact read, ~0.9s)",
            RoundResult(
                shooter_input=ShotInput(zone=Zone.TL, style=ShotStyle.PLACEMENT),
                keeper_zone=Zone.TL,
                outcome=Outcome.SAVED,
                commentary_tag="placement_saved_exact",
            ),
        ),
        (
            "Demo 3/3 — CHEEKY PANENKA (High-arc center chip, ~1.4s)",
            RoundResult(
                shooter_input=ShotInput(zone=Zone.TC, style=ShotStyle.PANENKA),
                keeper_zone=Zone.BR,
                outcome=Outcome.GOAL,
                commentary_tag="panenka_goal_cheeky",
            ),
        ),
    ]

    console.clear()
    console.rule("[bold cyan]Prompt View (Zones 1-6)[/]")
    renderer.render_prompt_screen(state)
    sleep_fn(1.5)

    for header, result in scripted_rounds:
        console.clear()
        console.rule(f"[bold yellow]{header}[/]")

        # Keep player shooting for all 3 scripted demo kicks
        state.player_shooting = True
        state_before = copy.deepcopy(state)
        state.record_result(result)
        keeper.update(result.shooter_input.zone)

        renderer.animate_round(
            state_before=state_before,
            result=result,
            state_after=state,
            hold_seconds=hold,
        )

    console.clear()
    console.rule("[bold magenta]Post-Match Heatmap Summary[/]")
    renderer.render_post_match(state, keeper.get_confidence_map(), winner="player")


if __name__ == "__main__":
    main()
