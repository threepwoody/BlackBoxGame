"""Wire protocol for Black Box online play.

Messages are JSON objects, one per websocket frame. Every message has a
``type`` field; other fields depend on the type.

Client -> Server
    hello    {role: "host"|"join", room: str, size: int, num_atoms: int}
    place    {atoms: [[r,c], ...]}         # hider submits placement
    fire     {slot: int}                   # seeker fires a ray
    commit   {guesses: [[r,c], ...]}       # seeker locks in guesses
    rematch  {}                            # "I'm ready for another game"

Server -> Client
    joined          {role: "hider"|"seeker", size: int, num_atoms: int,
                     room: str}
    opponent_joined {}                     # both players connected
    begin_place     {}                     # hider may place
    begin_seek      {}                     # seeker may fire rays
    ray             {slot: int,
                     outcome: "hit"|"reflection"|"detour",
                     exit: int | null}
    game_over       {atoms: [[r,c],...], correct: int, wrong: int,
                     markers_used: int, score: int,
                     guesses: [[r,c], ...]}
    rematch_start   {role: "hider"|"seeker"}  # role may have swapped
    opponent_left   {}
    error           {message: str}

Both clients receive every ``ray`` so the hider can watch the seeker probe.
"""

from __future__ import annotations

import json
from typing import Any, Dict, Iterable, List, Optional, Tuple


# ---- message types (string constants; avoids typos) ----

HELLO = "hello"
PLACE = "place"
FIRE = "fire"
COMMIT = "commit"
REMATCH = "rematch"

JOINED = "joined"
OPPONENT_JOINED = "opponent_joined"
BEGIN_PLACE = "begin_place"
BEGIN_SEEK = "begin_seek"
RAY = "ray"
GAME_OVER = "game_over"
REMATCH_START = "rematch_start"
OPPONENT_LEFT = "opponent_left"
ERROR = "error"

HOST = "host"
JOIN = "join"
HIDER = "hider"
SEEKER = "seeker"


# ---- (de)serialization ----

def encode(msg: Dict[str, Any]) -> str:
    return json.dumps(msg, separators=(",", ":"))


def decode(raw: str) -> Dict[str, Any]:
    obj = json.loads(raw)
    if not isinstance(obj, dict) or "type" not in obj:
        raise ValueError("malformed message")
    return obj


# ---- builders (client -> server) ----

def hello(role: str, room: str, size: int, num_atoms: int) -> Dict[str, Any]:
    return {"type": HELLO, "role": role, "room": room,
            "size": size, "num_atoms": num_atoms}


def place(atoms: Iterable[Tuple[int, int]]) -> Dict[str, Any]:
    return {"type": PLACE, "atoms": [list(a) for a in atoms]}


def fire(slot: int) -> Dict[str, Any]:
    return {"type": FIRE, "slot": slot}


def commit(guesses: Iterable[Tuple[int, int]]) -> Dict[str, Any]:
    return {"type": COMMIT, "guesses": [list(g) for g in guesses]}


def rematch() -> Dict[str, Any]:
    return {"type": REMATCH}


# ---- builders (server -> client) ----

def joined(role: str, room: str, size: int, num_atoms: int) -> Dict[str, Any]:
    return {"type": JOINED, "role": role, "room": room,
            "size": size, "num_atoms": num_atoms}


def opponent_joined() -> Dict[str, Any]:
    return {"type": OPPONENT_JOINED}


def begin_place() -> Dict[str, Any]:
    return {"type": BEGIN_PLACE}


def begin_seek() -> Dict[str, Any]:
    return {"type": BEGIN_SEEK}


def ray(slot: int, outcome: str, exit_slot: Optional[int]) -> Dict[str, Any]:
    return {"type": RAY, "slot": slot, "outcome": outcome, "exit": exit_slot}


def game_over(atoms: Iterable[Tuple[int, int]],
              correct: int, wrong: int, markers_used: int, score: int,
              guesses: Iterable[Tuple[int, int]]) -> Dict[str, Any]:
    return {"type": GAME_OVER,
            "atoms": [list(a) for a in atoms],
            "correct": correct, "wrong": wrong,
            "markers_used": markers_used, "score": score,
            "guesses": [list(g) for g in guesses]}


def rematch_start(role: str) -> Dict[str, Any]:
    return {"type": REMATCH_START, "role": role}


def opponent_left() -> Dict[str, Any]:
    return {"type": OPPONENT_LEFT}


def error(message: str) -> Dict[str, Any]:
    return {"type": ERROR, "message": message}


# ---- helpers ----

def as_cell_list(raw: Any) -> List[Tuple[int, int]]:
    """Validate and convert ``[[r,c], ...]`` payloads to a list of tuples."""
    if not isinstance(raw, list):
        raise ValueError("expected list of cells")
    out: List[Tuple[int, int]] = []
    for item in raw:
        if not (isinstance(item, (list, tuple)) and len(item) == 2
                and all(isinstance(x, int) for x in item)):
            raise ValueError(f"bad cell: {item!r}")
        out.append((item[0], item[1]))
    return out
