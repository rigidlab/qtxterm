"""The splitters panes sit in, which cope with some panes being hidden."""

from __future__ import annotations

from PySide6.QtCore import QChildEvent, QEvent, Qt, QTimer
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import QSplitter, QWidget

from qtxterm.pane import PaneWidget

# How small the keyboard can make a pane, in pixels. Holding a key would
# otherwise squeeze the one beside it out of sight. Its buttons still fit.
SMALLEST_BY_KEYBOARD = 80


class PaneSplitter(QSplitter):
    """Remembers how its space was shared, for when a hidden part comes back.

    QSplitter does so itself for a single pane, but loses it once a splitter
    inside it has had nothing to show.
    """

    def __init__(self, orientation: Qt.Orientation) -> None:
        super().__init__(orientation)
        # Panes start even; without this a new one can open at zero width.
        self.setChildrenCollapsible(False)
        # Within another splitter, take a part in its resizing as panes do. Qt's
        # default of 0 would leave the whole change to the panes beside it.
        policy = self.sizePolicy()
        policy.setHorizontalStretch(1)
        policy.setVerticalStretch(1)
        self.setSizePolicy(policy)
        self._shares: dict[QWidget, float] = {}
        # Whether sizes are still to be shared out, once it is on show.
        self._is_due = False

    def _parts(self) -> list[QWidget]:
        return [self.widget(i) for i in range(self.count())]

    def childEvent(self, event: QChildEvent) -> None:
        super().childEvent(event)
        if event.type() == QEvent.Type.ChildRemoved:
            # Or a closed pane would be kept alive by the space it once had.
            self._shares.pop(event.child(), None)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if self._is_due:
            # Once it has the size it is shown at.
            QTimer.singleShot(0, self, self._apply_overdue)

    def _apply_overdue(self) -> None:
        """For the whole tab, from the outside in: an inner splitter that went
        first would divide a space that is about to change."""
        root = self
        while isinstance(root.parentWidget(), PaneSplitter):
            root = root.parentWidget()
        for splitter in (root, *root.findChildren(PaneSplitter)):
            if splitter._is_due:
                splitter.apply_shares()

    @property
    def is_side_by_side(self) -> bool:
        return self.orientation() is Qt.Orientation.Horizontal

    def shares(self) -> list[float]:
        """How the space is shared, whatever of it is hidden just now."""
        self.remember_shares()
        return [self._shares.get(part, 1.0) for part in self._parts()]

    def set_shares(self, shares: list[float]) -> None:
        """Take these up at the next apply_shares()."""
        self._shares = dict(zip(self._parts(), shares, strict=True))
        # Until then the sizes are arbitrary, and must not be learnt from.
        self._is_due = True

    def apply_all_shares(self) -> None:
        """For this one and those within it, from the outside in."""
        for splitter in (self, *self.findChildren(PaneSplitter)):
            splitter.apply_shares()

    def share_of(self, part: QWidget) -> float | None:
        return self._shares.get(part)

    def set_share(self, part: QWidget, share: float | None) -> None:
        """For a part taking over the place, and so the size, of another."""
        if share is not None:
            self._shares[part] = share

    def move_divider_of(self, part: QWidget, distance: int) -> bool:
        """Move the divider after `part`, or before it if it is the last in view.

        In pixels, rightwards or down. False if it has no divider here.
        """
        shown = [other for other in self._parts() if not other.isHidden()]
        if part not in shown or len(shown) < 2:
            return False
        after = min(shown.index(part) + 1, len(shown) - 1)
        # A divider belongs to the part that follows it.
        index = self.indexOf(shown[after])
        shrinks = shown[after if distance > 0 else after - 1]
        room = max(0, self.sizes()[self.indexOf(shrinks)] - SMALLEST_BY_KEYBOARD)
        distance = max(-room, min(distance, room))
        handle = self.handle(index)
        at = handle.x() if self.is_side_by_side else handle.y()
        self.moveSplitter(at + distance, index)
        return True

    def keep_sizes(self, sizes: list[int]) -> None:
        """setSizes() with what sizes() said before a part was replaced."""
        if self._is_due or not any(sizes):
            # They were not real: it has not been laid out since panes came
            # back into view. Zeros would leave everything to the last part.
            self._is_due = True
            QTimer.singleShot(0, self, self._apply_overdue)
        else:
            self.setSizes(sizes)

    def remember_shares(self) -> None:
        """Note the current sizes, before something is hidden or shown.

        A divider can be dragged while a part is hidden. The parts in view
        then trade space among themselves, and what the hidden one is owed
        stays as it was.
        """
        if self._is_due:
            return  # Its sizes are not real yet; what is known still stands.
        parts = self._parts()
        sizes = dict(zip(parts, self.sizes(), strict=True))
        shown = [part for part in parts if not part.isHidden()]
        in_view = sum(sizes[part] for part in shown)
        if not in_view:
            return  # Not laid out yet, so there is nothing to learn.
        known = [self._shares[part] for part in shown if part in self._shares]
        scale = sum(known) / in_view if len(known) == len(shown) else 1.0
        shares = {part: sizes[part] * scale for part in shown}
        typical = sum(shares.values()) / len(shares)
        for part in parts:
            if part not in shares:
                shares[part] = self._shares.get(part, typical)
        self._shares = shares

    def apply_shares(self) -> None:
        """Share the space between the parts in view as remembered."""
        if not self.isVisible():
            # In a tab in the background, where Qt lays nothing out.
            self._is_due = True
            return
        self._is_due = False
        parts = self._parts()
        shown = [part for part in parts if not part.isHidden()]
        if not shown or not self._shares:
            return
        # Average for one that came while others were hidden.
        typical = sum(self._shares.values()) / len(self._shares)
        shares = [self._shares.get(part, typical) for part in parts]
        total = sum(self._shares.get(part, typical) for part in shown)
        extent = self.width() if self.is_side_by_side else self.height()
        extent -= self.handleWidth() * (len(shown) - 1)
        # Scaled to fit exactly: given any other total, setSizes() spreads the
        # difference evenly, which is not in proportion.
        scale = extent / total
        self.setSizes([round(share * scale) for share in shares])


def show_only(root: QWidget, visible: set[PaneWidget]) -> bool:
    """Show the panes of a tab that are in `visible` and hide the rest.

    The ones left fill the space, and a splitter with nothing to show is
    hidden too. True if anything changed. The root itself is left alone: the
    tab widget decides when that shows.
    """
    if not isinstance(root, PaneSplitter):
        return False

    def wanted(widget: QWidget) -> bool:
        if isinstance(widget, PaneSplitter):
            return any(wanted(part) for part in widget._parts())
        return widget in visible

    splitters = [root, *root.findChildren(PaneSplitter)]
    changes = [
        (part, wanted(part))
        for splitter in splitters
        for part in splitter._parts()
        if part.isHidden() is wanted(part)
    ]
    if not changes:
        return False
    for splitter in splitters:
        splitter.remember_shares()
    for part, show in changes:
        part.setVisible(show)
    # Qt takes in what was shown or hidden on a later turn of the event loop,
    # and a splitter that had nothing to show allows itself no space until
    # then. Innermost first, since each limits the one around it.
    for splitter in reversed(splitters):
        splitter.refresh()
    # Outermost first: an inner one can only share out what it was given.
    for splitter in splitters:
        splitter.apply_shares()
    return True
