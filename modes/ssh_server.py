"""AsyncSSH multiplayer server, lobby, matchmaking, and synchronized PvP shootout."""

from __future__ import annotations

import asyncio
import copy
import os
import random
import string
from pathlib import Path
from typing import Any, Awaitable, Callable

import asyncssh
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
    PlayerStats,
    ShotInput,
    ShotStyle,
    StatsStore,
    Zone,
    get_winner,
    is_match_over,
    resolve_round,
)
from modes.local import STYLE_KEYMAP, ZONE_KEYMAP, build_keypad_legend
from ui.renderer import MatchRenderer

DEFAULT_HOST_KEY_PATH = Path(".ssh_host_key")
DEFAULT_TURN_TIMEOUT = 15.0
_ROOM_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


class PlayerDisconnectedError(Exception):
    """Raised when an SSH client disconnects or sends Ctrl+C."""


class _SSHConsoleWriter:
    """File-like adapter converting newlines to CRLF for raw SSH PTYs."""

    def __init__(self, stream: Any) -> None:
        self._stream = stream

    def write(self, data: str) -> int:
        if not data:
            return 0
        normalized = data.replace("\r\n", "\n").replace("\n", "\r\n")
        try:
            self._stream.write(normalized)
        except Exception as exc:
            raise PlayerDisconnectedError("SSH stream closed") from exc
        return len(data)

    def flush(self) -> None:
        pass

    def isatty(self) -> bool:
        return True


class PlayerSession:
    """Wraps a single SSH client connection with a dedicated Rich Console and raw input."""

    def __init__(
        self,
        process: asyncssh.SSHServerProcess[str],
        username: str | None = None,
    ) -> None:
        self.process = process
        raw_name = username or process.get_extra_info("username") or "PLAYER"
        cleaned = "".join(ch for ch in str(raw_name) if ch.isprintable()).strip()
        self.username = (cleaned or "PLAYER")[:16].upper()
        self.connected = True

        width, height = 80, 24
        try:
            term_size = process.get_terminal_size()
            if term_size and term_size[0] > 0 and term_size[1] > 0:
                width, height = term_size[0], term_size[1]
        except Exception:
            pass

        self._writer = _SSHConsoleWriter(process.stdout)
        self.console = Console(
            file=self._writer,  # type: ignore[arg-type]
            force_terminal=True,
            width=width,
            height=height,
            color_system="truecolor",
            highlight=False,
        )

    async def read_key(self) -> str:
        """Read a single raw keystroke asynchronously from the SSH stdin."""
        try:
            ch = await self.process.stdin.read(1)
        except Exception as exc:
            self.connected = False
            raise PlayerDisconnectedError("Read failed") from exc

        if not ch or ch == "\x03":
            self.connected = False
            raise PlayerDisconnectedError("Client disconnected")

        return ch.lower() if len(ch) == 1 else ch

    async def read_room_code(self, length: int = 4) -> str | None:
        """Read an uppercase room code char-by-char; returns None if cancelled with Esc."""
        chars: list[str] = []
        while True:
            key = await self.read_key()
            if key == "\x1b":
                return None
            if key in ("\r", "\n"):
                if len(chars) == length:
                    return "".join(chars)
                continue
            if key in ("\x7f", "\x08"):
                if chars:
                    chars.pop()
                    self._writer.write("\b \b")
                continue
            if len(key) == 1 and key.isalnum() and len(chars) < length:
                upper = key.upper()
                chars.append(upper)
                self._writer.write(upper)
                if len(chars) == length:
                    return "".join(chars)

    def close(self) -> None:
        """Close the underlying SSH session cleanly."""
        self.connected = False
        try:
            self.process.exit(0)
        except Exception:
            pass


