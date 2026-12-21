"""Layer rail and layer-heading editing for :mod:`ui.config_editor`."""

from collections.abc import Iterable

from keyd.layers import LAYOUT_SUFFIX, MODIFIER_LABELS, LayerName
from PySide6.QtCore import (
    QModelIndex,
    QPersistentModelIndex,
    QPoint,
    QRegularExpression,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QActionGroup,
    QKeyEvent,
    QPainter,
    QPalette,
    QRegularExpressionValidator,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)
from ui.theme import Tone, heading, set_tone

# This feature mixin is composed into ConfigEditor and shares its editor shell.
# pylint: disable=no-member,too-many-instance-attributes,too-few-public-methods

# Heading suffixes offered to the user, with the text shown for each.
SUFFIX_CHOICES = (
    ("", "None"),
    *((code, label) for code, label in MODIFIER_LABELS.items()),
    (LAYOUT_SUFFIX, "Keyboard layout"),
)


def _suffix_meaning(name: LayerName) -> str:
    if name.suffix == LAYOUT_SUFFIX:
        return "A keyboard layout selected with setlayout()."
    if name.label:
        return f"Keys not bound in this layer are sent with {name.label} held."
    return "Keys not bound in this layer pass through unchanged."


class LayerNameDialog(QDialog):
    """Collect a layer name and its optional modifier or layout type."""

    def __init__(
        self,
        parent: QWidget | None = None,
        current_name: str = "",
        taken_names: Iterable[str] = (),
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Rename Layer" if current_name else "New Layer")
        self._taken_names = frozenset(taken_names)
        current = LayerName.parse(current_name) or LayerName("")

        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.name_edit = QLineEdit(current.base)
        self.name_edit.setPlaceholderText("nav")
        self.name_edit.setValidator(
            QRegularExpressionValidator(QRegularExpression(r"[A-Za-z0-9_-]*"))
        )
        form.addRow("Name:", self.name_edit)

        self.suffix_combo = QComboBox()
        for suffix, label in SUFFIX_CHOICES:
            self.suffix_combo.addItem(label, suffix)
        self.suffix_combo.setCurrentIndex(self.suffix_combo.findData(current.suffix))
        form.addRow("Modifier:", self.suffix_combo)
        layout.addLayout(form)

        self.meaning_label = QLabel()
        self.meaning_label.setWordWrap(True)
        set_tone(self.meaning_label, Tone.MUTED)
        layout.addWidget(self.meaning_label)
        self.error_label = QLabel()
        set_tone(self.error_label, Tone.NEGATIVE)
        layout.addWidget(self.error_label)

        self.dialog_buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.dialog_buttons.accepted.connect(self.accept)
        self.dialog_buttons.rejected.connect(self.reject)
        layout.addWidget(self.dialog_buttons)

        self.name_edit.textChanged.connect(self._update_state)
        self.suffix_combo.currentIndexChanged.connect(self._update_state)
        self._update_state()
        self.name_edit.selectAll()
        self.name_edit.setFocus()

    def layer_name(self) -> str:
        """Return the heading represented by the form."""
        return str(self._layer_name())

    def _layer_name(self) -> LayerName:
        return LayerName(self.name_edit.text().strip(), self.suffix_combo.currentData())

    def _update_state(self) -> None:
        """Explain the modifier and whether the heading can be used."""
        name = self._layer_name()
        self.meaning_label.setText(
            f"[{name}] — {_suffix_meaning(name)}"
            if name.base
            else _suffix_meaning(name)
        )
        taken = name.base in self._taken_names
        self.error_label.setText(
            f"A layer named '{name.base}' already exists." if taken else ""
        )
        self.dialog_buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(
            name.is_valid and not taken
        )

    @classmethod
    def get_name(
        cls,
        parent: QWidget | None = None,
        current_name: str = "",
        taken_names: Iterable[str] = (),
    ) -> tuple[str, bool]:
        """Show the dialog and return its composed name and acceptance state."""
        dialog = cls(parent, current_name, taken_names)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        return dialog.layer_name(), accepted


class LayerItemDelegate(QStyledItemDelegate):
    """Draw a layer as its referenced name with its modifier in muted text."""

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        """Paint the native row, the elided base name and the modifier."""
        name = LayerName.parse(str(index.data()))
        if name is None or not name.label:
            super().paint(painter, option, index)
            return

        item = QStyleOptionViewItem(option)
        self.initStyleOption(item, index)
        item.text = ""
        widget = item.widget
        style = widget.style() if widget is not None else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, item, painter, widget)

        group = (
            QPalette.ColorGroup.Normal
            if item.state & QStyle.StateFlag.State_Enabled
            else QPalette.ColorGroup.Disabled
        )
        selected = bool(item.state & QStyle.StateFlag.State_Selected)
        text_role = (
            QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text
        )
        hint_role = (
            QPalette.ColorRole.HighlightedText
            if selected
            else QPalette.ColorRole.PlaceholderText
        )
        # Same inset as the text QStyledItemDelegate draws for plain rows.
        margin = (
            style.pixelMetric(QStyle.PixelMetric.PM_FocusFrameHMargin, None, widget)
            + 1
        )
        text_rect = style.subElementRect(
            QStyle.SubElement.SE_ItemViewItemText, item, widget
        ).adjusted(margin, 0, -margin, 0)
        metrics = item.fontMetrics
        hint_width = metrics.horizontalAdvance(name.label)
        align = Qt.AlignmentFlag.AlignVCenter

        painter.save()
        painter.setPen(item.palette.color(group, hint_role))
        painter.drawText(text_rect, align | Qt.AlignmentFlag.AlignRight, name.label)
        painter.setPen(item.palette.color(group, text_role))
        base_rect = text_rect.adjusted(
            0, 0, -(hint_width + metrics.averageCharWidth()), 0
        )
        painter.drawText(
            base_rect,
            align | Qt.AlignmentFlag.AlignLeft,
            metrics.elidedText(
                name.base, Qt.TextElideMode.ElideRight, base_rect.width()
            ),
        )
        painter.restore()


