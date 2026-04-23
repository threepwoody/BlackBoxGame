"""Black Box server: asyncio + websockets, asymmetric mode.

One host (hider) creates a room, one joiner (seeker) connects to it.
The server owns the ``Box`` (ground truth); the seeker sees ray outcomes
only, until ``commit`` ends the game and atoms are revealed to both.

Run:  python -m server.main [--host 0.0.0.0] [--port 8765]
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from dataclasses import dataclass, field
from typing import Dict, Optional, Set

from websockets.asyncio.server import ServerConnection, serve
from websockets.exceptions import ConnectionClosed

import protocol as proto
from game.board import Box
from game.rules import RayOutcome, WRONG_GUESS_PENALTY


log = logging.getLogger("blackbox.server")


# ---------------------- room state ----------------------

class RoomState:
    WAITING = "waiting"       # host alone
    PLACING = "placing"       # both joined, hider placing
    SEEKING = "seeking"       # seeker probing
    OVER = "over"


@dataclass
class Room:
    name: str
    size: int
    num_atoms: int
    hider: Optional[ServerConnection] = None
    seeker: Optional[ServerConnection] = None
    box: Optional[Box] = None
    state: str = RoomState.WAITING
    markers_used: Set[int] = field(default_factory=set)
    rematch_ready: Set[ServerConnection] = field(default_factory=set)

    def peers(self) -> list:
        return [p for p in (self.hider, self.seeker) if p is not None]

    def other(self, ws: ServerConnection) -> Optional[ServerConnection]:
        if ws is self.hider:
            return self.seeker
        if ws is self.seeker:
            return self.hider
        return None


ROOMS: Dict[str, Room] = {}


# ---------------------- send helpers ----------------------

async def send(ws: ServerConnection, msg: dict) -> None:
    try:
        await ws.send(proto.encode(msg))
    except ConnectionClosed:
        pass


async def send_error(ws: ServerConnection, text: str) -> None:
    await send(ws, proto.error(text))


async def broadcast(room: Room, msg: dict) -> None:
    encoded = proto.encode(msg)
    for peer in room.peers():
        try:
            await peer.send(encoded)
        except ConnectionClosed:
            pass


# ---------------------- message handlers ----------------------

async def handle_hello(ws: ServerConnection, msg: dict) -> Optional[Room]:
    role = msg.get("role")
    name = msg.get("room")
    size = msg.get("size")
    num_atoms = msg.get("num_atoms")
    if role not in (proto.HOST, proto.JOIN) or not isinstance(name, str) or not name:
        await send_error(ws, "bad hello")
        return None
    if not (isinstance(size, int) and isinstance(num_atoms, int)):
        await send_error(ws, "bad hello (size/num_atoms)")
        return None

    if role == proto.HOST:
        if name in ROOMS:
            await send_error(ws, f"room '{name}' already exists")
            return None
        room = Room(name=name, size=size, num_atoms=num_atoms, hider=ws)
        ROOMS[name] = room
        await send(ws, proto.joined(proto.HIDER, name, size, num_atoms))
        log.info("room %s created by hider", name)
        return room

    # join
    room = ROOMS.get(name)
    if room is None:
        await send_error(ws, f"room '{name}' not found")
        return None
    if room.seeker is not None:
        await send_error(ws, f"room '{name}' is full")
        return None
    if room.size != size or room.num_atoms != num_atoms:
        await send_error(
            ws,
            f"room '{name}' is {room.size}x{room.size}/{room.num_atoms} atoms",
        )
        return None
    room.seeker = ws
    room.state = RoomState.PLACING
    await send(ws, proto.joined(proto.SEEKER, name, size, num_atoms))
    await broadcast(room, proto.opponent_joined())
    await send(room.hider, proto.begin_place())
    log.info("seeker joined room %s", name)
    return room


async def handle_place(room: Room, ws: ServerConnection, msg: dict) -> None:
    if ws is not room.hider:
        await send_error(ws, "only the hider may place atoms")
        return
    if room.state != RoomState.PLACING:
        await send_error(ws, "not in placing phase")
        return
    try:
        atoms = proto.as_cell_list(msg.get("atoms"))
    except ValueError as e:
        await send_error(ws, f"bad placement: {e}")
        return
    try:
        room.box = Box(size=room.size, num_atoms=room.num_atoms,
                       atoms=frozenset(atoms))
    except ValueError as e:
        await send_error(ws, f"invalid placement: {e}")
        return
    room.state = RoomState.SEEKING
    await broadcast(room, proto.begin_seek())
    log.info("room %s: atoms placed, seeking begins", room.name)


async def handle_fire(room: Room, ws: ServerConnection, msg: dict) -> None:
    if ws is not room.seeker:
        await send_error(ws, "only the seeker may fire rays")
        return
    if room.state != RoomState.SEEKING or room.box is None:
        await send_error(ws, "not in seeking phase")
        return
    slot = msg.get("slot")
    if not isinstance(slot, int) or not (0 <= slot < 4 * room.size):
        await send_error(ws, "bad slot")
        return
    if slot in room.markers_used:
        return  # idempotent no-op
    result = room.box.fire_ray(slot)
    room.markers_used.add(slot)
    if result.outcome == RayOutcome.DETOUR and result.exit is not None:
        room.markers_used.add(result.exit)
    outcome_str = {
        RayOutcome.HIT: "hit",
        RayOutcome.REFLECTION: "reflection",
        RayOutcome.DETOUR: "detour",
    }[result.outcome]
    await broadcast(room, proto.ray(slot, outcome_str, result.exit))


async def handle_commit(room: Room, ws: ServerConnection, msg: dict) -> None:
    if ws is not room.seeker:
        await send_error(ws, "only the seeker may commit")
        return
    if room.state != RoomState.SEEKING or room.box is None:
        await send_error(ws, "not in seeking phase")
        return
    try:
        guesses = proto.as_cell_list(msg.get("guesses"))
    except ValueError as e:
        await send_error(ws, f"bad guesses: {e}")
        return
    correct, wrong = room.box.check_guesses(guesses)
    score = len(room.markers_used) + wrong * WRONG_GUESS_PENALTY
    room.state = RoomState.OVER
    await broadcast(room, proto.game_over(
        atoms=room.box.atoms, correct=correct, wrong=wrong,
        markers_used=len(room.markers_used), score=score, guesses=guesses,
    ))
    log.info("room %s: game over (score=%d)", room.name, score)


async def handle_rematch(room: Room, ws: ServerConnection) -> None:
    if room.state != RoomState.OVER:
        await send_error(ws, "rematch only after game over")
        return
    if ws not in (room.hider, room.seeker):
        await send_error(ws, "not in this room")
        return
    room.rematch_ready.add(ws)
    if len(room.rematch_ready) < 2:
        return  # wait for the other player
    # Both ready: swap roles, wipe the box, restart the placement flow.
    room.hider, room.seeker = room.seeker, room.hider
    room.box = None
    room.markers_used = set()
    room.rematch_ready = set()
    room.state = RoomState.PLACING
    await send(room.hider, proto.rematch_start(proto.HIDER))
    await send(room.seeker, proto.rematch_start(proto.SEEKER))
    await send(room.hider, proto.begin_place())
    log.info("room %s: rematch started (roles swapped)", room.name)


# ---------------------- connection loop ----------------------

async def handle_connection(ws: ServerConnection) -> None:
    room: Optional[Room] = None
    try:
        async for raw in ws:
            try:
                msg = proto.decode(raw if isinstance(raw, str) else raw.decode())
            except ValueError as e:
                await send_error(ws, f"bad message: {e}")
                continue
            t = msg.get("type")

            if room is None:
                if t != proto.HELLO:
                    await send_error(ws, "expected hello first")
                    continue
                room = await handle_hello(ws, msg)
                continue

            if t == proto.PLACE:
                await handle_place(room, ws, msg)
            elif t == proto.FIRE:
                await handle_fire(room, ws, msg)
            elif t == proto.COMMIT:
                await handle_commit(room, ws, msg)
            elif t == proto.REMATCH:
                await handle_rematch(room, ws)
            else:
                await send_error(ws, f"unknown type: {t}")
    except ConnectionClosed:
        pass
    finally:
        if room is not None:
            await cleanup(room, ws)


async def cleanup(room: Room, ws: ServerConnection) -> None:
    if ws is room.hider:
        room.hider = None
    elif ws is room.seeker:
        room.seeker = None
    # Notify the peer (if any), and tear the room down: this design is
    # one-shot — a dropped player ends the game.
    other = room.other(ws) if (room.hider or room.seeker) else None
    if other is not None:
        await send(other, proto.opponent_left())
        try:
            await other.close()
        except Exception:
            pass
    ROOMS.pop(room.name, None)
    log.info("room %s closed", room.name)


# ---------------------- entry point ----------------------

async def serve_forever(host: str, port: int) -> None:
    log.info("listening on ws://%s:%d", host, port)
    async with serve(handle_connection, host, port):
        await asyncio.Future()  # run until cancelled


def main() -> None:
    p = argparse.ArgumentParser(description="Black Box server")
    p.add_argument("--host", default="0.0.0.0",
                   help="bind address (default: all interfaces)")
    p.add_argument("--port", type=int, default=8765)
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    try:
        asyncio.run(serve_forever(args.host, args.port))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