def ensure_host_key(key_path: Path = DEFAULT_HOST_KEY_PATH) -> Path:
    """Auto-generate an Ed25519 SSH host key if it does not already exist."""
    if not key_path.exists():
        key = asyncssh.generate_private_key("ssh-ed25519")
        key.write_private_key(str(key_path))
        try:
            os.chmod(key_path, 0o600)
        except OSError:
            pass
    return key_path


def generate_room_code(
    existing: set[str] | dict[str, Any],
    rng: random.Random | None = None,
    length: int = 4,
) -> str:
    """Generate a unique 4-character room code (e.g., K7P2)."""
    gen = rng or random.Random()
    for _ in range(1000):
        code = "".join(gen.choice(_ROOM_CODE_ALPHABET) for _ in range(length))
        if code not in existing:
            return code
    raise RuntimeError("Unable to allocate a unique room code")


class Matchmaker:
    """Coordinates Quick Match queue and Private Room codes across SSH sessions."""

    def __init__(
        self,
        *,
        turn_timeout: float = DEFAULT_TURN_TIMEOUT,
        hold_seconds: float = 0.8,
        post_match_timeout: float = 15.0,
        vibe: str = "classic",
        stats_store: StatsStore | None = None,
        async_sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
        rng: random.Random | None = None,
    ) -> None:
        self.turn_timeout = turn_timeout
        self.hold_seconds = hold_seconds
        self.post_match_timeout = post_match_timeout
        self.vibe = vibe
        self.stats_store = stats_store if stats_store is not None else StatsStore()
        self.async_sleep_fn = async_sleep_fn
        self.rng = rng or random.Random()

        self._quick_queue: list[tuple[PlayerSession, asyncio.Future[asyncio.Task[None]]]] = []
        self._rooms: dict[str, tuple[PlayerSession, asyncio.Future[asyncio.Task[None]]]] = {}

    def _spawn_match(self, p1: PlayerSession, p2: PlayerSession) -> asyncio.Task[None]:
        return asyncio.create_task(
            run_pvp_match(
                p1,
                p2,
                turn_timeout=self.turn_timeout,
                hold_seconds=self.hold_seconds,
                post_match_timeout=self.post_match_timeout,
                vibe=self.vibe,
                stats_store=self.stats_store,
                async_sleep_fn=self.async_sleep_fn,
                rng=self.rng,
            )
        )

    async def quick_match(self, session: PlayerSession) -> asyncio.Task[None] | None:
        """Pair with a waiting player or enqueue until matched/cancelled."""
        # Purge disconnected or already-matched entries
        while self._quick_queue:
            waiting_session, waiting_future = self._quick_queue.pop(0)
            if waiting_session.connected and not waiting_future.done():
                match_task = self._spawn_match(waiting_session, session)
                waiting_future.set_result(match_task)
                return match_task

        loop = asyncio.get_running_loop()
        match_future: asyncio.Future[asyncio.Task[None]] = loop.create_future()
        entry = (session, match_future)
        self._quick_queue.append(entry)

        session.console.clear()
        session.console.print(
            Panel(
                Align.center(
                    Text.from_markup(
                        "[bold cyan]Searching for an opponent...[/]\n\n"
                        "[dim]Press [bold white][Q][/bold white] to cancel and return to lobby.[/]"
                    )
                ),
                title="[bold white]QUICK MATCH[/]",
                box=ROUNDED,
                border_style="cyan",
                padding=(1, 4),
            )
        )

        return await self._wait_for_match_or_cancel(
            session,
            match_future,
            cleanup=lambda: self._quick_queue.remove(entry) if entry in self._quick_queue else None,
        )

    async def create_private_room(self, session: PlayerSession) -> asyncio.Task[None] | None:
        """Create a private 4-char room code and wait for a friend to join."""
        code = generate_room_code(self._rooms, rng=self.rng)
        loop = asyncio.get_running_loop()
        match_future: asyncio.Future[asyncio.Task[None]] = loop.create_future()
        self._rooms[code] = (session, match_future)

        session.console.clear()
        session.console.print(
            Panel(
                Align.center(
                    Text.from_markup(
                        f"[bold white]Room Code:[/]  [bold bright_green]{code}[/]\n\n"
                        "[cyan]Share this code with your opponent![/]\n"
                        "[dim]Waiting for opponent... Press [bold white][Q][/bold white] to cancel.[/]"
                    )
                ),
                title="[bold white]PRIVATE ROOM[/]",
                box=ROUNDED,
                border_style="green",
                padding=(1, 4),
            )
        )

        return await self._wait_for_match_or_cancel(
            session,
            match_future,
            cleanup=lambda: self._rooms.pop(code, None),
        )

    def join_private_room(
        self,
        session: PlayerSession,
        code: str,
    ) -> asyncio.Task[None] | None:
        """Join an existing private room by 4-char code."""
        normalized = code.strip().upper()
        entry = self._rooms.pop(normalized, None)
        if entry is None:
            return None
        host_session, host_future = entry
        if not host_session.connected or host_future.done():
            return None

        match_task = self._spawn_match(host_session, session)
        host_future.set_result(match_task)
        return match_task

    async def _wait_for_match_or_cancel(
        self,
        session: PlayerSession,
        match_future: asyncio.Future[asyncio.Task[None]],
        cleanup: Callable[[], Any],
    ) -> asyncio.Task[None] | None:
        """Wait until matched or until the player presses 'q' or disconnects."""

        async def _watch_cancel() -> None:
            while True:
                key = await session.read_key()
                if key == "q":
                    return

        cancel_task = asyncio.create_task(_watch_cancel())
        try:
            done, _ = await asyncio.wait(
                {match_future, cancel_task},
                return_when=asyncio.FIRST_COMPLETED,
            )
            if match_future in done:
                cancel_task.cancel()
                try:
                    await cancel_task
                except (asyncio.CancelledError, PlayerDisconnectedError):
                    pass
                return match_future.result()

            # Cancelled or disconnected
            cleanup()
            if not match_future.done():
                match_future.cancel()
            # Propagate disconnect if cancel_task failed with PlayerDisconnectedError
            cancel_task.result()
            return None
        finally:
            if not cancel_task.done():
                cancel_task.cancel()


