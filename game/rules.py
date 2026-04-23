"""Ray-tracing and scoring for Black Box.

Pure functions only — no state, no I/O. The ray tracer walks one cell at a
time; at each step it checks the target cell for a hit and the two
"shoulder" cells perpendicular to the direction of travel:

    - atom on target            -> HIT
    - atom on one shoulder      -> 90° deflection (or reflection on entry)
    - atoms on both shoulders   -> reverse direction (reflection)

Edge slot numbering for an N×N board (4N slots total):
    0        .. N-1       top,    col 0..N-1   (ray heads down)
    N        .. 2N-1      bottom, col 0..N-1   (ray heads up)
    2N       .. 3N-1      left,   row 0..N-1   (ray heads right)
    3N       .. 4N-1      right,  row 0..N-1   (ray heads left)
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import FrozenSet, Optional, Tuple


# Parker Brothers scoring: 1 point per marker used, 5 points per wrong guess.
WRONG_GUESS_PENALTY = 5

Cell = Tuple[int, int]
Direction = Tuple[int, int]


class RayOutcome(str, Enum):
    HIT = "hit"
    REFLECTION = "reflection"
    DETOUR = "detour"


@dataclass(frozen=True)
class RayResult:
    outcome: RayOutcome
    entry: int
    exit: Optional[int]  # None on hit; equals entry on reflection


def slot_to_entry(slot: int, size: int) -> Tuple[int, int, int, int]:
    """Return (row, col, dr, dc) — the first interior cell and inward direction."""
    n = size
    if not 0 <= slot < 4 * n:
        raise ValueError(f"slot {slot} out of range [0, {4 * n})")
    if slot < n:            # top, heading down
        return 0, slot, 1, 0
    if slot < 2 * n:        # bottom, heading up
        return n - 1, slot - n, -1, 0
    if slot < 3 * n:        # left, heading right
        return slot - 2 * n, 0, 0, 1
    # right, heading left
    return slot - 3 * n, n - 1, 0, -1


def cell_and_dir_to_slot(r: int, c: int, dr: int, dc: int, size: int) -> int:
    """Inverse of slot_to_entry: edge cell + outbound direction -> slot.

    Used to label the exit slot of a ray leaving the grid.
    """
    n = size
    if dr == -1 and r == 0:
        return c
    if dr == 1 and r == n - 1:
        return n + c
    if dc == 1 and c == n - 1:
        return 3 * n + r
    if dc == -1 and c == 0:
        return 2 * n + r
    raise ValueError(f"cell ({r},{c}) dir ({dr},{dc}) does not exit grid of size {n}")


def rotate_cw(d: Direction) -> Direction:
    """Rotate direction 90° clockwise in (row, col) space."""
    dr, dc = d
    return dc, -dr


def rotate_ccw(d: Direction) -> Direction:
    """Rotate direction 90° counter-clockwise in (row, col) space."""
    dr, dc = d
    return -dc, dr


def trace_ray(entry_slot: int, atoms: FrozenSet[Cell], size: int) -> RayResult:
    r, c, dr, dc = slot_to_entry(entry_slot, size)

    # Entry: atom on the first cell = hit; atom adjacent perpendicular = edge reflection.
    if (r, c) in atoms:
        return RayResult(RayOutcome.HIT, entry_slot, None)
    l_dr, l_dc = rotate_ccw((dr, dc))
    r_dr, r_dc = rotate_cw((dr, dc))
    if (r + l_dr, c + l_dc) in atoms or (r + r_dr, c + r_dc) in atoms:
        return RayResult(RayOutcome.REFLECTION, entry_slot, entry_slot)

    while True:
        nr, nc = r + dr, c + dc

        # Exit?
        if not (0 <= nr < size and 0 <= nc < size):
            exit_slot = cell_and_dir_to_slot(r, c, dr, dc, size)
            if exit_slot == entry_slot:
                return RayResult(RayOutcome.REFLECTION, entry_slot, entry_slot)
            return RayResult(RayOutcome.DETOUR, entry_slot, exit_slot)

        # Hit on next cell?
        if (nr, nc) in atoms:
            return RayResult(RayOutcome.HIT, entry_slot, None)

        # Shoulders of the target cell, perpendicular to (dr, dc).
        l_dr, l_dc = rotate_ccw((dr, dc))
        r_dr, r_dc = rotate_cw((dr, dc))
        left_atom = (nr + l_dr, nc + l_dc) in atoms
        right_atom = (nr + r_dr, nc + r_dc) in atoms

        if left_atom and right_atom:
            dr, dc = -dr, -dc  # both shoulders: reverse
        elif left_atom:
            dr, dc = rotate_cw((dr, dc))   # atom on left pushes ray right
        elif right_atom:
            dr, dc = rotate_ccw((dr, dc))  # atom on right pushes ray left
        else:
            r, c = nr, nc  # clear path: advance


def ray_cost(result: RayResult) -> int:
    """Markers a ray adds to the used-markers set: 2 for a detour, 1 otherwise."""
    return 2 if result.outcome == RayOutcome.DETOUR else 1
