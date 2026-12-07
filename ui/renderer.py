"""Rich-based ASCII renderer and frame-by-frame animation system."""

from __future__ import annotations

import asyncio
import math
import time
from typing import Awaitable, Callable

from rich.align import Align
from rich.box import ROUNDED
from rich.console import Console, Group, RenderableType
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from engine.models import MatchState, Outcome, RoundResult, ShotStyle, Zone
from ui.commentary import COMMENTARY_PACKS, get_commentary

# Canvas geometry (55 wide x 18 tall, perfectly symmetrical around x=27)
CANVAS_W = 55
CANVAS_H = 18
GOAL_LEFT = 7
GOAL_RIGHT = 47
CROSSBAR_Y = 2
GOAL_LINE_Y = 11
PENALTY_SPOT = (27, 15)

# Target coordinates for each of the 6 goal zones
ZONE_COORDS: dict[Zone, tuple[int, int]] = {
    Zone.TL: (14, 4),
    Zone.TC: (27, 4),
    Zone.TR: (40, 4),
    Zone.BL: (14, 8),
    Zone.BC: (27, 8),
    Zone.BR: (40, 8),
}

ZONE_NUMBERS: dict[Zone, str] = {
    Zone.TL: "1",
    Zone.TC: "2",
    Zone.TR: "3",
    Zone.BL: "4",
    Zone.BC: "5",
    Zone.BR: "6",
}

# Frame counts and total animation durations per shot style
ANIMATION_FRAMES = 10
STYLE_DURATIONS: dict[ShotStyle, float] = {
    ShotStyle.POWER: 0.60,
    ShotStyle.PLACEMENT: 0.90,
    ShotStyle.PANENKA: 1.40,
}

# Keeper ASCII sprites: (lines, anchor_dx, anchor_dy) relative to sprite origin
KEEPER_SPRITES: dict[str, list[str]] = {
    "IDLE": [
        "  (O)  ",
        r" \_|_/ ",
        "   |   ",
        r"  / \  ",
    ],
    "DIVE_TL": [
        r"\O___  ",
        r"  \__\ ",
        r"     \\",
    ],
    "DIVE_TC": [
        r"  \O/  ",
        "   |   ",
        r"  / \  ",
    ],
    "DIVE_TR": [
        "  ___O/",
        " /__/  ",
        "//     ",
    ],
    "DIVE_BL": [
        "=(O)===_",
        r"     / \ ",
    ],
    "DIVE_BC": [
        "  (O)  ",
        r" /| |\ ",
        r" /_ _\ ",
    ],
    "DIVE_BR": [
        "_===(O)=",
        r" / \     ",
    ],
}

# Final anchor (top-left x, y) for each keeper pose
KEEPER_ANCHORS: dict[str, tuple[int, int]] = {
    "IDLE": (24, 7),
    "DIVE_TL": (12, 4),
    "DIVE_TC": (24, 4),
    "DIVE_TR": (36, 4),
    "DIVE_BL": (11, 8),
    "DIVE_BC": (24, 8),
    "DIVE_BR": (36, 8),
}

COMMENTARY_LINES = COMMENTARY_PACKS["classic"]


