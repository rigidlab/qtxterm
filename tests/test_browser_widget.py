"""BrowserWidget: address bar input handling and tab-facing contract."""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from PySide6.QtCore import QUrl

from qtxterm import browser_widget
from qtxterm.browser_widget import SEARCH_URL, BrowserWidget, normalize_url


def test_full_urls_are_left_alone() -> None:
    for text in (
        "https://example.com/a?b=c",
        "http://example.com",
        "file:///C:/tmp/x.html",
        "about:blank",
    ):
        assert normalize_url(text) == text


def test_bare_hosts_get_https() -> None:
    assert normalize_url("example.com") == "https://example.com"
    assert normalize_url("example.com/path") == "https://example.com/path"
    assert normalize_url("  example.com  ") == "https://example.com"


def test_localhost_is_treated_as_a_host_despite_having_no_dot() -> None:
    assert normalize_url("localhost") == "http://localhost"
    assert normalize_url("localhost:8080") == "http://localhost:8080"


def test_this_machine_gets_http() -> None:
    """Development servers rarely speak TLS."""
    for text in (
        "LOCALHOST:3000",
        "localhost/docs",
        "localhost:3000/a?b=c#d",
        "app.localhost:3000",
        "127.0.0.1:8000",
        "0.0.0.0:8000/x",
        "[::1]:3000",
    ):
        assert normalize_url(text) == f"http://{text}"


def test_only_this_machine_gets_http() -> None:
    for text in ("localhost.example.com", "notlocalhost.com", "192.168.1.5:3000"):
        assert normalize_url(text) == f"https://{text}"
    assert normalize_url("localhost refused").startswith("https://duckduckgo.com")


def test_words_become_a_search_rather_than_a_broken_url() -> None:
    """https://hello%20world is never what someone meant by typing words."""
    assert normalize_url("hello world") == SEARCH_URL.format(query="hello%20world")
    assert normalize_url("qtwebengine") == SEARCH_URL.format(query="qtwebengine")


def test_empty_input_navigates_nowhere() -> None:
    assert normalize_url("") == ""
    assert normalize_url("   ") == ""


def test_scheme_detection_is_case_insensitive() -> None:
    assert normalize_url("HTTPS://Example.com") == "HTTPS://Example.com"


def test_address_bar_follows_navigation(qtbot) -> None:
    """The bar has to track links clicked in the page and redirects, not
    only what was typed into it."""
    widget = BrowserWidget(url="about:blank")
    qtbot.addWidget(widget)

    with qtbot.waitSignal(widget.host_changed, timeout=2000) as blocker:
        widget._view.urlChanged.emit(QUrl("https://example.com/page"))

    assert widget._address.text() == "https://example.com/page"
    assert blocker.args == ["example.com"]


def test_typing_in_the_address_bar_loads_it(qtbot) -> None:
    widget = BrowserWidget(url="about:blank")
    qtbot.addWidget(widget)
    loaded = []
    widget._view.load = lambda url: loaded.append(url.toString())

    widget._address.setText("example.com")
    widget._address.returnPressed.emit()

    assert loaded == ["https://example.com"]


def test_widget_offers_the_contract_the_tab_widget_expects(qtbot) -> None:
    """close_tab_at()/_apply_appearance_to_all_tabs() call these on every tab."""
    widget = BrowserWidget(url="about:blank")
    qtbot.addWidget(widget)

    assert widget.default_title == "browser"
    widget.apply_appearance(None)
    widget.shutdown()


class _Page(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<title>server is up</title>")

    def log_message(self, *_args) -> None:
        pass


def _failed_loads(widget) -> list[bool]:
    failed = []
    widget._view.loadFinished.connect(lambda ok: ok or failed.append(True))
    return failed


def test_waiting_for_a_server_shows_it_once_it_starts(qtbot, monkeypatch) -> None:
    monkeypatch.setattr(browser_widget, "RETRY_INTERVAL_MS", 100)
    # Bound but not listening: the port is ours, and connecting is refused.
    server = HTTPServer(("127.0.0.1", 0), _Page, bind_and_activate=False)
    server.server_bind()
    widget = BrowserWidget(url=f"127.0.0.1:{server.server_port}")
    qtbot.addWidget(widget)
    widget.wait_for_server()
    failed = _failed_loads(widget)
    qtbot.waitUntil(lambda: len(failed) >= 2, timeout=10000)

    server.server_activate()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        qtbot.waitUntil(lambda: widget._view.title() == "server is up", timeout=10000)
        # The title can arrive just before the load counts as finished.
        qtbot.waitUntil(lambda: widget._retries_left == 0, timeout=10000)
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_an_ordinary_page_is_not_retried(qtbot, monkeypatch) -> None:
    monkeypatch.setattr(browser_widget, "RETRY_INTERVAL_MS", 50)
    server = HTTPServer(("127.0.0.1", 0), _Page, bind_and_activate=False)
    server.server_bind()
    try:
        widget = BrowserWidget(url=f"127.0.0.1:{server.server_port}")
        qtbot.addWidget(widget)
        failed = _failed_loads(widget)
        qtbot.waitUntil(lambda: bool(failed), timeout=10000)
        qtbot.wait(500)
        assert len(failed) == 1
    finally:
        server.server_close()


def test_going_somewhere_else_stops_the_waiting(qtbot) -> None:
    widget = BrowserWidget(url="about:blank")
    qtbot.addWidget(widget)
    widget.wait_for_server()
    widget._retry_timer.start()

    widget.load("about:blank")

    assert widget._retries_left == 0
    assert widget._retry_timer.isActive() is False
