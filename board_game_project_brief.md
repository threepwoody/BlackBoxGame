# Online Board Game — Project Brief

This document is a handoff from an earlier Claude conversation. It summarizes my goals, the frameworks I researched, and the decisions I've made so far. Use it as the starting point for our coding work together.

## 1. Goal

I want to build my **first online game**: a simple two-player board game that I can play with a friend over the internet. Secondary goal: **learn Python** while doing it. I want most of the code to be in Python.

## 2. Scope decisions

- **Turn-based board game**, not real-time action. No 60-fps animation, no twitch gameplay.
- **Two human players**, connecting from different machines. No AI opponent in version 1.
- **Client-server architecture**: a small central server holds the official game state; each of us runs a client that connects to it.
- **Build in stages**: first get the game playable on one machine with no networking, then add online play. Do not try to do both at once.
- **Separation of concerns is a hard rule**: game logic must not know about pixels or sockets. This keeps the logic testable and each layer swappable.

## 3. Chosen stack

| Layer | Choice | Why |
|---|---|---|
| Graphics / UI | **Pygame CE** (Community Edition) | Huge tutorial ecosystem, modern actively-maintained fork of original Pygame, skills transfer to future game projects. |
| Game logic | **Plain Python classes** (no framework) | This is the part I actually want to learn. Classes like `Board`, `Piece`, `Player`, `Game` with methods like `is_legal_move()`, `apply_move()`, `check_winner()`. |
| Networking | **`websockets` + `asyncio`** | Modern, message-framed (one send = one receive), works well with JSON, future-proof (a JS browser client could talk to the same server). |
| Wire format | **JSON** | Python dicts ↔ JSON is trivial; human-readable during debugging. |

### Alternatives I considered and rejected (for now)

- **Arcade** — cleaner, more modern than Pygame, but fewer tutorials. Good pick if Pygame feels dated later.
- **Tkinter** — ships with Python, simplest possible option; viable fallback if Pygame feels heavy.
- **game2dboard** — niche library specifically for grid-based board games; would shortcut board drawing but I'd outgrow it.
- **Board-game frameworks** (e.g. Ludorum) — provide minimax/AI for zero-sum games. Skipped because writing the rules myself is the point.
- **Raw `socket` module** — works but requires handling message framing, partial reads, and threading myself.
- **PodSixNet** — built on `asyncore`, which was removed in Python 3.12. Skip.
- **Twisted** — powerful but overkill with a steep learning curve. Skip.

## 4. Suggested project structure

A layout that enforces the separation-of-concerns rule:

```
boardgame/
├── game/              # pure Python, no pygame, no networking
│   ├── __init__.py
│   ├── board.py       # Board class, state
│   ├── pieces.py      # Piece / Player classes
│   └── rules.py       # is_legal_move, apply_move, check_winner
├── client/
│   ├── __init__.py
│   ├── main.py        # entry point: `python -m client.main`
│   ├── render.py      # pygame drawing of game state
│   ├── input.py       # mouse/keyboard → intended move
│   └── net.py         # websocket client: send moves, receive state
├── server/
│   ├── __init__.py
│   └── main.py        # websockets server, holds authoritative game state
├── protocol.py        # shared: JSON message shapes used by client & server
├── tests/
│   └── test_rules.py  # pytest tests for game logic (no UI needed!)
├── requirements.txt
└── README.md
```

Key idea: `game/` imports nothing from `client/` or `server/`. That's what makes it testable.

## 5. Build order (milestones)

1. **M1 — Local hotseat.** Pygame window, board drawn, both players click on the same laptop taking turns. No network yet. Game rules fully working and unit-tested.
2. **M2 — Local network.** Add `server/main.py` and `client/net.py`. Both clients run on localhost, connect to a local server, play across two windows on the same machine.
3. **M3 — Online play.** Deploy the server somewhere reachable from the internet (cheap cloud VM like Hetzner / DigitalOcean, ~€4–5/month, or temporarily use ngrok to expose my laptop).
4. **M4 — Polish (optional).** Reconnect handling, player names, simple lobby, game-over screen, maybe an AI opponent using a board-game framework.

## 6. Which board game?

**Not yet decided.** Good candidates for a first project, in roughly increasing difficulty:

- **Tic-tac-toe** — trivially simple, good for validating the whole client/server stack end-to-end.
- **Connect Four** — still simple rules, but a 7×6 board looks more like a "real" game.
- **Checkers / Draughts** — meaningful rule complexity (captures, kings, forced captures in some variants).
- **Reversi / Othello** — moderate complexity, flipping logic is an interesting exercise.

Ask me which one I want to target when we start.

## 7. Things I explicitly want help with

- Setting up the project skeleton (files, `requirements.txt`, virtual environment).
- Writing the game-logic layer with clean classes and pytest tests.
- Building the Pygame UI layer on top, connected by a minimal event/state API.
- Writing the websockets server and client and defining the JSON message protocol.
- Explaining concepts as we go — I am **learning Python**, so don't just write code, explain what's happening and why, especially around: classes, `asyncio`, and the client-server split.

## 8. Things to keep in mind about me

- Beginner to Python. Comfortable with general programming concepts but not with Python idioms yet.
- Based in the Netherlands, so cloud regions in EU are preferable when we get to deployment.
- Goal is learning, not shipping fast. I'd rather understand 10 lines than copy-paste 100.

## 9. First action when we start

Confirm which board game to build (see §6), then scaffold the project structure from §4 and set up a virtual environment with Pygame CE, `websockets`, and `pytest`. Then start on Milestone 1 (§5): the pure-Python game-logic module with tests, before writing any UI code.