class LayerListWidget(QListWidget):  # pylint: disable=too-few-public-methods
    """Layer rail that exposes the conventional F2 rename gesture."""

    rename_requested = Signal()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # pylint: disable=invalid-name
        """Turn F2 into a rename request and delegate every other key."""
        if event.key() == Qt.Key.Key_F2:
            self.rename_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)


def _layer_tooltip(layer: str) -> str:
    name = LayerName.parse(layer)
    if name is None:
        return f"[{layer}]\nEdit this heading in the generated config."
    if layer == "main":
        return "[main]\nThe base layer."
    return f"[{layer}]\n{_suffix_meaning(name)}\nDouble-click or F2 to rename."


class ConfigLayersMixin:
    """Build the layer rail and switch the layer shown on the keyboard."""

    def _build_layer_panel(self) -> None:
        """Build the resizable left navigation rail."""
        self.layer_panel = QFrame()
        self.layer_panel.setFrameShape(QFrame.Shape.StyledPanel)
        self.layer_panel.setMinimumWidth(0)
        self.layer_panel.setMaximumWidth(16777215)
        layout = QVBoxLayout(self.layer_panel)
        layout.addWidget(heading("LAYERS"))

        self.layer_list = LayerListWidget()
        self.layer_list.setItemDelegate(LayerItemDelegate(self.layer_list))
        self.layer_list.currentTextChanged.connect(self._on_layer_changed)
        self.layer_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.layer_list.customContextMenuRequested.connect(
            self._show_layer_context_menu
        )
        self.layer_list.rename_requested.connect(self._rename_current_layer)
        self.layer_list.itemDoubleClicked.connect(self._rename_current_layer)
        layout.addWidget(self.layer_list, stretch=1)

        layer_buttons = QHBoxLayout()
        self.new_layer_btn = QPushButton("+ Layer")
        self.new_layer_btn.clicked.connect(self._create_new_layer)
        layer_buttons.addWidget(self.new_layer_btn)

        self.delete_layer_btn = QPushButton("Delete")
        self.delete_layer_btn.clicked.connect(self._delete_current_layer)
        self.delete_layer_btn.setEnabled(False)
        layer_buttons.addWidget(self.delete_layer_btn)
        layout.addLayout(layer_buttons)

        self._build_layout_navigation(layout)
        self._splitter.insertWidget(0, self.layer_panel)
        self._splitter.setChildrenCollapsible(True)

    def _refresh_layer_widgets(self, current_layer: str) -> None:
        """Synchronize the layer rail from the model.

        A layer whose suffix changed (undo, source edit) stays active.
        """
        if current_layer not in self.config.layers:
            current_layer = (
                self.config.layer_with_base(current_layer.split(":", 1)[0]) or "main"
            )

        self.layer_list.blockSignals(True)
        self.layer_list.clear()
        for layer in self.config.layer_order:
            item = QListWidgetItem(layer)
            item.setToolTip(_layer_tooltip(layer))
            self.layer_list.addItem(item)
            if layer == current_layer:
                self.layer_list.setCurrentItem(item)
        self.layer_list.blockSignals(False)
        self._current_layer = current_layer
        self.delete_layer_btn.setEnabled(current_layer != "main")

    def _layer_bases(self, excluding: str | None = None) -> set[str]:
        """Return the names actions use for every layer except ``excluding``."""
        return {
            layer.split(":", 1)[0]
            for layer in self.config.layer_order
            if layer != excluding
        }

    def _create_new_layer(self) -> None:
        """Create a navigable layer without changing the selected binding."""
        name, accepted = LayerNameDialog.get_name(self, taken_names=self._layer_bases())
        if not accepted:
            return

        self.config.add_layer(name)
        self._current_layer = name
        self.on_config_structure_changed()
        self._on_layer_changed(name)

    def _show_layer_context_menu(self, position: QPoint) -> None:
        """Offer rename, modifier and delete commands for the clicked layer."""
        item = self.layer_list.itemAt(position)
        if item is None:
            return
        self.layer_list.setCurrentItem(item)
        layer = item.text()
        name = LayerName.parse(layer)
        editable = layer != "main" and name is not None

        menu = QMenu(self.layer_list)
        rename_action = menu.addAction("Rename…")
        rename_action.setEnabled(editable)
        rename_action.triggered.connect(self._rename_current_layer)

        modifier_menu = menu.addMenu("Modifier")
        modifier_menu.setEnabled(editable)
        choices = QActionGroup(modifier_menu)
        for suffix, label in SUFFIX_CHOICES:
            action = modifier_menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(name is not None and name.suffix == suffix)
            choices.addAction(action)
            action.triggered.connect(
                lambda _checked=False, value=suffix: self._set_layer_suffix(
                    layer, value
                )
            )

        menu.addSeparator()
        delete_action = menu.addAction("Delete")
        delete_action.setEnabled(layer != "main")
        delete_action.triggered.connect(self._delete_current_layer)
        menu.exec(self.layer_list.viewport().mapToGlobal(position))

    def _rename_current_layer(self) -> None:
        """Rename the selected layer and every action that refers to it."""
        item = self.layer_list.currentItem()
        if (
            item is None
            or item.text() == "main"
            or LayerName.parse(item.text()) is None
        ):
            return

        old_name = item.text()
        new_name, accepted = LayerNameDialog.get_name(
            self, old_name, self._layer_bases(excluding=old_name)
        )
        if accepted:
            self._rename_layer(old_name, new_name)

    def _set_layer_suffix(self, layer: str, suffix: str) -> None:
        """Change only a layer's modifier; actions keep referring to it."""
        name = LayerName.parse(layer)
        if name is not None:
            self._rename_layer(layer, str(LayerName(name.base, suffix)))

    def _rename_layer(self, old_name: str, new_name: str) -> None:
        """Rename a layer in model and source, then keep it selected."""
        if new_name == old_name:
            return
        try:
            self.config.rename_layer(old_name, new_name)
        except ValueError as error:
            QMessageBox.warning(self, "Cannot rename layer", str(error))
            return

        self._current_layer = new_name
        self.on_config_structure_changed()
        self._on_layer_changed(new_name)

    def _on_layer_changed(self, layer: str) -> None:
        """Update the keyboard and inspectors for the active layer."""
        if not layer:
            return
        self._current_layer = layer
        matching_items = self.layer_list.findItems(layer, Qt.MatchFlag.MatchExactly)
        if matching_items and self.layer_list.currentItem() != matching_items[0]:
            self.layer_list.blockSignals(True)
            self.layer_list.setCurrentItem(matching_items[0])
            self.layer_list.blockSignals(False)
        self._refresh_scene_values()

        self.set_value_action.on_layer_changed(layer)
        self.keyd_action.on_layer_changed(layer)
        self.delete_layer_btn.setEnabled(layer != "main")
        self._on_selection_changed()
        self._focus_source_location(layer)

    def _delete_current_layer(self) -> None:
        """Delete the current non-main layer after confirmation."""
        if self._current_layer == "main":
            return
        confirm = QMessageBox.question(
            self,
            "Delete Layer",
            f"Are you sure you want to delete the layer '{self._current_layer}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return

        self.config.delete_layer(self._current_layer)
        self._refresh_layer_widgets("main")
        self._on_layer_changed("main")
        self.on_config_structure_changed()

    def on_config_structure_changed(self) -> None:
        """Refresh navigation, source and completions after structural edits."""
        self._refresh_layer_widgets(self._current_layer)
        self._sync_source_editor()
        self.source_editor.set_completion_layers(self.config.layer_order)
