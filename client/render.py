"""Drawing helpers and hit-testing for the Black Box Pygame client.

The board is drawn as an (N+2)×(N+2) grid of cells: an (N×N) interior with a
one-cell frame of 32 edge slots around it. Coordinates are in screen pixels.
"""

from __future__ import annotations

from typing import Dict, Optional, Tuple

import pygame as pg

from game.rules import RayOutcome


CELL_SIZE = 60
MARGIN = 20
PANEL_WIDTH = 230

# Palette
BG = (245, 245, 240)
GRID_LINE = (90, 90, 90)
EDGE_BG = (220, 220, 220)
CELL_BG = (255, 255, 255)
TEXT = (40, 40, 40)
HIT_COLOR = (200, 50, 50)
REFLECTION_COLOR = (70, 70, 200)
MAYBE_COLOR = (140, 140, 140)
DEFINITELY_COLOR = (20, 20, 20)
ATOM_CORRECT = (60, 180, 60)
ATOM_MISSED = (120, 120, 120)
ATOM_WRONG = (210, 60, 60)
BUTTON_ACTIVE = (60, 120, 200)
BUTTON_DISABLED = (160, 160, 160)

PAIR_COLORS = [
    (200, 50, 50), (50, 100, 200), (40, 150, 70), (170, 80, 190),
    (230, 140, 40), (40, 160, 160), (220, 120, 180), (130, 80, 40),
    (150, 150, 40), (30, 40, 120), (180, 90, 90), (90, 90, 90),
]


# ---------------------- geometry ----------------------

def window_size(n: int) -> Tuple[int, int]:
    width = MARGIN + (n + 2) * CELL_SIZE + MARGIN + PANEL_WIDTH + MARGIN
    height = MARGIN + (n + 2) * CELL_SIZE + MARGIN
    return width, height


def cell_rect(r: int, c: int) -> pg.Rect:
    """Interior grid cell (0-indexed)."""
    x = MARGIN + (c + 1) * CELL_SIZE
    y = MARGIN + (r + 1) * CELL_SIZE
    return pg.Rect(x, y, CELL_SIZE, CELL_SIZE)


def edge_rect(slot: int, n: int) -> pg.Rect:
    """Edge slot (0..4N-1); same numbering as game.rules.slot_to_entry."""
    if slot < n:                                # top
        return pg.Rect(MARGIN + (slot + 1) * CELL_SIZE, MARGIN,
                       CELL_SIZE, CELL_SIZE)
    if slot < 2 * n:                            # bottom
        return pg.Rect(MARGIN + (slot - n + 1) * CELL_SIZE,
                       MARGIN + (n + 1) * CELL_SIZE, CELL_SIZE, CELL_SIZE)
    if slot < 3 * n:                            # left
        return pg.Rect(MARGIN, MARGIN + (slot - 2 * n + 1) * CELL_SIZE,
                       CELL_SIZE, CELL_SIZE)
    # right
    return pg.Rect(MARGIN + (n + 1) * CELL_SIZE,
                   MARGIN + (slot - 3 * n + 1) * CELL_SIZE, CELL_SIZE, CELL_SIZE)


def commit_button_rect(n: int) -> pg.Rect:
    panel_x = MARGIN + (n + 2) * CELL_SIZE + MARGIN
    y = MARGIN + (n + 2) * CELL_SIZE - 160
    return pg.Rect(panel_x + 30, y, PANEL_WIDTH - 60, 50)


