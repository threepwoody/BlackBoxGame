"""Pygame client for Black Box.

Play modes (chosen from the start menu, unless ``--connect`` is set):
  - Play vs Computer      solitaire (atoms placed at random)
  - Play vs Friend        hotseat: one player hides, the other seeks
  - Play Online           asymmetric over websockets (via --connect)

Controls:
    Menu            Click a button, or press 1 / 2
    Placement       Click cells to add/remove atoms; Enter or READY to finish
    Handoff         Press Space (or click) to start seeking (hotseat only)
    Seeking         Click edge slot to fire a ray
                    Click cell to cycle marker: none -> ? -> ! -> none
                    Click COMMIT to submit ! cells as guesses
    N               back to menu (leaves online games)
    Esc             back to menu, or quit from the menu

Only "!" markers count as guesses; "?" is scratch for thinking and is
discarded on commit.

Run:
    python -m client.main [--size 8] [--atoms 4] [--seed N]
    python -m client.main --connect HOST:PORT --room NAME [--host-game]
"""

from __future__ import annotations

import argparse
import random
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple

import pygame as pg

import protocol as proto
from client import render
from client.net import NetClient
from game.board import Box
from game.rules import RayOutcome, RayResult, WRONG_GUESS_PENALTY


class Phase(str, Enum):
    MENU = "menu"
    PLACING = "placing"        # hider placing atoms (hotseat and online hider)
    HANDOFF = "handoff"        # hotseat seeker must not peek
    PLAYING = "playing"        # seeker probing; reveal shown once committed
    NET_LOBBY = "net_lobby"    # online: connecting / waiting for opponent
    NET_WATCH = "net_watch"    # online: hider watches seeker probe


@dataclass
class SlotInfo:
    outcome: RayOutcome
    pair_slot: Optional[int] = None
    pair_label: Optional[str] = None


@dataclass
class ClientState:
    size: int
    num_atoms: int
    seed: Optional[int] = None
    phase: Phase = Phase.MENU
    box: Optional[Box] = None
    placing_atoms: Set[Tuple[int, int]] = field(default_factory=set)
    slot_info: Dict[int, SlotInfo] = field(default_factory=dict)
    cell_state: Dict[Tuple[int, int], str] = field(default_factory=dict)
    next_pair_ord: int = ord("A")
    committed: bool = False
    last_ray_lines: List[str] = field(default_factory=list)
    score_lines: List[str] = field(default_factory=list)
    # online
    net: Optional[NetClient] = None
    role: Optional[str] = None            # proto.HIDER / proto.SEEKER / None
    net_status: str = ""                  # UI text while in NET_LOBBY
    online: bool = False                  # True after --connect
    rematch_pending: bool = False         # we asked for a rematch, waiting
    confirming_commit: bool = False       # "commit ? too?" modal is open

    @property
    def n(self) -> int:
        return self.size

    @property
    def markers_used(self) -> int:
        return len(self.slot_info)


# ---------------------- phase transitions (local) ----------------------

def start_solitaire(state: ClientState) -> None:
    rng = random.Random(state.seed) if state.seed is not None else None
    state.box = Box.random(size=state.size, num_atoms=state.num_atoms, rng=rng)
    _reset_play_state(state)
    state.phase = Phase.PLAYING


def start_hotseat(state: ClientState) -> None:
    state.placing_atoms = set()
    state.box = None
    _reset_play_state(state)
    state.phase = Phase.PLACING


def toggle_placement_cell(state: ClientState, cell: Tuple[int, int]) -> None:
    if state.phase != Phase.PLACING:
        return
    if cell in state.placing_atoms:
        state.placing_atoms.remove(cell)
    elif len(state.placing_atoms) < state.num_atoms:
        state.placing_atoms.add(cell)


