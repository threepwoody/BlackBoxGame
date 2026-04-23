# BlackBoxGame

An online two-player implementation of the **Black Box** deduction game
(hidden atoms, ray tracing). See `board_game_project_brief.md` for the
full project brief and design decisions.

## Quick start (Windows, Git Bash)

```bash
# Activate the virtual environment
source .venv/Scripts/activate

# Install dependencies
pip install -r requirements.txt

# Run tests
pytest

# Run the client (start menu: solitaire or hotseat)
python -m client.main
```

## Project layout

- `game/` — pure Python game logic (no pygame, no networking). Testable in isolation.
- `client/` — Pygame UI (`main.py`, `render.py`, `net.py`).
- `server/` — asyncio websocket server for online play.
- `protocol.py` — JSON wire-format helpers shared by client and server.
- `tests/` — pytest suite.

## Online play

The server is a small asyncio websockets process. One player **hosts** a
room (becomes the hider), the other **joins** it (seeker). The server
owns the ground truth; the seeker never sees atoms until game-over.

### On one machine (localhost smoke test)

Terminal 1 — start the server:

```bash
python -m server.main --port 8765
```

Terminal 2 — hider creates a room:

```bash
python -m client.main --connect 127.0.0.1:8765 --room demo --host-game
```

Terminal 3 — seeker joins:

```bash
python -m client.main --connect 127.0.0.1:8765 --room demo
```

### Over the internet via Tailscale

Tailscale is a mesh VPN — install it on two machines, log in, and they
can reach each other by a stable private IP without touching routers.

1. **Both players** install Tailscale from [tailscale.com](https://tailscale.com/) and log in (same account, or use "share a node" to invite).
2. **Server host** runs `tailscale ip -4` to find their tailnet IP (e.g. `100.101.102.103`), then starts the server bound to all interfaces:
   ```bash
   python -m server.main --host 0.0.0.0 --port 8765
   ```
   Also launches a client as the hider:
   ```bash
   python -m client.main --connect 100.101.102.103:8765 --room demo --host-game
   ```
3. **Friend** connects using the same tailnet IP:
   ```bash
   python -m client.main --connect 100.101.102.103:8765 --room demo
   ```

Traffic is WireGuard-encrypted. No port forwarding, no public IP.

### CLI flags

```
python -m client.main [--size 8] [--atoms 4] [--seed N]
                      [--connect HOST:PORT --room NAME [--host-game]]

python -m server.main [--host 0.0.0.0] [--port 8765]
```

Server-side configuration (size / atom count) comes from the hider's
`--size` / `--atoms`; the joining seeker must match those values.
