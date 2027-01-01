"""How a tab's panes are divided up, noted so that it can be built again."""

from __future__ import annotations

from dataclasses import dataclass, field

from qtxterm import tiling
from qtxterm.pane import PaneWidget
from qtxterm.pane_splitter import PaneSplitter


@dataclass
class Division:
    """A space shared between parts, side by side or stacked."""

    side_by_side: bool
    parts: list[Arrangement]
    shares: list[float]


# One pane, or a space divided between several.
Arrangement = PaneWidget | Division


@dataclass
class TabLayout:
    """The layout a tab is kept in, and what to go back to without it.

    Holds the panes themselves, so forget() any that leaves the tab, or it
    would be kept alive from here.
    """

    name: str
    # Every pane of the tab, minimized ones too, in the order they are placed.
    order: list[PaneWidget] = field(default_factory=list)
    # Without the panes that came since. None once all it held are gone.
    before: Arrangement | None = None

    def forget(self, pane: PaneWidget) -> None:
        self.order.remove(pane)
        self.before = _without(self.before, pane)

    def tiled(self) -> Arrangement:
        """The panes in this layout, those minimized out of the way at the end."""
        shown = [pane for pane in self.order if not pane.is_minimized]
        minimized = [pane for pane in self.order if pane.is_minimized]
        if not shown:
            return _equal(True, minimized)

        def place(node: tiling.Node) -> Arrangement:
            if not isinstance(node, tiling.Split):
                return shown[node]
            return _equal(node.side_by_side, [place(part) for part in node.parts])

        root = place(tiling.tile(self.name, len(shown)))
        if not minimized:
            return root
        if isinstance(root, Division):
            return _equal(root.side_by_side, [*root.parts, *minimized])
        return _equal(True, [root, *minimized])

    def undone(self, width: int, height: int) -> Arrangement | None:
        """What the tab was before, with later panes sharing the last one's
        space. None if nothing of it is left."""
        if self.before is None:
            return None
        known = panes_of(self.before)
        newer = [pane for pane in self.order if pane not in known]
        if not newer:
            return self.before
        return _beside_last(self.before, newer, width, height)


def _equal(side_by_side: bool, parts: list[Arrangement]) -> Division:
    return Division(side_by_side, parts, [1.0] * len(parts))


def panes_of(arrangement: Arrangement) -> list[PaneWidget]:
    if not isinstance(arrangement, Division):
        return [arrangement]
    return [pane for part in arrangement.parts for pane in panes_of(part)]


def arrangement_of(widget: PaneWidget | PaneSplitter) -> Arrangement:
    """What is on screen now. Nothing may be maximized, which hides sizes."""
    if not isinstance(widget, PaneSplitter):
        return widget
    parts = [widget.widget(i) for i in range(widget.count())]
    if len(parts) == 1:
        return arrangement_of(parts[0])  # Around a lone, minimized pane.
    return Division(
        widget.is_side_by_side, [arrangement_of(p) for p in parts], widget.shares()
    )


def _without(arrangement: Arrangement | None, pane: PaneWidget) -> Arrangement | None:
    if arrangement is None or arrangement is pane:
        return None
    if not isinstance(arrangement, Division):
        return arrangement
    kept = [
        (left, share)
        for part, share in zip(arrangement.parts, arrangement.shares, strict=True)
        if (left := _without(part, pane)) is not None
    ]
    if len(kept) < 2:
        return kept[0][0] if kept else None
    parts, shares = zip(*kept, strict=True)
    return Division(arrangement.side_by_side, list(parts), list(shares))


def _in_view(arrangement: Arrangement) -> bool:
    return any(not pane.is_minimized for pane in panes_of(arrangement))


def _beside_last(
    arrangement: Arrangement, newer: list[PaneWidget], width: float, height: float
) -> Arrangement:
    """Divide the last pane in view, along its longer side, with `newer`."""
    if not isinstance(arrangement, Division):
        return _equal(width >= height, [arrangement, *newer])
    parts, shares = arrangement.parts, arrangement.shares
    shown = [i for i, part in enumerate(parts) if _in_view(part)] or range(len(parts))
    at = shown[-1]
    portion = shares[at] / (sum(shares[i] for i in shown) or 1)
    if arrangement.side_by_side:
        width *= portion
    else:
        height *= portion
    changed = [*parts]
    changed[at] = _beside_last(parts[at], newer, width, height)
    return Division(arrangement.side_by_side, changed, shares)