def finish_placement(state: ClientState) -> None:
    if state.phase != Phase.PLACING:
        return
    if len(state.placing_atoms) != state.num_atoms:
        return
    if state.online and state.net is not None:
        state.net.send(proto.place(state.placing_atoms))
        # Hider also builds a local Box so they see their own atoms.
        state.box = Box(
            size=state.size, num_atoms=state.num_atoms,
            atoms=frozenset(state.placing_atoms),
        )
        state.phase = Phase.NET_WATCH
    else:
        state.phase = Phase.HANDOFF


def start_seeking(state: ClientState) -> None:
    if state.phase != Phase.HANDOFF:
        return
    state.box = Box(
        size=state.size, num_atoms=state.num_atoms,
        atoms=frozenset(state.placing_atoms),
    )
    state.phase = Phase.PLAYING


def back_to_menu(state: ClientState) -> None:
    if state.net is not None:
        state.net.close()
        state.net = None
    state.role = None
    state.online = False
    state.net_status = ""
    state.phase = Phase.MENU
    state.box = None
    state.placing_atoms = set()
    _reset_play_state(state)


def _reset_play_state(state: ClientState) -> None:
    state.slot_info = {}
    state.cell_state = {}
    state.next_pair_ord = ord("A")
    state.committed = False
    state.last_ray_lines = []
    state.score_lines = []


# ---------------------- play-phase actions ----------------------

def fire_ray(state: ClientState, slot: int) -> None:
    if state.phase != Phase.PLAYING or state.committed:
        return
    if slot in state.slot_info:
        return
    if state.online and state.net is not None:
        # Server is the source of truth; await the ray reply.
        state.net.send(proto.fire(slot))
        return
    if state.box is None:
        return
    result = state.box.fire_ray(slot)
    _apply_ray_result(state, slot, result.outcome, result.exit)


def _apply_ray_result(state: ClientState, slot: int,
                      outcome: RayOutcome, exit_slot: Optional[int]) -> None:
    if slot in state.slot_info:
        return
    if outcome == RayOutcome.HIT:
        state.slot_info[slot] = SlotInfo(RayOutcome.HIT)
    elif outcome == RayOutcome.REFLECTION:
        state.slot_info[slot] = SlotInfo(RayOutcome.REFLECTION)
    else:  # DETOUR
        assert exit_slot is not None
        label = chr(ord("A") + (state.next_pair_ord - ord("A")) % 26)
        state.next_pair_ord += 1
        state.slot_info[slot] = SlotInfo(RayOutcome.DETOUR, exit_slot, label)
        if exit_slot not in state.slot_info:
            state.slot_info[exit_slot] = SlotInfo(RayOutcome.DETOUR, slot, label)
    info = state.slot_info[slot]
    state.last_ray_lines = _format_ray(slot, outcome, exit_slot,
                                       info.pair_label, state.n)


def cycle_cell(state: ClientState, cell: Tuple[int, int]) -> None:
    if state.phase != Phase.PLAYING or state.committed:
        return
    # In online mode only the seeker marks cells.
    if state.online and state.role != proto.SEEKER:
        return
    cur = state.cell_state.get(cell, "none")
    nxt = {"none": "maybe", "maybe": "definitely", "definitely": "none"}[cur]
    if nxt == "none":
        state.cell_state.pop(cell, None)
    else:
        state.cell_state[cell] = nxt


def request_rematch(state: ClientState) -> None:
    if not state.online or state.net is None:
        return
    if not state.committed or state.rematch_pending:
        return
    state.net.send(proto.rematch())
    state.rematch_pending = True
    state.net_status = "Waiting for opponent to accept rematch..."


def commit(state: ClientState) -> None:
    """Clicked COMMIT. If any '?' cells exist, ask the player what to do."""
    if state.phase != Phase.PLAYING or state.committed:
        return
    has_maybe = any(s == "maybe" for s in state.cell_state.values())
    if has_maybe:
        state.confirming_commit = True
        return
    _do_commit(state, include_maybe=False)


