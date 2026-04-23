"""Tests for client state transitions and geometry.

We don't render pixels here (no display needed); we exercise coordinate math
and the pure state-mutation functions from client.main.
"""

import os

import pytest

# Pygame needs a "video driver". Use the dummy one for headless test runs.
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame as pg  # noqa: E402

from client import render  # noqa: E402
from client.main import (  # noqa: E402
    ClientState,
    Phase,
    back_to_menu,
    cancel_commit,
    commit,
    confirm_commit,
    cycle_cell,
    finish_placement,
    fire_ray,
    new_state,
    start_hotseat,
    start_seeking,
    start_solitaire,
    toggle_placement_cell,
)
from game.board import Box  # noqa: E402
from game.rules import RayOutcome  # noqa: E402


# Pygame Rect needs init for some platforms; safe to call repeatedly.
pg.init()


def _state_with_atoms(size, atoms):
    box = Box(size=size, num_atoms=len(atoms), atoms=frozenset(atoms))
    return ClientState(
        size=size,
        num_atoms=len(atoms),
        box=box,
        phase=Phase.PLAYING,
    )


# ---------------------- geometry ----------------------

def test_edge_rects_do_not_overlap_interior_cells():
    n = 8
    for slot in range(4 * n):
        er = render.edge_rect(slot, n)
        for r in range(n):
            for c in range(n):
                assert not er.colliderect(render.cell_rect(r, c))


def test_hit_test_cell_roundtrip():
    n = 6
    for r in range(n):
        for c in range(n):
            center = render.cell_rect(r, c).center
            assert render.hit_test_cell(center, n) == (r, c)


def test_hit_test_edge_roundtrip():
    n = 5
    for slot in range(4 * n):
        center = render.edge_rect(slot, n).center
        assert render.hit_test_edge(center, n) == slot


# ---------------------- client state transitions ----------------------

def test_cycle_cell_three_states_then_clears():
    state = _state_with_atoms(4, [(0, 0), (2, 2)])
    cycle_cell(state, (1, 1))
    assert state.cell_state[(1, 1)] == "maybe"
    cycle_cell(state, (1, 1))
    assert state.cell_state[(1, 1)] == "definitely"
    cycle_cell(state, (1, 1))
    assert (1, 1) not in state.cell_state


def test_fire_ray_hit_records_slot_info():
    state = _state_with_atoms(8, [(3, 0), (5, 5), (1, 4), (7, 2)])
    fire_ray(state, 0)  # top col 0 -> hits atom at (3, 0)
    assert 0 in state.slot_info
    assert state.slot_info[0].outcome == RayOutcome.HIT
    assert state.markers_used == 1


def test_fire_ray_detour_labels_both_ends():
    # Atom at (3, 3) causes a single-deflection detour when firing top col 2:
    # ray turns west at row 2, exits left row 2 = slot 2*8 + 2 = 18.
    state = _state_with_atoms(8, [(3, 3), (0, 7), (5, 1), (6, 6)])
    fire_ray(state, 2)
    assert 2 in state.slot_info and 18 in state.slot_info
    assert state.slot_info[2].pair_label == state.slot_info[18].pair_label == "A"
    assert state.markers_used == 2


def test_fire_ray_noop_when_slot_already_marked():
    state = _state_with_atoms(8, [(3, 3), (0, 7), (5, 1), (6, 6)])
    fire_ray(state, 2)  # detour to slot 18
    before = dict(state.slot_info)
    fire_ray(state, 18)  # already marked as exit -> no-op
    assert state.slot_info == before


def test_commit_scores_wrong_guesses():
    state = _state_with_atoms(4, [(0, 0), (2, 2)])
    # Two definites, one maybe. With a "?" present, commit opens the dialog
    # and waits for confirmation. We answer "No" -> only "!" cells count.
    cycle_cell(state, (0, 0)); cycle_cell(state, (0, 0))   # -> definitely
    cycle_cell(state, (3, 3)); cycle_cell(state, (3, 3))   # -> definitely (wrong)
    cycle_cell(state, (1, 1))                               # -> maybe
    commit(state)
    assert state.confirming_commit and not state.committed
    confirm_commit(state, include_maybe=False)
    assert not state.confirming_commit
    assert state.committed
    assert any("Correct: 1/2" in line for line in state.score_lines)
    # Markers=0 (no rays fired) + 1 wrong * 5 = 5
    assert any("Score: 5" in line for line in state.score_lines)


def test_commit_without_maybe_skips_dialog():
    state = _state_with_atoms(4, [(0, 0), (2, 2)])
    cycle_cell(state, (0, 0)); cycle_cell(state, (0, 0))   # -> definitely
    commit(state)
    # No "?" cells => no dialog, commit happens immediately.
    assert not state.confirming_commit
    assert state.committed


def test_confirm_commit_yes_promotes_maybe_to_definitely():
    state = _state_with_atoms(4, [(0, 0), (2, 2)])
    cycle_cell(state, (0, 0)); cycle_cell(state, (0, 0))   # definitely (correct)
    cycle_cell(state, (2, 2))                               # maybe (correct if promoted)
    cycle_cell(state, (3, 3))                               # maybe (wrong if promoted)
    commit(state)
    assert state.confirming_commit
    confirm_commit(state, include_maybe=True)
    assert state.committed
    # 2 correct out of 2; 1 wrong.
    assert any("Correct: 2/2" in line for line in state.score_lines)
    assert any("Wrong: 1" in line for line in state.score_lines)


def test_cancel_commit_keeps_game_live():
    state = _state_with_atoms(4, [(0, 0), (2, 2)])
    cycle_cell(state, (0, 0)); cycle_cell(state, (0, 0))
    cycle_cell(state, (1, 1))
    commit(state)
    assert state.confirming_commit
    cancel_commit(state)
    assert not state.confirming_commit
    assert not state.committed


def test_no_actions_accepted_after_commit():
    state = _state_with_atoms(4, [(0, 0), (2, 2)])
    commit(state)
    fire_ray(state, 0)
    cycle_cell(state, (1, 1))
    assert state.slot_info == {}
    assert state.cell_state == {}


def test_new_state_with_seed_is_reproducible():
    s1 = new_state(size=8, num_atoms=4, seed=123)
    s2 = new_state(size=8, num_atoms=4, seed=123)
    start_solitaire(s1)
    start_solitaire(s2)
    assert s1.box.atoms == s2.box.atoms


# ---------------------- phase transitions ----------------------

def test_new_state_starts_in_menu():
    s = new_state(size=8, num_atoms=4, seed=None)
    assert s.phase == Phase.MENU
    assert s.box is None


def test_start_solitaire_creates_box_and_enters_playing():
    s = new_state(size=6, num_atoms=3, seed=7)
    start_solitaire(s)
    assert s.phase == Phase.PLAYING
    assert s.box is not None
    assert len(s.box.atoms) == 3


def test_start_hotseat_enters_placing_with_no_box():
    s = new_state(size=6, num_atoms=3, seed=None)
    start_hotseat(s)
    assert s.phase == Phase.PLACING
    assert s.box is None
    assert s.placing_atoms == set()


def test_toggle_placement_cell_respects_cap_and_removes_on_repeat():
    s = new_state(size=4, num_atoms=2, seed=None)
    start_hotseat(s)
    toggle_placement_cell(s, (0, 0))
    toggle_placement_cell(s, (1, 1))
    toggle_placement_cell(s, (2, 2))  # over cap, ignored
    assert s.placing_atoms == {(0, 0), (1, 1)}
    toggle_placement_cell(s, (0, 0))  # remove
    assert s.placing_atoms == {(1, 1)}


def test_finish_placement_requires_exact_count():
    s = new_state(size=4, num_atoms=2, seed=None)
    start_hotseat(s)
    toggle_placement_cell(s, (0, 0))
    finish_placement(s)
    assert s.phase == Phase.PLACING  # not enough atoms
    toggle_placement_cell(s, (1, 1))
    finish_placement(s)
    assert s.phase == Phase.HANDOFF


def test_start_seeking_builds_box_from_placement():
    s = new_state(size=4, num_atoms=2, seed=None)
    start_hotseat(s)
    toggle_placement_cell(s, (0, 0))
    toggle_placement_cell(s, (3, 3))
    finish_placement(s)
    start_seeking(s)
    assert s.phase == Phase.PLAYING
    assert s.box is not None
    assert s.box.atoms == frozenset({(0, 0), (3, 3)})


def test_back_to_menu_resets_state():
    s = new_state(size=4, num_atoms=2, seed=None)
    start_solitaire(s)
    fire_ray(s, 0)
    cycle_cell(s, (1, 1))
    back_to_menu(s)
    assert s.phase == Phase.MENU
    assert s.box is None
    assert s.slot_info == {}
    assert s.cell_state == {}
    assert s.placing_atoms == set()


def test_play_actions_noop_outside_playing_phase():
    s = new_state(size=4, num_atoms=2, seed=None)
    # MENU phase
    fire_ray(s, 0)
    cycle_cell(s, (1, 1))
    commit(s)
    assert s.slot_info == {}
    assert s.cell_state == {}
    assert not s.committed
