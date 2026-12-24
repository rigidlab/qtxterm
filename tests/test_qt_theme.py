"""apply_qt_theme: repainting the Qt chrome, and restoring the native look."""

from __future__ import annotations

import re

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from qtxterm.qt_theme import (
    ACTIVE_PANE_CONTRAST,
    CHROME_BORDER_CONTRAST,
    apply_qt_theme,
    build_palette,
    chrome_border_color,
    chrome_stylesheet,
    contrast_ratio,
    ensure_contrast,
)
from qtxterm.themes import QT_DEFAULT, THEMES


def test_build_palette_maps_ui_colors_onto_roles() -> None:
    ui = THEMES["VS Code Dark High Contrast"].ui

    palette = build_palette(ui)

    assert palette.color(QPalette.ColorRole.Window).name() == ui.window
    assert palette.color(QPalette.ColorRole.WindowText).name() == ui.window_text
    assert palette.color(QPalette.ColorRole.Base).name() == ui.base
    assert palette.color(QPalette.ColorRole.Highlight).name() == ui.highlight


def test_build_palette_sets_disabled_text_explicitly() -> None:
    """Qt otherwise derives greyed-out text from the default palette, which
    is unreadable on a dark ground."""
    ui = THEMES["Solarized Dark"].ui

    palette = build_palette(ui)

    disabled = palette.color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text)
    assert disabled.name() == ui.disabled_text


def test_applying_a_themed_palette_repaints_the_app(qtbot) -> None:
    app = QApplication.instance()
    theme = THEMES["Solarized Light"]

    apply_qt_theme(app, theme)

    try:
        assert app.palette().color(QPalette.ColorRole.Window).name() == theme.ui.window
        # Not app.style().objectName() == "fusion" any more: the menu-border
        # style sheet makes Qt wrap the style, and the wrapper reports an
        # empty objectName. The style sheet's presence is the observable that
        # survives, and restoring the native style is covered by the next test.
        assert "QMenu" in app.styleSheet()
    finally:
        apply_qt_theme(app, QT_DEFAULT)


def test_qt_default_restores_the_original_style_and_palette(qtbot) -> None:
    app = QApplication.instance()
    original_style = app.style().objectName()
    original_window = app.palette().color(QPalette.ColorRole.Window).name()

    apply_qt_theme(app, THEMES["VS Code Dark High Contrast"])
    apply_qt_theme(app, QT_DEFAULT)

    assert app.style().objectName() == original_style
    assert app.palette().color(QPalette.ColorRole.Window).name() == original_window


def test_menu_border_clears_the_contrast_bar_on_every_theme() -> None:
    """Fusion derives the frame from window().darker(140), which on a dark
    theme is darker than the menu - 1.00:1 on black."""
    for name, theme in THEMES.items():
        if theme.ui is None:
            continue
        window = QColor(theme.ui.window)
        border = chrome_border_color(theme.ui)

        assert contrast_ratio(border, window) >= CHROME_BORDER_CONTRAST, name


def test_menu_border_beats_the_fusion_default() -> None:
    theme = THEMES["VS Code Dark High Contrast"]
    window = QColor(theme.ui.window)

    fusion_default = window.darker(140)
    assert contrast_ratio(fusion_default, window) < 1.1  # black on black
    assert contrast_ratio(chrome_border_color(theme.ui), window) > 3


def test_menu_border_goes_lighter_on_dark_and_darker_on_light() -> None:
    """One rule, either direction: the window text is mixed into the window."""
    dark = THEMES["VS Code Dark High Contrast"].ui
    light = THEMES["VS Code Light+"].ui

    assert chrome_border_color(dark).lightness() > QColor(dark.window).lightness()
    assert chrome_border_color(light).lightness() < QColor(light.window).lightness()


def test_menu_border_stays_a_frame_not_a_glowing_outline() -> None:
    """It steps up only until it clears the bar, so it never lands on the
    full text colour when something dimmer will do."""
    ui = THEMES["Solarized Dark"].ui

    assert chrome_border_color(ui) != QColor(ui.window_text)


def test_qt_default_clears_the_stylesheet(qapp) -> None:
    apply_qt_theme(qapp, THEMES["VS Code Dark High Contrast"])
    assert "QMenu" in qapp.styleSheet()

    apply_qt_theme(qapp, QT_DEFAULT)

    assert qapp.styleSheet() == ""


def test_chrome_stylesheet_covers_the_frames_fusion_draws_too_faint() -> None:
    sheet = chrome_stylesheet(THEMES["VS Code Dark High Contrast"].ui)

    assert "QMenu" in sheet
    assert "QTabWidget::pane" in sheet
    assert "QTabBar::tab" in sheet