def confirm_commit(state: ClientState, include_maybe: bool) -> None:
    """Resolution of the commit confirmation dialog."""
    if not state.confirming_commit:
        return
    state.confirming_commit = False
    _do_commit(state, include_maybe=include_maybe)


def cancel_commit(state: ClientState) -> None:
    state.confirming_commit = False


def _do_commit(state: ClientState, include_maybe: bool) -> None:
    if include_maybe:
        for cell, s in list(state.cell_state.items()):
            if s == "maybe":
                state.cell_state[cell] = "definitely"
    guesses = [cell for cell, s in state.cell_state.items() if s == "definitely"]
    if state.online and state.net is not None:
        state.net.send(proto.commit(guesses))
        # Server replies with game_over; we finalize scoring then.
        return
    if state.box is None:
        return
    state.committed = True
    correct, wrong = state.box.check_guesses(guesses)
    score = state.markers_used + wrong * WRONG_GUESS_PENALTY
    state.score_lines = [
        f"Correct: {correct}/{state.num_atoms}",
        f"Wrong: {wrong}",
        f"Score: {score}",
    ]


# ---------------------- online: incoming message handler ----------------------

def handle_net_message(state: ClientState, msg: Dict[str, Any]) -> None:
    t = msg.get("type")
    if t == proto.JOINED:
        state.role = msg.get("role")
        if state.role == proto.HIDER:
            state.net_status = "Waiting for seeker to join..."
        else:
            state.net_status = "Connected. Waiting for hider..."
    elif t == proto.OPPONENT_JOINED:
        state.net_status = "Opponent connected."
    elif t == proto.BEGIN_PLACE:
        # Hider starts placing.
        state.phase = Phase.PLACING
        state.placing_atoms = set()
        _reset_play_state(state)
    elif t == proto.BEGIN_SEEK:
        _reset_play_state(state)
        state.net_status = ""
        if state.role == proto.SEEKER:
            state.box = None  # seeker has no ground truth
            state.phase = Phase.PLAYING
        else:
            state.phase = Phase.NET_WATCH
    elif t == proto.RAY:
        slot = msg.get("slot")
        outcome_str = msg.get("outcome")
        exit_slot = msg.get("exit")
        outcome = {
            "hit": RayOutcome.HIT,
            "reflection": RayOutcome.REFLECTION,
            "detour": RayOutcome.DETOUR,
        }.get(outcome_str)
        if outcome is None or not isinstance(slot, int):
            return
        _apply_ray_result(state, slot, outcome,
                          exit_slot if isinstance(exit_slot, int) else None)
    elif t == proto.GAME_OVER:
        atoms = proto.as_cell_list(msg.get("atoms", []))
        guesses = proto.as_cell_list(msg.get("guesses", []))
        state.box = Box(size=state.size, num_atoms=state.num_atoms,
                        atoms=frozenset(atoms))
        # Overlay seeker's guesses so the hider also sees right/wrong.
        state.cell_state = {cell: "definitely" for cell in guesses}
        state.committed = True
        state.rematch_pending = False
        state.net_status = ""
        state.phase = Phase.PLAYING
        state.score_lines = [
            f"Correct: {msg.get('correct')}/{state.num_atoms}",
            f"Wrong: {msg.get('wrong')}",
            f"Score: {msg.get('score')}",
        ]
    elif t == proto.REMATCH_START:
        state.role = msg.get("role")
        _reset_play_state(state)
        state.placing_atoms = set()
        state.box = None
        state.rematch_pending = False
        if state.role == proto.HIDER:
            state.net_status = "Your turn to hide. Place your atoms."
        else:
            state.net_status = "Waiting for hider to place atoms..."
        state.phase = Phase.NET_LOBBY  # BEGIN_PLACE follows for the new hider
    elif t == proto.OPPONENT_LEFT:
        state.net_status = "Opponent left."
    elif t == proto.ERROR:
        state.net_status = f"Server error: {msg.get('message')}"


