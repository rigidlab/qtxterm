"""MainWindow: sidebar dock visibility, window/layout persistence, and the
Help menu.

Real PTYs get spawned here (MainWindow doesn't take an injected PtySession),
so these are closer to integration tests than the rest of the suite.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QDockWidget, QMenu

from conftest import FakePtySession
from qtxterm import keybindings, shortcuts
from qtxterm.cron import CronJob
from qtxterm.instance import InstanceNameError, claim_instance
from qtxterm.main_window import MainWindow


def make_settings(tmp_path: Path) -> QSettings:
    return QSettings(str(tmp_path / "window_state.ini"), QSettings.Format.IniFormat)


def test_sidebar_dock_has_close_feature(qtbot, tmp_path: Path) -> None:
    """The dock's title bar has an "x" (minimize) button so it can be
    hidden directly, without going through the Commands menu."""
    window = MainWindow(settings=make_settings(tmp_path))
    qtbot.addWidget(window)
    window.show()

    assert (
        window._sidebar_dock.features()
        & QDockWidget.DockWidgetFeature.DockWidgetClosable
    )

    window.close()


def test_closing_dock_from_title_bar_unchecks_show_sidebar_action(
    qtbot, tmp_path: Path
) -> None:
    """Closing the dock via its own "x" button only hides it (Qt semantics),
    and that hide is reflected back onto the Commands menu's toggle."""
    window = MainWindow(settings=make_settings(tmp_path))
    qtbot.addWidget(window)
    window.show()
    action = next(
        a for a in window._commands_menu.actions() if a.text() == "Show Sidebar"
    )

    window._sidebar_dock.close()

    assert window._sidebar_dock.isVisible() is False
    assert action.isChecked() is False

    window.close()


def test_show_sidebar_action_toggles_dock_visibility(qtbot, tmp_path: Path) -> None:
    window = MainWindow(settings=make_settings(tmp_path))
    qtbot.addWidget(window)
    window.show()
    action = next(
        a for a in window._commands_menu.actions() if a.text() == "Show Sidebar"
    )

    assert action.isEnabled() is True
    assert window._sidebar_dock.isVisible() is True
    assert action.isChecked() is True

    action.trigger()
    assert window._sidebar_dock.isVisible() is False
    assert action.isChecked() is False

    action.trigger()
    assert window._sidebar_dock.isVisible() is True
    assert action.isChecked() is True

    window.close()


