"""Bundled monochrome icons for keys that trigger a recognizable action."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from constants import ICONS_PATH
from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

# keyd key name -> file stem in ``resources/icons``. Keys whose legend is
# already the clearest label (letters, modifiers, Enter, ...) stay textual.
KEY_ICONS = {
    # Mouse
    "leftmouse": "click-left",
    "middlemouse": "click-middle",
    "rightmouse": "click-right",
    "scrollup": "scroll-up",
    "scrolldown": "scroll-down",
    "scrollleft": "scroll-left",
    "scrollright": "scroll-right",
    "mouseback": "circle-arrow-left",
    "mouseforward": "circle-arrow-right",
    # Sound and media
    "mute": "volume-x",
    "volumedown": "volume-1",
    "volumeup": "volume-2",
    "micmute": "mic-off",
    "voicecommand": "mic",
    "playpause": "play-pause",
    "play": "play",
    "playcd": "play",
    "pausecd": "pause",
    "stopcd": "square",
    "nextsong": "skip-forward",
    "previoussong": "skip-back",
    "fastforward": "fast-forward",
    "rewind": "rewind",
    "record": "circle-dot",
    "ejectcd": "eject",
    "ejectclosecd": "eject",
    "media": "music",
    # Hardware and power
    "brightnessup": "sun",
    "brightnessdown": "sun-dim",
    "kbdillumtoggle": "keyboard",
    "kbdillumup": "keyboard",
    "kbdillumdown": "keyboard",
    "display": "monitor",
    "switchvideomode": "monitor",
    "power": "power",
    "sleep": "moon",
    "suspend": "moon",
    "wakeup": "sunrise",
    "battery": "battery",
    "bluetooth": "bluetooth",
    "wlan": "wifi",
    "rfkill": "plane",
    "camera": "camera",
    "phone": "phone",
    "coffee": "lock",
    # Applications
    "calc": "calculator",
    "computer": "computer",
    "file": "folder",
    "documents": "file-text",
    "mail": "mail",
    "email": "mail",
    "chat": "message-circle",
    "shop": "shopping-cart",
    "config": "settings",
    "setup": "settings",
    "dashboard": "layout-dashboard",
    "scale": "layout-grid",
    "cyclewindows": "app-window",
    # Browser and navigation
    "www": "globe",
    "homepage": "house",
    "search": "search",
    "find": "search",
    "favorites": "star",
    "bookmarks": "bookmark",
    "back": "circle-arrow-left",
    "forward": "circle-arrow-right",
    "refresh": "rotate-cw",
    "stop": "circle-stop",
    "up": "arrow-up",
    "down": "arrow-down",
    "left": "arrow-left",
    "right": "arrow-right",
    # Editing and documents
    "copy": "copy",
    "paste": "clipboard-paste",
    "cut": "scissors",
    "undo": "undo-2",
    "redo": "redo-2",
    "again": "redo-2",
    "new": "file-plus",
    "open": "folder-open",
    "save": "save",
    "print": "printer",
    "edit": "pencil",
    "deletefile": "trash-2",
    "move": "move",
    "zoom": "zoom-in",
    "send": "send",
    "reply": "reply",
    "forwardmail": "forward",
    "close": "x",
    "cancel": "circle-x",
    "exit": "log-out",
    "menu": "menu",
    "help": "circle-question-mark",
    # keyd's "do nothing" action
    "noop": "ban",
}

_ICON_SIZES = (16, 24, 32, 48)


@lru_cache(maxsize=None)
def _renderer(name: str, color: str) -> QSvgRenderer:
    """Return the parsed icon; Qt itself cannot recolour ``currentColor``."""
    svg = Path(ICONS_PATH, f"{name}.svg").read_text(encoding="utf-8")
    return QSvgRenderer(
        QByteArray(svg.replace("currentColor", color).encode())
    )


def draw_icon(
    painter: QPainter, rect: QRectF, name: str, color: QColor
) -> None:
    """Draw the icon ``name`` in one colour, stretched to the square ``rect``."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    _renderer(name, color.name()).render(painter, rect)
    painter.restore()


@lru_cache(maxsize=None)
def _themed_icon(name: str, color: str) -> QIcon:
    icon = QIcon()
    for size in _ICON_SIZES:
        pixmap = QPixmap(QSize(size, size))
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        draw_icon(painter, QRectF(0, 0, size, size), name, QColor(color))
        painter.end()
        icon.addPixmap(pixmap)
    return icon


def key_menu_icon(key_name: str, color: QColor) -> QIcon:
    """Return the icon of a keyd key in ``color``, or a null icon."""
    name = KEY_ICONS.get(key_name.lower())
    return _themed_icon(name, color.name()) if name else QIcon()