def pump_net(state: ClientState) -> None:
    if state.net is None:
        return
    for msg in state.net.poll():
        handle_net_message(state, msg)
    if state.net.error and not state.net_status.startswith("Server error"):
        state.net_status = state.net.error


# ---------------------- label helpers ----------------------

def _slot_label(slot: int, n: int) -> str:
    if slot < n:
        return f"top {slot}"
    if slot < 2 * n:
        return f"bottom {slot - n}"
    if slot < 3 * n:
        return f"left {slot - 2 * n}"
    return f"right {slot - 3 * n}"


def _format_ray(slot: int, outcome: RayOutcome, exit_slot: Optional[int],
                label: Optional[str], n: int) -> List[str]:
    entry = _slot_label(slot, n)
    if outcome == RayOutcome.HIT:
        return [f"{entry} -> hit"]
    if outcome == RayOutcome.REFLECTION:
        return [f"{entry} -> reflection"]
    assert exit_slot is not None
    return [f"{entry} -> detour", f"  -> {_slot_label(exit_slot, n)} (pair {label})"]


# ---------------------- event handlers ----------------------

def _handle_menu_click(state: ClientState, pos: Tuple[int, int]) -> None:
    if render.menu_solitaire_rect(state.size).collidepoint(pos):
        start_solitaire(state)
    elif render.menu_hotseat_rect(state.size).collidepoint(pos):
        start_hotseat(state)


def _handle_placement_click(state: ClientState, pos: Tuple[int, int]) -> None:
    if render.placement_done_rect(state.n).collidepoint(pos):
        finish_placement(state)
        return
    cell = render.hit_test_cell(pos, state.n)
    if cell is not None:
        toggle_placement_cell(state, cell)


def _handle_play_click(state: ClientState, pos: Tuple[int, int]) -> None:
    if state.confirming_commit:
        if render.confirm_yes_rect(state.n).collidepoint(pos):
            confirm_commit(state, include_maybe=True)
        elif render.confirm_no_rect(state.n).collidepoint(pos):
            confirm_commit(state, include_maybe=False)
        return  # swallow all other clicks while the dialog is open
    if render.commit_button_rect(state.n).collidepoint(pos):
        if state.committed and state.online:
            request_rematch(state)
        else:
            commit(state)
        return
    edge = render.hit_test_edge(pos, state.n)
    if edge is not None:
        fire_ray(state, edge)
        return
    cell = render.hit_test_cell(pos, state.n)
    if cell is not None:
        cycle_cell(state, cell)


# ---------------------- main loop ----------------------

def new_state(size: int, num_atoms: int, seed: Optional[int]) -> ClientState:
    return ClientState(size=size, num_atoms=num_atoms, seed=seed, phase=Phase.MENU)


def _start_online(state: ClientState, url: str, room: str, host_game: bool) -> None:
    state.online = True
    state.phase = Phase.NET_LOBBY
    state.net_status = f"Connecting to {url}..."
    state.net = NetClient(url)
    role = proto.HOST if host_game else proto.JOIN
    state.net.send(proto.hello(role, room, state.size, state.num_atoms))


