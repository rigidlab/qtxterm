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
from qtxterm.terminal_tabs import PANE_BROWSER, TerminalTabWidget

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
    tabs.arrange_panes(tiling.COLUMNS)  # Three in one splitter, not nested.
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
        tabs.arrange_panes(tiling.ROWS)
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
        tabs.arrange_panes(tiling.MAIN)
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
    tabs.arrange_panes(tiling.COLUMNS)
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
    tabs.arrange_panes(tiling.GRID)  # a b over c d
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


def test_the_last_pane_in_view_cannot_be_minimized(tabs, qtbot) -> None:
    a = tab(tabs, "a")
    assert tabs.minimize_pane() is False
    assert "minimize" not in a._button_rects()
    b = split(tabs, qtbot, "b")
    assert tabs.minimize_pane() is True
    assert tabs.active_pane() is a
    assert tabs.minimize_pane() is False
    assert b.is_minimized and not a.is_minimized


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
    tabs.arrange_panes(tiling.COLUMNS)
    qtbot.wait(20)
    shown = rects(tabs)
    assert list(shown) == ["a", "b", "c", "d"]
    widths = [rect[2] for rect in shown.values()]
    assert max(widths) - min(widths) <= 2
    assert_fills_the_tab(tabs)

    tabs.arrange_panes(tiling.ROWS)
    qtbot.wait(20)
    heights = [rect[3] for rect in rects(tabs).values()]
    assert max(heights) - min(heights) <= 2
    assert_fills_the_tab(tabs)


def test_the_active_pane_is_the_main_one(tabs, qtbot, nested) -> None:
    c = nested[2]
    tabs.activate_pane(c)
    tabs.arrange_panes(tiling.MAIN)
    qtbot.wait(20)

    shown = rects(tabs)
    assert list(shown) == ["c", "a", "b", "d"]
    assert shown["c"][2] == pytest.approx(500, abs=8)
    assert shown["c"][3] > 3 * shown["a"][3]
    assert tabs.active_pane() is c


@pytest.mark.parametrize("layout", tiling.LAYOUTS)
def test_arranging_again_moves_nothing(tabs, qtbot, nested, layout) -> None:
    split(tabs, qtbot, "e")
    tabs.arrange_panes(layout)
    qtbot.wait(20)
    before = rects(tabs)
    assert len(before) == 5
    assert_fills_the_tab(tabs)

    tabs.arrange_panes(layout)
    qtbot.wait(20)

    assert near(before, rects(tabs)), (before, rects(tabs))


def test_minimized_panes_stay_away_when_arranging(tabs, qtbot, nested) -> None:
    b = nested[1]
    tabs.minimize_pane(b)
    tabs.arrange_panes(tiling.COLUMNS)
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
    tabs.arrange_panes(tiling.GRID)
    assert [tabs.tabText(i) for i in range(2)] == ["0:work", "1:bash"]
    assert tabs.currentIndex() == 0


def test_one_pane_cannot_be_arranged(tabs, qtbot) -> None:
    tab(tabs, "a")
    assert not tabs._layout_button.isEnabled()
    assert tabs.arrange_panes(tiling.GRID) is False
    split(tabs, qtbot, "b")
    assert tabs._layout_button.isEnabled()


# -- a new pane in the layout ------------------------------------------------


def add(tabs, qtbot, name: str):
    pane = tabs.add_pane(shell="/bin/bash", pty_session=FakePtySession())
    pane.rename(name)
    qtbot.wait(20)
    return pane


def test_adding_without_a_layout_makes_a_spiral(tabs, qtbot) -> None:
    assert tabs.add_pane() is None
    tab(tabs, "a")
    for name in "bcde":
        assert add(tabs, qtbot, name) is tabs.active_pane()
    added = rects(tabs)
    assert len(added) == 5
    assert_fills_the_tab(tabs)

    tabs.arrange_panes(tiling.SPIRAL)
    qtbot.wait(20)
    assert near(added, rects(tabs)), (added, rects(tabs))


@pytest.mark.parametrize("layout", [tiling.COLUMNS, tiling.ROWS, tiling.GRID])
def test_adding_keeps_the_layout_and_the_order(tabs, qtbot, nested, layout) -> None:
    tabs.arrange_panes(layout)
    tabs.activate_pane(nested[0])  # Last all the same, not beside this one.
    add(tabs, qtbot, "e")

    shown = rects(tabs)
    assert list(shown) == ["a", "b", "c", "d", "e"]
    tabs.arrange_panes(layout)
    qtbot.wait(20)
    assert near(shown, rects(tabs))


def test_adding_to_main_and_stack_joins_the_stack(tabs, qtbot, nested) -> None:
    tabs.activate_pane(nested[2])
    tabs.arrange_panes(tiling.MAIN)
    add(tabs, qtbot, "e")
    add(tabs, qtbot, "f")

    shown = rects(tabs)
    assert list(shown) == ["c", "a", "b", "d", "e", "f"]
    assert shown["c"][2] == pytest.approx(500, abs=8)
    assert_fills_the_tab(tabs)


@pytest.mark.parametrize("state", ["minimized", "maximized"])
def test_adding_beside_hidden_panes(tabs, qtbot, nested, state) -> None:
    tabs.arrange_panes(tiling.COLUMNS)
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
    held = Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.ShiftModifier
    qtbot.keyClick(tabs.window().windowHandle(), key, held)
    assert len(tabs.panes_in_current_tab()) == 2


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
        return shown & (names | {"Arrange"})

    tab(tabs, "a")
    assert enabled() == set()
    tabs.split_active(kind=PANE_BROWSER, url="about:blank")
    assert enabled() == {"Maximize", "Minimize", "Arrange"}
    tabs.toggle_maximized()
    assert enabled() == {"Put Back", "Minimize", "Arrange"}
    tabs.minimize_pane()
    assert enabled() == {"Restore Last Minimized"}
