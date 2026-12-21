"""Document commands for :mod:`ui.config_editor`.

Save writes the library file only; Apply installs the saved file in /etc/keyd.
Enabling, closing and edits made by other programs never save or apply the
document implicitly.
"""

from keyd import library
from keyd.config import ConfigSaveError
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
)
from ui.enable_prompt import confirm_enable
from ui.theme import Tone, set_tone

# This feature mixin is composed into ConfigEditor and shares its editor shell.
# pylint: disable=no-member,too-many-instance-attributes


class ConfigFileMixin:
    """Own the document toolbar, save/apply state and external changes."""

    def _build_config_toolbar(self) -> None:
        """Build document-level commands in the editor's top bar."""
        self.back_btn = QPushButton("← Configurations")
        self.back_btn.clicked.connect(self._handle_back)
        self.toolbar_layout.addWidget(self.back_btn)

        self.config_name_label = QLabel(self.config.name)
        font = self.config_name_label.font()
        font.setBold(True)
        self.config_name_label.setFont(font)
        self.toolbar_layout.addWidget(self.config_name_label)

        self.enabled_checkbox = QCheckBox("Enabled")
        self.enabled_checkbox.setToolTip(
            "keyd loads .conf files and ignores .disabled ones. Toggling "
            "renames this file and its copy in /etc/keyd without applying "
            "unsaved changes."
        )
        self.enabled_checkbox.clicked.connect(self._set_config_enabled)
        self.toolbar_layout.addSpacing(8)
        self.toolbar_layout.addWidget(self.enabled_checkbox)
        self._sync_enabled_checkbox()

        self.toolbar_layout.addStretch()
        self.overall_status = QLabel()
        self.toolbar_layout.addWidget(self.overall_status)
        self.toolbar_layout.addSpacing(8)

        self.undo_btn = QPushButton("Undo")
        self.undo_btn.clicked.connect(self.undo_config_change)
        self.toolbar_layout.addWidget(self.undo_btn)

        self.redo_btn = QPushButton("Redo")
        self.redo_btn.clicked.connect(self.redo_config_change)
        self.toolbar_layout.addWidget(self.redo_btn)

        self.save_config_btn = QPushButton("Save")
        self.save_config_btn.clicked.connect(self.save)
        self.toolbar_layout.addWidget(self.save_config_btn)

        self.apply_btn = QPushButton("Apply")
        self.apply_btn.clicked.connect(self.apply)
        self.toolbar_layout.addWidget(self.apply_btn)

        self.cancel_btn.hide()
        self.save_btn.hide()

    def _build_disk_change_bar(self) -> None:
        """Build the notice offered when a reload would discard unsaved work."""
        self.disk_change_bar = QFrame()
        self.disk_change_bar.setFrameShape(QFrame.Shape.StyledPanel)
        layout = QHBoxLayout(self.disk_change_bar)
        layout.setContentsMargins(10, 4, 4, 4)
        self.disk_change_label = QLabel()
        self.disk_change_label.setWordWrap(True)
        set_tone(self.disk_change_label, Tone.WARNING)
        layout.addWidget(self.disk_change_label, stretch=1)

        self.reload_from_disk_btn = QPushButton("Reload from disk")
        self.reload_from_disk_btn.clicked.connect(self.reload_from_disk)
        layout.addWidget(self.reload_from_disk_btn)
        self.keep_changes_btn = QPushButton("Keep my changes")
        self.keep_changes_btn.clicked.connect(self.disk_change_bar.hide)
        layout.addWidget(self.keep_changes_btn)

        self.disk_change_bar.hide()
        self._root_layout.insertWidget(1, self.disk_change_bar)

    def _has_unsaved_changes(self) -> bool:
        """Return whether the document differs from the saved library file."""
        return self.source_editor.toPlainText() != self._saved_source

    def _can_apply(self) -> bool:
        """Apply needs valid syntax and something keyd does not run yet."""
        return (
            not self._editing_layout
            and self._syntax_ok
            and (self._has_unsaved_changes() or not self.config.is_applied)
        )

    def _update_overall_status(self) -> None:
        """Show save/apply state in the toolbar and enable matching commands."""
        if self._editing_layout:
            return
        if self._has_unsaved_changes():
            text, tone = "Unsaved changes", Tone.WARNING
            tooltip = "Save (Ctrl+S) keeps them in your library."
        elif self.config.is_applied:
            text, tone = "Applied", Tone.POSITIVE
            tooltip = f"keyd uses this version from /etc/keyd/{self.config.name}."
        else:
            text, tone = "Saved · not applied", Tone.WARNING
            tooltip = (
                "Saved in your library. Apply (Ctrl+Enter) installs it in "
                "/etc/keyd and restarts keyd."
            )
        self.overall_status.setText(text)
        self.overall_status.setToolTip(tooltip)
        set_tone(self.overall_status, tone)
        self.save_config_btn.setEnabled(self._has_unsaved_changes())
        self.apply_btn.setEnabled(self._can_apply())

    def save(self) -> bool:
        """Save the physical layout, or the document to the library."""
        if self._editing_layout:
            if self._layout_editor is not None:
                self._layout_editor.save_current_layout()
            self._leave_layout_mode()
            return True

        text = self.source_editor.toPlainText()
        try:
            self.config.write(text)
        except ConfigSaveError as error:
            QMessageBox.critical(self, "Save failed", str(error))
            return False
        self._saved_source = text
        self._update_overall_status()
        return True

    def apply(self) -> None:
        """Save if needed, then install the document in /etc/keyd."""
        if not self._can_apply():
            return
        if self._has_unsaved_changes() and not self.save():
            return
        try:
            self.config.apply()
        except ConfigSaveError as error:
            QMessageBox.critical(self, "Apply failed", str(error))
        self._update_overall_status()

    def confirm_close(self) -> bool:
        """Ask before unsaved changes are lost; return whether to close."""
        if self._editing_layout or not self._has_unsaved_changes():
            return True
        answer = QMessageBox.question(
            self,
            "Unsaved changes",
            f"Save changes to {self.config.name} before closing?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if answer == QMessageBox.StandardButton.Save:
            return self.save()
        return answer == QMessageBox.StandardButton.Discard

    def _sync_enabled_checkbox(self) -> None:
        self.enabled_checkbox.blockSignals(True)
        self.enabled_checkbox.setChecked(library.is_enabled(self.config.name))
        self.enabled_checkbox.blockSignals(False)

    def _set_config_enabled(self, enabled: bool) -> None:
        """Rename the config to the requested suffix; content is untouched."""
        if (
            enabled
            and self.config.saved_text is not None
            and not confirm_enable(self, self.config.name)
        ):
            self._sync_enabled_checkbox()
            return
        try:
            self.config.rename(library.with_enabled(self.config.name, enabled))
        except ConfigSaveError as error:
            QMessageBox.critical(self, "Cannot change state", str(error))
        self._sync_enabled_checkbox()
        self.config_name_label.setText(self.config.name)
        self._update_overall_status()

    def check_disk_changes(self) -> None:
        """Follow the library file and its installed copy changing on disk.

        An external edit reloads silently, or asks first when it would
        discard unsaved work.
        """
        self.config.refresh_applied_text()
        # Layout mode hides the config; leaving it checks again.
        if self._editing_layout:
            return
        if self.config.poll_disk_change():
            if self._has_unsaved_changes():
                self.disk_change_label.setText(
                    f"{self.config.name} was changed by another program. "
                    "Reloading discards your unsaved changes."
                )
                self.disk_change_bar.show()
            else:
                self.reload_from_disk()
        self._update_overall_status()

    def reload_from_disk(self) -> None:
        """Replace the document with the library file's current content."""
        self.disk_change_bar.hide()
        self.config.load()
        text = self.config.source()
        self.source_editor.blockSignals(True)
        self.source_editor.setPlainText(text)
        self.source_editor.blockSignals(False)
        self._saved_source = text
        self._pending_source_text = None
        self._apply_source_to_visual_model(text)
        self._record_history(text)
        self._update_source_status()
        self._update_overall_status()
