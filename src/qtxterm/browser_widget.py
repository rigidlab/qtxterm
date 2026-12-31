"""A minimal web page tab: address bar plus a QWebEngineView."""

from __future__ import annotations

import re

from PySide6.QtCore import QPoint, Qt, QTimer, QUrl, Signal
from PySide6.QtWebEngineCore import QWebEngineLoadingInfo
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from qtxterm.pane import PANE_BORDER_WIDTH, PaneWidget

HOME_URL = "https://duckduckgo.com"
SEARCH_URL = "https://duckduckgo.com/?q={query}"

# Schemes typed in full are left alone; anything else gets https:// or is
# treated as a search (see normalize_url).
_KNOWN_SCHEMES = ("http://", "https://", "file://", "about:", "chrome://")

# This machine, with an optional port and path. Development servers rarely
# speak TLS, so these get http:// where every other host gets https://.
_LOCAL_HOST = re.compile(
    r"(([\w-]+\.)*localhost|127(\.\d+){3}|0\.0\.0\.0|\[::1\])(:\d+)?([/?#]\S*)?",
    re.IGNORECASE,
)

# How often, and how many times, a page that cannot be reached is tried again
# (see BrowserWidget.wait_for_server).
RETRY_INTERVAL_MS = 1000
MAX_RETRIES = 60


def normalize_url(text: str) -> str:
    """Turn whatever was typed into something loadable.

    An address bar is used for two different things - "go to this page" and
    "look this up" - and telling them apart has to be a guess. The rule:
    anything with a scheme is a URL verbatim; this machine is http://;
    anything with a dot and no space is a bare host to prefix with https://;
    everything else is a search, because https://hello%20world is never what
    someone meant.
    """
    stripped = text.strip()
    if not stripped:
        return ""

    lowered = stripped.lower()
    if lowered.startswith(_KNOWN_SCHEMES):
        return stripped

    if _LOCAL_HOST.fullmatch(stripped):
        return f"http://{stripped}"

    if " " not in stripped and "." in stripped:
        return f"https://{stripped}"

    return SEARCH_URL.format(query=QUrl.toPercentEncoding(stripped).data().decode())


class BrowserWidget(PaneWidget):
    """A web page in a tab, alongside the terminals.

    Deliberately no QWebChannel is registered on this page, unlike
    terminal.html - a browsed page must never reach TerminalBridge and be
    able to write to a PTY.
    """

    title_changed = Signal(str)
    host_changed = Signal(str)
    # The page was right-clicked: Chromium's menu for whatever is under the
    # pointer, and where to show it.
    page_menu_requested = Signal(QMenu, QPoint)

    def __init__(self, url: str | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        self._host = ""
        self._view = QWebEngineView(self)
        self._view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._view.customContextMenuRequested.connect(self._on_page_right_click)
        self._address = QLineEdit(self)
        self._address.setPlaceholderText("Enter a URL or search…")
        self._address.returnPressed.connect(self._navigate)

        bar = QHBoxLayout()
        bar.setContentsMargins(4, 4, 4, 0)
        bar.setSpacing(4)
        for text, tooltip, slot in (
            ("←", "Back", self._view.back),
            ("→", "Forward", self._view.forward),
            ("⟳", "Reload", self._view.reload),
        ):
            button = QToolButton(self)
            button.setText(text)
            button.setToolTip(tooltip)
            button.clicked.connect(slot)
            bar.addWidget(button)
        bar.addWidget(self._address, 1)

        layout = QVBoxLayout(self)
        # Room for the active-pane outline, same as a terminal pane.
        layout.setContentsMargins(
            PANE_BORDER_WIDTH, PANE_BORDER_WIDTH, PANE_BORDER_WIDTH, PANE_BORDER_WIDTH
        )
        layout.setSpacing(4)
        layout.addLayout(bar)
        layout.addWidget(self._view, 1)

        self._view.titleChanged.connect(self.title_changed.emit)
        # urlChanged, not just our own navigation: the address bar has to
        # follow links clicked in the page and redirects too.
        self._view.urlChanged.connect(self._on_url_changed)

        self._retries_left = 0
        self._retry_timer = QTimer(self)
        self._retry_timer.setSingleShot(True)
        self._retry_timer.setInterval(RETRY_INTERVAL_MS)
        self._retry_timer.timeout.connect(self._view.reload)
        self._view.page().loadingChanged.connect(self._on_loading_changed)

        self.load(url or HOME_URL)

    @property
    def default_title(self) -> str:
        """The site it is on: what tells two browser panes apart."""
        return self._host or "browser"

    def wait_for_server(self) -> None:
        """Keep trying the current page for a while if nothing answers.

        For a Macro that starts a server and opens its page in one go: the
        page always wins that race, and would sit on an error.
        """
        self._retries_left = MAX_RETRIES

    def _stop_waiting(self) -> None:
        self._retries_left = 0
        self._retry_timer.stop()

    def _on_loading_changed(self, info: QWebEngineLoadingInfo) -> None:
        if info.status() == QWebEngineLoadingInfo.LoadStatus.LoadSucceededStatus:
            self._stop_waiting()
        elif (
            info.status() == QWebEngineLoadingInfo.LoadStatus.LoadFailedStatus
            # Only "could not connect". A bad certificate or an error the
            # server sent will not be cured by asking again.
            and info.errorDomain()
            == QWebEngineLoadingInfo.ErrorDomain.ConnectionErrorDomain
            and self._retries_left > 0
        ):
            self._retries_left -= 1
            self._retry_timer.start()

    def load(self, text: str) -> None:
        self._stop_waiting()
        target = normalize_url(text)
        if target:
            self._view.load(QUrl(target))

    def _on_page_right_click(self, pos: QPoint) -> None:
        menu = self._view.createStandardContextMenu()
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.page_menu_requested.emit(menu, self._view.mapToGlobal(pos))

    def _navigate(self) -> None:
        self.load(self._address.text())

    def _on_url_changed(self, url: QUrl) -> None:
        self._address.setText(url.toString())
        self._host = url.host()
        self.host_changed.emit(self.default_title)
        # The name strip of a pane in a split shows the host too.
        self.update()

    def focus_pane(self) -> None:
        """Focus the page, not the address bar - this is a pane being
        navigated to, and landing in the URL box would eat the next
        keystrokes."""
        self._view.setFocus()

    def shutdown(self) -> None:
        """Stop loading and release the page, mirroring TerminalWidget.

        Called by the tab widget on close; a page left loading would
        otherwise keep running after its tab is gone.
        """
        self._stop_waiting()
        self._view.stop()
        self._view.setPage(None)
