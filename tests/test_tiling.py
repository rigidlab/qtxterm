"""Where each layout puts its panes, worked out without any widgets."""

from __future__ import annotations

import pytest

from qtxterm import tiling
from qtxterm.tiling import Split, next_layout, tile


def leaves(node: tiling.Node) -> list[int]:
    if not isinstance(node, Split):
        return [node]
    return [leaf for part in node.parts for leaf in leaves(part)]


@pytest.mark.parametrize("layout", tiling.LAYOUTS)
@pytest.mark.parametrize("count", [1, 2, 3, 4, 5, 6, 7, 10])
def test_every_pane_has_exactly_one_place(layout: str, count: int) -> None:
    node = tile(layout, count)
    assert sorted(leaves(node)) == list(range(count))

    def check(part: tiling.Node) -> None:
        if isinstance(part, Split):
            assert len(part.parts) > 1
            for inner in part.parts:
                check(inner)

    check(node)


def test_columns_and_rows() -> None:
    assert tile(tiling.COLUMNS, 3) == Split(True, (0, 1, 2))
    assert tile(tiling.ROWS, 3) == Split(False, (0, 1, 2))


def test_grid_is_near_square() -> None:
    assert tile(tiling.GRID, 4) == Split(
        False, (Split(True, (0, 1)), Split(True, (2, 3)))
    )
    assert tile(tiling.GRID, 6) == Split(
        False, (Split(True, (0, 1, 2)), Split(True, (3, 4, 5)))
    )
    assert tile(tiling.GRID, 3) == Split(False, (Split(True, (0, 1)), 2))


def test_main_and_stack() -> None:
    assert tile(tiling.MAIN, 4) == Split(True, (0, Split(False, (1, 2, 3))))


def test_spiral_turns_right_down_left_up() -> None:
    up = Split(False, (4, 3))
    left = Split(True, (up, 2))
    down = Split(False, (1, left))
    assert tile(tiling.SPIRAL, 5) == Split(True, (0, down))


def test_stepping_visits_every_layout_that_looks_different() -> None:
    seen = [next_layout(None, 5)]
    while (following := next_layout(seen[-1], 5)) not in seen:
        seen.append(following)
    assert seen == list(tiling.LAYOUTS)
    assert following == seen[0]


def test_stepping_with_two_panes_always_changes_something() -> None:
    assert next_layout(tiling.COLUMNS, 2) == tiling.ROWS
    assert tile(next_layout(tiling.ROWS, 2), 2) != tile(tiling.ROWS, 2)


def test_nothing_to_arrange_is_an_error() -> None:
    with pytest.raises(ValueError):
        tile(tiling.GRID, 0)
    with pytest.raises(ValueError):
        tile("sideways", 2)