def run(size: int = 8, num_atoms: int = 4, seed: Optional[int] = None,
        connect_url: Optional[str] = None, room: Optional[str] = None,
        host_game: bool = False) -> None:
    pg.init()
    pg.display.set_caption("Black Box")
    screen = pg.display.set_mode(render.window_size(size))
    font = pg.font.SysFont("Consolas,Courier", 16)
    font_big = pg.font.SysFont("Consolas,Courier", 22, bold=True)
    font_marker = pg.font.SysFont("Consolas,Courier", 32, bold=True)
    clock = pg.time.Clock()

    state = new_state(size, num_atoms, seed)
    if connect_url is not None and room is not None:
        _start_online(state, f"ws://{connect_url}", room, host_game)

    running = True
    while running:
        pump_net(state)

        for event in pg.event.get():
            if event.type == pg.QUIT:
                running = False
            elif event.type == pg.KEYDOWN:
                if event.key == pg.K_ESCAPE:
                    if state.confirming_commit:
                        cancel_commit(state)
                    elif state.phase == Phase.MENU:
                        running = False
                    else:
                        back_to_menu(state)
                elif event.key == pg.K_n and state.phase != Phase.MENU:
                    back_to_menu(state)
                elif state.phase == Phase.MENU:
                    if event.key == pg.K_1:
                        start_solitaire(state)
                    elif event.key == pg.K_2:
                        start_hotseat(state)
                elif state.phase == Phase.PLACING and event.key == pg.K_RETURN:
                    finish_placement(state)
                elif state.phase == Phase.HANDOFF and event.key == pg.K_SPACE:
                    start_seeking(state)
            elif event.type == pg.MOUSEBUTTONDOWN and event.button == 1:
                if state.phase == Phase.MENU:
                    _handle_menu_click(state, event.pos)
                elif state.phase == Phase.PLACING:
                    _handle_placement_click(state, event.pos)
                elif state.phase == Phase.HANDOFF:
                    start_seeking(state)
                elif state.phase == Phase.PLAYING:
                    _handle_play_click(state, event.pos)

        screen.fill(render.BG)
        if state.phase == Phase.MENU:
            render.draw_menu(screen, font_big, font, state.size, state.num_atoms)
        elif state.phase == Phase.PLACING:
            render.draw_board(screen, state.n)
            render.draw_placement(screen, font, font_big,
                                  state.placing_atoms, state.num_atoms, state.n)
        elif state.phase == Phase.HANDOFF:
            render.draw_handoff(screen, font_big)
        elif state.phase == Phase.NET_LOBBY:
            render.draw_net_lobby(screen, font_big, font, state.net_status)
        elif state.phase in (Phase.PLAYING, Phase.NET_WATCH):
            render.draw_board(screen, state.n)
            render.draw_slot_labels(screen, font, state.n)
            render.draw_ray_labels(screen, font_big, state.slot_info, state.n)

            if state.phase == Phase.NET_WATCH and state.box is not None:
                # Hider always sees their own atoms.
                render.draw_atoms(screen, state.box.atoms, state.n)
            else:
                render.draw_cell_markers(screen, font_marker, state.cell_state)

            if state.committed and state.box is not None:
                render.draw_reveal(screen, state.box.atoms, state.cell_state, state.n)

            render.draw_panel(
                screen, font, font_big, state.n,
                num_atoms=state.num_atoms,
                markers_used=state.markers_used,
                last_ray_lines=state.last_ray_lines,
                committed=state.committed,
                score_lines=state.score_lines,
                role=state.role,
                net_status=state.net_status,
                online=state.online,
                rematch_pending=state.rematch_pending,
            )

            if state.confirming_commit:
                render.draw_commit_confirm(screen, font_big, font, state.n)

        pg.display.flip()
        clock.tick(60)

    if state.net is not None:
        state.net.close()
    pg.quit()


def main() -> None:
    p = argparse.ArgumentParser(description="Black Box")
    p.add_argument("--size", type=int, default=8)
    p.add_argument("--atoms", type=int, default=4)
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--connect", metavar="HOST:PORT",
                   help="connect to a server for online play")
    p.add_argument("--room", help="room name (required with --connect)")
    p.add_argument("--host-game", action="store_true",
                   help="create the room and play as the hider "
                        "(otherwise join an existing room as the seeker)")
    args = p.parse_args()
    if args.connect and not args.room:
        p.error("--connect requires --room")
    run(size=args.size, num_atoms=args.atoms, seed=args.seed,
        connect_url=args.connect, room=args.room, host_game=args.host_game)


if __name__ == "__main__":
    main()