async def _prompt_zone_async(session: PlayerSession) -> Zone:
    while True:
        key = await session.read_key()
        if key in ZONE_KEYMAP:
            return ZONE_KEYMAP[key]


async def _prompt_style_async(session: PlayerSession) -> ShotStyle:
    while True:
        key = await session.read_key()
        if key in STYLE_KEYMAP:
            return STYLE_KEYMAP[key]


async def _get_shooter_turn(
    session: PlayerSession,
    timeout: float,
    rng: random.Random,
) -> ShotInput:
    """Read shooter's zone + style within timeout; auto-pick on timeout."""

    async def _read() -> ShotInput:
        zone = await _prompt_zone_async(session)
        session.console.print("[dim]Zone locked. Pick shot style [1/2/3]...[/]")
        style = await _prompt_style_async(session)
        return ShotInput(zone=zone, style=style)

    try:
        shot = await asyncio.wait_for(_read(), timeout=timeout)
        session.console.print("[bold green]✓ Shot locked in![/] Waiting for opponent...")
        return shot
    except asyncio.TimeoutError:
        zone = rng.choice(list(Zone))
        session.console.print(
            f"[yellow]⏱ Time's up! Auto-picked {zone.value} Placement. Waiting for opponent...[/]"
        )
        return ShotInput(zone=zone, style=ShotStyle.PLACEMENT)


async def _get_keeper_turn(
    session: PlayerSession,
    timeout: float,
    rng: random.Random,
) -> Zone:
    """Read keeper's dive zone within timeout; auto-pick on timeout."""
    try:
        zone = await asyncio.wait_for(_prompt_zone_async(session), timeout=timeout)
        session.console.print("[bold green]✓ Dive locked in![/] Waiting for opponent...")
        return zone
    except asyncio.TimeoutError:
        zone = rng.choice(list(Zone))
        session.console.print(
            f"[yellow]⏱ Time's up! Auto-picked {zone.value} dive. Waiting for opponent...[/]"
        )
        return zone


