"""Tests for saving, applying, enabling and closing in the config editor."""
# pylint: disable=protected-access, redefined-outer-name

import time
from unittest.mock import MagicMock, patch

from keyd.config import Config
from PySide6.QtCore import QRectF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox
from ui.config_editor import ConfigEditor
from ui.key_item import KeyItem

VALID_RIGHT = """[ids]
1234:5678

[main]
a = right
"""


def _new_editor() -> ConfigEditor:
    """Open a configuration that has never been saved."""
    config = Config("selected-live.conf", "1234:5678")
    return ConfigEditor(config=config, scene=MagicMock(), view=MagicMock())


def _validate(editor: ConfigEditor) -> None:
    """Check the current source with keyd now and wait for the verdict."""
    editor._run_keyd_validation()
    deadline = time.monotonic() + 5
    while editor._syntax_checker.busy and time.monotonic() < deadline:
        QTest.qWait(5)
    assert not editor._syntax_checker.busy


def _create_library_editor(local) -> tuple[ConfigEditor, Config, KeyItem]:
    """Open a real library file in an editor with one visual key."""
    (local / "disk.conf").write_text("[ids]\n1234:5678\n\n[main]\na = left\n")
    config = Config("disk.conf")
    mock_scene = MagicMock()
    key = KeyItem("a", "", QRectF(0, 0, 10, 10))
    mock_scene.items.return_value = [key]
    mock_scene.selectedItems.return_value = []
    editor = ConfigEditor(config=config, scene=mock_scene, view=MagicMock())
    return editor, config, key


def _focus_source(editor: ConfigEditor) -> None:
    editor.show()
    editor.activateWindow()
    editor.source_editor.setFocus()
    QApplication.processEvents()


def test_ctrl_s_saves_draft_without_applying_or_closing(config_dirs):
    """Save keeps work in the library; only Apply touches /etc/keyd."""
    local, _ = config_dirs
    editor = _new_editor()
    close_requested = MagicMock()
    editor.cancel_requested.connect(close_requested)
    editor.source_editor.setPlainText(VALID_RIGHT)
    _focus_source(editor)

    with patch("keyd.config.apply_config") as apply:
        QTest.keyClick(
            editor.source_editor,
            Qt.Key.Key_S,
            Qt.KeyboardModifier.ControlModifier,
        )

    assert (local / "selected-live.conf").read_text() == VALID_RIGHT
    assert editor.overall_status.text() == "Saved · not applied"
    assert editor.save_config_btn.isEnabled() is False
    apply.assert_not_called()
    close_requested.assert_not_called()
    editor.close()


def test_ctrl_enter_saves_and_applies_valid_document(config_dirs):
    """Apply installs exactly the saved text and reports it as applied."""
    local, _ = config_dirs
    editor = _new_editor()
    editor.source_editor.setPlainText(VALID_RIGHT)
    _validate(editor)
    _focus_source(editor)

    with patch("keyd.config.apply_config") as apply:
        QTest.keyClick(
            editor.source_editor,
            Qt.Key.Key_Return,
            Qt.KeyboardModifier.ControlModifier,
        )

    apply.assert_called_once_with(VALID_RIGHT, "selected-live.conf", None)
    assert editor.source_editor.toPlainText() == VALID_RIGHT
    assert (local / "selected-live.conf").read_text() == VALID_RIGHT
    assert editor.overall_status.text() == "Applied"
    assert editor.apply_btn.isEnabled() is False
    editor.close()


def test_enabled_checkbox_renames_without_applying_unsaved_edits(config_dirs):
    """Disabling keeps edits unsaved and moves only the installed copy."""
    local, system = config_dirs
    (local / "kb.conf").write_text(VALID_RIGHT)
    (system / "kb.conf").write_text(VALID_RIGHT)
    editor = ConfigEditor(
        config=Config("kb.conf"), scene=MagicMock(), view=MagicMock()
    )
    editor.source_editor.setPlainText(VALID_RIGHT + "b = c\n")

    with patch("keyd.library.apply_config") as apply:
        editor.enabled_checkbox.click()

    apply.assert_called_once_with(VALID_RIGHT, "kb.disabled", "kb.conf")
    assert editor.config_name_label.text() == "kb.disabled"
    assert editor.enabled_checkbox.isChecked() is False
    assert (local / "kb.disabled").read_text() == VALID_RIGHT
    assert editor.overall_status.text() == "Unsaved changes"


