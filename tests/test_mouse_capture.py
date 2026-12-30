"""Selecting text while the program in the terminal has captured the mouse.

Driven with real mouse events against the real page, because the bug this
covers lived in how xterm.js reacts to them: every report it sends the
program counts as user input, and user input clears the selection.
"""

from __future__ import annotations

import sys

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from conftest import FakePtySession
from qtxterm.terminal_widget import TerminalWidget

LEFT = Qt.MouseButton.LeftButton
RIGHT = Qt.MouseButton.RightButton
NO_BUTTON = Qt.MouseButton.NoButton
PLAIN = Qt.KeyboardModifier.NoModifier
FORCE_SELECT = (
    Qt.KeyboardModifier.AltModifier
    if sys.platform == "darwin"
    else Qt.KeyboardModifier.ShiftModifier
)
# What Claude Code asks for: clicks, drags, all motion, SGR encoding.
CAPTURE_MOUSE = "\x1b[?1000h\x1b[?1002h\x1b[?1003h\x1b[?1006h"


@pytest.fixture
def terminal(qtbot):
    widget = TerminalWidget(pty_session=FakePtySession())
    qtbot.addWidget(widget)
    widget.resize(800, 500)
    widget.show()
    qtbot.waitUntil(lambda: widget.is_pty_started, timeout=15000)
    widget._bridge.output.emit("hello world foo bar\r\n" + CAPTURE_MOUSE)
    # Motion is only reported once the page has processed the request.
    qtbot.waitUntil(lambda: _hover_is_reported(widget, qtbot), timeout=10000)
    return widget


def _mouse(widget, qtbot, kind, x, y, button, buttons, modifiers=PLAIN) -> None:
    target = widget._view.focusProxy() or widget._view
    pos = QPointF(x, y)
    QApplication.sendEvent(
        target,
        QMouseEvent(kind, pos, target.mapToGlobal(pos), button, buttons, modifiers),
    )
    qtbot.wait(50)


def _click(widget, qtbot, button, x, y) -> None:
    _mouse(widget, qtbot, QEvent.Type.MouseButtonPress, x, y, button, button)
    _mouse(widget, qtbot, QEvent.Type.MouseButtonRelease, x, y, button, NO_BUTTON)


def _hover(widget, qtbot) -> None:
    for x in (140, 180, 220):
        _mouse(widget, qtbot, QEvent.Type.MouseMove, x, 60, NO_BUTTON, NO_BUTTON)


def _hover_is_reported(widget, qtbot) -> bool:
    before = len(widget._pty.write_calls)
    _hover(widget, qtbot)
    return len(widget._pty.write_calls) > before


def _force_select(widget, qtbot) -> str:
    press, move, release = (
        QEvent.Type.MouseButtonPress,
        QEvent.Type.MouseMove,
        QEvent.Type.MouseButtonRelease,
    )
    _mouse(widget, qtbot, press, 12, 12, LEFT, LEFT, FORCE_SELECT)
    for x in (40, 80, 120):
        _mouse(widget, qtbot, move, x, 12, NO_BUTTON, LEFT, FORCE_SELECT)
    _mouse(widget, qtbot, release, 120, 12, LEFT, NO_BUTTON, FORCE_SELECT)
    qtbot.waitUntil(lambda: widget.selection != "", timeout=5000)
    return widget.selection


def test_selection_survives_moving_the_pointer_and_right_clicking(
    terminal, qtbot
) -> None:
    seen_by_menu = []
    terminal.context_menu_requested.connect(
        lambda _pos: seen_by_menu.append(terminal.selection)
    )
    selected = _force_select(terminal, qtbot)

    assert not _hover_is_reported(terminal, qtbot)
    qtbot.wait(200)
    assert terminal.selection == selected

    _click(terminal, qtbot, RIGHT, 60, 12)
    qtbot.waitUntil(lambda: bool(seen_by_menu), timeout=5000)
    qtbot.wait(200)
    assert seen_by_menu == [selected]
    assert terminal.selection == selected


def test_a_left_click_dismisses_the_selection_and_reporting_resumes(
    terminal, qtbot
) -> None:
    _force_select(terminal, qtbot)
    _click(terminal, qtbot, LEFT, 400, 300)
    qtbot.waitUntil(lambda: terminal.selection == "", timeout=5000)
    assert _hover_is_reported(terminal, qtbot)


def test_selecting_the_same_text_again_is_noticed(terminal, qtbot) -> None:
    """xterm.js announces no change when a cleared range is selected again."""
    selected = _force_select(terminal, qtbot)
    _click(terminal, qtbot, LEFT, 400, 300)
    qtbot.waitUntil(lambda: terminal.selection == "", timeout=5000)
    # Long enough not to count as a double click on the next press.
    qtbot.wait(600)
    assert _force_select(terminal, qtbot) == selected


def test_selection_survives_capture_being_requested_again(terminal, qtbot) -> None:
    """Claude Code repeats the request on the first input after a pause."""
    selected = _force_select(terminal, qtbot)
    terminal._bridge.output.emit(CAPTURE_MOUSE)
    qtbot.wait(300)
    assert terminal.selection == selected

    # Held back, not lost: once the selection goes, capture works as before.
    _click(terminal, qtbot, LEFT, 400, 300)
    qtbot.waitUntil(lambda: terminal.selection == "", timeout=5000)
    qtbot.wait(100)
    assert _hover_is_reported(terminal, qtbot)


def test_capture_turned_off_during_a_selection_stays_off(terminal, qtbot) -> None:
    _force_select(terminal, qtbot)
    terminal._bridge.output.emit(
        CAPTURE_MOUSE + "\x1b[?1003l\x1b[?1002l\x1b[?1000l\x1b[?1006l"
    )
    qtbot.wait(300)
    _click(terminal, qtbot, LEFT, 400, 300)
    qtbot.wait(300)
    assert not _hover_is_reported(terminal, qtbot)
