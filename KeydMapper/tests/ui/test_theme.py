"""Tests for theme-aware status colours."""

import pytest
from PySide6.QtGui import QColor, QPalette
from ui.theme import Tone, tone_color


def _luminance(colour: QColor) -> float:
    def channel(value: float) -> float:
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4

    return (
        0.2126 * channel(colour.redF())
        + 0.7152 * channel(colour.greenF())
        + 0.0722 * channel(colour.blueF())
    )


def _contrast(first: QColor, second: QColor) -> float:
    light, dark = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


@pytest.mark.parametrize("window", ["#202326", "#31363b", "#ffffff", "#eff0f1"])
@pytest.mark.parametrize("tone", [Tone.POSITIVE, Tone.WARNING, Tone.NEGATIVE])
def test_status_tones_stay_readable_on_light_and_dark_windows(window, tone):
    """Status text must meet WCAG AA contrast in both Breeze variants."""
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(window))

    assert _contrast(tone_color(tone, palette), QColor(window)) >= 4.5
