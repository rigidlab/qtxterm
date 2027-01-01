"""What a tab can hold: a terminal, a web page, or a split tree of them."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QFont, QFontMetrics, QPainter, QPalette, QPen
from PySide6.QtWidgets import QApplication, QInputDialog, QToolTip, QWidget

from qtxterm.appearance import (
    DEFAULT_PANE_LABEL_POSITION,
    DEFAULT_PANE_PREFIX,
    PANE_LABEL_BOTTOM,
    PANE_PREFIX_NUMBERS,
    Appearance,
)
from qtxterm.qt_theme import ACTIVE_PANE_CONTRAST, ensure_contrast, frame_color

# Thin enough to read as an outline rather than a frame.
PANE_BORDER_WIDTH = 2

# How far the name sits in from the pane's left edge.
PANE_LABEL_INDENT = 6

# The buttons at the end of the name strip.
MINIMIZE = "minimize"
MAXIMIZE = "maximize"
CLOSE = "close"


def pane_letter(number: int) -> str:
    """1 -> "a", 26 -> "z", 27 -> "aa": spreadsheet-column style.

    Letters rather than digits so a pane's name can't be mistaken for the
    tab's "{index}:" prefix, which is a number.
    """
    if number < 1:
        raise ValueError(f"pane numbers start at 1, got {number}")
    letters = ""
    while number:
        number, remainder = divmod(number - 1, 26)
        letters = chr(ord("a") + remainder) + letters
    return letters


def pane_prefix(number: int, style: str) -> str:
    """The prefix for the `number`th pane (1-based): "a" or "0".

    Numbers count from 0 to match the tabs' "0:pwsh", so pane 0 and tab 0
    mean the same kind of "first".
    """
    if style == PANE_PREFIX_NUMBERS:
        return str(number - 1)
    return pane_letter(number)


class PaneWidget(QWidget):
    """Base for anything that can be a pane: TerminalWidget, BrowserWidget.

    A common type rather than duck typing, because the tab widget finds
    panes by type (`_panes_in`). Matching on TerminalWidget alone
    used to make `_panes_in()` fall back to the tab's root widget, which for
    a split tab is a QSplitter - and calling shutdown() on that raised,
    leaving a tab open with its shells running. With one base type that
    whole class of bug can't recur.

    Subclasses must provide `default_title`, `shutdown()` and
    `apply_appearance()`, and lay out their content in `self.layout()`; the
    active-pane outline and its name label are shared here since they look
    the same whatever the pane contains.
    """

    # Right-clicked. A global position, so a listener can pop a menu up
    # without knowing where this widget sits.
    context_menu_requested = Signal(QPoint)
    # The name strip was pressed, then perhaps dragged. Positions are in the
    # pane's own coordinates, and can be well outside it.
    strip_pressed = Signal()
    # The x at the end of the name strip was clicked.
    close_requested = Signal()
    # And the two beside it, the second only when other panes are in view.
    minimize_requested = Signal()
    maximize_requested = Signal()
    drag_moved = Signal(QPoint)
    drag_finished = Signal(QPoint)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._press_pos: QPoint | None = None
        self._dragging = False
        self._pressed_button: str | None = None
        self._is_active_pane = False
        self._in_split = False
        self._number = 0
        self._label_position = DEFAULT_PANE_LABEL_POSITION
        self._label_prefix = DEFAULT_PANE_PREFIX
        # Lives on the pane, not in a map keyed by tab, so a name follows the
        # pane through moves and "Move to New Tab".
        self.custom_name: str | None = None
        # When it was minimized, counting up, or None if it is not. On the
        # pane for the same reason as its name.
        self.minimized_order: int | None = None
        self.is_maximized = False
        # Whether its window is, which the button for it then leaves.
        self.in_full_screen = False
        self._shows_restore = False

    @property
    def is_minimized(self) -> bool:
        return self.minimized_order is not None

    @property
    def default_title(self) -> str:
        raise NotImplementedError

    def shutdown(self) -> None:
        raise NotImplementedError

    def apply_appearance(self, appearance) -> None:
        """Terminal theme and font. A no-op for panes they don't apply to."""

    def focus_pane(self) -> None:
        """Put the keyboard in this pane.

        Overridden by panes that host a QWebEngineView, where focusing the
        PaneWidget itself is not enough: the thing that actually receives
        keystrokes is a Chromium child widget, and inside a terminal it is an
        element inside the page below that.
        """
        self.setFocus()

    @property
    def pane_name(self) -> str:
        """What the label calls this pane: a rename, else the default."""
        return self.custom_name or self.default_title

    @property
    def pane_label(self) -> str:
        """The label in the name strip, empty until the pane is in a tab."""
        if self._number == 0:
            return ""
        return f"{pane_prefix(self._number, self._label_prefix)}:{self.pane_name}"

    def rename(self, name: str) -> None:
        """Give the pane a name; blank restores the default."""
        self.custom_name = name.strip() or None
        self.update()

    def prompt_rename(self) -> None:
        name, accepted = QInputDialog.getText(
            self,
            "Rename Pane",
            "Pane name (leave blank to restore the default):",
            text=self.pane_name,
        )
        if accepted:
            self.rename(name)

    def set_pane_state(
        self,
        in_split: bool,
        active: bool,
        number: int = 1,
        appearance: Appearance | None = None,
    ) -> None:
        """Tell the pane whether others are in view, whether it is focused, its
        1-based position in the tab, and how its name is shown (`appearance`:
        which edge, and letter or number prefix).

        All of it matters to painting: every pane has a name strip, with the
        focused one picked out in the accent colour. Panes in a split are also
        framed; a pane alone in its tab is not, since the tab already outlines
        it and a second box inside the first is just noise.
        """
        appearance = appearance or Appearance()
        label_position = appearance.pane_label_position
        state = (in_split, active, number, label_position, appearance.pane_label_prefix)
        current = (
            self._in_split,
            self._is_active_pane,
            self._number,
            self._label_position,
            self._label_prefix,
        )
        shows_restore = self.is_maximized or self.in_full_screen
        if state == current and self._shows_restore == shows_restore:
            return
        self._shows_restore = shows_restore
        # The first time too: a pane is built without room for the strip.
        resized = self._number == 0 or label_position != self._label_position
        (
            self._in_split,
            self._is_active_pane,
            self._number,
            self._label_position,
            self._label_prefix,
        ) = state
        if resized:
            self._apply_margins()
        self.update()

    def _label_font(self) -> QFont:
        font = QFont(self.font())
        font.setBold(self._is_active_pane)
        return font

    def _strip_height(self) -> int:
        """Height of the name strip: frame edge, text and rule.

        Measured with the bold font so focusing a pane never changes its
        height - that would resize the terminal grid and reflow the shell.
        """
        bold = QFont(self.font())
        bold.setBold(True)
        return QFontMetrics(bold).height() + 2 * PANE_BORDER_WIDTH

    def _strip_rect(self) -> QRectF:
        height = self._strip_height()
        top = self.height() - height if self._label_at_bottom() else 0
        return QRectF(0, top, self.width(), height)

    def _button_rects(self) -> dict[str, QRectF]:
        """The squares at the right end of the strip, from the left.

        A pane with its tab to itself has nothing to be maximized over, but
        in full screen the same button is the way out.
        """
        names = [MINIMIZE, CLOSE]
        if self._in_split or self._shows_restore:
            names = [MINIMIZE, MAXIMIZE, CLOSE]
        strip = self._strip_rect()
        side = strip.height()
        left = strip.right() - side * len(names)
        return {
            name: QRectF(left + i * side, strip.top(), side, side)
            for i, name in enumerate(names)
        }

    def _button_at(self, pos: QPointF) -> str | None:
        for name, rect in self._button_rects().items():
            if rect.contains(pos):
                return name
        return None

    def _label_at_bottom(self) -> bool:
        return self._label_position == PANE_LABEL_BOTTOM

    def _apply_margins(self) -> None:
        layout = self.layout()
        if layout is None:
            return
        border = PANE_BORDER_WIDTH
        strip = self._strip_height()
        if self._label_at_bottom():
            layout.setContentsMargins(border, border, border, strip)
        else:
            layout.setContentsMargins(border, strip, border, border)

    def _in_strip(self, pos: QPointF) -> bool:
        return self._strip_rect().contains(pos)

    def mousePressEvent(self, event) -> None:
        if not self._in_strip(event.position()):
            super().mousePressEvent(event)
            return
        button = self._button_at(event.position())
        if event.button() is Qt.MouseButton.LeftButton and button is not None:
            # Without making it the active pane first: it may be about to go,
            # and the keyboard should stay where it is.
            self._pressed_button = button
            return
        self.strip_pressed.emit()
        if event.button() is Qt.MouseButton.LeftButton:
            self._press_pos = event.position().toPoint()

    def mouseMoveEvent(self, event) -> None:
        if self._press_pos is None:
            super().mouseMoveEvent(event)
            return
        pos = event.position().toPoint()
        if not self._dragging:
            # A click that wobbles is not a drag.
            distance = (pos - self._press_pos).manhattanLength()
            if distance < QApplication.startDragDistance():
                return
            self._dragging = True
        self.drag_moved.emit(pos)

    def mouseReleaseEvent(self, event) -> None:
        if self._pressed_button and event.button() is Qt.MouseButton.LeftButton:
            pressed, self._pressed_button = self._pressed_button, None
            # Like any button, sliding off it before letting go backs out.
            if self._button_at(event.position()) == pressed:
                {
                    CLOSE: self.close_requested,
                    MINIMIZE: self.minimize_requested,
                    MAXIMIZE: self.maximize_requested,
                }[pressed].emit()
            return
        if event.button() is not Qt.MouseButton.LeftButton or self._press_pos is None:
            super().mouseReleaseEvent(event)
            return
        dragged = self._dragging
        self.cancel_drag()
        if dragged:
            self.drag_finished.emit(event.position().toPoint())

    def cancel_drag(self) -> None:
        """Ignore the rest of the drag in progress, if there is one."""
        self._press_pos = None
        self._dragging = False

    def contextMenuEvent(self, event) -> None:
        if self._in_strip(QPointF(event.pos())):
            self.context_menu_requested.emit(event.globalPos())
            return
        super().contextMenuEvent(event)

    def event(self, event) -> bool:
        # By hand rather than setToolTip(), which would show it over the
        # pane's content too.
        if event.type() == QEvent.Type.ToolTip and self._in_strip(QPointF(event.pos())):
            maximize = "Put the pane back" if self.is_maximized else "Maximize pane"
            tips = {
                None: "Drag to move, double-click to rename",
                CLOSE: "Close pane",
                MINIMIZE: "Minimize pane",
                MAXIMIZE: "Leave full screen" if self.in_full_screen else maximize,
            }
            QToolTip.showText(
                event.globalPos(),
                tips[self._button_at(QPointF(event.pos()))],
                self,
            )
            return True
        return super().event(event)

    def mouseDoubleClickEvent(self, event) -> None:
        """Double-clicking the name renames the pane, like a tab."""
        if self._button_at(event.position()) is not None:
            return
        if self._in_strip(event.position()):
            self.prompt_rename()
            return
        super().mouseDoubleClickEvent(event)

    def _paint_button(self, painter: QPainter, name: str, rect: QRectF) -> None:
        # By hand, like the rest of the strip, so they match its colours.
        arm = rect.height() / 6
        middle = rect.center()
        box = QRectF(middle.x() - arm, middle.y() - arm, 2 * arm, 2 * arm)
        # Diagonals need smoothing; straight lines only blur.
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, name == CLOSE)
        if name == CLOSE:
            painter.drawLine(box.topLeft(), box.bottomRight())
            painter.drawLine(box.topRight(), box.bottomLeft())
        elif name == MINIMIZE:
            painter.drawLine(box.bottomLeft(), box.bottomRight())
        elif self._shows_restore:
            # Two overlapping windows, the usual sign for "put it back".
            step = arm / 2
            painter.drawRect(box.adjusted(-step, step, -step, step))
            painter.drawPolyline(
                [
                    box.topLeft() + QPointF(step, -step),
                    box.topRight() + QPointF(step, -step),
                    box.bottomRight() + QPointF(step, -step),
                ]
            )
        else:
            painter.drawRect(box)

    def paintEvent(self, event) -> None:
        """Name the pane in a strip at the top or bottom, and outline it if
        it is in a split; the focused one in the accent colour.

        Painted rather than styled: these panes host a QWebEngineView, whose
        native surface ignores a stylesheet border on its parent. The name
        sits in the pane's own margin for the same reason - anything laid
        over the web view is unreliable.

        The name is a strip inside the frame, ruled off from the content,
        rather than set into the top line group-box style: that left a dead
        band between the line and the terminal half the strip tall.
        """
        super().paintEvent(event)
        painter = QPainter(self)
        palette = self.palette()
        window = palette.color(QPalette.ColorRole.Window)
        # Same treatment as the tab and content frames, so an unfocused pane
        # is still clearly bounded rather than bleeding into its neighbour.
        neutral = frame_color(palette.color(QPalette.ColorRole.WindowText), window)
        if self._is_active_pane:
            # The raw highlight is too dim on some themes to mark the active
            # pane: 2.34:1 against black on VS Code Dark High Contrast, while
            # the frames beside it sit at 3.66:1. Lifted past them, keeping
            # its hue so it still reads as an accent, not another grey frame.
            colour = ensure_contrast(
                palette.color(QPalette.ColorRole.Highlight),
                window,
                ACTIVE_PANE_CONTRAST,
            )
        else:
            colour = neutral
        # Alone, the accent is kept to the name: there is no other pane to
        # tell it from.
        pen = QPen(colour if self._in_split else neutral)
        pen.setWidth(PANE_BORDER_WIDTH)
        painter.setPen(pen)
        inset = PANE_BORDER_WIDTH / 2
        frame = QRectF(self.rect()).adjusted(inset, inset, -inset, -inset)
        if self._in_split:
            painter.drawRect(frame)
        strip = self._strip_rect()
        # The rule sits on whichever side of the strip faces the content.
        rule_y = (
            strip.top() + inset if self._label_at_bottom() else strip.bottom() - inset
        )
        painter.drawLine(QPointF(frame.left(), rule_y), QPointF(frame.right(), rule_y))

        buttons = self._button_rects()
        pen.setColor(
            colour
            if self._is_active_pane
            else palette.color(QPalette.ColorRole.WindowText)
        )
        painter.setPen(pen)
        for name, rect in buttons.items():
            self._paint_button(painter, name, rect)

        font = self._label_font()
        metrics = QFontMetrics(font)
        room = min(r.left() for r in buttons.values()) - 2 * PANE_LABEL_INDENT
        if room <= 0:
            return
        text = metrics.elidedText(self.pane_label, Qt.TextElideMode.ElideRight, room)
        if not self._is_active_pane:
            colour = palette.color(QPalette.ColorRole.PlaceholderText)
        painter.setPen(colour)
        painter.setFont(font)
        # Centred in the strip, between the frame's edge and the rule.
        baseline = (
            strip.top()
            + PANE_BORDER_WIDTH
            + (strip.height() - 2 * PANE_BORDER_WIDTH - metrics.height()) / 2
            + metrics.ascent()
        )
        painter.drawText(QPointF(PANE_LABEL_INDENT, baseline), text)