async def _handle_forfeit(
    winner_session: PlayerSession,
    disconnected_name: str,
    async_sleep_fn: Callable[[float], Awaitable[None]],
) -> None:
    """Notify the remaining player of a forfeit win and return them to the lobby."""
    if not winner_session.connected:
        return
    try:
        winner_session.console.clear()
        winner_session.console.print(
            Panel(
                Align.center(
                    Text.from_markup(
                        f"[bold yellow]{disconnected_name} disconnected![/]\n\n"
                        f"[bold green]🏆 {winner_session.username} WINS BY FORFEIT! 🏆[/]\n\n"
                        "[dim]Returning to lobby...[/]"
                    )
                ),
                title="[bold white]FORFEIT VICTORY[/]",
                box=ROUNDED,
                border_style="green",
                padding=(1, 4),
            )
        )
        await async_sleep_fn(1.5)
    except PlayerDisconnectedError:
        pass


async def run_pvp_match(
    p1: PlayerSession,
    p2: PlayerSession,
    *,
    turn_timeout: float = DEFAULT_TURN_TIMEOUT,
    hold_seconds: float = 0.8,
    post_match_timeout: float = 15.0,
    vibe: str = "classic",
    stats_store: StatsStore | None = None,
    async_sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
    rng: random.Random | None = None,
) -> None:
    """Run a synchronized 2-player shootout over two SSH sessions."""
    game_rng = rng or random.Random()
    store = stats_store if stats_store is not None else StatsStore()
    state = MatchState()
    p1_tracker = BanditKeeper(rng=game_rng)

    r1 = MatchRenderer(p1.console, player_name=p1.username, opponent_name=p2.username, vibe=vibe)
    r2 = MatchRenderer(p2.console, player_name=p1.username, opponent_name=p2.username, vibe=vibe)

    while not is_match_over(state):
        if state.player_shooting:
            shooter_sess, keeper_sess = p1, p2
            shooter_rend, keeper_rend = r1, r2
        else:
            shooter_sess, keeper_sess = p2, p1
            shooter_rend, keeper_rend = r2, r1

        # Send role prompts to both players simultaneously
        try:
            shooter_sess.console.clear()
            shooter_rend.render_prompt_screen(
                state,
                prompt_message=(
                    f"{shooter_sess.username} — YOUR TURN TO SHOOT! "
                    f"Pick Zone [Q/W/E/A/S/D] & Style [1/2/3] ({int(turn_timeout)}s)"
                ),
            )
            shooter_sess.console.print(build_keypad_legend(include_styles=True))
        except PlayerDisconnectedError:
            await _handle_forfeit(keeper_sess, shooter_sess.username, async_sleep_fn)
            return

        try:
            keeper_sess.console.clear()
            keeper_rend.render_prompt_screen(
                state,
                prompt_message=(
                    f"{keeper_sess.username} — YOUR TURN TO KEEP! "
                    f"Pick Dive Zone [Q/W/E/A/S/D] ({int(turn_timeout)}s)"
                ),
            )
            keeper_sess.console.print(build_keypad_legend(include_styles=False))
        except PlayerDisconnectedError:
            await _handle_forfeit(shooter_sess, keeper_sess.username, async_sleep_fn)
            return

        # Gather both inputs concurrently with 15s turn timer
        shot_res, keeper_res = await asyncio.gather(
            _get_shooter_turn(shooter_sess, turn_timeout, game_rng),
            _get_keeper_turn(keeper_sess, turn_timeout, game_rng),
            return_exceptions=True,
        )

        shooter_dc = isinstance(shot_res, BaseException)
        keeper_dc = isinstance(keeper_res, BaseException)

        if shooter_dc and keeper_dc:
            return
        if shooter_dc:
            await _handle_forfeit(keeper_sess, shooter_sess.username, async_sleep_fn)
            return
        if keeper_dc:
            await _handle_forfeit(shooter_sess, keeper_sess.username, async_sleep_fn)
            return

        assert isinstance(shot_res, ShotInput)
        assert isinstance(keeper_res, Zone)

        result = resolve_round(shot_res, keeper_res, game_rng)
        if state.player_shooting:
            p1_tracker.update(result.shooter_input.zone)

        state_before = copy.deepcopy(state)
        state.record_result(result)

        # Stream the exact same animation simultaneously to both consoles
        anim_p1, anim_p2 = await asyncio.gather(
            r1.animate_round_async(
                state_before,
                result,
                state_after=state,
                hold_seconds=hold_seconds,
                async_sleep_fn=async_sleep_fn,
            ),
            r2.animate_round_async(
                state_before,
                result,
                state_after=state,
                hold_seconds=hold_seconds,
                async_sleep_fn=async_sleep_fn,
            ),
            return_exceptions=True,
        )
        p1_dc = isinstance(anim_p1, BaseException)
        p2_dc = isinstance(anim_p2, BaseException)
        if p1_dc and not p2_dc:
            await _handle_forfeit(p2, p1.username, async_sleep_fn)
            return
        if p2_dc and not p1_dc:
            await _handle_forfeit(p1, p2.username, async_sleep_fn)
            return
        if p1_dc and p2_dc:
            return

    # Post-match summary on both consoles
    winner = get_winner(state)
    store.record_match(state, p1.username, p2.username, winner, record_opponent=True)
    conf_map = p1_tracker.get_confidence_map()

    async def _show_post_match(sess: PlayerSession, rend: MatchRenderer) -> None:
        try:
            sess.console.clear()
            rend.render_post_match(state, conf_map, winner=winner)
            sess.console.print(
                Align.center(Text("Press any key to return to lobby...", style="dim white"))
            )
            await asyncio.wait_for(sess.read_key(), timeout=post_match_timeout)
        except (asyncio.TimeoutError, PlayerDisconnectedError):
            pass

    await asyncio.gather(
        _show_post_match(p1, r1),
        _show_post_match(p2, r2),
        return_exceptions=True,
    )