def _dialog_rect(n: int) -> pg.Rect:
    w, h = window_size(n)
    dw, dh = 460, 200
    return pg.Rect((w - dw) // 2, (h - dh) // 2, dw, dh)


def confirm_yes_rect(n: int) -> pg.Rect:
    box = _dialog_rect(n)
    bw, bh = 180, 50
    return pg.Rect(box.left + 30, box.bottom - bh - 20, bw, bh)


def confirm_no_rect(n: int) -> pg.Rect:
    box = _dialog_rect(n)
    bw, bh = 180, 50
    return pg.Rect(box.right - bw - 30, box.bottom - bh - 20, bw, bh)


def placement_done_rect(n: int) -> pg.Rect:
    panel_x = MARGIN + (n + 2) * CELL_SIZE + MARGIN
    y = MARGIN + (n + 2) * CELL_SIZE - 160
    return pg.Rect(panel_x + 30, y, PANEL_WIDTH - 60, 50)


def menu_solitaire_rect(n: int) -> pg.Rect:
    w, h = window_size(n)
    bw, bh = 300, 60
    x = (w - bw) // 2
    y = h // 2 - 40
    return pg.Rect(x, y, bw, bh)


def menu_hotseat_rect(n: int) -> pg.Rect:
    w, h = window_size(n)
    bw, bh = 300, 60
    x = (w - bw) // 2
    y = h // 2 + 40
    return pg.Rect(x, y, bw, bh)


def hit_test_cell(pos: Tuple[int, int], n: int) -> Optional[Tuple[int, int]]:
    for r in range(n):
        for c in range(n):
            if cell_rect(r, c).collidepoint(pos):
                return (r, c)
    return None


def hit_test_edge(pos: Tuple[int, int], n: int) -> Optional[int]:
    for slot in range(4 * n):
        if edge_rect(slot, n).collidepoint(pos):
            return slot
    return None


# ---------------------- drawing ----------------------

def draw_board(screen: pg.Surface, n: int) -> None:
    # Fill interior cells and edge slots with different shades.
    for r in range(n):
        for c in range(n):
            pg.draw.rect(screen, CELL_BG, cell_rect(r, c))
    for slot in range(4 * n):
        pg.draw.rect(screen, EDGE_BG, edge_rect(slot, n))
    # Grid lines.
    total = (n + 2) * CELL_SIZE
    for i in range(n + 3):
        x = MARGIN + i * CELL_SIZE
        pg.draw.line(screen, GRID_LINE, (x, MARGIN), (x, MARGIN + total))
        y = MARGIN + i * CELL_SIZE
        pg.draw.line(screen, GRID_LINE, (MARGIN, y), (MARGIN + total, y))


def _slot_label_color(slot: int, slot_info) -> Tuple[Optional[str], Tuple[int, int, int]]:
    info = slot_info.get(slot)
    if info is None:
        return None, TEXT
    if info.outcome == RayOutcome.HIT:
        return "Hit", HIT_COLOR
    if info.outcome == RayOutcome.REFLECTION:
        return "Ref", REFLECTION_COLOR
    # Detour
    idx = (ord(info.pair_label) - ord("A")) % len(PAIR_COLORS)
    return info.pair_label, PAIR_COLORS[idx]


def draw_slot_labels(screen: pg.Surface, font: pg.font.Font, n: int) -> None:
    """Draw slot indices (0..n-1 per side) in the margin OUTSIDE each edge
    cell, so they stay visible after a ray label is drawn inside the cell."""
    for slot in range(4 * n):
        idx = slot % n
        cell = edge_rect(slot, n)
        if slot < n:                 # top row — label above the cell
            pos = (cell.centerx, MARGIN // 2)
        elif slot < 2 * n:           # bottom row — label below
            pos = (cell.centerx, cell.bottom + MARGIN // 2)
        elif slot < 3 * n:           # left column — label to the left
            pos = (MARGIN // 2, cell.centery)
        else:                        # right column — label to the right
            pos = (cell.right + MARGIN // 2, cell.centery)
        surf = font.render(str(idx), True, (120, 120, 120))
        screen.blit(surf, surf.get_rect(center=pos))


def draw_ray_labels(screen: pg.Surface, font: pg.font.Font,
                    slot_info: Dict[int, object], n: int) -> None:
    for slot in slot_info:
        label, color = _slot_label_color(slot, slot_info)
        if label is None:
            continue
        surf = font.render(label, True, color)
        screen.blit(surf, surf.get_rect(center=edge_rect(slot, n).center))


def draw_cell_markers(screen: pg.Surface, font: pg.font.Font,
                      cell_state: Dict[Tuple[int, int], str]) -> None:
    for (r, c), state in cell_state.items():
        if state == "maybe":
            surf = font.render("?", True, MAYBE_COLOR)
        elif state == "definitely":
            surf = font.render("!", True, DEFINITELY_COLOR)
        else:
            continue
        screen.blit(surf, surf.get_rect(center=cell_rect(r, c).center))


def draw_reveal(screen: pg.Surface, atoms, cell_state: Dict[Tuple[int, int], str],
                n: int) -> None:
    """Post-commit overlay: atoms + right/wrong guesses."""
    radius = CELL_SIZE // 3
    for r in range(n):
        for c in range(n):
            rect = cell_rect(r, c)
            is_atom = (r, c) in atoms
            is_guess = cell_state.get((r, c)) == "definitely"
            if is_atom and is_guess:
                pg.draw.circle(screen, ATOM_CORRECT, rect.center, radius)
            elif is_atom:
                pg.draw.circle(screen, ATOM_MISSED, rect.center, radius)
            elif is_guess:
                pad = 14
                pg.draw.line(screen, ATOM_WRONG,
                             (rect.left + pad, rect.top + pad),
                             (rect.right - pad, rect.bottom - pad), 4)
                pg.draw.line(screen, ATOM_WRONG,
                             (rect.right - pad, rect.top + pad),
                             (rect.left + pad, rect.bottom - pad), 4)


def draw_panel(screen: pg.Surface, font: pg.font.Font, font_big: pg.font.Font,
               n: int, num_atoms: int, markers_used: int,
               last_ray_lines, committed: bool, score_lines,
               role: Optional[str] = None,
               net_status: str = "",
               online: bool = False,
               rematch_pending: bool = False) -> None:
    panel_x = MARGIN + (n + 2) * CELL_SIZE + MARGIN
    y = MARGIN

    def blit(text: str, f: pg.font.Font,
             color: Tuple[int, int, int] = TEXT) -> None:
        nonlocal y
        surf = f.render(text, True, color)
        screen.blit(surf, (panel_x, y))
        y += f.get_height() + 4

    blit("Black Box", font_big)
    if role is not None:
        blit(f"You are the {role}", font, (120, 80, 40))
    y += 6
    blit(f"Atoms: {num_atoms}", font)
    blit(f"Markers used: {markers_used}", font)
    y += 10
    blit("Last ray:", font)
    for line in last_ray_lines:
        blit(line, font)
    if net_status:
        y += 8
        blit(net_status, font, (120, 80, 40))

    # Bottom button: COMMIT during play (seeker only in online mode),
    # then PLAY AGAIN after the game ends in online mode.
    btn = commit_button_rect(n)
    if committed and online:
        color = BUTTON_DISABLED if rematch_pending else BUTTON_ACTIVE
        label = "WAITING..." if rematch_pending else "PLAY AGAIN"
        pg.draw.rect(screen, color, btn, border_radius=6)
        surf = font_big.render(label, True, (255, 255, 255))
        screen.blit(surf, surf.get_rect(center=btn.center))
    elif not committed and role != "hider":
        pg.draw.rect(screen, BUTTON_ACTIVE, btn, border_radius=6)
        surf = font_big.render("COMMIT", True, (255, 255, 255))
        screen.blit(surf, surf.get_rect(center=btn.center))

    # Score (after commit)
    if committed:
        y2 = commit_button_rect(n).bottom + 16
        for line in score_lines:
            surf = font_big.render(line, True, TEXT)
            screen.blit(surf, (panel_x, y2))
            y2 += font_big.get_height() + 2

    # Help hint at bottom
    hint_y = MARGIN + (n + 2) * CELL_SIZE - 28
    hint = font.render("N = menu   Esc = menu", True, (120, 120, 120))
    screen.blit(hint, (panel_x, hint_y))


# ---------------------- menu, placement, handoff screens ----------------------

def draw_menu(screen: pg.Surface, font_big: pg.font.Font, font: pg.font.Font,
              size: int, num_atoms: int) -> None:
    w, h = window_size(size)
    title_font = pg.font.SysFont("Consolas,Courier", 56, bold=True)
    title = title_font.render("Black Box", True, TEXT)
    screen.blit(title, title.get_rect(center=(w // 2, h // 3)))

    for rect, label in [
        (menu_solitaire_rect(size), "Play vs Computer  (1)"),
        (menu_hotseat_rect(size), "Play vs Friend  (2)"),
    ]:
        pg.draw.rect(screen, BUTTON_ACTIVE, rect, border_radius=8)
        surf = font_big.render(label, True, (255, 255, 255))
        screen.blit(surf, surf.get_rect(center=rect.center))

    sub = font.render(f"{size} x {size}, {num_atoms} atoms", True, (100, 100, 100))
    screen.blit(sub, sub.get_rect(center=(w // 2, h * 2 // 3 + 40)))

    hint = font.render("Esc = quit", True, (140, 140, 140))
    screen.blit(hint, hint.get_rect(center=(w // 2, h - 30)))


def draw_placement(screen: pg.Surface, font: pg.font.Font, font_big: pg.font.Font,
                   placing_atoms, num_atoms: int, n: int) -> None:
    # Draw atoms as filled green circles — the hider can see them.
    radius = CELL_SIZE // 3
    for (r, c) in placing_atoms:
        pg.draw.circle(screen, ATOM_CORRECT, cell_rect(r, c).center, radius)

    # Right-panel instructions.
    panel_x = MARGIN + (n + 2) * CELL_SIZE + MARGIN
    y = MARGIN

    def blit(text: str, f: pg.font.Font) -> None:
        nonlocal y
        surf = f.render(text, True, TEXT)
        screen.blit(surf, (panel_x, y))
        y += f.get_height() + 4

    blit("Hider's turn", font_big)
    y += 6
    blit("(Seeker, look away!)", font)
    y += 10
    blit("Click cells to place", font)
    blit("atoms. Click again", font)
    blit("to remove.", font)
    y += 10
    count = len(placing_atoms)
    blit(f"Placed: {count} / {num_atoms}", font_big)

    btn = placement_done_rect(n)
    enabled = count == num_atoms
    pg.draw.rect(screen, BUTTON_ACTIVE if enabled else BUTTON_DISABLED,
                 btn, border_radius=6)
    label = font_big.render("READY", True, (255, 255, 255))
    screen.blit(label, label.get_rect(center=btn.center))

    hint_y = MARGIN + (n + 2) * CELL_SIZE - 28
    hint = font.render("Enter = done   Esc = menu", True, (120, 120, 120))
    screen.blit(hint, (panel_x, hint_y))


def draw_commit_confirm(screen: pg.Surface, font_big: pg.font.Font,
                        font: pg.font.Font, n: int) -> None:
    # Dim the rest of the screen.
    overlay = pg.Surface(screen.get_size(), pg.SRCALPHA)
    overlay.fill((0, 0, 0, 140))
    screen.blit(overlay, (0, 0))

    box = _dialog_rect(n)
    pg.draw.rect(screen, BG, box, border_radius=10)
    pg.draw.rect(screen, GRID_LINE, box, width=2, border_radius=10)

    lines = [
        "Commit all marked cells?",
        "Yes = submit both '?' and '!' as guesses.",
        "No  = submit only '!' (discard '?').",
    ]
    y = box.top + 20
    for i, line in enumerate(lines):
        f = font_big if i == 0 else font
        surf = f.render(line, True, TEXT)
        screen.blit(surf, surf.get_rect(centerx=box.centerx, top=y))
        y += f.get_height() + 6

    yes = confirm_yes_rect(n)
    no = confirm_no_rect(n)
    pg.draw.rect(screen, BUTTON_ACTIVE, yes, border_radius=6)
    pg.draw.rect(screen, BUTTON_DISABLED, no, border_radius=6)
    ys = font_big.render("Yes (? and !)", True, (255, 255, 255))
    ns = font_big.render("No (only !)", True, (255, 255, 255))
    screen.blit(ys, ys.get_rect(center=yes.center))
    screen.blit(ns, ns.get_rect(center=no.center))


def draw_atoms(screen: pg.Surface, atoms, n: int) -> None:
    """Hider's view: show atoms as filled green circles."""
    radius = CELL_SIZE // 3
    for (r, c) in atoms:
        if 0 <= r < n and 0 <= c < n:
            pg.draw.circle(screen, ATOM_CORRECT, cell_rect(r, c).center, radius)


def draw_net_lobby(screen: pg.Surface, font_big: pg.font.Font,
                   font: pg.font.Font, status: str) -> None:
    w, h = screen.get_size()
    title_font = pg.font.SysFont("Consolas,Courier", 40, bold=True)
    title = title_font.render("Black Box Online", True, TEXT)
    screen.blit(title, title.get_rect(center=(w // 2, h // 2 - 60)))
    msg = font_big.render(status or "Connecting...", True, TEXT)
    screen.blit(msg, msg.get_rect(center=(w // 2, h // 2)))
    hint = font.render("N or Esc = back to menu", True, (120, 120, 120))
    screen.blit(hint, hint.get_rect(center=(w // 2, h // 2 + 60)))


def draw_handoff(screen: pg.Surface, font_big: pg.font.Font) -> None:
    w, h = screen.get_size()
    big = pg.font.SysFont("Consolas,Courier", 30, bold=True)
    m1 = big.render("Pass the laptop to the seeker.", True, TEXT)
    m2 = font_big.render("Press Space (or click) when ready.", True, TEXT)
    screen.blit(m1, m1.get_rect(center=(w // 2, h // 2 - 30)))
    screen.blit(m2, m2.get_rect(center=(w // 2, h // 2 + 20)))
