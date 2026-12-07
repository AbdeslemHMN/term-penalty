"""Interactive local gameplay modes (Solo vs AI and Hotseat 2-player)."""

from __future__ import annotations

import contextlib
import copy
import random
import sys
import time
from typing import Callable, Iterator

import readchar
from rich.align import Align
from rich.box import ROUNDED
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from engine import (
    AIShooter,
    BanditKeeper,
    MatchState,
    Outcome,
    ShotInput,
    ShotStyle,
    StatsStore,
    Zone,
    get_winner,
    is_match_over,
    resolve_round,
)
from ui.renderer import MatchRenderer

try:
    import termios
except ImportError:  # pragma: no cover - non-POSIX platforms
    termios = None  # type: ignore[assignment]

ZONE_KEYMAP: dict[str, Zone] = {
    "q": Zone.TL,
    "w": Zone.TC,
    "e": Zone.TR,
    "a": Zone.BL,
    "s": Zone.BC,
    "d": Zone.BR,
}

STYLE_KEYMAP: dict[str, ShotStyle] = {
    "1": ShotStyle.PLACEMENT,
    "2": ShotStyle.POWER,
    "3": ShotStyle.PANENKA,
}


@contextlib.contextmanager
def _preserve_terminal_state(console: Console) -> Iterator[None]:
    """Save and restore POSIX terminal settings and cursor visibility cleanly."""
    fd: int | None = None
    saved_attrs = None
    if termios is not None and sys.stdin.isatty():
        try:
            fd = sys.stdin.fileno()
            saved_attrs = termios.tcgetattr(fd)
        except Exception:
            fd = None
            saved_attrs = None
    try:
        yield
    finally:
        if fd is not None and saved_attrs is not None and termios is not None:
            try:
                termios.tcsetattr(fd, termios.TCSADRAIN, saved_attrs)
            except Exception:
                pass
        console.show_cursor(True)


def _read_single_key(read_key: Callable[[], str]) -> str:
    """Read a single key without echo and convert Ctrl+C into KeyboardInterrupt."""
    key = read_key()
    if key in (readchar.key.CTRL_C, "\x03"):
        raise KeyboardInterrupt
    return key.lower() if len(key) == 1 else key


def prompt_zone(read_key: Callable[[], str]) -> Zone:
    """Block until a valid zone key (q/w/e/a/s/d) is pressed (hidden)."""
    while True:
        key = _read_single_key(read_key)
        if key in ZONE_KEYMAP:
            return ZONE_KEYMAP[key]


def prompt_style(read_key: Callable[[], str]) -> ShotStyle:
    """Block until a valid shot style key (1/2/3) is pressed (hidden)."""
    while True:
        key = _read_single_key(read_key)
        if key in STYLE_KEYMAP:
            return STYLE_KEYMAP[key]


def prompt_rematch(console: Console, read_key: Callable[[], str]) -> bool:
    """Prompt `[R] Rematch / [Q] Quit` and return True for rematch, False to quit."""
    panel = Panel(
        Align.center(
            Text.from_markup("[bold green][R] Rematch[/]    [dim]|[/]    [bold red][Q] Quit[/]")
        ),
        box=ROUNDED,
        border_style="bright_white",
        padding=(0, 2),
    )
    console.print(panel)
    while True:
        key = _read_single_key(read_key)
        if key == "r":
            return True
        if key == "q":
            return False


def build_keypad_legend(*, include_styles: bool) -> Panel:
    """Build a compact visual keypad legend for zone and optional style selection."""
    grid = Table.grid(expand=True, padding=(0, 2))
    grid.add_column(justify="center", ratio=1)
    if include_styles:
        grid.add_column(justify="center", ratio=1)

    zone_block = (
        "[bold cyan]ZONES (hidden key)[/]\n"
        "[bold white][Q][/] TL   [bold white][W][/] TC   [bold white][E][/] TR\n"
        "[bold white][A][/] BL   [bold white][S][/] BC   [bold white][D][/] BR"
    )
    if include_styles:
        style_block = (
            "[bold yellow]SHOT STYLE (hidden key)[/]\n"
            "[bold white][1][/] Placement  [dim](95% acc)[/]\n"
            "[bold white][2][/] Power      [dim](82% acc, 35% overpower)[/]\n"
            "[bold white][3][/] Panenka    [dim](center chip, 98% acc)[/]"
        )
        grid.add_row(zone_block, style_block)
    else:
        grid.add_row(zone_block)

    return Panel(
        grid,
        title="[bold white]CONTROLS[/]",
        box=ROUNDED,
        border_style="dim cyan",
        padding=(0, 2),
    )


