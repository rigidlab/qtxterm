from __future__ import annotations

import dataclasses

from PySide6.QtCore import QObject, QSettings, Signal

from qtxterm.themes import THEMES, Theme, default_theme_name

_THEME_KEY = "appearance/theme"
_FONT_FAMILY_KEY = "appearance/fontFamily"
_FONT_SIZE_KEY = "appearance/fontSize"
_SCROLLBACK_KEY = "appearance/scrollback"
_BACKGROUND_IMAGE_KEY = "appearance/backgroundImage"
_BACKGROUND_OPACITY_KEY = "appearance/backgroundOpacity"
_PANE_LABEL_POSITION_KEY = "appearance/paneLabelPosition"
_PANE_LABEL_PREFIX_KEY = "appearance/paneLabelPrefix"

DEFAULT_FONT_FAMILY = "Consolas"
DEFAULT_FONT_SIZE = 14
# Shared by the Preferences spin box and the zoom shortcuts, so the two
# cannot drift apart - zooming past a size the dialog refuses to show would
# leave a preference the user could see but not edit back.
MIN_FONT_SIZE = 6
MAX_FONT_SIZE = 72

# xterm.js's own default, kept as ours so the setting starts where the
# terminal already was. Every line held is memory that a terminal left open
# for days never gives back, which is why this is worth exposing at all.
DEFAULT_SCROLLBACK = 1000
# 0 means "keep nothing but the screen". The ceiling is xterm.js's
# MAX_BUFFER_SIZE, past which it silently clamps - better to stop at a
# number the user chose than one they didn't.
MIN_SCROLLBACK = 0
MAX_SCROLLBACK = 100_000

# How strongly a background image shows through, as a percentage. 0 hides it
# entirely (the theme's own background, i.e. no image at all) and 100 shows it
# untouched. The default is deliberately well below 100: a photograph at full
# strength behind text is unreadable, and someone trying the feature for the
# first time should see something that still works as a terminal.
MIN_BACKGROUND_OPACITY = 0
MAX_BACKGROUND_OPACITY = 100
DEFAULT_BACKGROUND_OPACITY = 30

# Where a split pane shows its name. Bottom by default, so the first line
# of every pane sits level with its neighbours' and the name reads like a
# status line rather than a window title.
PANE_LABEL_TOP = "top"
PANE_LABEL_BOTTOM = "bottom"
PANE_LABEL_POSITIONS = (PANE_LABEL_BOTTOM, PANE_LABEL_TOP)
PANE_LABEL_POSITION_LABELS = {
    PANE_LABEL_BOTTOM: "Bottom of the pane",
    PANE_LABEL_TOP: "Top of the pane",
}
DEFAULT_PANE_LABEL_POSITION = PANE_LABEL_BOTTOM

# What goes before a pane's name. Letters by default, so "a:pwsh" can't be
# mistaken for the tab's "0:pwsh"; numbers count from 0 like the tabs do.
PANE_PREFIX_LETTERS = "letters"
PANE_PREFIX_NUMBERS = "numbers"
PANE_PREFIXES = (PANE_PREFIX_LETTERS, PANE_PREFIX_NUMBERS)
PANE_PREFIX_LABELS = {
    PANE_PREFIX_LETTERS: "Letters (a:, b:, c:)",
    PANE_PREFIX_NUMBERS: "Numbers (0:, 1:, 2:)",
}
DEFAULT_PANE_PREFIX = PANE_PREFIX_LETTERS


@dataclasses.dataclass
class Appearance:
    theme_name: str = default_theme_name()
    font_family: str = DEFAULT_FONT_FAMILY
    font_size: int = DEFAULT_FONT_SIZE
    scrollback: int = DEFAULT_SCROLLBACK
    # Absolute path to an image, or "" for none. Stored as the path the
    # user picked rather than a copy, so replacing the file on disk
    # changes the background without touching the setting.
    background_image: str = ""
    background_opacity: int = DEFAULT_BACKGROUND_OPACITY
    pane_label_position: str = DEFAULT_PANE_LABEL_POSITION
    pane_label_prefix: str = DEFAULT_PANE_PREFIX

    @property
    def theme(self) -> Theme:
        return THEMES.get(self.theme_name, THEMES[default_theme_name()])


class AppearanceStore(QObject):
    """Loads/saves terminal appearance prefs (theme, font) via QSettings.

    Emits `changed` after every save() so every open TerminalWidget can
    re-apply live, the same pattern PresetStore uses for presets.
    """

    changed = Signal()

    def __init__(self, settings: QSettings) -> None:
        super().__init__()
        self._settings = settings
        self.current = self._load()

    def _load(self) -> Appearance:
        theme_name = self._settings.value(_THEME_KEY, default_theme_name())
        if theme_name not in THEMES:
            theme_name = default_theme_name()
        font_family = self._settings.value(_FONT_FAMILY_KEY, DEFAULT_FONT_FAMILY)
        font_size = int(self._settings.value(_FONT_SIZE_KEY, DEFAULT_FONT_SIZE))
        font_size = max(MIN_FONT_SIZE, min(font_size, MAX_FONT_SIZE))
        scrollback = int(self._settings.value(_SCROLLBACK_KEY, DEFAULT_SCROLLBACK))
        background_image = self._settings.value(_BACKGROUND_IMAGE_KEY, "") or ""
        background_opacity = int(
            self._settings.value(_BACKGROUND_OPACITY_KEY, DEFAULT_BACKGROUND_OPACITY)
        )
        pane_label_position = self._settings.value(
            _PANE_LABEL_POSITION_KEY, DEFAULT_PANE_LABEL_POSITION
        )
        # Falls back rather than raising: the ini is hand-editable.
        if pane_label_position not in PANE_LABEL_POSITIONS:
            pane_label_position = DEFAULT_PANE_LABEL_POSITION
        pane_label_prefix = self._settings.value(
            _PANE_LABEL_PREFIX_KEY, DEFAULT_PANE_PREFIX
        )
        if pane_label_prefix not in PANE_PREFIXES:
            pane_label_prefix = DEFAULT_PANE_PREFIX
        return Appearance(
            theme_name=theme_name,
            pane_label_position=pane_label_position,
            pane_label_prefix=pane_label_prefix,
            font_family=font_family,
            font_size=font_size,
            background_image=background_image,
            background_opacity=max(
                MIN_BACKGROUND_OPACITY,
                min(background_opacity, MAX_BACKGROUND_OPACITY),
            ),
            # Clamped on the way in: a hand-edited ini shouldn't be able to
            # ask xterm.js for a negative buffer.
            scrollback=max(MIN_SCROLLBACK, min(scrollback, MAX_SCROLLBACK)),
        )

    def save(self, appearance: Appearance) -> None:
        self.current = appearance
        self._settings.setValue(_THEME_KEY, appearance.theme_name)
        self._settings.setValue(_FONT_FAMILY_KEY, appearance.font_family)
        self._settings.setValue(_FONT_SIZE_KEY, appearance.font_size)
        self._settings.setValue(_SCROLLBACK_KEY, appearance.scrollback)
        self._settings.setValue(_BACKGROUND_IMAGE_KEY, appearance.background_image)
        self._settings.setValue(_BACKGROUND_OPACITY_KEY, appearance.background_opacity)
        self._settings.setValue(
            _PANE_LABEL_POSITION_KEY, appearance.pane_label_position
        )
        self._settings.setValue(_PANE_LABEL_PREFIX_KEY, appearance.pane_label_prefix)
        self.changed.emit()