def test_selected_tab_is_marked_by_more_than_a_background() -> None:
    """alternate_base is #0d0d0d against a #000000 window on this theme, so a
    background swap alone left the selected tab indistinguishable."""
    ui = THEMES["VS Code Dark High Contrast"].ui

    sheet = chrome_stylesheet(ui)
    selected = re.search(r"QTabBar::tab:selected\s*\{([^{}]*)\}", sheet)
    assert selected is not None
    rule = selected.group(1)

    accent = re.search(r"border-top:\s*\d+px solid (#[0-9a-f]{6})", rule)
    assert accent is not None
    # The raw highlight was 2.34:1 on black - too faint to spot the tab.
    window = QColor(ui.window)
    assert contrast_ratio(QColor(accent.group(1)), window) >= ACTIVE_PANE_CONTRAST

    background = re.search(r"background:\s*(#[0-9a-f]{6})", rule)
    assert background is not None
    assert QColor(background.group(1)) != window  # tinted body

    assert ui.disabled_text in sheet  # unselected tabs dimmed


def test_active_pane_accent_outshouts_the_frames_beside_it() -> None:
    """It marks state, so it has to beat the static chrome next to it - the
    raw highlight was 2.34:1 against black while frames sat at 3.66:1."""
    for name, theme in THEMES.items():
        if theme.ui is None:
            continue
        window = QColor(theme.ui.window)
        accent = ensure_contrast(
            QColor(theme.ui.highlight), window, ACTIVE_PANE_CONTRAST
        )

        assert contrast_ratio(accent, window) >= ACTIVE_PANE_CONTRAST, name
        assert contrast_ratio(accent, window) > contrast_ratio(
            chrome_border_color(theme.ui), window
        ), name


def test_ensure_contrast_keeps_the_hue() -> None:
    """An accent washed to grey is no longer an accent."""
    theme = THEMES["VS Code Dark High Contrast"].ui
    highlight = QColor(theme.highlight)

    lifted = ensure_contrast(highlight, QColor(theme.window), ACTIVE_PANE_CONTRAST)

    assert lifted != highlight
    assert abs(lifted.hue() - highlight.hue()) <= 2
    assert lifted.saturation() > 100


def test_ensure_contrast_leaves_a_colour_that_already_passes() -> None:
    ui = THEMES["Solarized Dark"].ui

    assert ensure_contrast(
        QColor(ui.highlight), QColor(ui.window), ACTIVE_PANE_CONTRAST
    ) == QColor(ui.highlight)


def test_text_inputs_get_a_visible_frame() -> None:
    """Fusion's frame is invisible on a dark theme, which left "Name" and the
    command box in the macro editor looking like labels, not fields."""
    sheet = chrome_stylesheet(THEMES["VS Code Dark High Contrast"].ui)
    without_comments = re.sub(r"/\*.*?\*/", "", sheet, flags=re.DOTALL)

    # Checked with the comments stripped, because a rule is only in force if
    # it is actually outside one.
    assert re.search(r"QLineEdit\s*,", without_comments)
    assert re.search(r"QPlainTextEdit\s*,", without_comments)
    assert re.search(r"QListWidget\s*,", without_comments)
    assert re.search(r"QTextEdit\s*\{[^{}]*border[^{}]*\}", without_comments)


def test_menu_bar_items_get_a_frame_and_keep_a_hover_state() -> None:
    """Styling QMenuBar::item takes over its painting, so the hover/open
    state must be restated or the bar stops showing which menu is active."""
    ui = THEMES["VS Code Dark High Contrast"].ui
    sheet = re.sub(r"/\*.*?\*/", "", chrome_stylesheet(ui), flags=re.DOTALL)

    item = re.search(r"QMenuBar::item\s*\{([^{}]*)\}", sheet)
    assert item is not None
    assert chrome_border_color(ui).name() in item.group(1)

    active = re.search(r"QMenuBar::item:pressed\s*\{([^{}]*)\}", sheet)
    assert active is not None
    assert "QMenuBar::item:selected" in sheet
    accent = re.search(r"border-color:\s*(#[0-9a-f]{6})", active.group(1))
    assert accent is not None
    assert (
        contrast_ratio(QColor(accent.group(1)), QColor(ui.window))
        >= ACTIVE_PANE_CONTRAST
    )


def test_the_stylesheet_has_no_unbalanced_comment() -> None:
    """An unclosed comment silently swallows every rule after it, and Qt
    reports nothing. This happened: a stray `*/` left the text-input borders
    parsed as garbage for two commits while a test asserting the selector was
    merely *present* stayed green."""
    sheet = chrome_stylesheet(THEMES["VS Code Dark High Contrast"].ui)

    assert sheet.count("/*") == sheet.count("*/")


def test_spin_boxes_are_left_unstyled() -> None:
    """Styling any part of a QSpinBox hands its painting to the style sheet,
    and its up/down arrows come back as one squashed glyph."""
    sheet = chrome_stylesheet(THEMES["VS Code Dark High Contrast"].ui)

    assert "QSpinBox {" not in sheet
    assert "QSpinBox," not in sheet