async def run_ssh_solo_match(
    session: PlayerSession,
    *,
    hold_seconds: float = 0.8,
    vibe: str = "classic",
    stats_store: StatsStore | None = None,
    async_sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
    rng: random.Random | None = None,
) -> None:
    """Run a Solo vs Bandit AI match over an SSH session."""
    game_rng = rng or random.Random()
    store = stats_store if stats_store is not None else StatsStore()
    renderer = MatchRenderer(
        session.console,
        player_name=session.username,
        opponent_name="BANDIT AI",
        vibe=vibe,
    )

    while True:
        state = MatchState()
        bandit_keeper = BanditKeeper(rng=game_rng)
        ai_shooter = AIShooter(rng=game_rng)
        bandit_read_streak = 0

        while not is_match_over(state):
            session.console.clear()
            active_streak = 0
            if state.player_shooting:
                renderer.render_prompt_screen(
                    state,
                    prompt_message=f"{session.username} shooting — Zone [Q/W/E/A/S/D], then Style [1/2/3]...",
                )
                session.console.print(build_keypad_legend(include_styles=True))
                zone = await _prompt_zone_async(session)
                session.console.print("[dim]Zone locked. Pick shot style [1/2/3]...[/]")
                style = await _prompt_style_async(session)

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
                    prompt_message=f"{session.username} keeping — pick Dive Zone [Q/W/E/A/S/D]...",
                )
                session.console.print(build_keypad_legend(include_styles=False))
                keeper_zone = await _prompt_zone_async(session)
                shot = ai_shooter.choose_shot(state)
                result = resolve_round(shot, keeper_zone, game_rng)

            state_before = copy.deepcopy(state)
            state.record_result(result)
            await renderer.animate_round_async(
                state_before,
                result,
                state_after=state,
                hold_seconds=hold_seconds,
                async_sleep_fn=async_sleep_fn,
                bandit_read_streak=active_streak,
            )

        winner = get_winner(state)
        store.record_match(state, session.username, "BANDIT AI", winner, record_opponent=False)

        session.console.clear()
        renderer.render_post_match(
            state,
            bandit_keeper.get_confidence_map(),
            winner=winner,
        )
        session.console.print(
            Panel(
                Align.center(
                    Text.from_markup("[bold green][R] Rematch[/]    [dim]|[/]    [bold cyan][L] Lobby[/]")
                ),
                box=ROUNDED,
                border_style="bright_white",
            )
        )
        while True:
            key = await session.read_key()
            if key == "r":
                break
            if key in ("l", "q"):
                return