def test_enabling_a_competing_config_can_be_declined(config_dirs):
    """keyd uses one config per device, so enabling a second one asks."""
    local, _ = config_dirs
    (local / "desk.conf").write_text(VALID_RIGHT)
    (local / "kb.disabled").write_text(VALID_RIGHT)
    editor = ConfigEditor(
        config=Config("kb.disabled"), scene=MagicMock(), view=MagicMock()
    )

    with patch(
        "ui.config_editor_file.QMessageBox.question",
        return_value=QMessageBox.StandardButton.No,
    ) as ask:
        editor.enabled_checkbox.click()

    assert "desk.conf" in ask.call_args.args[2]
    assert editor.config.name == "kb.disabled"
    assert editor.enabled_checkbox.isChecked() is False
    assert (local / "kb.disabled").exists()



def test_escape_leaves_a_saved_editor_without_asking(config_dirs):
    """Esc returns to the configuration list when nothing would be lost."""
    local, _ = config_dirs
    editor, _, _ = _create_library_editor(local)
    close_requested = MagicMock()
    editor.cancel_requested.connect(close_requested)
    _focus_source(editor)

    with patch("ui.config_editor_file.QMessageBox.question") as ask:
        QTest.keyClick(editor.source_editor, Qt.Key.Key_Escape)

    ask.assert_not_called()
    close_requested.assert_called_once()
    editor.close()


def test_escape_asks_before_discarding_unsaved_changes(config_dirs):
    """Cancel keeps the editor open; Save writes the file, then leaves."""
    local, _ = config_dirs
    editor = _new_editor()
    close_requested = MagicMock()
    editor.cancel_requested.connect(close_requested)
    _focus_source(editor)

    with patch(
        "ui.config_editor_file.QMessageBox.question",
        return_value=QMessageBox.StandardButton.Cancel,
    ):
        QTest.keyClick(editor.source_editor, Qt.Key.Key_Escape)
    close_requested.assert_not_called()

    with patch(
        "ui.config_editor_file.QMessageBox.question",
        return_value=QMessageBox.StandardButton.Save,
    ):
        QTest.keyClick(editor.source_editor, Qt.Key.Key_Escape)

    close_requested.assert_called_once()
    assert (local / "selected-live.conf").exists()
    editor.close()



def test_external_edit_reloads_an_unmodified_editor(config_dirs):
    """Without unsaved work, a file changed by another program just reloads."""
    local, _ = config_dirs
    editor, config, key = _create_library_editor(local)
    (local / "disk.conf").write_text("[ids]\n1234:5678\n\n[main]\na = right\n")

    editor.check_disk_changes()

    assert "a = right" in editor.source_editor.toPlainText()
    assert config.layers["main"]["a"] == "right"
    assert key.key_value == "right"
    assert editor.overall_status.text() == "Saved · not applied"
    assert editor.disk_change_bar.isHidden()


def test_external_edit_asks_before_discarding_unsaved_changes(config_dirs):
    """Unsaved work is only replaced after the user chooses Reload."""
    local, _ = config_dirs
    editor, config, key = _create_library_editor(local)
    editor.set_key_mapping(key, "down")
    (local / "disk.conf").write_text("[ids]\n1234:5678\n\n[main]\na = right\n")

    editor.check_disk_changes()

    assert not editor.disk_change_bar.isHidden()
    assert config.layers["main"]["a"] == "down"
    editor.reload_from_disk_btn.click()
    assert editor.disk_change_bar.isHidden()
    assert config.layers["main"]["a"] == "right"
    assert editor.overall_status.text() == "Saved · not applied"

    editor.set_key_mapping(key, "up")
    (local / "disk.conf").write_text("[ids]\n1234:5678\n\n[main]\na = esc\n")
    editor.check_disk_changes()
    editor.keep_changes_btn.click()
    editor.check_disk_changes()

    assert editor.disk_change_bar.isHidden()
    assert config.layers["main"]["a"] == "up"
    assert editor.overall_status.text() == "Unsaved changes"
