"""Gymnasium environment wrapping a Black Box puzzle for RL.

Flat Discrete action space:
    [0 .. 4N)             fire a ray from that edge slot
    [4N .. 4N + N²)       toggle a guess marker at cell index (row-major)
    4N + N²               commit guesses and end the episode

Rewards:
    -1 per new edge marker a ray adds (detour adds 2 markers, hit/reflection 1).
    -5 per wrong guess at episode end.
    Higher reward (less negative) = better, matching Gymnasium convention.

Observation is a Dict of arrays — the seeker's visible state only.
"""

from __future__ import annotations

import random as _random
from typing import Any, Dict, Optional, SupportsFloat, Tuple

import gymnasium as gym
import numpy as np
from gymnasium import spaces

from game.board import Box
from game.rules import RayOutcome, WRONG_GUESS_PENALTY


# Encoding for the `ray_outcome` array in observations.
_UNFIRED = 0
_HIT = 1
_REFLECTION = 2
_DETOUR = 3
_OUTCOME_CODE = {
    RayOutcome.HIT: _HIT,
    RayOutcome.REFLECTION: _REFLECTION,
    RayOutcome.DETOUR: _DETOUR,
}


class BlackBoxEnv(gym.Env):
    """Single-agent (seeker) Black Box environment.

    The environment owns the hidden `Box` — atoms are placed on `reset()` and
    are never exposed in the observation. Configure with `size` and `num_atoms`.
    """

    metadata = {"render_modes": ["human"]}

    def __init__(
        self,
        size: int = 8,
        num_atoms: int = 4,
        render_mode: Optional[str] = None,
    ) -> None:
        super().__init__()
        self.size = size
        self.num_atoms = num_atoms
        self.render_mode = render_mode

        n_edges = 4 * size
        n_cells = size * size
        self._n_edges = n_edges
        self._n_cells = n_cells
        self._commit_action = n_edges + n_cells

        self.action_space = spaces.Discrete(n_edges + n_cells + 1)
        self.observation_space = spaces.Dict({
            "ray_outcome": spaces.Box(low=0, high=3, shape=(n_edges,), dtype=np.int8),
            "ray_partner": spaces.Box(low=-1, high=n_edges - 1, shape=(n_edges,), dtype=np.int16),
            "guesses": spaces.Box(low=0, high=1, shape=(size, size), dtype=np.int8),
            "markers_used": spaces.Box(low=0, high=n_edges, shape=(1,), dtype=np.int32),
        })

        self.box: Optional[Box] = None
        self._ray_outcome: Optional[np.ndarray] = None
        self._ray_partner: Optional[np.ndarray] = None
        self._guesses: Optional[np.ndarray] = None
        self._markers: Optional[set] = None
        # Once the agent toggles any cell, it transitions to the guessing phase
        # and ray actions become no-ops. This separates probing from guessing.
        self._marking_phase: bool = False

    def reset(
        self,
        *,
        seed: Optional[int] = None,
        options: Optional[Dict[str, Any]] = None,
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        super().reset(seed=seed)
        rng = _random.Random(int(self.np_random.integers(0, 2**63 - 1)))

        if options and "atoms" in options:
            self.box = Box(
                size=self.size,
                num_atoms=self.num_atoms,
                atoms=frozenset(tuple(c) for c in options["atoms"]),
            )
        else:
            self.box = Box.random(size=self.size, num_atoms=self.num_atoms, rng=rng)

        self._ray_outcome = np.zeros(self._n_edges, dtype=np.int8)
        self._ray_partner = np.full(self._n_edges, -1, dtype=np.int16)
        self._guesses = np.zeros((self.size, self.size), dtype=np.int8)
        self._markers = set()
        self._marking_phase = False

        return self._obs(), {"num_atoms": self.num_atoms, "size": self.size}

    def step(
        self, action: int
    ) -> Tuple[Dict[str, Any], SupportsFloat, bool, bool, Dict[str, Any]]:
        assert self.box is not None, "call reset() before step()"
        a = int(action)
        if a < self._n_edges:
            return self._fire_ray(a)
        if a < self._n_edges + self._n_cells:
            return self._toggle_guess(a - self._n_edges)
        if a == self._commit_action:
            return self._commit()
        raise ValueError(f"action {a} out of range")

    # ------------------------- action handlers -------------------------

    def _fire_ray(self, slot: int) -> Tuple[Dict[str, Any], float, bool, bool, Dict[str, Any]]:
        # Rays are locked once the agent has started marking cells.
        if self._marking_phase:
            return self._obs(), 0.0, False, False, {"invalid": "rays locked after marking"}
        # Re-firing a slot is a no-op (the marker is already placed).
        if self._ray_outcome[slot] != _UNFIRED:
            return self._obs(), 0.0, False, False, {"noop": True}

        result = self.box.fire_ray(slot)
        self._ray_outcome[slot] = _OUTCOME_CODE[result.outcome]

        new_markers = 0
        if slot not in self._markers:
            self._markers.add(slot)
            new_markers += 1

        if result.outcome == RayOutcome.DETOUR:
            assert result.exit is not None
            self._ray_partner[slot] = result.exit
            if self._ray_outcome[result.exit] == _UNFIRED:
                self._ray_outcome[result.exit] = _DETOUR
                self._ray_partner[result.exit] = slot
            if result.exit not in self._markers:
                self._markers.add(result.exit)
                new_markers += 1

        return (
            self._obs(),
            -float(new_markers),
            False,
            False,
            {"outcome": result.outcome.value, "exit": result.exit},
        )

    def _toggle_guess(self, cell_index: int) -> Tuple[Dict[str, Any], float, bool, bool, Dict[str, Any]]:
        r, c = divmod(cell_index, self.size)
        self._guesses[r, c] = 1 - self._guesses[r, c]
        self._marking_phase = True  # rays are locked from here on
        return self._obs(), 0.0, False, False, {}

    def _commit(self) -> Tuple[Dict[str, Any], float, bool, bool, Dict[str, Any]]:
        guesses = [
            (int(r), int(c))
            for r in range(self.size)
            for c in range(self.size)
            if self._guesses[r, c] == 1
        ]
        correct, wrong = self.box.check_guesses(guesses)
        total_score = len(self._markers) + wrong * WRONG_GUESS_PENALTY
        return (
            self._obs(),
            -float(wrong * WRONG_GUESS_PENALTY),
            True,
            False,
            {
                "correct": correct,
                "wrong": wrong,
                "markers_used": len(self._markers),
                "total_score": total_score,
            },
        )

    # ------------------------- helpers -------------------------

    def _obs(self) -> Dict[str, Any]:
        return {
            "ray_outcome": self._ray_outcome.copy(),
            "ray_partner": self._ray_partner.copy(),
            "guesses": self._guesses.copy(),
            "markers_used": np.array([len(self._markers)], dtype=np.int32),
        }

    def render(self) -> None:
        if self.render_mode != "human" or self.box is None:
            return
        for r in range(self.size):
            row = []
            for c in range(self.size):
                is_atom = (r, c) in self.box.atoms
                guessed = self._guesses[r, c] == 1
                if is_atom and guessed:
                    row.append("●")  # correctly guessed atom
                elif is_atom:
                    row.append("○")  # hidden atom (not guessed)
                elif guessed:
                    row.append("?")  # wrong guess
                else:
                    row.append(".")
            print(" ".join(row))