def build_leaderboard_panel(entries: list[PlayerStats]) -> Panel:
    """Build a compact leaderboard panel for the SSH lobby."""
    if not entries:
        return Panel(
            Align.center(Text("No matches recorded yet — play a round to claim #1!", style="dim")),
            title="[bold yellow]🏆 LEADERBOARD[/]",
            box=ROUNDED,
            border_style="yellow",
            padding=(0, 2),
        )

    table = Table(box=None, expand=True, padding=(0, 1))
    table.add_column("#", justify="right", style="bold yellow", width=3)
    table.add_column("Player", style="bold bright_white")
    table.add_column("W-L", justify="center", style="green")
    table.add_column("Goals", justify="right", style="cyan")
    table.add_column("Saves", justify="right", style="magenta")
    table.add_column("Fav Corner", justify="center", style="white")

    for rank, ps in enumerate(entries, start=1):
        table.add_row(
            str(rank),
            ps.name,
            f"{ps.wins}-{ps.losses}",
            str(ps.goals),
            str(ps.saves),
            ps.favorite_corner,
        )

    return Panel(
        table,
        title="[bold yellow]🏆 LEADERBOARD[/]",
        box=ROUNDED,
        border_style="yellow",
        padding=(0, 2),
    )


async def run_lobby_session(
    session: PlayerSession,
    matchmaker: Matchmaker,
) -> None:
    """Main per-client lobby loop for an incoming SSH session."""
    try:
        while session.connected:
            session.console.clear()
            menu = Panel(
                Align.center(
                    Text.from_markup(
                        f"[bold bright_white]Welcome, {session.username}![/]  [dim](vibe: {matchmaker.vibe})[/]\n\n"
                        "[bold cyan][1][/] Quick Match          [dim](auto-pair with next player)[/]\n"
                        "[bold green][2][/] Create Private Room  [dim](get a 4-char room code)[/]\n"
                        "[bold yellow][3][/] Join Room            [dim](enter a 4-char code)[/]\n"
                        "[bold magenta][4][/] Solo vs Bandit AI    [dim](play solo over SSH)[/]\n\n"
                        "[dim]Press [bold white][Q][/bold white] to disconnect.[/]"
                    )
                ),
                title="[bold white]⚽ TERMINAL PENALTY SHOOTOUT — SSH LOBBY ⚽[/]",
                box=ROUNDED,
                border_style="bright_blue",
                padding=(1, 4),
            )
            session.console.print(menu)
            session.console.print(
                build_leaderboard_panel(matchmaker.stats_store.get_leaderboard(limit=5))
            )

            choice = await session.read_key()
            if choice == "1":
                match_task = await matchmaker.quick_match(session)
                if match_task is not None:
                    await match_task
            elif choice == "2":
                match_task = await matchmaker.create_private_room(session)
                if match_task is not None:
                    await match_task
            elif choice == "3":
                session.console.clear()
                session.console.print(
                    Panel(
                        Align.center(
                            Text.from_markup(
                                "[bold yellow]Enter 4-character room code[/] [dim](Esc to cancel):[/]"
                            )
                        ),
                        title="[bold white]JOIN ROOM[/]",
                        box=ROUNDED,
                        border_style="yellow",
                        padding=(1, 4),
                    )
                )
                session.console.print("Code: ", end="")
                code = await session.read_room_code(length=4)
                if code is None:
                    continue
                match_task = matchmaker.join_private_room(session, code)
                if match_task is not None:
                    await match_task
                else:
                    session.console.print(f"\n[bold red]Room '{code}' not found or full.[/]")
                    await matchmaker.async_sleep_fn(1.2)
            elif choice == "4":
                await run_ssh_solo_match(
                    session,
                    hold_seconds=matchmaker.hold_seconds,
                    vibe=matchmaker.vibe,
                    stats_store=matchmaker.stats_store,
                    async_sleep_fn=matchmaker.async_sleep_fn,
                    rng=matchmaker.rng,
                )
            elif choice == "q":
                session.console.print("\n[cyan]Goodbye! Thanks for playing.[/]")
                break
    except PlayerDisconnectedError:
        pass
    finally:
        session.close()


