import os
import tomllib
from pathlib import Path

from PyQt6.QtCore import QFileSystemWatcher, QObject, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPalette, QPixmap
from PyQt6.QtWidgets import QApplication, QProxyStyle, QStyle

_STATE_DIR = Path.home() / ".local" / "state" / "omarchy" / "current"
_COLORS_FILE = _STATE_DIR / "theme" / "colors.toml"

_DEFAULTS = {
    "background": "#2c2525",
    "foreground": "#e6d9db",
    "dark_background": "#211b1b",
    "darker_background": "#181414",
    "lighter_background": "#3d2f2a",
    "muted": "#72696a",
    "light_foreground": "#c3b7b8",
    "accent": "#f38d70",
    "red": "#e0686c",
}

# Omarchy's text size (`omarchy display text size`) lives in the shell's
# `[font] base-size`: the user's override first, then the active theme's.
_USER_SHELL_DIR = Path.home() / ".config" / "omarchy"
_USER_SHELL_FILE = _USER_SHELL_DIR / "shell.toml"
_THEME_SHELL_FILE = _STATE_DIR / "theme" / "shell.toml"

# The Omarchy shell's type scale (Commons/Style.qml), which its plugins and
# Flea draw with too: body text is the shell's base-size itself, 12px by
# default. Scaled with it from 0.75x up to 2x, like Folio, so every stop of
# `omarchy display text size` (9-20px) fits.
_DESIGN_PX = 12
_SHELL_DEFAULT_PX = 12
_MIN_TEXT_SCALE = 0.75
_MAX_TEXT_SCALE = 2.0

_RELOAD_DEBOUNCE_MS = 400


def is_omarchy() -> bool:
    return bool(os.environ.get("OMARCHY_PATH"))


def _load_colors() -> dict | None:
    try:
        with open(_COLORS_FILE, "rb") as f:
            return tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError):
        return None


def _shell_base_size() -> float | None:
    for path in (_USER_SHELL_FILE, _THEME_SHELL_FILE):
        try:
            with open(path, "rb") as f:
                value = tomllib.load(f).get("font", {}).get("base-size")
        except (OSError, tomllib.TOMLDecodeError, AttributeError):
            continue
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
            return float(value)
    return None


def _ui_font() -> QFont:
    """The UI font Omarchy's own apps use: the system monospace font (what
    `omarchy font set` picks) at a size that follows the shell's text size.
    The Qt platform theme's font (qtengine's Adwaita Sans 11) is ignored, as
    Folio does, so the app matches the shell rather than generic Qt apps."""
    base = _shell_base_size() or _SHELL_DEFAULT_PX
    scale = min(max(base / _SHELL_DEFAULT_PX, _MIN_TEXT_SCALE), _MAX_TEXT_SCALE)
    # The fontconfig alias, like glyphs.py and the Omarchy shell: fontconfig
    # resolves it to the family `omarchy font set` chose.
    font = QFont("monospace")
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setPixelSize(round(_DESIGN_PX * scale))
    return font


def _contrast_text(color: QColor) -> QColor:
    """Black or white, whichever reads better on top of `color`."""
    luminance = (0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue()) / 255
    return QColor("black") if luminance > 0.5 else QColor("white")


