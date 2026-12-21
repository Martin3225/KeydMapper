"""Status colours that stay readable in both light and dark Qt palettes.

Widgets keep the system style; only the foreground of status text is tinted.
Call :func:`refresh_tones` after the application palette changes so tinted
widgets follow a theme switch.
"""

from enum import Enum

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QLabel, QWidget


class Tone(Enum):
    """Meaning of a piece of status text."""

    NORMAL = "normal"
    MUTED = "muted"
    POSITIVE = "positive"
    WARNING = "warning"
    NEGATIVE = "negative"


# Chosen for at least 4.5:1 contrast on typical light and dark window colours.
_LIGHT = {
    Tone.POSITIVE: "#1b6e2e",
    Tone.WARNING: "#8a5300",
    Tone.NEGATIVE: "#b3261e",
}
_DARK = {
    Tone.POSITIVE: "#7ed58f",
    Tone.WARNING: "#f2be5c",
    Tone.NEGATIVE: "#f4978e",
}
_TONE_PROPERTY = "keydmapperTone"
_FOREGROUND_ROLES = (
    QPalette.ColorRole.WindowText,
    QPalette.ColorRole.Text,
    QPalette.ColorRole.ButtonText,
)


def is_dark(palette: QPalette) -> bool:
    """Return whether ``palette`` draws light text on a dark window."""
    return palette.color(QPalette.ColorRole.Window).lightness() < 128


def tone_color(tone: Tone, palette: QPalette) -> QColor:
    """Return the foreground colour for ``tone`` on ``palette``'s window."""
    if tone is Tone.NORMAL:
        return palette.color(QPalette.ColorRole.WindowText)
    if tone is Tone.MUTED:
        return palette.color(QPalette.ColorRole.PlaceholderText)
    return QColor((_DARK if is_dark(palette) else _LIGHT)[tone])


def set_tone(widget: QWidget, tone: Tone) -> None:
    """Tint ``widget``'s text; Tone.NORMAL restores the inherited colour."""
    widget.setProperty(_TONE_PROPERTY, tone.value)
    _apply_tone(widget, tone)


def _apply_tone(widget: QWidget, tone: Tone) -> None:
    # A default-constructed palette resolves no roles, so the widget keeps
    # inheriting everything except the roles set here.
    palette = QPalette()
    if tone is not Tone.NORMAL:
        colour = tone_color(tone, QApplication.palette(widget))
        for role in _FOREGROUND_ROLES:
            palette.setColor(role, colour)
    widget.setPalette(palette)


def heading(text: str) -> QLabel:
    """Return a bold section heading in the system font."""
    label = QLabel(text)
    font = label.font()
    font.setBold(True)
    label.setFont(font)
    return label


def refresh_tones(root: QWidget) -> None:
    """Recompute tinted text below ``root`` for the current palette."""
    for widget in (root, *root.findChildren(QWidget)):
        value = widget.property(_TONE_PROPERTY)
        if value:
            _apply_tone(widget, Tone(value))
