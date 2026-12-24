"""Tests for keyboard commands handled by the physical-layout canvas."""

from unittest.mock import MagicMock

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QGraphicsScene
from ui.key_item import KeyItem
from ui.layout_view import MAX_FIT_ZOOM, LayoutView


def _shows_whole_layout(view: LayoutView) -> bool:
    visible = view.mapToScene(view.viewport().rect()).boundingRect()
    return visible.contains(view.scene().itemsBoundingRect())


def test_view_fits_layout_until_user_zooms() -> None:
    """Resizing refits an untouched view but never overrides the user's zoom."""
    scene = QGraphicsScene(0, 0, 5000, 2500)
    scene.addItem(KeyItem("a", "", QRectF(1000, 1000, 60, 60)))
    scene.addItem(KeyItem("b", "", QRectF(2800, 1500, 60, 60)))
    view = LayoutView(scene)
    view.resize(800, 600)
    view.show()
    QApplication.processEvents()
    assert _shows_whole_layout(view)

    view.resize(1400, 900)
    QApplication.processEvents()
    assert _shows_whole_layout(view)
    fitted = view.transform().m11()

    position = QPointF(200, 200)
    view.wheelEvent(
        QWheelEvent(
            position,
            position,
            QPoint(),
            QPoint(0, 120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
    )
    zoomed = view.transform().m11()
    assert zoomed > fitted
    view.resize(1000, 700)
    QApplication.processEvents()
    assert view.transform().m11() == zoomed

    QTest.keyClick(view, Qt.Key.Key_0, Qt.KeyboardModifier.ControlModifier)
    assert _shows_whole_layout(view)
    view.close()


def test_fit_does_not_overscale_a_tiny_layout() -> None:
    """A single key is centred at a sensible size, not blown up."""
    scene = QGraphicsScene(0, 0, 5000, 2500)
    scene.addItem(KeyItem("a", "", QRectF(1000, 1000, 60, 60)))
    view = LayoutView(scene)
    view.resize(800, 600)

    view.fit_layout()

    assert view.transform().m11() == MAX_FIT_ZOOM


def test_ctrl_a_selects_all_and_insert_adds_key() -> None:
    """Conventional selection replaces Ctrl+A's former add-key behavior."""
    view = LayoutView()
    select_all = MagicMock()
    add = MagicMock()
    view.select_all_requested.connect(select_all)
    view.add_requested.connect(add)

    QTest.keyClick(
        view,
        Qt.Key.Key_A,
        Qt.KeyboardModifier.ControlModifier,
    )
    select_all.assert_called_once()
    add.assert_not_called()

    QTest.keyClick(view, Qt.Key.Key_Insert)
    add.assert_called_once()