def _build_palette(colors: dict) -> QPalette:
    def c(key: str) -> QColor:
        return QColor(colors.get(key, _DEFAULTS.get(key)))

    background = c("background")
    foreground = c("foreground")
    base = c("dark_background")
    alt_base = c("lighter_background")
    tooltip_base = c("darker_background")
    muted = c("muted")
    light_foreground = c("light_foreground")
    accent = c("accent")
    highlighted_text = _contrast_text(accent)

    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, background)
    pal.setColor(QPalette.ColorRole.Button, background)
    pal.setColor(QPalette.ColorRole.WindowText, foreground)
    pal.setColor(QPalette.ColorRole.Text, foreground)
    pal.setColor(QPalette.ColorRole.ButtonText, foreground)
    pal.setColor(QPalette.ColorRole.Base, base)
    pal.setColor(QPalette.ColorRole.AlternateBase, alt_base)
    pal.setColor(QPalette.ColorRole.ToolTipBase, tooltip_base)
    pal.setColor(QPalette.ColorRole.ToolTipText, foreground)
    # `muted` reads fine as a subtle border/divider tone (below), but as text
    # it's often near-invisible against `background` in stock themes (well
    # under WCAG's 4.5:1 minimum). The app uses PlaceholderText for real
    # secondary content too (station metadata, section headers), not just
    # input hints, so it needs to stay legible.
    pal.setColor(QPalette.ColorRole.PlaceholderText, light_foreground)
    pal.setColor(QPalette.ColorRole.Mid, muted)
    pal.setColor(QPalette.ColorRole.Highlight, accent)
    pal.setColor(QPalette.ColorRole.HighlightedText, highlighted_text)
    pal.setColor(QPalette.ColorRole.Link, accent)

    for role in (
        QPalette.ColorRole.WindowText,
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
    ):
        pal.setColor(QPalette.ColorGroup.Disabled, role, muted)

    return pal


def _scrollbar_qss(palette: QPalette) -> str:
    """Pill scrollbars like Omarchy's own apps (Qt Quick's in the shell and
    Omaroll, CSS in Strata): a thin rounded handle in a translucent text
    color, widening on hover, with no arrow buttons and no visible track.
    Built from the palette so it follows live theme switches."""
    fg = palette.color(QPalette.ColorRole.WindowText)
    accent = palette.color(QPalette.ColorRole.Highlight)

    def rgba(c: QColor, alpha: float) -> str:
        return f"rgba({c.red()}, {c.green()}, {c.blue()}, {alpha})"

    return f"""
        QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px 0; }}
        QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 0 2px; }}
        QScrollBar::handle {{ background: {rgba(fg, 0.28)}; border-radius: 3px; }}
        QScrollBar::handle:vertical {{ min-height: 32px; margin: 0 3px; }}
        QScrollBar::handle:horizontal {{ min-width: 32px; margin: 3px 0; }}
        QScrollBar::handle:hover {{ background: {rgba(fg, 0.45)}; border-radius: 4px; }}
        QScrollBar::handle:vertical:hover {{ margin: 0 2px; }}
        QScrollBar::handle:horizontal:hover {{ margin: 2px 0; }}
        QScrollBar::handle:pressed {{ background: {rgba(accent, 0.85)}; border-radius: 4px; }}
        QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; border: none; background: none; }}
        QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    """


