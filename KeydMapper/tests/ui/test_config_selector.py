"""Tests for the ConfigSelector home screen."""

# pylint: disable=protected-access

from unittest.mock import MagicMock, patch

import pytest
from keyd.library import SyncState
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QDialog, QMessageBox
from ui.config_selector import ENTRY_ROLE, ConfigSelector, entry_pills, row_color
from ui.theme import Tone

SOURCE = "[ids]\n1234:5678\n\n[main]\na = b\n"
YES = QMessageBox.StandardButton.Yes
NO = QMessageBox.StandardButton.No


@pytest.fixture(autouse=True)
def _no_proc_devices():
    with patch("ui.config_selector.connected_device_names", return_value={}):
        yield


def _names(selector: ConfigSelector) -> list[str]:
    return [
        selector.config_list.item(i).text() for i in range(selector.config_list.count())
    ]


def _select(selector: ConfigSelector, name: str) -> None:
    selector.config_list.setCurrentRow(_names(selector).index(name))


def _accept_dialog():
    return patch(
        "ui.config_selector.ConfigNameDialog.exec",
        return_value=QDialog.DialogCode.Accepted,
    )


def test_lists_enabled_configs_first_with_their_entries(config_dirs) -> None:
    """Enabled configs lead the list; each group is alphabetical."""
    local, system = config_dirs
    for name in ("d.disabled", "c.conf", "b.conf", "a.disabled"):
        (local / name).write_text(SOURCE.replace("1234", name[0] * 4))
    (local / "notes.txt").write_text("ignored")
    (system / "b.conf").write_text(SOURCE.replace("1234", "bbbb"))

    selector = ConfigSelector()

    assert _names(selector) == ["b.conf", "c.conf", "a.disabled", "d.disabled"]
    entry = selector.config_list.item(0).data(ENTRY_ROLE)
    assert entry.name == "b.conf" and entry.state is SyncState.APPLIED
    assert entry_pills(entry) == [
        ("Enabled", Tone.POSITIVE),
        ("Applied", Tone.POSITIVE),
    ]
    disabled = selector.config_list.item(2).data(ENTRY_ROLE)
    assert entry_pills(disabled) == [("Not applied", Tone.WARNING)]
    assert selector.notice_label.isHidden()
    assert selector.config_list.currentRow() == 0


def test_empty_library_offers_create_and_import() -> None:
    """An empty library hides the list and explains how to start."""
    selector = ConfigSelector()

    assert selector.config_list.isHidden()
    assert "Refresh from /etc/keyd" in selector.empty_label.text()
    assert not selector.duplicate_action.isEnabled()


def test_activating_item_opens_config(config_dirs) -> None:
    """Activating a row requests the editor for that file."""
    local, _ = config_dirs
    (local / "kb.conf").write_text(SOURCE)
    selector = ConfigSelector()
    opened = MagicMock()
    selector.open_editor_requested.connect(opened)

    selector.config_list.itemActivated.emit(selector.config_list.item(0))

    opened.assert_called_once_with("kb.conf", None)


def test_refresh_imports_missing_and_asks_before_replacing(config_dirs) -> None:
    """Refresh copies system-only configs; diverged ones need confirmation."""
    local, system = config_dirs
    (local / "edited.conf").write_text("local edit")
    (system / "edited.conf").write_text(SOURCE)
    (system / "only-system.conf").write_text(SOURCE)
    selector = ConfigSelector()
    assert "only-system.conf" in selector.notice_label.text()

    with patch("ui.config_selector.QMessageBox.question", return_value=NO) as question:
        selector.refresh_from_system()

    assert "edited.conf" in question.call_args.args[2]
    assert (local / "only-system.conf").read_text() == SOURCE
    assert (local / "edited.conf").read_text() == "local edit"
    assert selector.notice_label.isHidden()
    assert "Copied 1 configuration" in selector.status_label.text()

    with patch("ui.config_selector.QMessageBox.question", return_value=YES):
        selector.refresh_from_system()

    assert (local / "edited.conf").read_text() == SOURCE


def test_duplicate_creates_a_disabled_copy_and_selects_it(config_dirs) -> None:
    """Duplicate suggests a disabled name, lists the copy and selects it."""
    local, _ = config_dirs
    (local / "kb.conf").write_text(SOURCE)
    selector = ConfigSelector()

    with _accept_dialog():
        selector.duplicate_action.trigger()

    assert (local / "kb-copy.disabled").read_text() == SOURCE
    assert _names(selector) == ["kb.conf", "kb-copy.disabled"]
    assert selector.selected_entry().name == "kb-copy.disabled"
    assert "Created kb-copy.disabled" in selector.status_label.text()


