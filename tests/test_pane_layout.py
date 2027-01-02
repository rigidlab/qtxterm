"""Minimizing, maximizing and arranging panes."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QPointF, QSettings, Qt
from PySide6.QtGui import QKeySequence, QMouseEvent
from PySide6.QtWidgets import QApplication

from conftest import FakePtySession
from qtxterm import shortcuts, terminal_widget, tiling
from qtxterm.main_window import MainWindow
from qtxterm.minimized_bar import MinimizedBar
from qtxterm.pane_menu import PaneMenu
from qtxterm.pane_splitter import SMALLEST_BY_KEYBOARD
from qtxterm.terminal_tabs import _RESIZE_STEP, PANE_BROWSER, TerminalTabWidget

SIDE_BY_SIDE = Qt.Orientation.Horizontal
STACKED = Qt.Orientation.Vertical


@pytest.fixture(autouse=True)
def fake_shells(monkeypatch) -> None:
    monkeypatch.setattr(terminal_widget, "create_pty_session", FakePtySession)


@pytest.fixture
def tabs(qtbot):
    widget = TerminalTabWidget()
    qtbot.addWidget(widget)
    widget.resize(1000, 640)
    widget.show()
    qtbot.waitExposed(widget)
    return widget


def tab(tabs, name: str):
    pane = tabs.new_tab(shell="/bin/bash", pty_session=FakePtySession())
    pane.rename(name)
    return pane


def split(tabs, qtbot, name: str, orientation=SIDE_BY_SIDE):
    pane = tabs.split_active(
        orientation, shell="/bin/bash", pty_session=FakePtySession()
    )
    pane.rename(name)
    qtbot.wait(20)
    return pane


@pytest.fixture
def nested(tabs, qtbot):
    """a | b over c | d"""
    a, b = tab(tabs, "a"), split(tabs, qtbot, "b")
    d = split(tabs, qtbot, "d")
    tabs.set_layout(tiling.COLUMNS)  # Three in one splitter, not nested.
    tabs._layouts.clear()  # From here on as if divided up by hand.
    tabs.activate_pane(b)
    c = split(tabs, qtbot, "c", STACKED)
    return a, b, c, d


def rects(tabs) -> dict[str, tuple[int, int, int, int]]:
    """Where the panes in view are, by name."""
    return {
        pane.custom_name: tabs.pane_rect(pane).getRect()
        for pane in tabs.panes_in_current_tab()
        if pane.isVisible()
    }


def near(before: dict, after: dict, slack: int = 3) -> bool:
    return before.keys() == after.keys() and all(
        abs(x - y) <= slack
        for name in before
        for x, y in zip(before[name], after[name], strict=True)
    )


def assert_fills_the_tab(tabs) -> None:
    """No gap where a hidden pane was: only dividers are uncovered."""
    page = tabs.currentWidget()
    covered = sum(w * h for _x, _y, w, h in rects(tabs).values())
    assert covered > 0.96 * page.width() * page.height()


def click(pane, button: str) -> None:
    pos = pane._button_rects()[button].center()
    left = Qt.MouseButton.LeftButton
    for kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
        event = QMouseEvent(
            kind,
            pos,
            QPointF(pane.mapToGlobal(pos)),
            left,
            left,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(pane, event)


def press(tabs, qtbot, action: str) -> None:
    chord = QKeySequence(shortcuts.sequences_for(action)[0])[0]
    window = tabs.window().windowHandle()
    qtbot.keyClick(window, chord.key(), chord.keyboardModifiers())
    qtbot.wait(20)


# -- maximize ---------------------------------------------------------------


def test_maximizing_covers_the_tab_and_putting_back_restores_it(
    tabs, qtbot, nested
) -> None:
    _a, _b, c, _d = nested
    tabs.currentWidget().setSizes([200, 500, 280])
    qtbot.wait(20)
    before = rects(tabs)

    click(c, "maximize")
    qtbot.wait(20)
    assert set(rects(tabs)) == {"c"}
    assert_fills_the_tab(tabs)
    assert tabs.active_pane() is c

    click(c, "maximize")
    qtbot.wait(20)
    assert near(before, rects(tabs)), (before, rects(tabs))


def test_a_window_resized_while_maximized_keeps_the_proportions(
    tabs, qtbot, nested
) -> None:
    tabs.currentWidget().setSizes([200, 500, 280])
    tabs.toggle_maximized(nested[3])
    tabs.resize(700, 500)
    qtbot.wait(20)
    tabs.toggle_maximized(nested[3])
    qtbot.wait(20)

    widths = {name: rect[2] for name, rect in rects(tabs).items()}
    assert widths["a"] / widths["d"] == pytest.approx(200 / 280, abs=0.05)
    assert widths["b"] / widths["d"] == pytest.approx(500 / 280, abs=0.08)


@pytest.mark.parametrize("change", ["split", "move away", "close", "arrange"])
def test_changing_the_layout_puts_a_maximized_pane_back(
    tabs, qtbot, nested, change
) -> None:
    _a, b, _c, _d = nested
    tabs.toggle_maximized(b)
    if change == "split":
        split(tabs, qtbot, "e")
        expected = {"a", "b", "c", "d", "e"}
    elif change == "move away":
        tabs.move_pane_to_new_tab(b)
        assert not b.is_maximized
        tabs.setCurrentIndex(0)
        expected = {"a", "c", "d"}
    elif change == "close":
        tabs.close_pane(b)
        expected = {"a", "c", "d"}
    else:
        tabs.set_layout(tiling.ROWS)
        expected = {"a", "b", "c", "d"}
    qtbot.wait(20)

    assert set(rects(tabs)) == expected
    assert_fills_the_tab(tabs)
    assert not any(pane.is_maximized for pane in tabs.panes_in_current_tab())


# -- minimize ---------------------------------------------------------------


def test_the_others_fill_the_space_of_a_minimized_pane(tabs, qtbot, nested) -> None:
    a, b, c, _d = nested
    tabs.activate_pane(a)
    before = rects(tabs)

    click(b, "minimize")
    qtbot.wait(20)
    assert set(rects(tabs)) == {"a", "c", "d"}
    assert_fills_the_tab(tabs)
    # The one being worked in keeps the keyboard.
    assert tabs.active_pane() is a

    # Its whole column goes when both halves of it have.
    tabs.minimize_pane(c)
    qtbot.wait(20)
    assert set(rects(tabs)) == {"a", "d"}
    assert_fills_the_tab(tabs)

    assert tabs.restore_pane() is True
    assert tabs.active_pane() is c
    assert tabs.restore_pane() is True
    qtbot.wait(20)
    assert near(before, rects(tabs)), (before, rects(tabs))
    assert tabs.restore_pane() is False


def test_a_divider_dragged_meanwhile_stays_where_it_was_put(
    tabs, qtbot, nested
) -> None:
    _a, b, c, _d = nested
    root = tabs.currentWidget()
    root.setSizes([300, 400, 300])
    qtbot.wait(20)
    tabs.minimize_pane(b)
    tabs.minimize_pane(c)
    root.setSizes([100, 0, 500])  # a is now a fifth of d.
    qtbot.wait(20)
    tabs.restore_pane(b)
    qtbot.wait(20)

    widths = {name: rect[2] for name, rect in rects(tabs).items()}
    assert widths["d"] / widths["a"] == pytest.approx(5, abs=0.4)
    assert widths["b"] / 1000 == pytest.approx(0.4, abs=0.03)


@pytest.mark.parametrize("change", ["swap", "close", "split"])
def test_a_place_keeps_its_size_when_something_else_takes_it(
    tabs, qtbot, nested, change
) -> None:
    """While a neighbour is minimized, so nobody can see what it should be."""
    a, b, c, d = nested
    tabs.currentWidget().setSizes([200, 500, 280])
    qtbot.wait(20)
    middle = b.parentWidget()
    tabs.minimize_pane(d)
    if change == "swap":
        assert tabs.swap_panes(a, b)
    elif change == "close":
        tabs.close_pane(c)  # Its splitter goes, and b takes that place.
        middle = b
    else:
        tabs.activate_pane(a)
        split(tabs, qtbot, "e", STACKED)
    tabs.restore_pane(d)
    qtbot.wait(20)

    assert d.width() == pytest.approx(280, abs=8)
    assert middle.width() == pytest.approx(500, abs=8)


@pytest.mark.parametrize("arranged", [False, True])
def test_moving_into_a_tab_that_changed_in_the_background(
    tabs, qtbot, arranged
) -> None:
    """It has not been laid out since, so it has no sizes to go by."""
    a, b = tab(tabs, "a"), split(tabs, qtbot, "b")
    c = split(tabs, qtbot, "c")
    if arranged:
        tabs.set_layout(tiling.MAIN)
        qtbot.wait(20)
    moved = tab(tabs, "moved")
    qtbot.wait(20)
    tabs.close_pane(c)
    tabs.resize(800, 600)

    tabs.move_pane_to_tab(moved, tabs.widget(0))
    qtbot.wait(40)

    widths = {name: rect[2] for name, rect in rects(tabs).items()}
    assert set(widths) == {"a", "b", "moved"}
    assert min(widths.values()) > 150, widths
    assert_fills_the_tab(tabs)
    assert a.isVisible() and b.isVisible()


@pytest.mark.parametrize("state", ["maximized", "minimized neighbour"])
@pytest.mark.parametrize("resized", [False, True])
def test_a_pane_that_closes_in_a_background_tab(tabs, qtbot, state, resized) -> None:
    """The others come back into view in a tab that is not itself on show."""
    a, b = tab(tabs, "a"), split(tabs, qtbot, "b")
    c = split(tabs, qtbot, "c")
    tabs.set_layout(tiling.COLUMNS)
    qtbot.wait(20)
    if state == "maximized":
        tabs.toggle_maximized(c)
    else:
        tabs.minimize_pane(a)
        tabs.minimize_pane(b)
    qtbot.wait(20)
    tab(tabs, "other")
    qtbot.wait(20)

    tabs.close_pane(c)
    tabs.restore_pane(a)
    tabs.restore_pane(b)
    tabs.setCurrentIndex(1)
    if resized:
        tabs.resize(800, 600)
    tabs.setCurrentIndex(0)
    qtbot.wait(40)

    assert a.width() == pytest.approx(b.width(), abs=4)
    assert_fills_the_tab(tabs)


@pytest.mark.parametrize("then", ["come back", "resize", "join"])
def test_a_maximized_pane_that_moves_to_a_new_tab(tabs, qtbot, then) -> None:
    """The panes it covered come back in a tab that is no longer on show."""
    a, b = tab(tabs, "a"), split(tabs, qtbot, "b")
    c = split(tabs, qtbot, "c")
    tabs.toggle_maximized(b)
    qtbot.wait(20)
    tabs.move_pane_to_new_tab(b)
    qtbot.wait(20)

    if then == "resize":
        tabs.resize(700, 500)
        qtbot.wait(20)
    if then == "join":
        tabs.move_pane_to_tab(b, tabs.widget(0))
    else:
        tabs.setCurrentIndex(0)
    qtbot.wait(40)

    widths = sorted(pane.width() for pane in tabs.visible_panes())
    if then == "join":
        assert widths == pytest.approx([248, 248, 496], abs=8)
    else:
        assert a.width() == pytest.approx(c.width(), abs=4)
    assert_fills_the_tab(tabs)


@pytest.mark.parametrize("resized", [False, True])
def test_the_pane_left_in_a_nested_split_takes_all_its_space(
    tabs, qtbot, nested, resized
) -> None:
    a, b, c, d = nested
    tabs.set_layout(tiling.GRID)  # a b over c d
    qtbot.wait(20)
    if resized:
        tabs.resize(700, 500)
    tabs.move_pane_to_new_tab(d)
    tabs.setCurrentIndex(0)
    qtbot.wait(40)

    assert a.width() == pytest.approx(b.width(), abs=4)
    assert c.height() == pytest.approx(a.height(), abs=8)
    assert_fills_the_tab(tabs)


@pytest.mark.parametrize("vertical", [False, True])
def test_a_split_within_a_split_shares_in_a_resize(tabs, qtbot, vertical) -> None:
    """One side used to take the whole change, down to nothing."""
    outer, inner = (STACKED, SIDE_BY_SIDE) if vertical else (SIDE_BY_SIDE, STACKED)
    a = tab(tabs, "a")
    split(tabs, qtbot, "b", outer)
    split(tabs, qtbot, "c", inner)

    for size in ((600, 400), (1200, 800), (1000, 640)):
        tabs.resize(*size)
        qtbot.wait(20)
        first, second = tabs.currentWidget().sizes()
        assert first == pytest.approx(second, abs=4)
    assert a.isVisible()


@pytest.mark.parametrize("layout", [None, tiling.GRID])
@pytest.mark.parametrize("count", [1, 3])
def test_every_pane_can_be_minimized(window, qtbot, count, layout) -> None:
    tabs = window._tabs
    tab(tabs, "a")
    for name in "bc"[: count - 1]:
        split(tabs, qtbot, name)
    if layout:
        tabs.set_layout(layout)
    qtbot.wait(20)
    title, before = tabs.tabText(0), rects(tabs)
    for _ in range(count):
        assert "minimize" in tabs.active_pane()._button_rects()
        press(tabs, qtbot, shortcuts.MINIMIZE_PANE)

    assert rects(tabs) == {} and tabs.active_pane() is None
    assert len(tabs.minimized_panes()) == count
    assert tabs.count() == 1 and tabs.tabText(0) == title
    # With the keyboard on the last to go, so Enter brings that one back.
    last = tabs.minimized_panes()[-1]
    assert selected(window) == last.custom_name
    assert tabs.minimize_pane() is False

    # Nor does it come back by itself, by going to another tab and returning.
    tab(tabs, "other")
    tabs.setCurrentIndex(0)
    qtbot.wait(20)
    assert rects(tabs) == {}

    for _ in range(count):
        press(tabs, qtbot, shortcuts.RESTORE_PANE)
    qtbot.wait(20)
    assert near(before, rects(tabs)), (before, rects(tabs))
    assert tabs.active_pane() is not None
    if count == 1:
        assert tabs.currentWidget() is tabs.active_pane()


@pytest.mark.parametrize("layout", [None, tiling.COLUMNS])
@pytest.mark.parametrize("count", [1, 2])
@pytest.mark.parametrize("how", ["add", "split", "join"])
def test_a_new_pane_in_an_empty_looking_tab(tabs, qtbot, how, count, layout) -> None:
    tab(tabs, "a")
    if count == 2:
        split(tabs, qtbot, "b")
    if layout:
        tabs.set_layout(layout)
    for _ in range(count):
        tabs.minimize_pane()
    if how == "add":
        add(tabs, qtbot, "new")
    elif how == "split":
        split(tabs, qtbot, "new", STACKED)
    else:
        tabs.move_pane_to_tab(tab(tabs, "new"), tabs.widget(0))
    qtbot.wait(20)
    assert set(rects(tabs)) == {"new"}
    assert_fills_the_tab(tabs)

    while tabs.restore_pane():
        pass
    qtbot.wait(20)
    shown = rects(tabs)
    assert len(shown) == count + 1
    assert min(min(w, h) for _x, _y, w, h in shown.values()) > 100, shown
    assert_fills_the_tab(tabs)


def test_a_pane_put_beside_a_minimized_one_has_its_share(tabs, qtbot, nested) -> None:
    a, _b, _c, d = nested
    tabs.minimize_pane(d)
    qtbot.wait(20)
    tabs.move_pane_beside(a, d, STACKED)
    qtbot.wait(20)
    assert a.width() > 200
    assert_fills_the_tab(tabs)


def test_closing_a_minimized_pane_brings_none_back(tabs, qtbot) -> None:
    a, b, c = tab(tabs, "a"), split(tabs, qtbot, "b"), split(tabs, qtbot, "c")
    for pane in (a, b, c):
        tabs.minimize_pane(pane)
    tabs.close_pane(b)
    tabs.close_pane(c)
    qtbot.wait(20)
    assert rects(tabs) == {} and tabs.minimized_panes() == [a]

    assert tabs.restore_pane() is True
    assert tabs.currentWidget() is a
    tabs.minimize_pane()
    tabs.close_pane(a)
    assert tabs.count() == 0


def test_a_lone_minimized_pane_moves_and_keeps_no_wrapping(tabs, qtbot) -> None:
    a = tab(tabs, "a")
    tabs.minimize_pane()
    tabs.set_layout(tiling.GRID)
    tabs.set_layout(None)
    tabs.restore_pane()
    assert tabs.currentWidget() is a

    tabs.minimize_pane()
    assert tabs.move_pane_to_new_tab(a) is None  # It has one already.
    b = tab(tabs, "b")
    assert tabs.move_pane_to_tab(a, b) is True
    qtbot.wait(20)
    assert tabs.count() == 1
    assert set(rects(tabs)) == {"a", "b"}


def test_layouts_change_with_every_pane_minimized(tabs, qtbot, nested) -> None:
    before = rects(tabs)
    for pane in nested:
        tabs.minimize_pane(pane)
    for _ in range(len(tiling.LAYOUTS) + 1):
        assert tabs.next_layout() is True
        assert rects(tabs) == {}
    assert tabs.layout_name() is None
    while tabs.restore_pane():
        pass
    qtbot.wait(20)
    assert near(before, rects(tabs), slack=8), (before, rects(tabs))


@pytest.mark.parametrize("how", ["closed", "moved"])
def test_a_minimized_pane_takes_the_place_of_the_last_in_view(tabs, qtbot, how) -> None:
    a, b, c = tab(tabs, "a"), split(tabs, qtbot, "b"), split(tabs, qtbot, "c")
    tabs.minimize_pane(a)
    tabs.minimize_pane(b)
    if how == "closed":
        tabs.close_pane(c)
    else:
        tabs.move_pane_to_new_tab(c)
        tabs.setCurrentIndex(0)
    qtbot.wait(20)

    assert len(rects(tabs)) == 1
    assert not tabs.active_pane().is_minimized
    assert_fills_the_tab(tabs)
    assert len(tabs.minimized_panes()) == 1


def test_minimized_panes_are_not_neighbours(tabs, qtbot) -> None:
    a, b, c = tab(tabs, "a"), split(tabs, qtbot, "b"), split(tabs, qtbot, "c")
    tabs.minimize_pane(b)
    qtbot.wait(20)
    tabs.activate_pane(a)

    assert tabs.focus_pane_in_direction(1, 0) is c
    tabs.toggle_maximized(c)
    assert tabs.focus_pane_in_direction(-1, 0) is None


def test_joining_a_tab_with_minimized_panes(tabs, qtbot) -> None:
    tab(tabs, "a")
    b = split(tabs, qtbot, "b")
    tabs.minimize_pane(b)
    moved = tab(tabs, "moved")

    tabs.move_pane_to_tab(moved, tabs.widget(0))
    qtbot.wait(20)

    assert set(rects(tabs)) == {"a", "moved"}
    assert tabs.minimized_panes() == [b]


def test_the_bar_lists_minimized_panes_of_the_current_tab(tabs, qtbot) -> None:
    bar = MinimizedBar(tabs)
    qtbot.addWidget(bar)
    tab(tabs, "a")
    b, c = split(tabs, qtbot, "b&b"), split(tabs, qtbot, "c")
    assert bar.isHidden()

    tabs.minimize_pane(c)
    tabs.minimize_pane(b)
    assert [button.text() for button in bar.buttons()] == ["c:c", "b:b&&b"]
    assert not bar.isHidden()

    tab(tabs, "other")
    assert bar.isHidden()
    tabs.setCurrentIndex(0)
    assert not bar.isHidden()

    bar.buttons()[0].click()
    assert tabs.active_pane() is c
    assert [button.text() for button in bar.buttons()] == ["b:b&&b"]
    tabs.close_pane(b)
    assert bar.isHidden()


def test_the_window_shows_the_bar_under_the_tab(qtbot, tmp_path) -> None:
    settings = QSettings(str(tmp_path / "window.ini"), QSettings.Format.IniFormat)
    window = MainWindow(settings=settings)
    qtbot.addWidget(window)
    window.show()
    tabs, bar = window._tabs, window._minimized_bar
    tab(tabs, "a")
    split(tabs, qtbot, "b")
    assert not bar.isVisible()

    tabs.minimize_pane()

    assert bar.isVisible()
    qtbot.wait(20)
    assert bar.geometry().top() > tabs.geometry().bottom() - 1
    window.close()


@pytest.fixture
def window(qtbot, tmp_path):
    settings = QSettings(str(tmp_path / "bar.ini"), QSettings.Format.IniFormat)
    window = MainWindow(settings=settings)
    qtbot.addWidget(window)
    window.resize(1000, 640)
    window.show()
    window.activateWindow()
    qtbot.waitExposed(window)
    yield window
    window.close()


def selected(window) -> str | None:
    pane = window._minimized_bar._selected()
    return pane.custom_name if pane else None


def test_the_keyboard_reaches_minimized_panes(window, qtbot) -> None:
    tabs = window._tabs
    a = tab(tabs, "a")
    below = split(tabs, qtbot, "below", STACKED)
    b, c = split(tabs, qtbot, "b"), split(tabs, qtbot, "c")
    tabs.minimize_pane(b)
    tabs.minimize_pane(c)
    tabs.activate_pane(a)

    press(tabs, qtbot, shortcuts.FOCUS_PANE_DOWN)
    assert tabs.active_pane() is below and selected(window) is None
    press(tabs, qtbot, shortcuts.FOCUS_PANE_DOWN)
    assert selected(window) == "b"
    # Neither end wraps around, nor leads back to the panes.
    for action, name in (
        (shortcuts.FOCUS_PANE_LEFT, "b"),
        (shortcuts.FOCUS_PANE_RIGHT, "c"),
        (shortcuts.FOCUS_PANE_RIGHT, "c"),
        (shortcuts.FOCUS_PANE_DOWN, "c"),
    ):
        press(tabs, qtbot, action)
        assert selected(window) == name
    assert set(rects(tabs)) == {"a", "below"}

    press(tabs, qtbot, shortcuts.FOCUS_PANE_UP)
    assert selected(window) is None
    assert tabs._owning_pane(QApplication.focusWidget()) is below

    press(tabs, qtbot, shortcuts.FOCUS_PANE_DOWN)
    press(tabs, qtbot, shortcuts.FOCUS_PANE_RIGHT)
    qtbot.keyClick(window.windowHandle(), Qt.Key.Key_Return)
    qtbot.wait(20)
    assert tabs.active_pane() is c and not c.is_minimized
    assert tabs._owning_pane(QApplication.focusWidget()) is c
    assert tabs.minimized_panes() == [b]


def test_the_selection_survives_a_rename_and_not_its_pane(window, qtbot) -> None:
    tabs = window._tabs
    a = tab(tabs, "a")
    b, c = split(tabs, qtbot, "b"), split(tabs, qtbot, "c")
    tabs.minimize_pane(b)
    tabs.minimize_pane(c)
    press(tabs, qtbot, shortcuts.FOCUS_PANE_DOWN)
    b.rename("renamed")
    assert selected(window) == "renamed"

    # Closes what is selected, not the pane last typed in.
    press(tabs, qtbot, shortcuts.CLOSE_PANE)
    assert tabs.panes_in_current_tab() == [a, c]
    assert tabs._owning_pane(QApplication.focusWidget()) is a

    press(tabs, qtbot, shortcuts.FOCUS_PANE_DOWN)
    assert selected(window) == "c"
    qtbot.keyClick(window.windowHandle(), Qt.Key.Key_Escape)
    assert tabs._owning_pane(QApplication.focusWidget()) is a


def test_changing_tab_from_the_bar_goes_to_a_pane(window, qtbot) -> None:
    tabs = window._tabs
    other = tab(tabs, "other")
    tab(tabs, "a")
    split(tabs, qtbot, "b")
    tabs.minimize_pane()
    press(tabs, qtbot, shortcuts.FOCUS_PANE_DOWN)
    assert selected(window) == "b"

    press(tabs, qtbot, shortcuts.NEXT_TAB)
    assert tabs.active_pane() is other
    assert tabs._owning_pane(QApplication.focusWidget()) is other


# -- arrange ----------------------------------------------------------------


def test_equal_columns_and_rows(tabs, qtbot, nested) -> None:
    tabs.set_layout(tiling.COLUMNS)
    qtbot.wait(20)
    shown = rects(tabs)
    assert list(shown) == ["a", "b", "c", "d"]
    widths = [rect[2] for rect in shown.values()]
    assert max(widths) - min(widths) <= 2
    assert_fills_the_tab(tabs)

    tabs.set_layout(tiling.ROWS)
    qtbot.wait(20)
    heights = [rect[3] for rect in rects(tabs).values()]
    assert max(heights) - min(heights) <= 2
    assert_fills_the_tab(tabs)


def test_the_active_pane_is_the_main_one(tabs, qtbot, nested) -> None:
    c = nested[2]
    tabs.activate_pane(c)
    tabs.set_layout(tiling.MAIN)
    qtbot.wait(20)

    shown = rects(tabs)
    assert list(shown) == ["c", "a", "b", "d"]
    assert shown["c"][2] == pytest.approx(500, abs=8)
    assert shown["c"][3] > 3 * shown["a"][3]
    assert tabs.active_pane() is c


@pytest.mark.parametrize("layout", tiling.LAYOUTS)
def test_arranging_again_moves_nothing(tabs, qtbot, nested, layout) -> None:
    split(tabs, qtbot, "e")
    tabs.set_layout(layout)
    qtbot.wait(20)
    before = rects(tabs)
    assert len(before) == 5
    assert_fills_the_tab(tabs)

    tabs.set_layout(layout)
    qtbot.wait(20)

    assert near(before, rects(tabs)), (before, rects(tabs))


def test_minimized_panes_stay_away_when_arranging(tabs, qtbot, nested) -> None:
    b = nested[1]
    tabs.minimize_pane(b)
    tabs.set_layout(tiling.COLUMNS)
    qtbot.wait(20)
    assert list(rects(tabs)) == ["a", "c", "d"]
    assert_fills_the_tab(tabs)

    tabs.restore_pane(b)
    qtbot.wait(20)
    shown = rects(tabs)
    assert set(shown) == {"a", "b", "c", "d"}
    assert min(rect[2] for rect in shown.values()) > 200


def test_arranging_keeps_the_tabs_name_and_place(tabs, qtbot, nested) -> None:
    tab(tabs, "other")
    tabs.rename_tab(0, "work")
    tabs.setCurrentIndex(0)
    tabs.set_layout(tiling.GRID)
    assert [tabs.tabText(i) for i in range(2)] == ["0:work", "1:bash"]
    assert tabs.currentIndex() == 0


def test_a_layout_picked_with_one_pane_waits_for_more(tabs, qtbot) -> None:
    assert tabs.set_layout(tiling.ROWS) is False  # No tab at all.
    tab(tabs, "a")
    assert tabs.set_layout(tiling.ROWS) is True
    add(tabs, qtbot, "b")
    split(tabs, qtbot, "c")
    heights = [rect[3] for rect in rects(tabs).values()]
    assert len(heights) == 3 and max(heights) - min(heights) <= 2


# -- a layout is kept -------------------------------------------------------


def assert_columns(tabs, names: str) -> None:
    shown = rects(tabs)
    assert "".join(shown) == names
    widths = [rect[2] for rect in shown.values()]
    assert max(widths) - min(widths) <= 3, shown
    assert_fills_the_tab(tabs)


def test_a_layout_survives_every_change(tabs, qtbot, nested) -> None:
    a, b, c, d = nested
    tabs.set_layout(tiling.COLUMNS)
    tabs.activate_pane(b)
    split(tabs, qtbot, "e", STACKED)  # Beside the one split, as a column.
    assert_columns(tabs, "abecd")

    def then(names: str) -> None:
        qtbot.wait(20)
        assert_columns(tabs, names)
        assert tabs.layout_name() == tiling.COLUMNS

    tabs.minimize_pane(b)
    then("aecd")
    tabs.close_pane(c)
    then("aed")
    tabs.restore_pane(b)  # To its own place, not the end.
    then("abed")
    assert tabs.active_pane() is b
    tabs.swap_panes(a, d)
    then("dbea")
    tabs.move_pane_beside(a, d, STACKED, before=True)
    then("adbe")
    tabs.move_pane_beside(a, b, SIDE_BY_SIDE)
    then("dbae")
    tabs.toggle_maximized(a)
    assert set(rects(tabs)) == {"a"}
    tabs.toggle_maximized(a)
    then("dbae")
    tabs.move_pane_to_new_tab(a)
    assert tabs.layout_name() is None
    tabs.setCurrentIndex(0)
    then("dbe")
    tabs.move_pane_to_tab(a, tabs.widget(0))
    qtbot.wait(20)
    assert set(rects(tabs)) == set("dbea")


def test_a_shell_that_exits_in_the_background_keeps_the_layout(
    tabs, qtbot, nested
) -> None:
    tabs.set_layout(tiling.COLUMNS)
    other = tab(tabs, "other")
    tabs.resize(700, 500)
    tabs.close_pane(nested[1])  # As one whose shell exits is.
    qtbot.wait(20)
    assert tabs.active_pane() is other
    tabs.setCurrentIndex(0)
    qtbot.wait(20)
    assert_columns(tabs, "acd")


def test_the_last_in_view_closing_brings_one_back_in_a_layout(tabs, qtbot) -> None:
    tab(tabs, "a")
    split(tabs, qtbot, "b")
    c = split(tabs, qtbot, "c")
    tabs.set_layout(tiling.GRID)
    for pane in tabs.panes_in_current_tab()[:2]:
        tabs.minimize_pane(pane)
    tabs.close_pane(c)
    qtbot.wait(20)
    assert len(rects(tabs)) == 1
    assert len(tabs.minimized_panes()) == 1
    assert_fills_the_tab(tabs)


# -- and undone -------------------------------------------------------------


def test_no_layout_goes_back_to_how_it_was(tabs, qtbot, nested) -> None:
    tabs.currentWidget().setSizes([200, 500, 280])
    qtbot.wait(20)
    before = rects(tabs)
    assert tabs.set_layout(None) is False  # Nothing to undo yet.

    for layout in tiling.LAYOUTS:  # From one to the next, then all the way back.
        tabs.set_layout(layout)
        qtbot.wait(20)
    assert not near(before, rects(tabs))
    assert tabs.set_layout(None) is True
    qtbot.wait(20)

    assert near(before, rects(tabs)), (before, rects(tabs))
    assert tabs.layout_name() is None


def test_no_layout_keeps_what_changed_since(tabs, qtbot, nested) -> None:
    a, b, _c, d = nested
    tabs.currentWidget().setSizes([200, 500, 280])
    qtbot.wait(20)
    tabs.set_layout(tiling.GRID)
    tabs.swap_panes(a, d)  # Placed by the layout, so undone with it.
    add(tabs, qtbot, "e")
    add(tabs, qtbot, "f")
    tabs.close_pane(b)
    tabs.set_layout(None)
    qtbot.wait(20)

    shown = rects(tabs)
    assert set(shown) == set("acdef")
    assert shown["a"][2] == pytest.approx(200, abs=8)
    assert shown["c"][2] == pytest.approx(500, abs=8)
    assert shown["c"][3] == shown["a"][3]  # Took over what b had above it.
    # The newer ones share the last one's place, which is a tall one.
    for name in "def":
        assert shown[name][2] == pytest.approx(280, abs=8)
        assert shown[name][3] == pytest.approx(shown["a"][3] / 3, abs=8)
    assert_fills_the_tab(tabs)


def test_no_layout_with_minimized_panes(tabs, qtbot, nested) -> None:
    _a, b, c, _d = nested
    before = rects(tabs)
    tabs.minimize_pane(b)
    tabs.set_layout(tiling.ROWS)
    tabs.minimize_pane(c)
    tabs.set_layout(None)
    qtbot.wait(20)
    assert set(rects(tabs)) == {"a", "d"}
    assert_fills_the_tab(tabs)
    tabs.restore_pane(b)
    tabs.restore_pane(c)
    qtbot.wait(20)
    assert near(before, rects(tabs), slack=8), (before, rects(tabs))


def test_no_layout_when_nothing_of_the_old_is_left(tabs, qtbot) -> None:
    a = tab(tabs, "a")
    tabs.set_layout(tiling.ROWS)
    add(tabs, qtbot, "b")
    add(tabs, qtbot, "c")
    tabs.close_pane(a)
    qtbot.wait(20)
    before = rects(tabs)
    assert tabs.set_layout(None) is True
    qtbot.wait(20)
    assert near(before, rects(tabs))
    assert tabs.layout_name() is None


def test_the_button_names_the_layout_of_the_tab_on_show(tabs, qtbot) -> None:
    button = tabs._layout_button
    tab(tabs, "a")
    assert button.text() == "No Layout"
    tabs.set_layout(tiling.GRID)
    assert button.text() == "Grid"
    tab(tabs, "b")
    assert button.text() == "No Layout"
    tabs.setCurrentIndex(0)
    assert button.text() == "Grid"

    menu = tabs._layout_menu
    menu.refresh()
    marked = [a.text() for a in menu.actions() if "\t" in a.text()]
    assert marked == ["Grid\t\N{CHECK MARK}"]
    menu.actions()[0].trigger()
    assert button.text() == "No Layout"


# -- a new pane in the layout ------------------------------------------------


def add(tabs, qtbot, name: str):
    pane = tabs.add_pane(shell="/bin/bash", pty_session=FakePtySession())
    pane.rename(name)
    qtbot.wait(20)
    return pane


def test_adding_without_a_layout_divides_the_longer_side(tabs, qtbot) -> None:
    assert tabs.add_pane() is None
    a = tab(tabs, "a")
    qtbot.wait(20)
    add(tabs, qtbot, "b")
    add(tabs, qtbot, "c")
    shown = rects(tabs)
    assert shown["a"][2] == pytest.approx(500, abs=8)
    assert shown["b"][0] == shown["c"][0]  # Beside a, one above the other.
    assert shown["b"][1] < shown["c"][1]
    assert tabs.layout_name() is None

    tabs.activate_pane(a)
    tabs.toggle_maximized(a)
    add(tabs, qtbot, "d")  # By its real size, not the maximized one.
    assert rects(tabs)["d"][0] == rects(tabs)["a"][0]


@pytest.mark.parametrize("layout", [tiling.COLUMNS, tiling.ROWS, tiling.GRID])
def test_adding_keeps_the_layout_and_the_order(tabs, qtbot, nested, layout) -> None:
    tabs.set_layout(layout)
    tabs.activate_pane(nested[0])  # Last all the same, not beside this one.
    add(tabs, qtbot, "e")

    shown = rects(tabs)
    assert list(shown) == ["a", "b", "c", "d", "e"]
    tabs.set_layout(layout)
    qtbot.wait(20)
    assert near(shown, rects(tabs))


def test_adding_to_main_and_stack_joins_the_stack(tabs, qtbot, nested) -> None:
    tabs.activate_pane(nested[2])
    tabs.set_layout(tiling.MAIN)
    add(tabs, qtbot, "e")
    add(tabs, qtbot, "f")

    shown = rects(tabs)
    assert list(shown) == ["c", "a", "b", "d", "e", "f"]
    assert shown["c"][2] == pytest.approx(500, abs=8)
    assert_fills_the_tab(tabs)


@pytest.mark.parametrize("state", ["minimized", "maximized"])
def test_adding_beside_hidden_panes(tabs, qtbot, nested, state) -> None:
    tabs.set_layout(tiling.COLUMNS)
    b = nested[1]
    if state == "minimized":
        tabs.minimize_pane(b)
    else:
        tabs.toggle_maximized(b)
    add(tabs, qtbot, "e")

    hidden = {"b"} if state == "minimized" else set()
    assert set(rects(tabs)) == {"a", "b", "c", "d", "e"} - hidden
    assert b.is_minimized is (state == "minimized")
    widths = [rect[2] for rect in rects(tabs).values()]
    assert max(widths) - min(widths) <= 4


def test_adding_beside_a_browser_opens_a_terminal(tabs, qtbot) -> None:
    tabs.new_browser_tab("about:blank")
    pane = add(tabs, qtbot, "a")
    assert isinstance(pane, terminal_widget.TerminalWidget)


@pytest.mark.parametrize("key", [Qt.Key.Key_Return, Qt.Key.Key_Enter])
def test_both_enter_keys_add_a_pane(tabs, qtbot, key) -> None:
    tab(tabs, "a")
    # macOS has its own modifiers for this.
    chord = QKeySequence(shortcuts.sequences_for(shortcuts.ADD_PANE)[0])[0]
    held = chord.keyboardModifiers()
    qtbot.keyClick(tabs.window().windowHandle(), key, held)
    assert len(tabs.panes_in_current_tab()) == 2


# -- resize ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "action", "grows", "shrinks"),
    [
        ("a", shortcuts.RESIZE_PANE_RIGHT, "a", "b"),
        ("a", shortcuts.RESIZE_PANE_LEFT, "b", "a"),
        ("d", shortcuts.RESIZE_PANE_RIGHT, "b", "d"),  # The last in the row.
        ("d", shortcuts.RESIZE_PANE_LEFT, "d", "b"),
        ("c", shortcuts.RESIZE_PANE_RIGHT, "c", "d"),  # By the split around it.
        ("b", shortcuts.RESIZE_PANE_DOWN, "b", "c"),
        ("b", shortcuts.RESIZE_PANE_UP, "c", "b"),
        ("c", shortcuts.RESIZE_PANE_UP, "c", "b"),  # The last in the column.
    ],
)
def test_an_arrow_moves_the_divider(
    tabs, qtbot, nested, name, action, grows, shrinks
) -> None:
    tabs.activate_pane(next(p for p in nested if p.custom_name == name))
    side = (
        2 if action in (shortcuts.RESIZE_PANE_LEFT, shortcuts.RESIZE_PANE_RIGHT) else 3
    )
    # Once the page has the keyboard, as it claims some keys for itself.
    qtbot.waitUntil(lambda: all(pane.is_pty_started for pane in nested))
    qtbot.wait(50)
    before = rects(tabs)
    press(tabs, qtbot, action)
    press(tabs, qtbot, action)
    after = rects(tabs)

    change = {n: after[n][side] - before[n][side] for n in before}
    assert change[grows] == -change[shrinks] == 2 * _RESIZE_STEP
    assert_fills_the_tab(tabs)
    assert tabs.active_pane().custom_name == name


def test_holding_a_resize_key_leaves_the_neighbour_in_sight(
    tabs, qtbot, nested
) -> None:
    tabs.activate_pane(nested[0])
    before = rects(tabs)
    for dx, squeezed in ((1, "b"), (-1, "a")):
        for _ in range(60):
            tabs.resize_active_pane(dx, 0)
        assert rects(tabs)[squeezed][2] == SMALLEST_BY_KEYBOARD
        assert rects(tabs)["d"] == before["d"]


def test_resizing_past_a_minimized_pane(tabs, qtbot, nested) -> None:
    a, b, c, _d = nested
    for pane in (b, c):
        tabs.minimize_pane(pane)
    qtbot.wait(20)
    tabs.activate_pane(a)
    before = rects(tabs)
    tabs.resize_active_pane(1, 0)

    after = rects(tabs)
    assert after["a"][2] - before["a"][2] == _RESIZE_STEP
    assert before["d"][2] - after["d"][2] == _RESIZE_STEP


def test_nothing_to_resize(tabs, qtbot) -> None:
    assert not tabs.resize_active_pane(1, 0)
    a = tab(tabs, "a")
    assert not tabs.resize_active_pane(1, 0)
    split(tabs, qtbot, "b")
    assert not tabs.resize_active_pane(0, 1)  # Side by side, nothing below.
    tabs.toggle_maximized(a)
    assert not tabs.resize_active_pane(1, 0)


# -- keys and menu ----------------------------------------------------------


def test_the_keys(tabs, qtbot, nested) -> None:
    b = nested[1]
    tabs.activate_pane(b)
    press(tabs, qtbot, shortcuts.MAXIMIZE_PANE)
    assert set(rects(tabs)) == {"b"}
    press(tabs, qtbot, shortcuts.MAXIMIZE_PANE)
    press(tabs, qtbot, shortcuts.MINIMIZE_PANE)
    assert set(rects(tabs)) == {"a", "c", "d"}
    press(tabs, qtbot, shortcuts.RESTORE_PANE)
    assert set(rects(tabs)) == {"a", "b", "c", "d"}

    seen = []
    for _ in range(4):
        press(tabs, qtbot, shortcuts.ARRANGE_PANES)
        seen.append(tuple(sorted(rects(tabs).items())))
    assert len(set(seen)) == 4


def test_the_menu_follows_the_pane(tabs, qtbot) -> None:
    menu = PaneMenu("Pane", tabs)
    qtbot.addWidget(menu)

    def enabled() -> set[str]:
        menu.refresh()
        names = {"Maximize", "Put Back", "Minimize", "Restore Last Minimized"}
        shown = {a.text().split("\t")[0] for a in menu.actions() if a.isEnabled()}
        return shown & (names | {"Layout"})

    tab(tabs, "a")
    assert enabled() == {"Minimize", "Layout"}
    tabs.split_active(kind=PANE_BROWSER, url="about:blank")
    assert enabled() == {"Maximize", "Minimize", "Layout"}
    tabs.toggle_maximized()
    assert enabled() == {"Put Back", "Minimize", "Layout"}
    tabs.minimize_pane()
    assert enabled() == {"Minimize", "Restore Last Minimized", "Layout"}
    tabs.minimize_pane()
    assert enabled() == {"Restore Last Minimized", "Layout"}


# -- full screen ------------------------------------------------------------


def chrome(window) -> list[bool]:
    tabs = window._tabs
    corner = tabs.cornerWidget(Qt.Corner.TopRightCorner)
    bars = (window.menuBar(), window.statusBar(), window._sidebar_dock)
    return [w.isVisible() for w in (*bars, tabs.tabBar(), corner)]


@pytest.mark.parametrize("count", [1, 3])
@pytest.mark.parametrize("sidebar", [True, False])
def test_full_screen_shows_one_pane_and_nothing_else(
    window, qtbot, count, sidebar
) -> None:
    tabs = window._tabs
    window._sidebar_dock.setVisible(sidebar)
    tab(tabs, "a")
    for name in "bc"[: count - 1]:
        split(tabs, qtbot, name)
    qtbot.wait(20)
    pane, before, shown = tabs.active_pane(), rects(tabs), chrome(window)

    press(tabs, qtbot, shortcuts.FULL_SCREEN)
    qtbot.wait(50)
    assert window.isFullScreen()
    assert not any(chrome(window))
    assert list(rects(tabs)) == [pane.custom_name]
    assert pane.height() > window.height() - 8 and pane.width() > window.width() - 8

    click(pane, "maximize")  # The way out for whoever does not know the key.
    qtbot.wait(50)
    assert not window.isFullScreen()
    assert chrome(window) == shown
    assert window._sidebar_dock.isVisible() is sidebar
    assert near(before, rects(tabs)), (before, rects(tabs))
    assert ("maximize" in pane._button_rects()) is (count > 1)


def test_full_screen_leaves_a_maximized_pane_maximized(window, qtbot) -> None:
    tabs = window._tabs
    tab(tabs, "a")
    b = split(tabs, qtbot, "b")
    tabs.toggle_maximized(b)
    window.toggle_full_screen()
    window.toggle_full_screen()
    assert b.is_maximized


def test_working_in_full_screen(window, qtbot) -> None:
    tabs = window._tabs
    other = tab(tabs, "other")
    tab(tabs, "a")
    b = split(tabs, qtbot, "b")
    tabs.minimize_pane(b)
    window.toggle_full_screen()
    assert not window._minimized_bar.isVisible()
    split(tabs, qtbot, "c")
    assert set(rects(tabs)) == {"a", "c"}
    press(tabs, qtbot, shortcuts.NEXT_TAB)
    assert tabs.active_pane() is other
    assert not any(chrome(window))

    # Nothing else says how to get them back.
    tabs.minimize_pane()
    assert window._minimized_bar.isVisible()
    window.toggle_full_screen()
    assert all(chrome(window))
    tabs.setCurrentIndex(1)
    qtbot.wait(20)
    assert set(rects(tabs)) == {"a", "c"}


@pytest.mark.parametrize("how", ["desktop", "last tab closes", "pane closes"])
def test_other_ways_out_of_full_screen(window, qtbot, how) -> None:
    tabs = window._tabs
    window.toggle_full_screen()
    assert not window.isFullScreen()  # There is no pane to show.
    tab(tabs, "a")
    if how == "pane closes":
        split(tabs, qtbot, "b")
    window.toggle_full_screen()
    if how == "desktop":
        window.showNormal()
    else:
        tabs.close_active_pane()
    qtbot.wait(50)
    if how == "pane closes":  # The one left takes over.
        assert window.isFullScreen() and set(rects(tabs)) == {"a"}
        window.toggle_full_screen()
    assert not window.isFullScreen()
    assert window.menuBar().isVisible() and not tabs.is_full_screen


def test_closing_in_full_screen_is_not_remembered(qtbot, tmp_path) -> None:
    def make() -> MainWindow:
        path = str(tmp_path / "full.ini")
        window = MainWindow(settings=QSettings(path, QSettings.Format.IniFormat))
        qtbot.addWidget(window)
        window.show()
        return window

    first = make()
    tab(first._tabs, "a")
    first.toggle_full_screen()
    first.close()
    second = make()
    assert not second.isFullScreen()
    assert second._sidebar_dock.isVisible() and second.menuBar().isVisible()


def test_the_desktop_can_put_the_window_in_full_screen(window, qtbot) -> None:
    window.showFullScreen()
    assert window.menuBar().isVisible()  # There is no pane to show instead.
    window.showNormal()

    tab(window._tabs, "a")
    window.showFullScreen()
    qtbot.wait(20)
    assert not any(chrome(window))
    window.showNormal()
    qtbot.wait(20)
    assert all(chrome(window))


def test_holding_the_key_does_not_keep_toggling(window) -> None:
    keys = shortcuts.sequences_for(shortcuts.FULL_SCREEN)
    held = {
        shortcut.key().toString(): shortcut.autoRepeat()
        for shortcut in window._tabs._shortcuts
    }
    assert [held[key] for key in keys] == [False] * len(keys)
