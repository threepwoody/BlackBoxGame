"""Box: a single Black Box puzzle's state (grid size, atoms)."""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import FrozenSet, Iterable, Optional, Tuple

from game.rules import RayResult, WRONG_GUESS_PENALTY, trace_ray

Cell = Tuple[int, int]


@dataclass(frozen=True)
class Box:
    """An N×N grid with a fixed set of hidden atoms.

    `atoms` is the ground truth only the "hider" or the environment knows.
    The "seeker" interacts by firing rays and (at the end) submitting guesses.
    """
    size: int
    num_atoms: int
    atoms: FrozenSet[Cell]

    def __post_init__(self) -> None:
        if self.size < 2:
            raise ValueError("size must be >= 2")
        if not 1 <= self.num_atoms <= self.size * self.size:
            raise ValueError("num_atoms out of range")
        if len(self.atoms) != self.num_atoms:
            raise ValueError(f"expected {self.num_atoms} atoms, got {len(self.atoms)}")
        for (r, c) in self.atoms:
            if not (0 <= r < self.size and 0 <= c < self.size):
                raise ValueError(f"atom ({r},{c}) outside {self.size}×{self.size} grid")

    @classmethod
    def random(
        cls,
        size: int = 8,
        num_atoms: int = 4,
        rng: Optional[random.Random] = None,
    ) -> "Box":
        rng = rng if rng is not None else random.Random()
        cells = [(r, c) for r in range(size) for c in range(size)]
        chosen = rng.sample(cells, num_atoms)
        return cls(size=size, num_atoms=num_atoms, atoms=frozenset(chosen))

    def fire_ray(self, slot: int) -> RayResult:
        return trace_ray(slot, self.atoms, self.size)

    def check_guesses(self, guesses: Iterable[Cell]) -> Tuple[int, int]:
        """Return (correct, wrong) guess counts against the hidden atoms."""
        g = frozenset(guesses)
        correct = len(g & self.atoms)
        wrong = len(g - self.atoms)
        return correct, wrong

    def score(self, markers_used: int, guesses: Iterable[Cell]) -> int:
        """Total score (lower is better): markers used + 5 per wrong guess."""
        _, wrong = self.check_guesses(guesses)
        return markers_used + wrong * WRONG_GUESS_PENALTY