class OmarchyThemeManager(QObject):
    theme_changed = pyqtSignal()

    def __init__(self, app: QApplication):
        super().__init__()
        self._app = app
        self._watcher = QFileSystemWatcher()
        self._watcher.directoryChanged.connect(self._on_changed)
        self._watcher.fileChanged.connect(self._on_changed)
        self._arm_watches()
        # The platform theme (qtengine) sets the application font itself when
        # windows first show and whenever its config or the theme changes,
        # replacing ours with its own (Adwaita Sans 11). Put ours back each
        # time, as Folio does; the comparison in _apply_font ends the loop.
        self._font: QFont | None = None
        app.fontChanged.connect(self._on_app_font_changed)
        self._reload_timer = QTimer()
        self._reload_timer.setSingleShot(True)
        self._reload_timer.timeout.connect(self._reload)
        self._reload()

    def _on_changed(self, _path: str):
        self._reload_timer.start(_RELOAD_DEBOUNCE_MS)
        self._arm_watches()

    def _arm_watches(self):
        # A watch is dropped when its file or directory is replaced (theme
        # switches swap symlinks, editors save via rename), and the user's
        # shell.toml may not exist yet; re-arm on every change.
        # `omarchy display text size` rewrites shell.toml in place (file
        # watch) or creates it (directory watch).
        watched = set(self._watcher.directories()) | set(self._watcher.files())
        for path in (_STATE_DIR, _USER_SHELL_DIR, _USER_SHELL_FILE):
            if str(path) not in watched and path.exists():
                self._watcher.addPath(str(path))

    def _reload(self):
        self._apply_font()
        colors = _load_colors()
        if colors is None:
            return
        self.colors = colors
        palette = _build_palette(colors)
        self._app.setPalette(palette)
        self._app.setStyleSheet(_scrollbar_qss(palette))
        self._refresh_stylesheets()
        self.theme_changed.emit()

    def _on_app_font_changed(self, font: QFont):
        if self._font is not None and font != self._font:
            # Deferred: setting the font from inside its change notification
            # would be overwritten by whatever the platform theme does next.
            QTimer.singleShot(0, self._apply_font)

    def _apply_font(self):
        font = self._font = _ui_font()
        if font != self._app.font():
            # Widgets without a font of their own follow at once; ones that set
            # only bold/size keep that and inherit the rest.
            self._app.setFont(font)

    def _refresh_stylesheets(self):
        # Qt resolves `palette(...)` refs inside a widget's own setStyleSheet()
        # string once and caches the result; QApplication.setPalette() alone
        # doesn't invalidate that cache. Re-assigning the same string forces
        # Qt to recompute it against the new palette. Widgets painted directly
        # from QPalette (the vast majority) don't need this and already just
        # repaint on their own.
        for widget in self._app.allWidgets():
            sheet = widget.styleSheet()
            if sheet:
                widget.setStyleSheet(sheet)


class _OmarchyStyle(QProxyStyle):
    """Fusion without stock icons on dialog buttons (OK, Cancel, Close...).
    Omarchy's own UI uses plain text buttons; Breeze on KDE keeps its icons."""

    def styleHint(self, hint, option=None, widget=None, returnData=None):
        if hint == QStyle.StyleHint.SH_DialogButtonBox_ButtonsHaveIcons:
            return 0
        return super().styleHint(hint, option, widget, returnData)


_manager: OmarchyThemeManager | None = None


def apply(app: QApplication) -> OmarchyThemeManager | None:
    global _manager
    if not is_omarchy():
        return None
    app.setStyle(_OmarchyStyle("Fusion"))
    _manager = OmarchyThemeManager(app)
    return _manager


def on_theme_changed(slot) -> None:
    """Subscribe to live Omarchy palette reloads; no-op outside Omarchy."""
    if _manager is not None:
        _manager.theme_changed.connect(slot)


def theme_color(key: str) -> QColor:
    """A named color from the active theme's colors.toml (e.g. "red"), falling
    back to _DEFAULTS when the theme doesn't define it."""
    colors = getattr(_manager, "colors", None) or {}
    return QColor(colors.get(key, _DEFAULTS.get(key, "#808080")))


def tinted_icon(name: str, size: QSize = QSize(20, 20)) -> QIcon:
    """QIcon.fromTheme(), recolored to match the current palette's button text.

    Icon-theme assets carry fixed colors baked in for the system's own icon
    theme (often tuned for a light desktop) and don't adapt to an arbitrary
    app palette the way text does — some render as a barely-visible dark
    gray against a dark Omarchy background. Use this instead of
    QIcon.fromTheme() for plain monochrome icons where that's a problem;
    icons that carry meaningful color of their own (e.g. a red delete icon)
    shouldn't be flattened this way.
    """
    icon = QIcon.fromTheme(name)
    if icon.isNull():
        return icon
    color = QApplication.palette().color(QPalette.ColorRole.ButtonText)
    tinted = QPixmap(size)
    tinted.fill(Qt.GlobalColor.transparent)
    painter = QPainter(tinted)
    painter.drawPixmap(0, 0, icon.pixmap(size))
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(tinted.rect(), color)
    painter.end()
    return QIcon(tinted)