class PenaltySSHServer(asyncssh.SSHServer):
    """Passwordless SSHServer accepting any username as the player's display name."""

    def begin_auth(self, username: str) -> bool:
        return False

    def password_auth_supported(self) -> bool:
        return False

    def public_key_auth_supported(self) -> bool:
        return False


async def start_ssh_server(
    host: str = "0.0.0.0",
    port: int = 2222,
    host_key_path: Path = DEFAULT_HOST_KEY_PATH,
    vibe: str = "classic",
    stats_store: StatsStore | None = None,
    matchmaker: Matchmaker | None = None,
) -> asyncssh.SSHAcceptor:
    """Start the AsyncSSH multiplayer server and return the acceptor."""
    key_path = ensure_host_key(host_key_path)
    mm = matchmaker or Matchmaker(vibe=vibe, stats_store=stats_store)

    async def _handle_client(process: asyncssh.SSHServerProcess[str]) -> None:
        session = PlayerSession(process)
        await run_lobby_session(session, mm)

    return await asyncssh.create_server(
        PenaltySSHServer,
        host,
        port,
        server_host_keys=[str(key_path)],
        process_factory=_handle_client,
        line_editor=False,
        encoding="utf-8",
    )


def run_ssh_server_forever(
    host: str = "0.0.0.0",
    port: int = 2222,
    host_key_path: Path = DEFAULT_HOST_KEY_PATH,
    vibe: str = "classic",
) -> None:
    """Blocking entrypoint to host the SSH multiplayer server until Ctrl+C."""
    console = Console()

    async def _serve() -> None:
        server = await start_ssh_server(
            host=host,
            port=port,
            host_key_path=host_key_path,
            vibe=vibe,
        )
        console.print(
            Panel(
                Align.center(
                    Text.from_markup(
                        f"[bold green]SSH Penalty Shootout Server running![/]\n\n"
                        f"Connect with: [bold cyan]ssh -p {port} <your_name>@{host if host != '0.0.0.0' else 'localhost'}[/]\n"
                        f"[dim]Host key: {host_key_path}  |  Press Ctrl+C to stop.[/]"
                    )
                ),
                title="[bold white]HOSTING MULTIPLAYER[/]",
                box=ROUNDED,
                border_style="green",
                padding=(1, 3),
            )
        )
        try:
            await server.wait_closed()
        except asyncio.CancelledError:
            server.close()
            await server.wait_closed()

    try:
        asyncio.run(_serve())
    except KeyboardInterrupt:
        console.print("\n[yellow]SSH server stopped.[/]")
