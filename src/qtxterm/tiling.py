"""Ways to arrange the panes of a tab, as plain trees with no widgets in them."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

COLUMNS = "columns"
ROWS = "rows"
GRID = "grid"
MAIN = "main"
SPIRAL = "spiral"

# In the order they are offered, and stepped through from the keyboard.
LAYOUTS = {
    COLUMNS: "Equal Columns",
    ROWS: "Equal Rows",
    GRID: "Grid",
    MAIN: "Main and Stack",
    SPIRAL: "Spiral",
}


@dataclass(frozen=True)
class Split:
    """Parts sharing a space equally: side by side, or stacked."""

    side_by_side: bool
    parts: tuple[Node, ...]


# A pane's place in the order given, or a space divided further.
Node = int | Split


def _divide(side_by_side: bool, parts: Sequence[Node]) -> Node:
    return parts[0] if len(parts) == 1 else Split(side_by_side, tuple(parts))


def _grid(count: int) -> Node:
    """Rows of columns, near enough square; a short row has wider panes."""
    across = math.ceil(math.sqrt(count))
    rows = [
        _divide(True, range(start, min(start + across, count)))
        for start in range(0, count, across)
    ]
    return _divide(False, rows)


def _spiral(count: int, first: int = 0) -> Node:
    """Each pane takes half of what is left; the rest turns right, down, left
    and up in turn."""
    if first == count - 1:
        return first
    parts = (first, _spiral(count, first + 1))
    return Split(first % 2 == 0, parts if first % 4 < 2 else parts[::-1])


def tile(layout: str, count: int) -> Node:
    """Where `count` panes go. MAIN gives the first one half of the space."""
    if count < 1:
        raise ValueError(f"nothing to arrange: {count} panes")
    if layout == COLUMNS:
        return _divide(True, range(count))
    if layout == ROWS:
        return _divide(False, range(count))
    if layout == GRID:
        return _grid(count)
    if layout == MAIN:
        if count == 1:
            return 0
        return Split(True, (0, _divide(False, range(1, count))))
    if layout == SPIRAL:
        return _spiral(count)
    raise ValueError(f"unknown layout: {layout!r}")


def next_layout(current: str | None, count: int) -> str:
    """The layout after `current` that would look different.

    With two panes most of them are the same two columns, and a key that
    seems to do nothing reads as broken.
    """
    names = list(LAYOUTS)
    if current not in names:
        return names[0]
    at = names.index(current)
    for name in names[at + 1 :] + names[:at]:
        if tile(name, count) != tile(current, count):
            return name
    return current
