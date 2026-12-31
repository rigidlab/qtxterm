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
    drag_moved = Signal(QPoint)
    drag_finished = Signal(QPoint)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._press_pos: QPoint | None = None
        self._dragging = False
        self._pressed_close = False
        self._is_active_pane = False
        self._in_split = False
        self._number = 0
        self._label_position = DEFAULT_PANE_LABEL_POSITION
        self._label_prefix = DEFAULT_PANE_PREFIX
        # Lives on the pane, not in a map keyed by tab, so a name follows the
        # pane through moves and "Move to New Tab".
        self.custom_name: str | None = None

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
        """Tell the pane whether it shares its tab, whether it is focused, its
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
        if state == current:
            return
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

    def _close_rect(self) -> QRectF:
        """The square at the right end of the strip that closes the pane."""
        strip = self._strip_rect()
        return QRectF(
            strip.right() - strip.height(), strip.top(), strip.height(), strip.height()
        )

    def _in_close_button(self, pos: QPointF) -> bool:
        return self._close_rect().contains(pos)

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
        if event.button() is Qt.MouseButton.LeftButton and self._in_close_button(
            event.position()
        ):
            # Without making it the active pane first: it is about to go, and
            # the keyboard should stay where it is.
            self._pressed_close = True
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
        if self._pressed_close and event.button() is Qt.MouseButton.LeftButton:
            self._pressed_close = False
            # Like any button, sliding off it before letting go backs out.
            if self._in_close_button(event.position()):
                self.close_requested.emit()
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
            closes = self._in_close_button(QPointF(event.pos()))
            QToolTip.showText(
                event.globalPos(),
                "Close pane" if closes else "Drag to move, double-click to rename",
                self,
            )
            return True
        return super().event(event)

    def mouseDoubleClickEvent(self, event) -> None:
        """Double-clicking the name renames the pane, like a tab."""
        if self._in_close_button(event.position()):
            return
        if self._in_strip(event.position()):
            self.prompt_rename()
            return
        super().mouseDoubleClickEvent(event)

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

        close = self._close_rect()
        arm = close.height() / 6
        middle = close.center()
        pen.setColor(
            colour
            if self._is_active_pane
            else palette.color(QPalette.ColorRole.WindowText)
        )
        painter.setPen(pen)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for slope in (1, -1):
            offset = QPointF(arm, arm * slope)
            painter.drawLine(middle - offset, middle + offset)

        font = self._label_font()
        metrics = QFontMetrics(font)
        room = close.left() - 2 * PANE_LABEL_INDENT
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
