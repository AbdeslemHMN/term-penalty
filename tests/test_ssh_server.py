"""Tests for AsyncSSH multiplayer server, matchmaking, and synchronized PvP turns."""

from __future__ import annotations

import asyncio
import io
import random
from pathlib import Path

import asyncssh
import pytest

from main import build_parser
from modes.ssh_server import (
    Matchmaker,
    PlayerDisconnectedError,
    PlayerSession,
    ensure_host_key,
    generate_room_code,
    run_lobby_session,
    run_pvp_match,
    run_ssh_solo_match,
)


class _FakeStdin:
    """Async queue-backed fake SSH stdin for deterministic testing."""

    def __init__(self, keys: list[str] | None = None, *, hang_after: bool = False) -> None:
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._hang_after = hang_after
        for k in keys or []:
            self._queue.put_nowait(k)

    def feed(self, *keys: str) -> None:
        for k in keys:
            self._queue.put_nowait(k)

    async def read(self, n: int = 1) -> str:
        if self._queue.empty() and not self._hang_after:
            return ""  # EOF -> disconnect
        return await self._queue.get()


class _FakeProcess:
    """Minimal fake SSHServerProcess compatible with PlayerSession."""

    def __init__(
        self,
        username: str,
        keys: list[str] | None = None,
        *,
        hang_after: bool = False,
        size: tuple[int, int] = (90, 28),
    ) -> None:
        self._username = username
        self._size = size
        self.stdin = _FakeStdin(keys, hang_after=hang_after)
        self.stdout = io.StringIO()
        self.exited = False

    def get_extra_info(self, name: str) -> str | None:
        if name == "username":
            return self._username
        return None

    def get_terminal_size(self) -> tuple[int, int]:
        return self._size

    def exit(self, status: int) -> None:
        self.exited = True


async def _noop_sleep(_: float) -> None:
    await asyncio.sleep(0)


def test_ensure_host_key_generates_ed25519_and_reuses(tmp_path: Path) -> None:
    key_path = tmp_path / ".ssh_host_key"
    assert not key_path.exists()

    created = ensure_host_key(key_path)
    assert created == key_path
    assert key_path.exists()

    key = asyncssh.read_private_key(str(key_path))
    assert key.get_algorithm() == "ssh-ed25519"

    first_bytes = key_path.read_bytes()
    ensure_host_key(key_path)
    assert key_path.read_bytes() == first_bytes


def test_generate_room_code_format_and_uniqueness() -> None:
    existing = {"K7P2"}
    code = generate_room_code(existing, rng=random.Random(42))
    assert len(code) == 4
    assert code.isalnum() and code == code.upper()
    assert code not in existing


def test_quick_match_pairs_two_players_and_completes_match() -> None:
    async def _run() -> None:
        # P1 wins 3-0 early clinch:
        # R1: P1 shoots q+1, P2 dives d (goal) | P2 shoots q+1, P1 dives q (saved)
        # R2: P1 shoots e+1, P2 dives a (goal) | P2 shoots e+1, P1 dives e (saved)
        # R3: P1 shoots d+1, P2 dives q (goal) | P2 shoots d+1, P1 dives d (saved)
        p1_keys = ["q", "1", "q", "e", "1", "e", "d", "1", "d"] * 3
        p2_keys = ["d", "q", "1", "a", "e", "1", "q", "d", "1"] * 3

        proc1 = _FakeProcess("alice", [], hang_after=True)
        proc2 = _FakeProcess("bob", p2_keys, hang_after=True)
        s1 = PlayerSession(proc1)  # type: ignore[arg-type]
        s2 = PlayerSession(proc2)  # type: ignore[arg-type]

        mm = Matchmaker(
            turn_timeout=2.0,
            hold_seconds=0.0,
            post_match_timeout=0.05,
            async_sleep_fn=_noop_sleep,
            rng=random.Random(7),
        )

        async def _p1_join() -> None:
            task = await mm.quick_match(s1)
            assert task is not None
            proc1.stdin.feed(*p1_keys)
            await task

        async def _p2_join() -> None:
            await asyncio.sleep(0.01)
            task = await mm.quick_match(s2)
            assert task is not None
            await task

        await asyncio.gather(_p1_join(), _p2_join())

        out1 = proc1.stdout.getvalue()
        out2 = proc2.stdout.getvalue()
        assert "ALICE" in out1 and "BOB" in out1
        assert "Waiting for opponent..." in out1
        assert "FULL TIME" in out1
        assert "FULL TIME" in out2

    asyncio.run(_run())


