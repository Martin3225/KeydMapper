"""Home screen listing the configurations in the user's library."""

import os

from constants import CONFIGS_PATH, KEYD_CONFIG_PATH
from keyd import library
from keyd.devices import connected_device_names, describe_devices
from keyd.library import LibraryEntry, SyncState
from keyd.system_helper import SystemHelperError
from PySide6.QtCore import (
    QModelIndex,
    QPersistentModelIndex,
    QRect,
    QRectF,
    QSize,
    Qt,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QColor,
    QDesktopServices,
    QFont,
    QFontMetrics,
    QKeySequence,
    QPainter,
    QPalette,
    QPen,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from ui.config_name_dialog import ConfigNameDialog
from ui.enable_prompt import confirm_enable
from ui.new_config_dialog import NewConfigDialog
from ui.theme import Tone, set_tone, tone_color

ENTRY_ROLE = Qt.ItemDataRole.UserRole

_SYNC_TOOLTIPS = {
    SyncState.APPLIED: (
        f"Applied: identical to the copy in {KEYD_CONFIG_PATH} that keyd reads."
    ),
    SyncState.MODIFIED: (
        f"Not applied: differs from the copy in {KEYD_CONFIG_PATH}. Open it "
        "and use Apply, or use Refresh from /etc/keyd to discard local changes."
    ),
    SyncState.NOT_APPLIED: (
        f"Not applied: not in {KEYD_CONFIG_PATH} yet. Open it and use Apply."
    ),
}
_LibraryError = (OSError, SystemHelperError)


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}{'' if count == 1 else 's'}"


def _join(names) -> str:
    names = list(names)
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def entry_pills(entry: LibraryEntry) -> list[tuple[str, Tone]]:
    """Return the status pills shown for ``entry``, left to right.

    Enabled configs are outlined instead of labelled.
    """
    pills = [
        (
            ("Applied", Tone.POSITIVE)
            if entry.state is SyncState.APPLIED
            else ("Not applied", Tone.WARNING)
        )
    ]
    if entry.conflicts:
        pills.append(("Conflict", Tone.NEGATIVE))
    return pills


def display_order(entries: list[LibraryEntry]) -> list[LibraryEntry]:
    """List enabled configs first, each group alphabetically."""
    return sorted(entries, key=lambda entry: (not entry.enabled, entry.name))


def entry_tooltip(entry: LibraryEntry) -> str:
    """Explain the enabled, applied and conflict state of ``entry``."""
    lines = [
        (
            "Enabled: keyd loads this config."
            if entry.enabled
            else "Disabled: keyd ignores .disabled files."
        ),
        _SYNC_TOOLTIPS[entry.state],
    ]
    if entry.conflicts:
        lines.append(
            f"Conflict: {_join(entry.conflicts)} also targets this device; "
            "keyd uses only one config per device."
        )
    return "\n".join(lines)


def row_color(
    tone: Tone, palette: QPalette, selected: bool, enabled: bool = True
) -> QColor:
    """Return the colour for row text or a pill of ``tone``.

    Selected rows use HighlightedText for everything so nothing is
    low-contrast on the accent colour.
    """
    group = QPalette.ColorGroup.Normal if enabled else QPalette.ColorGroup.Disabled
    if selected:
        return palette.color(group, QPalette.ColorRole.HighlightedText)
    if not enabled:
        return palette.color(
            group,
            (
                QPalette.ColorRole.PlaceholderText
                if tone is Tone.MUTED
                else QPalette.ColorRole.Text
            ),
        )
    if tone is Tone.NORMAL:
        return palette.color(group, QPalette.ColorRole.Text)
    return tone_color(tone, palette)


