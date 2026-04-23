"""Unit tests for ray tracing, Box, and the Gymnasium environment."""

import random

import numpy as np
import pytest

from game.board import Box
from game.env import BlackBoxEnv
from game.rules import (
    RayOutcome,
    cell_and_dir_to_slot,
    rotate_ccw,
    rotate_cw,
    slot_to_entry,
    trace_ray,
)


# ---------------------- slot arithmetic ----------------------

@pytest.mark.parametrize("n", [4, 8, 12])
def test_slot_roundtrip(n):
    """slot -> (cell, inward dir) -> reverse that dir -> same slot."""
    for slot in range(4 * n):
        r, c, dr, dc = slot_to_entry(slot, n)
        assert cell_and_dir_to_slot(r, c, -dr, -dc, n) == slot


def test_rotate_cw_four_times_identity():
    d = (1, 0)
    for _ in range(4):
        d = rotate_cw(d)
    assert d == (1, 0)


def test_rotate_cw_ccw_inverse():
    for d in [(1, 0), (-1, 0), (0, 1), (0, -1)]:
        assert rotate_cw(rotate_ccw(d)) == d


# ---------------------- ray tracing: core outcomes ----------------------

def test_empty_grid_passes_straight_through():
    atoms = frozenset()
    r = trace_ray(0, atoms, 8)  # top col 0 -> bottom col 0 (slot 8)
    assert r.outcome == RayOutcome.DETOUR
    assert r.exit == 8


def test_direct_hit():
    atoms = frozenset({(3, 0)})
    r = trace_ray(0, atoms, 8)
    assert r.outcome == RayOutcome.HIT
    assert r.exit is None


def test_hit_on_entry_cell():
    atoms = frozenset({(0, 5)})
    r = trace_ray(5, atoms, 8)
    assert r.outcome == RayOutcome.HIT


def test_edge_reflection_left_shoulder():
    # Atom at (0, 1) is immediately beside the entry of slot 0 (top col 0).
    atoms = frozenset({(0, 1)})
    r = trace_ray(0, atoms, 8)
    assert r.outcome == RayOutcome.REFLECTION
    assert r.exit == 0


def test_edge_reflection_right_shoulder():
    # Atom at (0, 1) sits beside slot 2 (top col 2) on the other shoulder.
    atoms = frozenset({(0, 1)})
    r = trace_ray(2, atoms, 8)
    assert r.outcome == RayOutcome.REFLECTION


def test_edge_reflection_from_left_side():
    # Firing from the left edge row 0 with an atom at (1, 0): edge reflection.
    atoms = frozenset({(1, 0)})
    r = trace_ray(2 * 8 + 0, atoms, 8)  # left, row 0
    assert r.outcome == RayOutcome.REFLECTION


# ---------------------- ray tracing: deflections ----------------------

def test_single_deflection():
    """Atom at (3,3); ray from top col 2 deflects right and exits left side."""
    atoms = frozenset({(3, 3)})
    n = 8
    r = trace_ray(2, atoms, n)  # top col 2
    assert r.outcome == RayOutcome.DETOUR
    # ray turns west at row 2, walks out through left row 2 -> slot 2n + 2
    assert r.exit == 2 * n + 2


def test_mirrored_deflection():
    """Mirror of the above: atom at (3,4); ray from top col 5 -> right side."""
    atoms = frozenset({(3, 4)})
    n = 8
    r = trace_ray(5, atoms, n)
    assert r.outcome == RayOutcome.DETOUR
    # ray turns east at row 2, exits right side row 2 -> slot 3n + 2
    assert r.exit == 3 * n + 2


# ---------------------- ray tracing: reflections in the grid ----------------------

def test_double_shoulder_reflection_in_grid():
    """Both shoulders of (3,2) hold atoms: ray reverses and exits where it entered."""
    atoms = frozenset({(3, 1), (3, 3)})
    r = trace_ray(2, atoms, 8)
    assert r.outcome == RayOutcome.REFLECTION
    assert r.exit == 2


# ---------------------- Box ----------------------

def test_box_validation():
    with pytest.raises(ValueError):
        Box(size=1, num_atoms=1, atoms=frozenset({(0, 0)}))
    with pytest.raises(ValueError):
        Box(size=4, num_atoms=3, atoms=frozenset({(0, 0), (1, 1)}))  # wrong count
    with pytest.raises(ValueError):
        Box(size=4, num_atoms=1, atoms=frozenset({(4, 4)}))  # out of range


def test_box_random_placement_reproducible():
    rng1 = random.Random(42)
    rng2 = random.Random(42)
    b1 = Box.random(size=8, num_atoms=4, rng=rng1)
    b2 = Box.random(size=8, num_atoms=4, rng=rng2)
    assert b1.atoms == b2.atoms
    assert len(b1.atoms) == 4


def test_box_check_guesses():
    b = Box(size=4, num_atoms=3, atoms=frozenset({(0, 0), (1, 1), (2, 2)}))
    correct, wrong = b.check_guesses([(0, 0), (1, 1), (3, 3)])
    assert correct == 2
    assert wrong == 1


def test_box_score_formula():
    b = Box(size=4, num_atoms=2, atoms=frozenset({(0, 0), (1, 1)}))
    # 5 markers used, 1 wrong guess -> 5 + 5 = 10
    assert b.score(markers_used=5, guesses=[(0, 0), (3, 3)]) == 10


# ---------------------- BlackBoxEnv ----------------------

def test_env_reset_observation_shape():
    env = BlackBoxEnv(size=8, num_atoms=4)
    obs, info = env.reset(seed=0)
    assert obs["ray_outcome"].shape == (32,)
    assert obs["ray_partner"].shape == (32,)
    assert obs["guesses"].shape == (8, 8)
    assert obs["markers_used"].shape == (1,)
    assert info["num_atoms"] == 4


def test_env_fire_ray_updates_observation_and_reward():
    env = BlackBoxEnv(size=8, num_atoms=4)
    env.reset(seed=0, options={"atoms": [(0, 1), (3, 4), (5, 2), (7, 7)]})
    # Slot 0: atom at (0, 1) is beside entry (0, 0) -> reflection (1 marker, -1 reward).
    obs, reward, term, trunc, info = env.step(0)
    assert info["outcome"] == "reflection"
    assert reward == -1.0
    assert not term
    assert obs["ray_outcome"][0] == 2  # REFLECTION
    assert int(obs["markers_used"][0]) == 1


def test_env_commit_ends_episode_and_scores_wrong_guesses():
    env = BlackBoxEnv(size=4, num_atoms=2)
    env.reset(seed=0, options={"atoms": [(0, 0), (2, 2)]})
    # Toggle one correct, one wrong guess.
    env.step(4 * 4 + 0 * 4 + 0)  # guess (0, 0) -> correct
    env.step(4 * 4 + 3 * 4 + 3)  # guess (3, 3) -> wrong
    obs, reward, term, trunc, info = env.step(4 * 4 + 4 * 4)  # commit
    assert term
    assert info["correct"] == 1
    assert info["wrong"] == 1
    assert reward == -5.0  # one wrong guess * WRONG_GUESS_PENALTY


def test_env_action_space_size_matches_spec():
    env = BlackBoxEnv(size=8, num_atoms=4)
    # 4N edges + N^2 cells + 1 commit = 32 + 64 + 1 = 97
    assert env.action_space.n == 97


def test_env_rays_locked_after_first_mark():
    """Once a cell is toggled, ray actions become no-ops."""
    env = BlackBoxEnv(size=4, num_atoms=2)
    env.reset(seed=0, options={"atoms": [(0, 0), (2, 2)]})
    # Fire one ray: should work.
    _, r1, _, _, info1 = env.step(0)
    assert "invalid" not in info1
    # Toggle a cell: enters marking phase.
    env.step(4 * 4 + 1 * 4 + 1)
    # Fire another ray: should be a no-op, flagged as invalid.
    obs_before = env._ray_outcome.copy()
    _, r2, _, _, info2 = env.step(1)
    assert info2.get("invalid") == "rays locked after marking"
    assert r2 == 0.0
    # Ray state did not change.
    assert np.array_equal(env._ray_outcome, obs_before)