class MatchRenderer:
    """Renders the penalty shootout pitch, HUD, animations, and post-match stats.

    Accepts any ``rich.console.Console`` instance so it works identically for local
    terminals, SSH multiplayer sessions, and off-screen test consoles.
    """

    def __init__(
        self,
        console: Console,
        player_name: str = "PLAYER",
        opponent_name: str = "AI",
        sleep_fn: Callable[[float], None] = time.sleep,
        vibe: str = "classic",
    ) -> None:
        self.console = console
        self.player_name = player_name
        self.opponent_name = opponent_name
        self._sleep = sleep_fn
        self.vibe = vibe

    # ------------------------------------------------------------------
    # HUD & Commentary Builders
    # ------------------------------------------------------------------

    def build_hud(self, state: MatchState) -> Panel:
        """Build the top scoreboard panel with round info and dot trackers."""
        if state.is_sudden_death:
            round_label = f"[bold red]⚡ SUDDEN DEATH — ROUND {state.round_number} ⚡[/]"
        else:
            round_label = f"[bold cyan]ROUND {min(state.round_number, state.regulation_rounds)} / {state.regulation_rounds}[/]"

        player_dots = self._format_dots(state, "player")
        ai_dots = self._format_dots(state, "ai")

        grid = Table.grid(expand=True)
        grid.add_column(justify="left", ratio=2)
        grid.add_column(justify="center", ratio=1)
        grid.add_column(justify="right", ratio=2)

        grid.add_row(
            f"[bold bright_white]{self.player_name}[/]  {player_dots}",
            f"[bold white]{state.player_score}  -  {state.ai_score}[/]",
            f"{ai_dots}  [bold bright_white]{self.opponent_name}[/]",
        )
        grid.add_row(
            f"[dim]{'SHOOTING' if state.player_shooting else 'KEEPING'}[/]",
            round_label,
            f"[dim]{'KEEPING' if state.player_shooting else 'SHOOTING'}[/]",
        )

        return Panel(
            grid,
            title="[bold white]TERMINAL PENALTY SHOOTOUT[/]",
            box=ROUNDED,
            border_style="bright_blue",
            padding=(0, 2),
        )

    def _format_dots(self, state: MatchState, side: str) -> str:
        """Render goal/miss/remaining dots for one team."""
        outcomes = [
            res.outcome
            for shooter, res in zip(state.shooter_history, state.history)
            if shooter == side
        ]
        reg = state.regulation_rounds
        reg_dots: list[str] = []
        for idx in range(reg):
            if idx < len(outcomes):
                if outcomes[idx] is Outcome.GOAL:
                    reg_dots.append("[green]●[/]")
                else:
                    reg_dots.append("[red]✖[/]")
            else:
                reg_dots.append("[dim]○[/]")

        result = " ".join(reg_dots)
        if len(outcomes) > reg:
            sd_dots = [
                "[green]●[/]" if o is Outcome.GOAL else "[red]✖[/]"
                for o in outcomes[reg:]
            ]
            result += " [dim]|[/] " + " ".join(sd_dots)
        return result

    def build_commentary(
        self,
        commentary_tag: str | None = None,
        fallback_message: str = "Step up to the spot... pick your zone and shot style.",
        bandit_read_streak: int = 0,
    ) -> Panel:
        """Build the bottom commentary panel reacting to a commentary_tag."""
        if commentary_tag is None:
            text = Text(fallback_message, style="italic bright_white")
            border = "dim white"
        else:
            msg, style = get_commentary(
                commentary_tag,
                vibe=self.vibe,
                bandit_read_streak=bandit_read_streak,
            )
            text = Text(msg, style=style)
            if bandit_read_streak >= 3 and "saved" in commentary_tag:
                border = "magenta"
            elif "goal" in commentary_tag:
                border = "magenta" if "cheeky" in commentary_tag else "green"
            elif "post" in commentary_tag:
                border = "yellow"
            else:
                border = "red"

        return Panel(
            Align.center(text),
            title="[bold white]COMMENTARY[/]",
            box=ROUNDED,
            border_style=border,
            padding=(0, 2),
        )

    # ------------------------------------------------------------------
    # Goal & Pitch Canvas Rendering
    # ------------------------------------------------------------------

    def _create_base_canvas(self, show_zones: bool) -> tuple[list[list[str]], list[list[str]]]:
        """Create character and style grids for the pitch, goal frame, and net."""
        chars = [[" " for _ in range(CANVAS_W)] for _ in range(CANVAS_H)]
        styles = [["" for _ in range(CANVAS_W)] for _ in range(CANVAS_H)]

        # Grass field below goal line
        for y in range(GOAL_LINE_Y + 1, CANVAS_H):
            for x in range(CANVAS_W):
                chars[y][x] = "." if (x + y) % 4 == 0 else " "
                styles[y][x] = "dim green"

        # Goal line across the pitch
        for x in range(CANVAS_W):
            chars[GOAL_LINE_Y][x] = "─"
            styles[GOAL_LINE_Y][x] = "green"

        # Penalty box touchlines (subtle perspective)
        for y in range(GOAL_LINE_Y + 1, CANVAS_H - 1):
            left_box = max(1, GOAL_LEFT - 4)
            right_box = min(CANVAS_W - 2, GOAL_RIGHT + 4)
            chars[y][left_box] = "│"
            styles[y][left_box] = "dim green"
            chars[y][right_box] = "│"
            styles[y][right_box] = "dim green"

        # Penalty spot
        px, py = PENALTY_SPOT
        chars[py][px] = "•"
        styles[py][px] = "bold white"

        # Goal net interior
        for y in range(CROSSBAR_Y + 1, GOAL_LINE_Y):
            for x in range(GOAL_LEFT + 1, GOAL_RIGHT):
                if show_zones:
                    if x in (20, 34):
                        chars[y][x] = "┆"
                        styles[y][x] = "dim cyan"
                    elif y == 6:
                        chars[y][x] = "┄"
                        styles[y][x] = "dim cyan"
                    else:
                        chars[y][x] = "·" if (x + y) % 2 == 0 else " "
                        styles[y][x] = "dim white"
                else:
                    chars[y][x] = "+" if (x % 2 == 0 and y % 2 == 1) else "·"
                    styles[y][x] = "dim white"

        # Crossbar and goalposts
        chars[CROSSBAR_Y][GOAL_LEFT] = "╔"
        chars[CROSSBAR_Y][GOAL_RIGHT] = "╗"
        styles[CROSSBAR_Y][GOAL_LEFT] = "bold white"
        styles[CROSSBAR_Y][GOAL_RIGHT] = "bold white"
        for x in range(GOAL_LEFT + 1, GOAL_RIGHT):
            chars[CROSSBAR_Y][x] = "═"
            styles[CROSSBAR_Y][x] = "bold white"

        for y in range(CROSSBAR_Y + 1, GOAL_LINE_Y):
            chars[y][GOAL_LEFT] = "║"
            chars[y][GOAL_RIGHT] = "║"
            styles[y][GOAL_LEFT] = "bold white"
            styles[y][GOAL_RIGHT] = "bold white"

        chars[GOAL_LINE_Y][GOAL_LEFT] = "╩"
        chars[GOAL_LINE_Y][GOAL_RIGHT] = "╩"
        styles[GOAL_LINE_Y][GOAL_LEFT] = "bold white"
        styles[GOAL_LINE_Y][GOAL_RIGHT] = "bold white"

        # Zone labels 1-6 when prompting
        if show_zones:
            for zone, (zx, zy) in ZONE_COORDS.items():
                label = f"[{ZONE_NUMBERS[zone]}] {zone.value}"
                start_x = zx - len(label) // 2
                for i, ch in enumerate(label):
                    cx = start_x + i
                    if 0 <= cx < CANVAS_W:
                        chars[zy][cx] = ch
                        styles[zy][cx] = "bold bright_cyan"

        return chars, styles

    def _blit_sprite(
        self,
        chars: list[list[str]],
        styles: list[list[str]],
        sprite: list[str],
        origin_x: int,
        origin_y: int,
        style: str,
    ) -> None:
        """Overlay a multi-line ASCII sprite onto the canvas (ignoring spaces)."""
        for dy, line in enumerate(sprite):
            y = origin_y + dy
            if not (0 <= y < CANVAS_H):
                continue
            for dx, ch in enumerate(line):
                if ch == " ":
                    continue
                x = origin_x + dx
                if 0 <= x < CANVAS_W:
                    chars[y][x] = ch
                    styles[y][x] = style

    def _canvas_to_text(
        self,
        chars: list[list[str]],
        styles: list[list[str]],
    ) -> Text:
        """Convert character + style grids into a Rich Text renderable."""
        text = Text()
        for y in range(CANVAS_H):
            for x in range(CANVAS_W):
                st = styles[y][x]
                text.append(chars[y][x], style=st if st else None)
            if y < CANVAS_H - 1:
                text.append("\n")
        return text

    def build_pitch_frame(
        self,
        *,
        show_zones: bool = False,
        keeper_pose: str = "IDLE",
        keeper_pos: tuple[int, int] | None = None,
        ball_pos: tuple[int, int] | None = PENALTY_SPOT,
        ball_char: str = "O",
        ball_style: str = "bold bright_white",
        trail: list[tuple[int, int]] | None = None,
    ) -> Panel:
        """Render a single pitch frame as a Rich Panel."""
        chars, styles = self._create_base_canvas(show_zones=show_zones)

        # Draw motion trail behind the ball
        if trail:
            for tx, ty in trail:
                if 0 <= tx < CANVAS_W and 0 <= ty < CANVAS_H:
                    chars[ty][tx] = "·"
                    styles[ty][tx] = "bright_yellow"

        # Draw keeper sprite (only in animation or non-overlapping idle)
        sprite = KEEPER_SPRITES.get(keeper_pose, KEEPER_SPRITES["IDLE"])
        kx, ky = keeper_pos if keeper_pos is not None else KEEPER_ANCHORS[keeper_pose]
        if not show_zones:
            self._blit_sprite(chars, styles, sprite, kx, ky, style="bold yellow")

        # Draw ball on top
        if ball_pos is not None:
            bx, by = ball_pos
            if 0 <= bx < CANVAS_W and 0 <= by < CANVAS_H:
                chars[by][bx] = ball_char
                styles[by][bx] = ball_style

        return Panel(
            Align.center(self._canvas_to_text(chars, styles)),
            box=ROUNDED,
            border_style="green",
            padding=(0, 1),
        )

    # ------------------------------------------------------------------
    # Trajectory & Animation
    # ------------------------------------------------------------------

    def _compute_ball_trajectory(
        self,
        result: RoundResult,
    ) -> list[tuple[tuple[int, int], str, str]]:
        """Generate 10-frame ball positions, characters, and styles."""
        sx, sy = PENALTY_SPOT
        target_zone = result.shooter_input.zone
        tx, ty = ZONE_COORDS[target_zone]
        style = result.shooter_input.style
        outcome = result.outcome

        if style is ShotStyle.PANENKA:
            arc_lift = 4.5
        elif style is ShotStyle.PLACEMENT:
            arc_lift = 2.0
        else:
            arc_lift = 0.6

        # Adjust target endpoint for off-target outcomes
        if outcome is Outcome.MISS_OVER:
            end_x, end_y = tx, 0
        elif outcome is Outcome.POST:
            if target_zone.side == "L":
                end_x, end_y = GOAL_LEFT, ty
            elif target_zone.side == "R":
                end_x, end_y = GOAL_RIGHT, ty
            else:
                end_x, end_y = tx, CROSSBAR_Y
        else:
            end_x, end_y = tx, ty

        frames: list[tuple[tuple[int, int], str, str]] = []
        impact_frame = 7 if outcome in (Outcome.SAVED, Outcome.POST) else 8

        for i in range(ANIMATION_FRAMES):
            if i <= impact_frame:
                t = i / impact_frame
                x = round(sx + (end_x - sx) * t)
                y = round(sy + (end_y - sy) * t - arc_lift * math.sin(math.pi * t))
                x = max(0, min(CANVAS_W - 1, x))
                y = max(0, min(CANVAS_H - 1, y))

                if i == impact_frame and outcome in (Outcome.GOAL, Outcome.SAVED, Outcome.POST):
                    ch = "*"
                    b_style = (
                        "bold bright_green"
                        if outcome is Outcome.GOAL
                        else "bold bright_yellow"
                        if outcome is Outcome.POST
                        else "bold bright_red"
                    )
                else:
                    ch = "O" if t < 0.35 else "o"
                    b_style = "bold bright_white"
                frames.append(((x, y), ch, b_style))
            else:
                # Post-impact frames (deflection / rebound / settling in net)
                step = i - impact_frame
                if outcome is Outcome.SAVED:
                    dx = -3 * step if target_zone.side == "L" else (3 * step if target_zone.side == "R" else 0)
                    bx = max(1, min(CANVAS_W - 2, end_x + dx))
                    by = min(CANVAS_H - 2, end_y + 2 * step)
                    frames.append(((bx, by), "o", "bold red"))
                elif outcome is Outcome.POST:
                    dx = 2 * step if target_zone.side == "L" else (-2 * step if target_zone.side == "R" else 0)
                    bx = max(1, min(CANVAS_W - 2, end_x + dx))
                    by = min(CANVAS_H - 2, end_y + 2 * step)
                    frames.append(((bx, by), "o", "bold yellow"))
                elif outcome is Outcome.MISS_OVER:
                    frames.append(((end_x, 0), "·", "dim white"))
                else:
                    # GOAL: settles slightly lower in the net
                    by = min(GOAL_LINE_Y - 1, end_y + 1)
                    frames.append(((end_x, by), "o", "bold bright_green"))

        return frames

    def _compute_keeper_frames(
        self,
        keeper_zone: Zone,
    ) -> list[tuple[str, tuple[int, int]]]:
        """Generate 10-frame keeper pose and (x, y) anchor positions."""
        dive_pose = f"DIVE_{keeper_zone.value}"
        idle_x, idle_y = KEEPER_ANCHORS["IDLE"]
        dive_x, dive_y = KEEPER_ANCHORS[dive_pose]

        frames: list[tuple[str, tuple[int, int]]] = []
        for i in range(ANIMATION_FRAMES):
            if i <= 1:
                frames.append(("IDLE", (idle_x, idle_y)))
            elif i <= 4:
                t = (i - 1) / 4.0
                kx = round(idle_x + (dive_x - idle_x) * t)
                ky = round(idle_y + (dive_y - idle_y) * t)
                pose = "IDLE" if i == 2 else dive_pose
                frames.append((pose, (kx, ky)))
            else:
                frames.append((dive_pose, (dive_x, dive_y)))
        return frames

    def build_screen(
        self,
        state: MatchState,
        pitch_panel: Panel,
        commentary_tag: str | None = None,
        fallback_message: str = "Step up to the spot... pick your zone and shot style.",
        bandit_read_streak: int = 0,
    ) -> RenderableType:
        """Compose HUD + Pitch + Commentary into a single renderable Group."""
        return Group(
            self.build_hud(state),
            pitch_panel,
            self.build_commentary(
                commentary_tag,
                fallback_message=fallback_message,
                bandit_read_streak=bandit_read_streak,
            ),
        )

    def render_prompt_screen(
        self,
        state: MatchState,
        prompt_message: str = "Choose target zone (1-6) and shot style [Placement / Power / Panenka].",
    ) -> None:
        """Render the static prompt view with numbered goal zones (1-6)."""
        pitch = self.build_pitch_frame(show_zones=True, ball_pos=PENALTY_SPOT)
        self.console.print(
            self.build_screen(state, pitch, commentary_tag=None, fallback_message=prompt_message)
        )

    def animate_round(
        self,
        state_before: MatchState,
        result: RoundResult,
        state_after: MatchState | None = None,
        hold_seconds: float = 0.8,
        bandit_read_streak: int = 0,
    ) -> None:
        """Play a 10-frame animation for a resolved round on ``self.console``."""
        ball_frames = self._compute_ball_trajectory(result)
        keeper_frames = self._compute_keeper_frames(result.keeper_zone)

        total_duration = STYLE_DURATIONS.get(result.shooter_input.style, 0.90)
        frame_delay = total_duration / ANIMATION_FRAMES

        style_name = result.shooter_input.style.value
        shooter_label = (
            self.player_name if state_before.player_shooting else self.opponent_name
        )
        flight_msg = f"{shooter_label} strikes a {style_name} shot..."

        final_state = state_after if state_after is not None else state_before
        trail: list[tuple[int, int]] = []

        with Live(
            console=self.console,
            refresh_per_second=30,
            transient=False,
        ) as live:
            for i in range(ANIMATION_FRAMES):
                (bx, by), b_char, b_style = ball_frames[i]
                k_pose, k_pos = keeper_frames[i]

                show_outcome = i >= ANIMATION_FRAMES - 2
                active_state = final_state if show_outcome else state_before
                active_tag = result.commentary_tag if show_outcome else None

                pitch = self.build_pitch_frame(
                    show_zones=False,
                    keeper_pose=k_pose,
                    keeper_pos=k_pos,
                    ball_pos=(bx, by),
                    ball_char=b_char,
                    ball_style=b_style,
                    trail=trail[-2:] if i > 0 and not show_outcome else None,
                )
                live.update(
                    self.build_screen(
                        active_state,
                        pitch,
                        commentary_tag=active_tag,
                        fallback_message=flight_msg,
                        bandit_read_streak=bandit_read_streak if show_outcome else 0,
                    ),
                    refresh=True,
                )
                trail.append((bx, by))
                self._sleep(frame_delay)

            if hold_seconds > 0:
                self._sleep(hold_seconds)

    async def animate_round_async(
        self,
        state_before: MatchState,
        result: RoundResult,
        state_after: MatchState | None = None,
        hold_seconds: float = 0.8,
        async_sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
        bandit_read_streak: int = 0,
    ) -> None:
        """Stream a 10-frame animation asynchronously without blocking the event loop."""
        ball_frames = self._compute_ball_trajectory(result)
        keeper_frames = self._compute_keeper_frames(result.keeper_zone)

        total_duration = STYLE_DURATIONS.get(result.shooter_input.style, 0.90)
        frame_delay = total_duration / ANIMATION_FRAMES

        style_name = result.shooter_input.style.value
        shooter_label = (
            self.player_name if state_before.player_shooting else self.opponent_name
        )
        flight_msg = f"{shooter_label} strikes a {style_name} shot..."

        final_state = state_after if state_after is not None else state_before
        trail: list[tuple[int, int]] = []

        self.console.clear()
        for i in range(ANIMATION_FRAMES):
            (bx, by), b_char, b_style = ball_frames[i]
            k_pose, k_pos = keeper_frames[i]

            show_outcome = i >= ANIMATION_FRAMES - 2
            active_state = final_state if show_outcome else state_before
            active_tag = result.commentary_tag if show_outcome else None

            pitch = self.build_pitch_frame(
                show_zones=False,
                keeper_pose=k_pose,
                keeper_pos=k_pos,
                ball_pos=(bx, by),
                ball_char=b_char,
                ball_style=b_style,
                trail=trail[-2:] if i > 0 and not show_outcome else None,
            )
            # Reposition cursor to top-left to overwrite cleanly without flicker
            self.console.file.write("\x1b[H")
            self.console.print(
                self.build_screen(
                    active_state,
                    pitch,
                    commentary_tag=active_tag,
                    fallback_message=flight_msg,
                    bandit_read_streak=bandit_read_streak if show_outcome else 0,
                )
            )
            trail.append((bx, by))
            await async_sleep_fn(frame_delay)

        if hold_seconds > 0:
            await async_sleep_fn(hold_seconds)

    # ------------------------------------------------------------------
    # Post-Match Screen & Side-by-Side 3x2 Heatmaps
    # ------------------------------------------------------------------

    def build_post_match(
        self,
        state: MatchState,
        confidence_map: dict[Zone, float],
        winner: str | None = None,
    ) -> RenderableType:
        """Build the post-match summary with side-by-side 3x2 shooting & keeper heatmaps."""
        if winner is None:
            if state.player_score > state.ai_score:
                winner = "player"
            elif state.ai_score > state.player_score:
                winner = "ai"

        if winner == "player":
            banner_text = f"🏆 {self.player_name} WINS {state.player_score} - {state.ai_score}! 🏆"
            banner_style = "bold green"
        elif winner == "ai":
            banner_text = f"💀 {self.opponent_name} WINS {state.ai_score} - {state.player_score}! 💀"
            banner_style = "bold red"
        else:
            banner_text = f"FINAL SCORE: {self.player_name} {state.player_score} - {state.ai_score} {self.opponent_name}"
            banner_style = "bold yellow"

        banner = Panel(
            Align.center(Text(banner_text, style=banner_style)),
            title="[bold white]FULL TIME[/]",
            box=ROUNDED,
            border_style="bright_blue",
            padding=(0, 2),
        )

        # Compute player shooting distribution from history
        shot_counts: dict[Zone, int] = {z: 0 for z in Zone}
        for shooter, res in zip(state.shooter_history, state.history):
            if shooter == "player":
                shot_counts[res.shooter_input.zone] += 1
        total_player_shots = sum(shot_counts.values())
        player_pcts: dict[Zone, float] = {
            z: (shot_counts[z] / total_player_shots if total_player_shots > 0 else 0.0)
            for z in Zone
        }

        left_map = self._build_heatmap_panel(
            title=f"{self.player_name} SHOT HEATMAP",
            pct_map=player_pcts,
            counts=shot_counts,
            border_style="cyan",
        )
        right_map = self._build_heatmap_panel(
            title="BANDIT KEEPER FINAL READS",
            pct_map=confidence_map,
            counts=None,
            border_style="magenta",
        )

        side_by_side = Table.grid(expand=True, padding=(0, 2))
        side_by_side.add_column(ratio=1)
        side_by_side.add_column(ratio=1)
        side_by_side.add_row(left_map, right_map)

        return Group(banner, side_by_side)

    def _build_heatmap_panel(
        self,
        title: str,
        pct_map: dict[Zone, float],
        counts: dict[Zone, int] | None,
        border_style: str,
    ) -> Panel:
        """Render a 3x2 ASCII goal grid heatmap."""
        rows = [
            (Zone.TL, Zone.TC, Zone.TR),
            (Zone.BL, Zone.BC, Zone.BR),
        ]
        max_pct = max(pct_map.values()) if pct_map else 0.0

        table = Table(
            show_header=False,
            show_lines=True,
            box=ROUNDED,
            border_style="white",
            expand=True,
        )
        for _ in range(3):
            table.add_column(justify="center", ratio=1)

        for row_zones in rows:
            cells: list[str] = []
            for z in row_zones:
                pct = pct_map.get(z, 0.0)
                pct_str = f"{pct * 100:4.1f}%"
                if max_pct > 0 and math.isclose(pct, max_pct, rel_tol=1e-6):
                    color = "bold bright_red" if counts is None else "bold bright_green"
                elif pct >= 0.20:
                    color = "bold yellow"
                elif pct > 0.0:
                    color = "white"
                else:
                    color = "dim white"

                if counts is not None:
                    cell = f"[dim]{z.value}[/]\n[{color}]{pct_str}[/]\n[dim]({counts[z]})[/]"
                else:
                    cell = f"[dim]{z.value}[/]\n[{color}]{pct_str}[/]"
                cells.append(cell)
            table.add_row(*cells)

        return Panel(
            table,
            title=f"[bold white]{title}[/]",
            box=ROUNDED,
            border_style=border_style,
            padding=(0, 1),
        )

    def render_post_match(
        self,
        state: MatchState,
        confidence_map: dict[Zone, float],
        winner: str | None = None,
    ) -> None:
        """Print the post-match summary screen to ``self.console``."""
        self.console.print(self.build_post_match(state, confidence_map, winner=winner))