def test_sidebar_hidden_state_persists_across_restart(qtbot, tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    window = MainWindow(settings=settings)
    qtbot.addWidget(window)
    window.show()
    window._sidebar_dock.setVisible(False)

    window.close()

    reopened = MainWindow(settings=settings)
    qtbot.addWidget(reopened)
    reopened.show()

    assert reopened._sidebar_dock.isVisible() is False
    action = next(
        a for a in reopened._commands_menu.actions() if a.text() == "Show Sidebar"
    )
    assert action.isChecked() is False

    reopened.close()


@pytest.mark.skipif(
    # The env var, not QGuiApplication.platformName(): the platform plugin is
    # only chosen when the application is constructed, and at import time
    # platformName() reports the default it *would* pick ("xcb"), so the skip
    # never fired.
    os.environ.get("QT_QPA_PLATFORM") == "offscreen",
    reason="the offscreen platform ignores resize (no propagateSizeHints), so a "
    "restored geometry cannot be observed there - run under xvfb to cover it",
)
def test_window_size_persists_across_restart(qtbot, tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    window = MainWindow(settings=settings)
    qtbot.addWidget(window)
    window.show()
    window.resize(1234, 789)

    window.close()

    reopened = MainWindow(settings=settings)
    qtbot.addWidget(reopened)
    reopened.show()

    assert reopened.size().width() == 1234
    assert reopened.size().height() == 789

    reopened.close()


def test_help_menu_usage_action_opens_the_dialog(
    qtbot, monkeypatch, tmp_path: Path
) -> None:
    """exec() is monkeypatched - a real modal would block the test run."""
    from qtxterm import main_window

    opened = []

    class FakeHelpDialog:
        def __init__(self, parent=None) -> None:
            opened.append(parent)

        def exec(self) -> int:
            return 0

    monkeypatch.setattr(main_window, "HelpDialog", FakeHelpDialog)

    window = MainWindow(settings=make_settings(tmp_path))
    qtbot.addWidget(window)
    window.show()

    assert "&Help" in [a.text() for a in window.menuBar().actions()]
    assert window._usage_action.text() == "Usage"
    assert not window._usage_action.icon().isNull()

    window._usage_action.trigger()

    assert opened == [window]

    window.close()


def test_help_menu_about_action_opens_the_dialog(
    qtbot, monkeypatch, tmp_path: Path
) -> None:
    """exec() is monkeypatched - a real modal would block the test run."""
    from qtxterm import main_window

    opened = []

    class FakeAboutDialog:
        def __init__(self, parent=None) -> None:
            opened.append(parent)

        def exec(self) -> int:
            return 0

    monkeypatch.setattr(main_window, "AboutDialog", FakeAboutDialog)

    window = MainWindow(settings=make_settings(tmp_path))
    qtbot.addWidget(window)
    window.show()

    assert window._about_action.text() == "About qtxterm"
    assert not window._about_action.icon().isNull()

    window._about_action.trigger()

    assert opened == [window]

    window.close()


def test_help_menu_lists_usage_then_about(qtbot, tmp_path: Path) -> None:
    window = MainWindow(settings=make_settings(tmp_path))
    qtbot.addWidget(window)

    entries = [a.text() for a in window._help_menu.actions() if not a.isSeparator()]

    assert entries == ["Usage", "About qtxterm"]


def test_menu_bar_order(qtbot, tmp_path: Path) -> None:
    window = MainWindow(settings=make_settings(tmp_path))
    qtbot.addWidget(window)

    assert [a.text() for a in window.menuBar().actions()] == [
        "&File",
        "&Pane",
        "&Macros",
        "&Commands",
        "&Selection",
        "C&ron",
        "&Help",
    ]


def test_window_starts_with_no_terminals(qtbot, tmp_path: Path) -> None:
    """Opening the app doesn't decide what you wanted to open."""
    window = MainWindow(settings=make_settings(tmp_path))
    qtbot.addWidget(window)

    assert window._tabs.count() == 0


def test_closing_the_last_terminal_leaves_the_window_open(
    qtbot, tmp_path: Path
) -> None:
    window = MainWindow(settings=make_settings(tmp_path))
    qtbot.addWidget(window)
    window.show()
    window._tabs.new_tab(pty_session=FakePtySession())

    window._tabs.close_tab_at(0)

    assert window._tabs.count() == 0
    assert window.isVisible()


def test_a_terminal_can_be_opened_again_after_the_last_one_closed(
    qtbot, tmp_path: Path
) -> None:
    window = MainWindow(settings=make_settings(tmp_path))
    qtbot.addWidget(window)
    window._tabs.new_tab(pty_session=FakePtySession())
    window._tabs.close_tab_at(0)

    window._tabs.new_tab(pty_session=FakePtySession())

    assert window._tabs.count() == 1


# -- renaming the instance ---------------------------------------------------


def _named_window(qtbot, tmp_path: Path, name: str | None) -> MainWindow:
    locks = tmp_path / "locks"
    lock = claim_instance(name, locks) if name is not None else None
    window = MainWindow(
        settings=make_settings(tmp_path),
        instance=name if lock is not None else None,
        wanted=name,
        lock=lock,
        lock_dir=locks,
    )
    qtbot.addWidget(window)
    return window


def test_rename_moves_the_window_to_the_new_name(qtbot, tmp_path: Path) -> None:
    window = _named_window(qtbot, tmp_path, "trading")

    window.rename_instance("feeds")

    assert window.instance == "feeds"
    assert window.windowTitle() == "qtxterm - feeds"
    assert "Runs jobs for: feeds" in [a.text() for a in window._cron_menu.actions()]
    # The old name is free for another window; the new one is not.
    assert claim_instance("trading", tmp_path / "locks") is not None
    assert claim_instance("feeds", tmp_path / "locks") is None


def test_rename_to_a_name_in_use_changes_nothing(qtbot, tmp_path: Path) -> None:
    other = claim_instance("feeds", tmp_path / "locks")
    assert other is not None
    window = _named_window(qtbot, tmp_path, "trading")

    with pytest.raises(InstanceNameError, match="already open"):
        window.rename_instance("feeds")

    assert window.instance == "trading"
    assert window.windowTitle() == "qtxterm - trading"
    assert claim_instance("trading", tmp_path / "locks") is None  # still held


def test_rename_to_an_unusable_name_changes_nothing(qtbot, tmp_path: Path) -> None:
    window = _named_window(qtbot, tmp_path, "trading")

    with pytest.raises(InstanceNameError):
        window.rename_instance("my window")

    assert window.instance == "trading"


def test_a_window_without_cron_can_rename_itself_into_it(qtbot, tmp_path: Path) -> None:
    """The way out for a second window whose name was already taken."""
    taken = claim_instance("trading", tmp_path / "locks")
    assert taken is not None
    window = _named_window(qtbot, tmp_path, "trading")
    assert window.instance is None

    window.rename_instance("trading-2")

    assert window.instance == "trading-2"
    assert window.windowTitle() == "qtxterm - trading-2"


def test_rename_changing_only_case_keeps_the_lock(qtbot, tmp_path: Path) -> None:
    window = _named_window(qtbot, tmp_path, "trading")

    window.rename_instance("Trading")

    assert window.instance == "Trading"
    assert claim_instance("trading", tmp_path / "locks") is None


def test_rename_says_which_jobs_are_left_waiting(qtbot, tmp_path: Path) -> None:
    window = _named_window(qtbot, tmp_path, "trading")
    window._cron_store.jobs = [
        CronJob(name="A", expression="* * * * *", preset_name="x", instance="trading"),
        CronJob(name="B", expression="* * * * *", preset_name="x", instance="other"),
    ]

    window.rename_instance("feeds")

    assert "1 job(s) for 'trading' will wait" in window.statusBar().currentMessage()


def test_the_cron_menu_offers_rename(qtbot, tmp_path: Path, monkeypatch) -> None:
    """getText is stubbed as cancelled - a real modal would block the run."""
    from qtxterm import main_window

    asked = []

    def cancelled(*args, **kwargs):
        asked.append(kwargs.get("text"))
        return "", False

    monkeypatch.setattr(main_window.QInputDialog, "getText", cancelled)
    window = _named_window(qtbot, tmp_path, "trading")
    action = next(
        a for a in window._cron_menu.actions() if a.text() == "Rename This Window..."
    )

    with qtbot.waitSignal(window._cron_menu.rename_requested, timeout=1000):
        action.trigger()

    assert asked == ["trading"]
    assert window.instance == "trading"


def test_the_status_bar_follows_a_rename(qtbot, tmp_path: Path) -> None:
    taken = claim_instance("trading", tmp_path / "locks")
    assert taken is not None
    window = _named_window(qtbot, tmp_path, "trading")
    assert (
        window._cron_status.text() == "Cron: off - 'trading' is open in another window"
    )

    window.rename_instance("feeds")

    assert window._cron_status.text().startswith("Cron (feeds): ")


def test_the_file_menu_shows_the_keys_in_force(
    qtbot, tmp_path: Path, monkeypatch
) -> None:
    # Never the real file: this test saves to it.
    monkeypatch.setattr(
        keybindings, "default_keybindings_path", lambda: tmp_path / "keys.json"
    )
    window = MainWindow(settings=make_settings(tmp_path))
    qtbot.addWidget(window)

    def shown() -> dict[str, str]:
        window._file_menu.aboutToShow.emit()
        actions = window._new_terminal_menu.actions() + window._file_menu.actions()
        texts = [a.text().partition("\t") for a in actions]
        return {text: keys for text, _tab, keys in texts}

    for text, action in (
        ("Default Shell", shortcuts.NEW_TAB),
        ("New Browser", shortcuts.NEW_BROWSER_TAB),
    ):
        assert shown()[text] == shortcuts.display_sequences_for(action)[0]
        window._keybinding_store.set_sequences(action, [])
        assert shown()[text] == ""


def test_right_clicking_a_web_page_offers_the_pane_menu(qtbot, tmp_path: Path) -> None:
    """After the page's own entries, and acting on the page clicked."""
    window = MainWindow(settings=make_settings(tmp_path))
    qtbot.addWidget(window)
    window.show()
    tabs = window._tabs
    clicked = tabs.new_browser_tab(url="about:blank")
    other = tabs.split_active(kind="browser", url="about:blank")
    assert tabs.active_pane() is other

    menu = QMenu(window)
    menu.addAction("Back")
    clicked.page_menu_requested.emit(menu, window.mapToGlobal(window.rect().center()))

    assert tabs.active_pane() is clicked
    assert [a.text() for a in menu.actions() if not a.isSeparator()] == ["Back", "Pane"]
    pane_menu = menu.actions()[-1].menu()
    entries = {a.text().split("\t")[0]: a for a in pane_menu.actions()}
    for name in ("Split Right", "Split Down", "Terminal Right", "Terminal Down"):
        assert entries[name].isEnabled()
    entries["Close"].trigger()
    menu.close()

    assert tabs._panes_in(tabs.widget(0)) == [other]