def test_private_room_create_and_join() -> None:
    async def _run() -> None:
        p1_keys = ["q", "1", "q", "e", "1", "e", "d", "1", "d"] * 3
        p2_keys = ["d", "q", "1", "a", "e", "1", "q", "d", "1"] * 3

        proc1 = _FakeProcess("host", [], hang_after=True)
        proc2 = _FakeProcess("guest", p2_keys, hang_after=True)
        s1 = PlayerSession(proc1)  # type: ignore[arg-type]
        s2 = PlayerSession(proc2)  # type: ignore[arg-type]

        mm = Matchmaker(
            turn_timeout=2.0,
            hold_seconds=0.0,
            post_match_timeout=0.05,
            async_sleep_fn=_noop_sleep,
            rng=random.Random(100),
        )

        async def _host() -> None:
            task = await mm.create_private_room(s1)
            assert task is not None
            proc1.stdin.feed(*p1_keys)
            await task

        async def _guest() -> None:
            await asyncio.sleep(0.01)
            assert len(mm._rooms) == 1
            code = next(iter(mm._rooms.keys()))
            task = mm.join_private_room(s2, code)
            assert task is not None
            await task

        await asyncio.gather(_host(), _guest())
        assert "FULL TIME" in proc1.stdout.getvalue()
        assert "FULL TIME" in proc2.stdout.getvalue()

    asyncio.run(_run())


def test_turn_timeout_auto_picks_and_completes() -> None:
    async def _run() -> None:
        # Both sessions hang without sending keys; 0.02s timeout auto-picks every turn
        proc1 = _FakeProcess("slow1", [], hang_after=True)
        proc2 = _FakeProcess("slow2", [], hang_after=True)
        s1 = PlayerSession(proc1)  # type: ignore[arg-type]
        s2 = PlayerSession(proc2)  # type: ignore[arg-type]

        await run_pvp_match(
            s1,
            s2,
            turn_timeout=0.02,
            hold_seconds=0.0,
            post_match_timeout=0.02,
            async_sleep_fn=_noop_sleep,
            rng=random.Random(1),
        )
        assert "Time's up!" in proc1.stdout.getvalue()
        assert "FULL TIME" in proc1.stdout.getvalue()

    asyncio.run(_run())


def test_mid_match_disconnect_awards_forfeit_to_remaining_player() -> None:
    async def _run() -> None:
        # P1 disconnects immediately (empty stdin -> EOF), P2 stays connected
        proc1 = _FakeProcess("quitter", [])
        proc2 = _FakeProcess("stayer", ["d"], hang_after=True)
        s1 = PlayerSession(proc1)  # type: ignore[arg-type]
        s2 = PlayerSession(proc2)  # type: ignore[arg-type]

        await run_pvp_match(
            s1,
            s2,
            turn_timeout=1.0,
            hold_seconds=0.0,
            async_sleep_fn=_noop_sleep,
            rng=random.Random(42),
        )
        out2 = proc2.stdout.getvalue()
        assert "FORFEIT VICTORY" in out2
        assert "STAYER WINS BY FORFEIT" in out2

    asyncio.run(_run())


def test_ssh_lobby_solo_mode_and_disconnect() -> None:
    async def _run() -> None:
        # Choose [4] Solo vs Bandit AI, play kicks, press 'l' for lobby, then 'q' to quit
        keys = ["4"] + ["q", "1", "d", "e", "2", "a"] * 12 + ["l", "q"]
        proc = _FakeProcess("soloplayer", keys)
        sess = PlayerSession(proc)  # type: ignore[arg-type]
        mm = Matchmaker(
            turn_timeout=1.0,
            hold_seconds=0.0,
            async_sleep_fn=_noop_sleep,
            rng=random.Random(12),
        )
        await run_lobby_session(sess, mm)
        out = proc.stdout.getvalue()
        assert "SSH LOBBY" in out
        assert "FULL TIME" in out
        assert proc.exited is True

    asyncio.run(_run())


def test_cli_host_subcommand_parser() -> None:
    parser = build_parser()
    args = parser.parse_args(["host", "--port", "2222"])
    assert args.mode == "host"
    assert args.port == 2222
    assert args.host == "0.0.0.0"
