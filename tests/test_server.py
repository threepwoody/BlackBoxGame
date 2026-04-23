"""End-to-end server tests.

Spin up server/main on an ephemeral port, connect two websocket clients,
and walk through a full game. Uses plain ``asyncio.run`` to avoid a
pytest-asyncio dep.
"""

import asyncio
import json

import pytest
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve

import protocol as proto
from server.main import handle_connection, ROOMS


async def _recv(ws):
    return json.loads(await ws.recv())


async def _run_game():
    # Clear any leftovers from earlier tests.
    ROOMS.clear()
    async with serve(handle_connection, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        url = f"ws://127.0.0.1:{port}"

        async with connect(url) as hider, connect(url) as seeker:
            # --- hello / hello ---
            await hider.send(proto.encode(proto.hello(proto.HOST, "r1", 8, 4)))
            m = await _recv(hider)
            assert m == {"type": proto.JOINED, "role": proto.HIDER,
                         "room": "r1", "size": 8, "num_atoms": 4}

            await seeker.send(proto.encode(proto.hello(proto.JOIN, "r1", 8, 4)))
            m = await _recv(seeker)
            assert m["role"] == proto.SEEKER

            # Both see opponent_joined; hider also gets begin_place.
            evts_hider = {(await _recv(hider))["type"] for _ in range(2)}
            assert evts_hider == {proto.OPPONENT_JOINED, proto.BEGIN_PLACE}
            evts_seeker = {(await _recv(seeker))["type"]}
            assert evts_seeker == {proto.OPPONENT_JOINED}

            # --- place atoms ---
            atoms = [(0, 0), (2, 2), (5, 5), (7, 1)]
            await hider.send(proto.encode(proto.place(atoms)))
            assert (await _recv(hider))["type"] == proto.BEGIN_SEEK
            assert (await _recv(seeker))["type"] == proto.BEGIN_SEEK

            # --- fire a ray (top col 0 -> hit on (0,0) indirectly? It's a hit
            # on (0,0) only if slot 0 enters at (0,0), which it does.) ---
            await seeker.send(proto.encode(proto.fire(0)))
            h_ray = await _recv(hider)
            s_ray = await _recv(seeker)
            assert h_ray == s_ray
            assert h_ray["type"] == proto.RAY
            assert h_ray["slot"] == 0
            assert h_ray["outcome"] == "hit"

            # --- commit with one correct and one wrong guess ---
            guesses = [(0, 0), (3, 3)]
            await seeker.send(proto.encode(proto.commit(guesses)))
            h_end = await _recv(hider)
            s_end = await _recv(seeker)
            assert h_end == s_end
            assert h_end["type"] == proto.GAME_OVER
            assert h_end["correct"] == 1
            assert h_end["wrong"] == 1
            # 1 marker used (+ 1 wrong * 5) = 6
            assert h_end["markers_used"] == 1
            assert h_end["score"] == 6


async def _bad_placement_rejected():
    ROOMS.clear()
    async with serve(handle_connection, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        url = f"ws://127.0.0.1:{port}"
        async with connect(url) as hider, connect(url) as seeker:
            await hider.send(proto.encode(proto.hello(proto.HOST, "r2", 8, 4)))
            await _recv(hider)
            await seeker.send(proto.encode(proto.hello(proto.JOIN, "r2", 8, 4)))
            await _recv(seeker)
            await _recv(hider); await _recv(hider)  # opp + begin_place
            await _recv(seeker)

            # Send the wrong number of atoms: server should emit error.
            await hider.send(proto.encode(proto.place([(0, 0)])))
            m = await _recv(hider)
            assert m["type"] == proto.ERROR


async def _wrong_room_config_rejected():
    ROOMS.clear()
    async with serve(handle_connection, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        url = f"ws://127.0.0.1:{port}"
        async with connect(url) as hider, connect(url) as seeker:
            await hider.send(proto.encode(proto.hello(proto.HOST, "r3", 8, 4)))
            await _recv(hider)
            # Seeker tries wrong atom count.
            await seeker.send(proto.encode(proto.hello(proto.JOIN, "r3", 8, 5)))
            m = await _recv(seeker)
            assert m["type"] == proto.ERROR


def test_server_full_game_happy_path():
    asyncio.run(asyncio.wait_for(_run_game(), timeout=5))


def test_server_rejects_bad_placement():
    asyncio.run(asyncio.wait_for(_bad_placement_rejected(), timeout=5))


def test_server_rejects_size_mismatch():
    asyncio.run(asyncio.wait_for(_wrong_room_config_rejected(), timeout=5))


async def _rematch_swaps_roles():
    ROOMS.clear()
    async with serve(handle_connection, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        url = f"ws://127.0.0.1:{port}"
        async with connect(url) as a, connect(url) as b:
            # a hosts, b joins.
            await a.send(proto.encode(proto.hello(proto.HOST, "rm", 4, 2)))
            assert (await _recv(a))["role"] == proto.HIDER
            await b.send(proto.encode(proto.hello(proto.JOIN, "rm", 4, 2)))
            assert (await _recv(b))["role"] == proto.SEEKER
            # Drain opponent_joined / begin_place.
            await _recv(a); await _recv(a)
            await _recv(b)

            # Play a complete (trivial) game.
            await a.send(proto.encode(proto.place([(0, 0), (2, 2)])))
            await _recv(a); await _recv(b)  # begin_seek x2
            await b.send(proto.encode(proto.commit([])))
            await _recv(a); await _recv(b)  # game_over x2

            # Both request rematch.
            await a.send(proto.encode(proto.rematch()))
            await b.send(proto.encode(proto.rematch()))

            # Each client gets rematch_start with its NEW role.
            m_a = await _recv(a)
            m_b = await _recv(b)
            assert {m_a["type"], m_b["type"]} == {proto.REMATCH_START}
            # a was hider, should now be seeker; b vice versa.
            assert m_a["role"] == proto.SEEKER
            assert m_b["role"] == proto.HIDER

            # New hider (b) receives begin_place.
            m = await _recv(b)
            assert m["type"] == proto.BEGIN_PLACE

            # Sanity: a second full game round works.
            await b.send(proto.encode(proto.place([(1, 1), (3, 3)])))
            await _recv(a); await _recv(b)  # begin_seek x2
            await a.send(proto.encode(proto.commit([(1, 1)])))
            end_a = await _recv(a)
            end_b = await _recv(b)
            assert end_a == end_b
            assert end_a["correct"] == 1


def test_server_rematch_swaps_roles():
    asyncio.run(asyncio.wait_for(_rematch_swaps_roles(), timeout=5))