def test_rename_uses_helper_only_for_installed_configs(config_dirs) -> None:
    """Rename keeps the suffix and renames the installed copy when present."""
    local, system = config_dirs
    (local / "local.disabled").write_text(SOURCE)
    (local / "used.conf").write_text(SOURCE)
    (system / "used.conf").write_text(SOURCE)
    selector = ConfigSelector()

    with (
        _accept_dialog(),
        patch("ui.config_selector.ConfigNameDialog.config_name", "moved.disabled"),
        patch("keyd.library.apply_config") as apply,
    ):
        _select(selector, "local.disabled")
        selector.rename_action.trigger()
    apply.assert_not_called()
    assert (local / "moved.disabled").exists() and not (
        local / "local.disabled"
    ).exists()
    assert selector.selected_entry().name == "moved.disabled"

    with (
        _accept_dialog(),
        patch("ui.config_selector.ConfigNameDialog.config_name", "main.conf"),
        patch("keyd.library.apply_config") as apply,
    ):
        _select(selector, "used.conf")
        selector.rename_action.trigger()
    apply.assert_called_once_with(SOURCE, "main.conf", "used.conf")
    assert (local / "main.conf").exists()


def test_rename_dialog_prefills_stem_and_keeps_suffix(config_dirs) -> None:
    """Typing a bare name keeps the current suffix."""
    local, _ = config_dirs
    (local / "kb.disabled").write_text(SOURCE)
    selector = ConfigSelector()
    seen = {}

    def fake_exec(dialog):
        seen["initial"] = dialog._name_input.text()
        dialog._name_input.setText("other")
        seen["name"] = dialog.config_name
        return QDialog.DialogCode.Rejected

    with patch("ui.config_selector.ConfigNameDialog.exec", fake_exec):
        selector.rename_action.trigger()
    assert seen == {"initial": "kb", "name": "other.disabled"}


def test_delete_asks_and_cancel_keeps_file(config_dirs) -> None:
    """Delete removes the library file (and installed copy) only when confirmed."""
    local, system = config_dirs
    (local / "kb.conf").write_text(SOURCE)
    (system / "kb.conf").write_text(SOURCE)
    selector = ConfigSelector()

    with (
        patch("ui.config_selector.QMessageBox.question", return_value=NO) as question,
        patch("keyd.library.remove_config") as remove,
    ):
        selector.delete_action.trigger()
    assert (
        "/etc/keyd" in question.call_args.args[2]
        or str(system) in question.call_args.args[2]
    )
    remove.assert_not_called()
    assert (local / "kb.conf").exists()

    with (
        patch("ui.config_selector.QMessageBox.question", return_value=YES),
        patch("keyd.library.remove_config") as remove,
    ):
        selector.delete_action.trigger()
    remove.assert_called_once_with("kb.conf")
    assert not (local / "kb.conf").exists()
    assert selector.config_list.isHidden()


def test_library_errors_are_reported(config_dirs) -> None:
    """A failing helper shows a warning and leaves the library unchanged."""
    local, system = config_dirs
    (local / "kb.conf").write_text(SOURCE)
    (system / "kb.conf").write_text(SOURCE)
    selector = ConfigSelector()

    with (
        patch("ui.config_selector.QMessageBox.question", return_value=YES),
        patch("keyd.library.remove_config", side_effect=OSError("denied")),
        patch("ui.config_selector.QMessageBox.warning") as warning,
    ):
        selector.delete_action.trigger()
    assert "denied" in warning.call_args.args[2]
    assert (local / "kb.conf").exists()


def test_enabling_conflicting_config_asks_first(config_dirs) -> None:
    """Enabling a config that shares a device asks; declining keeps it disabled."""
    local, _ = config_dirs
    (local / "a.conf").write_text(SOURCE)
    (local / "b.disabled").write_text(SOURCE)
    selector = ConfigSelector()
    _select(selector, "b.disabled")
    assert selector.toggle_action.text() == "Enable"

    with patch("ui.config_selector.QMessageBox.question", return_value=NO) as question:
        selector.toggle_action.trigger()
    assert "a.conf" in question.call_args.args[2]
    assert (local / "b.disabled").exists()

    with patch("ui.config_selector.QMessageBox.question", return_value=YES):
        selector.toggle_action.trigger()
    assert (local / "b.conf").exists()
    assert selector.selected_entry().name == "b.conf"
    assert selector.toggle_action.text() == "Disable"
    assert "a.conf and b.conf are both enabled" in selector.notice_label.text()
    assert ("Conflict", Tone.NEGATIVE) in entry_pills(selector.selected_entry())


def test_selected_row_uses_highlighted_text() -> None:
    """Selected rows draw text and pills in HighlightedText, never tone colours."""
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#202326"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#3daee9"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#fcfcfc"))

    for tone in Tone:
        assert row_color(tone, palette, selected=True) == QColor("#fcfcfc")
    assert row_color(Tone.POSITIVE, palette, selected=False) != QColor("#fcfcfc")