def build_ai_brain_panel(confidence_map: dict[Zone, float]) -> Panel:
    """Build a live 'Keeper's Read' confidence bar panel for --show-ai-brain."""
    max_prob = max(confidence_map.values()) if confidence_map else 0.0
    bar_width = 16

    table = Table.grid(expand=True, padding=(0, 2))
    table.add_column(justify="left", ratio=1)
    table.add_column(justify="left", ratio=1)

    ordered = [
        (Zone.TL, Zone.BL),
        (Zone.TC, Zone.BC),
        (Zone.TR, Zone.BR),
    ]
    for top_z, bot_z in ordered:
        row_cells: list[str] = []
        for z in (top_z, bot_z):
            prob = confidence_map.get(z, 0.0)
            filled = round(prob * bar_width)
            bar = "█" * filled + "░" * (bar_width - filled)
            is_top = max_prob > 0.0 and abs(prob - max_prob) < 1e-6
            color = "bold bright_magenta" if is_top else "cyan"
            row_cells.append(
                f"[bold white]{z.value}[/] [{color}]{bar}[/] [{color}]{prob * 100:5.1f}%[/]"
            )
        table.add_row(*row_cells)

    return Panel(
        table,
        title="[bold magenta]🧠 KEEPER'S READ (BanditKeeper Confidence)[/]",
        box=ROUNDED,
        border_style="magenta",
        padding=(0, 2),
    )


def run_solo_mode(
    console: Console,
    player_name: str = "YOU",
    show_ai_brain: bool = False,
    *,
    vibe: str = "classic",
    stats_store: StatsStore | None = None,
    rng: random.Random | None = None,
    read_key: Callable[[], str] = readchar.readkey,
    sleep_fn: Callable[[float], None] = time.sleep,
    hold_seconds: float = 0.8,
) -> None:
    """Run an interactive Solo vs AI shootout with post-match rematch loop."""
    game_rng = rng or random.Random()
    store = stats_store if stats_store is not None else StatsStore()
    renderer = MatchRenderer(
        console=console,
        player_name=player_name,
        opponent_name="AI",
        sleep_fn=sleep_fn,
        vibe=vibe,
    )

    with _preserve_terminal_state(console):
        try:
            while True:
                state = MatchState()
                bandit_keeper = BanditKeeper(rng=game_rng)
                ai_shooter = AIShooter(rng=game_rng)
                bandit_read_streak = 0

                while not is_match_over(state):
                    console.clear()
                    active_streak = 0
                    if state.player_shooting:
                        renderer.render_prompt_screen(
                            state,
                            prompt_message=f"{player_name} shooting — press Zone [Q/W/E/A/S/D], then Style [1/2/3]...",
                        )
                        if show_ai_brain:
                            console.print(build_ai_brain_panel(bandit_keeper.get_confidence_map()))
                        console.print(build_keypad_legend(include_styles=True))

                        zone = prompt_zone(read_key)
                        console.print("[dim]Zone locked. Choose shot style [1/2/3]...[/]")
                        style = prompt_style(read_key)

                        shot = ShotInput(zone=zone, style=style)
                        keeper_zone = bandit_keeper.choose_zone()
                        result = resolve_round(shot, keeper_zone, game_rng)
                        bandit_keeper.update(result.shooter_input.zone)

                        if (
                            result.outcome is Outcome.SAVED
                            and keeper_zone is result.shooter_input.zone
                        ):
                            bandit_read_streak += 1
                        else:
                            bandit_read_streak = 0
                        active_streak = bandit_read_streak
                    else:
                        renderer.render_prompt_screen(
                            state,
                            prompt_message=f"{player_name} keeping — pick your dive zone [Q/W/E/A/S/D]...",
                        )
                        if show_ai_brain:
                            console.print(build_ai_brain_panel(bandit_keeper.get_confidence_map()))
                        console.print(build_keypad_legend(include_styles=False))

                        keeper_zone = prompt_zone(read_key)
                        shot = ai_shooter.choose_shot(state)
                        result = resolve_round(shot, keeper_zone, game_rng)

                    state_before = copy.deepcopy(state)
                    state.record_result(result)

                    console.clear()
                    renderer.animate_round(
                        state_before=state_before,
                        result=result,
                        state_after=state,
                        hold_seconds=hold_seconds,
                        bandit_read_streak=active_streak,
                    )

                winner = get_winner(state)
                store.record_match(state, player_name, "AI", winner, record_opponent=False)

                console.clear()
                renderer.render_post_match(
                    state,
                    bandit_keeper.get_confidence_map(),
                    winner=winner,
                )
                if not prompt_rematch(console, read_key):
                    break
        except KeyboardInterrupt:
            console.print("\n[yellow]Match aborted. Thanks for playing![/]")


