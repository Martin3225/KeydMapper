"""Tests for application-wide main-window behavior."""
# pylint: disable=protected-access

import time
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QKeySequence, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox
from ui.config_selector import ENTRY_ROLE
from ui.main_window import MainWindow
from ui.theme import Tone, tone_color


def test_ctrl_q_action_closes_main_window() -> None:
    """The app-wide Ctrl+Q action closes the main window."""
    window = MainWindow()
    window.show()
    window.activateWindow()
    window._selector_page.new_config_btn.setFocus()
    QApplication.processEvents()

    assert window._quit_action.shortcut() == QKeySequence("Ctrl+Q")
    assert (
        window._quit_action.shortcutContext()
        == Qt.ShortcutContext.ApplicationShortcut
    )

    QTest.keyClick(
        window._selector_page.new_config_btn,
        Qt.Key.Key_Q,
        Qt.KeyboardModifier.ControlModifier,
    )
    QApplication.processEvents()

    assert window.isVisible() is False


def test_application_shortcuts_create_config_and_show_help() -> None:
    """Ctrl+N and both help gestures are registered application-wide."""
    window = MainWindow()
    new_action = window._application_actions["new_config"]
    help_action = window._application_actions["shortcuts"]

    assert new_action.shortcuts() == [QKeySequence("Ctrl+N")]
    assert help_action.shortcuts() == [
        QKeySequence("F1"),
        QKeySequence("Ctrl+?"),
    ]

    with patch.object(
        window._selector_page, "create_new_config"
    ) as create_mock:
        new_action.trigger()
        create_mock.assert_called_once()

    with patch("ui.main_window.QMessageBox.information") as information:
        help_action.trigger()
    assert "Ctrl+S" in information.call_args.args[2]
    assert "Ctrl+A" in information.call_args.args[2]


def _wait_until(condition, timeout: float = 3.0) -> bool:
    """Process Qt events until ``condition`` holds or ``timeout`` expires."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        QTest.qWait(20)
    return condition()


def _entries(selector) -> dict[str, tuple[str, ...]]:
    items = map(selector.config_list.item, range(selector.config_list.count()))
    return {item.text(): item.data(ENTRY_ROLE).device_ids for item in items}


def test_library_files_added_or_edited_on_disk_appear(config_dirs) -> None:
    """Dropping a file into the library, or rewriting it, updates the list."""
    local, _ = config_dirs
    window = MainWindow()
    selector = window._selector_page

    (local / "dropped.disabled").write_text("[ids]\n1111:2222\n\n[main]\n")

    assert _wait_until(
        lambda: _entries(selector) == {"dropped.disabled": ("1111:2222",)}
    )

    with open(local / "dropped.disabled", "w", encoding="utf-8") as file:
        file.write("[ids]\n3333:4444\n\n[main]\n")

    assert _wait_until(
        lambda: _entries(selector) == {"dropped.disabled": ("3333:4444",)}
    )
    window.close()


@patch("ui.combined_editor.does_layout_exist", return_value=True)
def test_closing_with_unsaved_changes_asks_first(_layout_exists, config_dirs):
    """Quitting must not silently drop an edited configuration."""
    local, _ = config_dirs
    window = MainWindow()
    window.show()
    window.show_combined_editor("draft.conf", "1234:5678")
    editor = window._stacked.currentWidget().config_editor
    editor.source_editor.appendPlainText("a = b")

    with patch(
        "ui.config_editor_file.QMessageBox.question",
        return_value=QMessageBox.StandardButton.Cancel,
    ) as ask:
        window.close()

    ask.assert_called_once()
    assert window.isVisible() is True

    with patch(
        "ui.config_editor_file.QMessageBox.question",
        return_value=QMessageBox.StandardButton.Discard,
    ):
        window.close()

    assert window.isVisible() is False
    assert not (local / "draft.conf").exists()


def test_status_text_follows_a_theme_switch() -> None:
    """Switching to a dark theme re-tints status text for the new window."""
    app = QApplication.instance()
    original = QPalette(app.palette())
    window = MainWindow()
    notice = window._selector_page.notice_label
    dark = QPalette(original)
    dark.setColor(QPalette.ColorRole.Window, QColor("#202326"))
    dark.setColor(QPalette.ColorRole.WindowText, QColor("#fcfcfc"))
    try:
        app.setPalette(dark)
        QApplication.processEvents()

        assert notice.palette().color(QPalette.ColorRole.WindowText) == (
            tone_color(Tone.WARNING, dark)
        )
    finally:
        app.setPalette(original)
        window.close()
