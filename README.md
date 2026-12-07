# ⚽ Terminal Penalty Shootout

A fast, animated ASCII penalty shootout game for the terminal — featuring an adaptive **Discounted UCB1 Bandit AI** goalkeeper, hidden-input local Hotseat, selectable commentary vibes, persistent leaderboards, and zero-setup **SSH multiplayer**.

## Quickstart

```bash
pip install -r requirements.txt
```

### Play Locally
```bash
# Solo vs adaptive BanditKeeper AI (with optional live AI confidence bar)
python3 main.py solo --name YOU --show-ai-brain --vibe toxic

# Local 2-player Hotseat (hidden single-key inputs, no peeking!)
python3 main.py hotseat --p1 ALICE --p2 BOB --vibe dramatic

# Preview scripted animations
python3 demo_anim.py
```

### Host SSH Multiplayer
```bash
# Start the passwordless SSH game server on port 2222
python3 main.py host --port 2222 --vibe classic

# Friends connect with any username (no password needed):
ssh -p 2222 striker@localhost
```

> **Playing with friends over the internet:** Expose port `2222` in one command with `ngrok tcp 2222` (friends connect via `ssh -p <ngrok_port> <name>@<ngrok_host>`) or share your machine's [Tailscale](https://tailscale.com) IP directly.

### Docker
```bash
docker build -t term-penalty .
docker run -p 2222:2222 term-penalty
```

## Controls
- **Zones (hidden single-key):** `q w e` (Top Left / Center / Right) · `a s d` (Bottom Left / Center / Right)
- **Shot Styles:** `1` Placement (95% acc) · `2` Power (82% acc, 35% overpower) · `3` Panenka (center chip)
- **Commentary Vibes:** `--vibe classic|toxic|dramatic`
- **Stats:** Saved locally to `~/.term_penalty_stats.json` and displayed on the SSH lobby leaderboard.