def run_hotseat_mode(
    console: Console,
    p1_name: str = "P1",
    p2_name: str = "P2",
    *,
    vibe: str = "classic",
    stats_store: StatsStore | None = None,
    rng: random.Random | None = None,
    read_key: Callable[[], str] = readchar.readkey,
    sleep_fn: Callable[[float], None] = time.sleep,
    hold_seconds: float = 0.8,
) -> None:
    """Run an interactive 2-player local Hotseat shootout with hidden inputs."""
    game_rng = rng or random.Random()
    store = stats_store if stats_store is not None else StatsStore()
    renderer = MatchRenderer(
        console=console,
        player_name=p1_name,
        opponent_name=p2_name,
        sleep_fn=sleep_fn,
        vibe=vibe,
    )

    with _preserve_terminal_state(console):
        try:
            while True:
                state = MatchState()
                # Track P1 shot tendencies for the post-match heatmap comparison
                p1_tracker = BanditKeeper(rng=game_rng)

                while not is_match_over(state):
                    shooter_name = p1_name if state.player_shooting else p2_name
                    keeper_name = p2_name if state.player_shooting else p1_name

                    # 1. Hidden shooter input
                    console.clear()
                    renderer.render_prompt_screen(
                        state,
                        prompt_message=(
                            f"{shooter_name} (SHOOTER): Pick hidden Zone [Q/W/E/A/S/D], then Style [1/2/3]. "
                            f"({keeper_name}, look away!)"
                        ),
                    )
                    console.print(build_keypad_legend(include_styles=True))
                    zone = prompt_zone(read_key)
                    console.print(f"[dim]{shooter_name}: Zone locked. Pick hidden Style [1/2/3]...[/]")
                    style = prompt_style(read_key)
                    console.print(f"[bold green]✓ {shooter_name} locking in...[/]")
                    sleep_fn(0.35)

                    # 2. Clear and prompt keeper for hidden input
                    console.clear()
                    renderer.render_prompt_screen(
                        state,
                        prompt_message=(
                            f"{keeper_name} (KEEPER): {shooter_name} is locked in! "
                            f"Pick hidden dive Zone [Q/W/E/A/S/D]..."
                        ),
                    )
                    console.print(build_keypad_legend(include_styles=False))
                    keeper_zone = prompt_zone(read_key)
                    console.print(f"[bold green]✓ {keeper_name} locking in...[/]")
                    sleep_fn(0.35)

                    # 3. Resolve and reveal animation
                    shot = ShotInput(zone=zone, style=style)
                    result = resolve_round(shot, keeper_zone, game_rng)
                    if state.player_shooting:
                        p1_tracker.update(result.shooter_input.zone)

                    state_before = copy.deepcopy(state)
                    state.record_result(result)

                    console.clear()
                    renderer.animate_round(
                        state_before=state_before,
                        result=result,
                        state_after=state,
                        hold_seconds=hold_seconds,
                    )

                winner = get_winner(state)
                store.record_match(state, p1_name, p2_name, winner, record_opponent=True)

                console.clear()
                renderer.render_post_match(
                    state,
                    p1_tracker.get_confidence_map(),
                    winner=winner,
                )
                if not prompt_rematch(console, read_key):
                    break
        except KeyboardInterrupt:
            console.print("\n[yellow]Match aborted. Thanks for playing![/]")
