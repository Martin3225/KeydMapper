"""Binding inspector for :mod:`ui.config_editor`."""

from typing import cast

from keyd.actions import ACTION_SPECS, ActionCategory
from PySide6.QtCore import Qt
from PySide6.QtGui import QStandardItemModel
from PySide6.QtWidgets import (
    QComboBox,
    QLabel,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from ui.actions.base import ConfigActionWidget
from ui.actions.keyd_action import KeydActionEditor
from ui.actions.set_value import SetValueAction
from ui.key_item import KeyItem
from ui.theme import heading

# This feature mixin is composed into ConfigEditor and shares its editor shell.
# pylint: disable=no-member,too-many-instance-attributes

LITERAL_BINDING = "literal"


class ConfigBindingsMixin:
    """Build the binding inspector and coordinate visual key bindings."""

    def _build_inspector_shell(self) -> None:
        """Create the right stack shared by Binding and Physical layout modes."""
        self.side_panel.setMinimumWidth(0)
        self.side_panel.setMaximumWidth(16777215)
        self.inspector_stack = QStackedWidget()
        self.panel_layout.addWidget(self.inspector_stack)

        self.inspector_splitter = QSplitter(Qt.Orientation.Vertical)
        self.inspector_splitter.setChildrenCollapsible(True)
        self.inspector_stack.addWidget(self.inspector_splitter)

    def _build_binding_panel(self) -> None:
        """Build controls for the currently selected visual key binding."""
        self.actions_page = QWidget()
        layout = QVBoxLayout(self.actions_page)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addWidget(heading("BINDING"))
        self.selection_hint = QLabel("Select a key on the keyboard")
        self.selection_hint.setWordWrap(True)
        layout.addWidget(self.selection_hint)
        layout.addWidget(QLabel("Action:"))

        self._action_selector = QComboBox()
        self._populate_action_selector()
        layout.addWidget(self._action_selector)

        self._action_stack = QStackedWidget()
        self.set_value_action = SetValueAction(self)
        self.keyd_action = KeydActionEditor(self)
        self._action_stack.addWidget(self.set_value_action)
        self._action_stack.addWidget(self.keyd_action)
        self._action_selector.currentIndexChanged.connect(
            self._on_action_selected
        )
        layout.addWidget(self._action_stack)
        layout.addStretch()
        self.inspector_splitter.addWidget(self.actions_page)

    def _populate_action_selector(self) -> None:
        """Add literal input first, followed by labelled action groups."""
        self._action_selector.addItem("Key / shortcut", LITERAL_BINDING)
        model = cast(QStandardItemModel, self._action_selector.model())

        for category in ActionCategory:
            self._action_selector.insertSeparator(
                self._action_selector.count()
            )
            header_index = self._action_selector.count()
            self._action_selector.addItem(category.value)
            header = model.item(header_index)
            header.setEnabled(False)
            font = header.font()
            font.setBold(True)
            header.setFont(font)

            for spec in ACTION_SPECS:
                if spec.category is category:
                    self._action_selector.addItem(
                        spec.label,
                        spec.keyd_function,
                    )

    def attach_view(self) -> None:
        """Place the shared keyboard view between navigation and inspector."""
        if self._splitter.indexOf(self._view) != -1:
            return
        self._splitter.insertWidget(1, self._view)
        self._splitter.setStretchFactor(0, 0)
        self._splitter.setStretchFactor(1, 5)
        self._splitter.setStretchFactor(2, 3)
        self._splitter.setSizes([180, 760, 430])

    def _on_action_selected(self, index: int) -> None:
        """Open the literal editor or selected structured action form."""
        action_name = self._action_selector.itemData(index)
        if not action_name:
            return
        if action_name == LITERAL_BINDING:
            self._action_stack.setCurrentIndex(0)
            self._active_action.on_selection_changed(
                self.get_selected_key_item()
            )
        else:
            self._action_stack.setCurrentIndex(1)
            self.keyd_action.select_action(str(action_name))

    def _refresh_scene_values(self) -> None:
        """Refresh displayed key values from the active layer."""
        layer = self.config.layers.get(self._current_layer, {})
        for item in self._scene.items():
            if isinstance(item, KeyItem):
                item.key_value = layer.get(item.key_name, "")
                item.update()

    def set_key_mapping(self, key: KeyItem, val: str) -> None:
        """Update a key in both the visual scene and configuration model."""
        key.key_value = val
        key.update()
        self.config.set_mapping(self._current_layer, key.key_name, val)
        self._sync_source_editor(focus_key=key.key_name)

    @property
    def _active_action(self) -> ConfigActionWidget:
        """Return the visible binding action widget."""
        return cast(ConfigActionWidget, self._action_stack.currentWidget())