class ConfigItemDelegate(QStyledItemDelegate):
    """Paints a row as filename, device summary and outline status pills.

    Rows of enabled configs get a rounded outline.
    """

    MARGIN = 10
    PILL_SPACING = 6
    OUTLINE_INSET = 2
    OUTLINE_WIDTH = 2

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.device_names: dict[str, str] = {}

    @staticmethod
    def _fonts(base: QFont) -> tuple[QFont, QFont]:
        bold = QFont(base)
        bold.setBold(True)
        return bold, QFont(base)

    def sizeHint(
        self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex
    ) -> QSize:  # pylint: disable=invalid-name
        """Fit two text lines and the row margins."""
        bold, normal = self._fonts(option.font)
        height = (
            QFontMetrics(bold).height()
            + QFontMetrics(normal).height()
            + 2 * self.MARGIN
            + 2
        )
        return QSize(super().sizeHint(option, index).width(), height)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        """Paint the native item background, then text and pills."""
        entry = index.data(ENTRY_ROLE)
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""
        widget = opt.widget
        style = widget.style() if widget is not None else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, widget)
        if not isinstance(entry, LibraryEntry):
            return

        selected = bool(opt.state & QStyle.StateFlag.State_Selected)
        enabled = bool(opt.state & QStyle.StateFlag.State_Enabled)
        palette = opt.palette
        bold, normal = self._fonts(opt.font)
        metrics = QFontMetrics(normal)
        rect = opt.rect.adjusted(self.MARGIN, self.MARGIN, -self.MARGIN, -self.MARGIN)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if entry.enabled:
            inset = self.OUTLINE_INSET + self.OUTLINE_WIDTH / 2
            outline = QRectF(opt.rect).adjusted(inset, inset, -inset, -inset)
            painter.setPen(
                QPen(
                    row_color(Tone.POSITIVE, palette, selected, enabled),
                    self.OUTLINE_WIDTH,
                )
            )
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(outline, 6, 6)
        painter.setFont(normal)
        pad = metrics.horizontalAdvance(" ") * 2
        pill_height = metrics.height() + 4
        right = rect.right()
        for text, tone in reversed(entry_pills(entry)):
            width = metrics.horizontalAdvance(text) + 2 * pad
            pill = QRect(
                right - width + 1,
                rect.center().y() - pill_height // 2,
                width,
                pill_height,
            )
            colour = row_color(tone, palette, selected, enabled)
            painter.setPen(QPen(colour, 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            radius = pill_height / 2
            painter.drawRoundedRect(pill.adjusted(0, 0, -1, -1), radius, radius)
            painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, text)
            right = pill.left() - self.PILL_SPACING

        text_rect = QRect(
            rect.left(),
            rect.top(),
            max(0, right - rect.left() - self.MARGIN),
            rect.height(),
        )
        bold_height = QFontMetrics(bold).height()
        painter.setFont(bold)
        painter.setPen(row_color(Tone.NORMAL, palette, selected, enabled))
        name_rect = QRect(
            text_rect.left(), text_rect.top(), text_rect.width(), bold_height
        )
        painter.drawText(
            name_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            QFontMetrics(bold).elidedText(
                entry.name, Qt.TextElideMode.ElideRight, name_rect.width()
            ),
        )
        painter.setFont(normal)
        painter.setPen(row_color(Tone.MUTED, palette, selected, enabled))
        device_rect = QRect(
            text_rect.left(),
            name_rect.bottom() + 3,
            text_rect.width(),
            metrics.height(),
        )
        painter.drawText(
            device_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            metrics.elidedText(
                describe_devices(entry.device_ids, self.device_names),
                Qt.TextElideMode.ElideRight,
                device_rect.width(),
            ),
        )
        painter.restore()


class ConfigSelector(QWidget):  # pylint: disable=too-many-instance-attributes
    """Home screen for the library in ``CONFIGS_PATH``.

    The list is rebuilt by :meth:`load_configs`, which the main window calls
    whenever files in the library or in /etc/keyd change.
    """

    open_editor_requested = Signal(str, object)

    def __init__(self):
        super().__init__()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.addLayout(self._build_header())

        home = os.path.expanduser("~")
        library_path = (
            "~" + CONFIGS_PATH[len(home) :]
            if CONFIGS_PATH.startswith(home + os.sep)
            else CONFIGS_PATH
        )
        subtitle = QLabel(
            f"Your configurations in {library_path}. Files added or changed "
            "there appear automatically."
        )
        subtitle.setWordWrap(True)
        set_tone(subtitle, Tone.MUTED)
        layout.addWidget(subtitle)

        self.notice_label = QLabel()
        self.notice_label.setWordWrap(True)
        set_tone(self.notice_label, Tone.WARNING)
        self.notice_label.hide()
        layout.addWidget(self.notice_label)

        self.config_list = QListWidget()
        self.config_list.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.config_list.setUniformItemSizes(True)
        self._delegate = ConfigItemDelegate(self.config_list)
        self.config_list.setItemDelegate(self._delegate)
        self.config_list.itemActivated.connect(self._open_item)
        self.config_list.itemSelectionChanged.connect(self._update_actions)
        self.config_list.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
        layout.addWidget(self.config_list, stretch=1)

        self.empty_label = QLabel(
            "No configurations yet.\nCreate a new config, or use Refresh "
            "from /etc/keyd to import the ones keyd already uses."
        )
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        set_tone(self.empty_label, Tone.MUTED)
        self.empty_label.hide()
        layout.addWidget(self.empty_label, stretch=1)

        layout.addLayout(self._build_actions())
        self.load_configs()

    def _build_actions(self) -> QHBoxLayout:
        self.open_action = self._action("Open", None, self.open_selected)
        self.duplicate_action = self._action(
            "Duplicate…", "Ctrl+D", self.duplicate_selected
        )
        self.rename_action = self._action("Rename…", "F2", self.rename_selected)
        self.toggle_action = self._action("Enable", "Ctrl+E", self.toggle_selected)
        self.delete_action = self._action(
            "Delete…",
            QKeySequence(QKeySequence.StandardKey.Delete),
            self.delete_selected,
        )
        actions = [
            self.open_action,
            self.duplicate_action,
            self.rename_action,
            self.toggle_action,
            self.delete_action,
        ]
        self.config_list.addActions(actions)

        actions_layout = QHBoxLayout()
        for action in actions:
            button = QToolButton()
            button.setDefaultAction(action)
            actions_layout.addWidget(button)
        actions_layout.addStretch()
        self.status_label = QLabel()
        set_tone(self.status_label, Tone.MUTED)
        actions_layout.addWidget(self.status_label)
        return actions_layout

    def _action(self, text: str, shortcut, slot) -> QAction:
        action = QAction(text, self)
        if shortcut is not None:
            action.setShortcut(QKeySequence(shortcut))
            action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        action.triggered.connect(slot)
        self.addAction(action)
        return action

    def _build_header(self) -> QHBoxLayout:
        header_layout = QHBoxLayout()
        title = QLabel("Configurations")
        title_font = QFont(title.font())
        title_font.setBold(True)
        title_font.setPointSizeF(title_font.pointSizeF() * 1.5)
        title.setFont(title_font)
        header_layout.addWidget(title)
        header_layout.addStretch()

        open_folder_btn = QPushButton("Open folder")
        open_folder_btn.setToolTip(f"Show {CONFIGS_PATH} in the file manager")
        open_folder_btn.clicked.connect(self._open_library_folder)
        header_layout.addWidget(open_folder_btn)

        refresh_btn = QPushButton("Refresh from /etc/keyd")
        refresh_btn.setToolTip(
            f"Copy the configurations keyd uses from {KEYD_CONFIG_PATH} into this list"
        )
        refresh_btn.clicked.connect(self.refresh_from_system)
        header_layout.addWidget(refresh_btn)

        self.new_config_btn = QPushButton("New configuration…")
        self.new_config_btn.clicked.connect(self.create_new_config)
        header_layout.addWidget(self.new_config_btn)
        return header_layout

    # List -----------------------------------------------------------------

    def load_configs(self) -> None:
        """Rebuild the list from the library, keeping the selected config."""
        entry = self.selected_entry()
        self._reload(entry.name if entry is not None else None)

    def _reload(self, select: str | None) -> None:
        self._delegate.device_names = connected_device_names()
        entries = display_order(library.library_entries())

        notices = []
        missing = library.system_only_configs()
        if missing:
            notices.append(
                f"{_plural(len(missing), 'configuration')} in {KEYD_CONFIG_PATH} "
                f"{'is' if len(missing) == 1 else 'are'} not listed here: "
                f"{', '.join(missing)}. Use Refresh from /etc/keyd to add "
                f"{'it' if len(missing) == 1 else 'them'}."
            )
        seen: set[str] = set()
        for entry in entries:
            if entry.conflicts and entry.name not in seen:
                group = [entry.name, *entry.conflicts]
                seen.update(group)
                notices.append(
                    f"{_join(group)} are {'both ' if len(group) == 2 else ''}enabled "
                    "for the same device; keyd uses only one config per device. "
                    f"Disable {'one' if len(group) == 2 else 'all but one'} of them."
                )
        self.notice_label.setText("\n".join(notices))
        self.notice_label.setVisible(bool(notices))

        self.config_list.blockSignals(True)
        self.config_list.clear()
        selected_row = 0
        for row, entry in enumerate(entries):
            item = QListWidgetItem(entry.name)
            item.setData(ENTRY_ROLE, entry)
            item.setToolTip(entry_tooltip(entry))
            self.config_list.addItem(item)
            if entry.name == select:
                selected_row = row
        if entries:
            self.config_list.setCurrentRow(selected_row)
        self.config_list.blockSignals(False)

        self.config_list.setVisible(bool(entries))
        self.empty_label.setVisible(not entries)
        self._update_actions()

    def selected_entry(self) -> LibraryEntry | None:
        """Return the entry of the selected row, if any."""
        item = self.config_list.currentItem()
        if item is None or not item.isSelected():
            return None
        return item.data(ENTRY_ROLE)

    def _update_actions(self, *_args) -> None:
        entry = self.selected_entry()
        for action in (
            self.open_action,
            self.duplicate_action,
            self.rename_action,
            self.toggle_action,
            self.delete_action,
        ):
            action.setEnabled(entry is not None)
        self.toggle_action.setText(
            "Disable" if entry is not None and entry.enabled else "Enable"
        )

    def _show_status(self, message: str) -> None:
        self.status_label.setText(message)

    def _library_error(self, title: str, error: Exception) -> None:
        QMessageBox.warning(self, title, str(error))
        self.load_configs()

    # Actions --------------------------------------------------------------

    def _open_item(self, item: QListWidgetItem) -> None:
        self.open_editor_requested.emit(item.text(), None)

    def open_selected(self) -> None:
        """Open the selected configuration in the editor."""
        entry = self.selected_entry()
        if entry is not None:
            self.open_editor_requested.emit(entry.name, None)

    def _open_library_folder(self) -> None:
        os.makedirs(CONFIGS_PATH, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(CONFIGS_PATH))

    def create_new_config(self) -> None:
        """Open the existing dialog for creating a configuration."""
        dialog = NewConfigDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.open_editor_requested.emit(dialog.config_name, dialog.device_id)

    def duplicate_selected(self) -> None:
        """Copy the selected configuration under a name chosen by the user."""
        entry = self.selected_entry()
        if entry is None:
            return
        dialog = ConfigNameDialog(
            "Duplicate Configuration",
            f"Copy {entry.name} as:",
            library.copy_name_for(entry.name),
            ".disabled",
            self,
            hint="keyd ignores .disabled files, so the copy cannot conflict with "
            "the original until you enable it.",
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        new_name = dialog.config_name
        try:
            library.duplicate_config(entry.name, new_name)
        except _LibraryError as error:
            self._library_error("Duplicate failed", error)
            return
        self._reload(new_name)
        self._show_status(f"Created {new_name} from {entry.name}.")

    def rename_selected(self) -> None:
        """Rename the selected configuration and its installed copy."""
        entry = self.selected_entry()
        if entry is None:
            return
        stem, suffix = entry.name.rsplit(".", 1)
        dialog = ConfigNameDialog(
            "Rename Configuration",
            f"Rename {entry.name} to:",
            stem,
            f".{suffix}",
            self,
            hint=f"The installed copy in {KEYD_CONFIG_PATH} is renamed too, "
            "which may ask for authentication.",
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        new_name = dialog.config_name
        try:
            library.rename_config(entry.name, new_name)
        except _LibraryError as error:
            self._library_error("Rename failed", error)
            return
        self._reload(new_name)
        self._show_status(f"Renamed {entry.name} to {new_name}.")

    def toggle_selected(self) -> None:
        """Enable a disabled configuration or disable an enabled one."""
        entry = self.selected_entry()
        if entry is None:
            return
        enable = not entry.enabled
        if enable and not confirm_enable(self, entry.name):
            return
        try:
            new_name = library.set_enabled(entry.name, enable)
        except _LibraryError as error:
            self._library_error("Enable failed" if enable else "Disable failed", error)
            return
        self._reload(new_name)
        self._show_status(f"{'Enabled' if enable else 'Disabled'} {new_name}.")

    def delete_selected(self) -> None:
        """Delete the selected configuration after confirmation."""
        entry = self.selected_entry()
        if entry is None:
            return
        text = f"Delete {entry.name}? It is removed from your library."
        if entry.state is not SyncState.NOT_APPLIED:
            text += (
                f"\n\nkeyd stops using it, and its copy in {KEYD_CONFIG_PATH} "
                "is removed (may ask for authentication)."
            )
        if (
            QMessageBox.question(
                self,
                "Delete configuration?",
                text,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        row = self.config_list.currentRow()
        try:
            library.delete_config(entry.name)
        except _LibraryError as error:
            self._library_error("Delete failed", error)
            return
        neighbour = self.config_list.item(row + 1) or self.config_list.item(row - 1)
        self._reload(neighbour.text() if neighbour is not None else None)
        self._show_status(f"Deleted {entry.name}.")

    def refresh_from_system(self) -> None:
        """Copy configs from /etc/keyd, asking before replacing local versions."""
        names = library.system_only_configs()
        diverged = library.diverged_configs()
        if diverged and self._confirm_replace(diverged):
            names += diverged
        try:
            library.import_from_system(names)
        except OSError as error:
            QMessageBox.warning(
                self,
                "Refresh failed",
                f"Could not copy from {KEYD_CONFIG_PATH}:\n{error}",
            )
            self.load_configs()
            return
        self.load_configs()
        if names:
            copied = _plural(len(names), "configuration")
            self._show_status(f"Copied {copied} from {KEYD_CONFIG_PATH}.")
        else:
            self._show_status(f"Nothing new in {KEYD_CONFIG_PATH}.")

    def _confirm_replace(self, names: list[str]) -> bool:
        answer = QMessageBox.question(
            self,
            "Replace local versions?",
            f"These configurations differ from the copies in {KEYD_CONFIG_PATH}:"
            "\n\n"
            + "\n".join(f"• {name}" for name in names)
            + f"\n\nReplace them with the {KEYD_CONFIG_PATH} versions? Changes "
            "you have not applied will be lost.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes
