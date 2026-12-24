"""Main application window for KeydMapper."""

from constants import CONFIGS_PATH, KEYD_CONFIG_PATH
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QMainWindow, QMessageBox, QStackedWidget
from ui.combined_editor import CombinedEditor
from ui.config_selector import ConfigSelector
from ui.config_watcher import ConfigFolderWatcher
from ui.theme import refresh_tones


class MainWindow(QMainWindow):
    """
    The root window of the application.
    Manages switching between the configuration selector and the combined editor.
    """

    def __init__(self):
        super().__init__()
        self.setWindowTitle("KeydMapper")

        self._stacked = QStackedWidget()
        self.setCentralWidget(self._stacked)
        self.resize(1280, 800)

        self._application_actions: dict[str, QAction] = {}
        self._add_application_action(
            "new_config",
            "New Configuration",
            ["Ctrl+N"],
            self._create_new_config,
        )
        self._quit_action = self._add_application_action(
            "quit",
            "Quit",
            ["Ctrl+Q"],
            self.close,
        )
        self._add_application_action(
            "shortcuts",
            "Keyboard Shortcuts",
            ["F1", "Ctrl+?"],
            self._show_keyboard_shortcuts,
        )

        self._selector_page = ConfigSelector()
        self._selector_page.open_editor_requested.connect(self.show_combined_editor)
        self._stacked.addWidget(self._selector_page)

        self._config_watcher = ConfigFolderWatcher(
            (CONFIGS_PATH, KEYD_CONFIG_PATH), self
        )
        self._config_watcher.changed.connect(self._on_config_files_changed)

    def _add_application_action(
        self,
        name: str,
        text: str,
        shortcuts: list[str],
        callback,
    ) -> QAction:
        """Register one application-wide keyboard command."""
        action = QAction(text, self)
        action.setShortcuts([QKeySequence(shortcut) for shortcut in shortcuts])
        action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        action.triggered.connect(callback)
        self.addAction(action)
        self._application_actions[name] = action
        return action

    def _create_new_config(self) -> None:
        """Open the new-configuration dialog from any application page."""
        self._selector_page.create_new_config()

    def _on_config_files_changed(self) -> None:
        """Follow edits made outside KeydMapper on the visible page."""
        page = self._stacked.currentWidget()
        if isinstance(page, CombinedEditor):
            page.config_editor.check_disk_changes()
        else:
            self._selector_page.load_configs()

    def _show_keyboard_shortcuts(self) -> None:
        """Show the keyboard commands available in each application context."""
        QMessageBox.information(
            self,
            "Keyboard Shortcuts",
            "Application\n"
            "Ctrl+N        New configuration\n"
            "Ctrl+Q        Quit\n"
            "F1 / Ctrl+?   Show this help\n\n"
            "Configuration list\n"
            "Enter         Open selected configuration\n"
            "Ctrl+D        Duplicate\n"
            "F2            Rename\n"
            "Ctrl+E        Enable / disable\n"
            "Delete        Delete\n\n"
            "Configuration editor\n"
            "Ctrl+S        Save to your library\n"
            "Ctrl+Enter    Apply (install in /etc/keyd)\n"
            "Ctrl+Shift+F  Format generated config\n"
            "Ctrl+Z        Undo\n"
            "Ctrl+Shift+Z  Redo\n"
            "Esc           Back / leave physical-layout mode\n"
            "F2            Rename selected layer and its modifier\n"
            "Ctrl+Space    Show source suggestions\n"
            "Alt+Up/Down   Move source lines\n"
            "Ctrl+0        Fit the layout to the canvas\n\n"
            "Physical-layout canvas\n"
            "Insert        Add key\n"
            "Delete        Delete selected keys\n"
            "Ctrl+A        Select all keys\n"
            "Ctrl+C / V    Copy / paste keys",
        )

    def show_config_selector(self):
        """Switches the view back to the configuration selection screen."""
        self._selector_page.load_configs()
        self._stacked.setCurrentIndex(0)
        while self._stacked.count() > 1:
            w = self._stacked.widget(self._stacked.count() - 1)
            if w is not None:
                if isinstance(w, CombinedEditor):
                    w.shutdown()
                self._stacked.removeWidget(w)
                w.deleteLater()

    def show_combined_editor(self, config_name: str, device_id: str | None = None):
        """Initializes and shows the combined editor for a specific configuration."""
        if not config_name:
            return
        current = self._stacked.currentWidget()
        if isinstance(current, CombinedEditor):
            # Ctrl+N from an editor replaces it, so ask about its changes.
            if not current.config_editor.confirm_close():
                return
            self.show_config_selector()

        page = CombinedEditor(
            config_name=config_name,
            device_id=device_id,
        )
        page.closed.connect(self.show_config_selector)
        self._stacked.addWidget(page)
        self._stacked.setCurrentWidget(page)

    # pylint: disable=invalid-name
    def changeEvent(self, event) -> None:
        """Re-tint status text when the system theme changes."""
        # The window inherits the application palette, so a theme switch
        # reaches it as PaletteChange.
        if event.type() == QEvent.Type.PaletteChange:
            refresh_tones(self)
        super().changeEvent(event)

    def closeEvent(self, event) -> None:
        """Ask about unsaved changes, then shut down editors safely."""
        editors = [
            page
            for page in map(self._stacked.widget, range(self._stacked.count()))
            if isinstance(page, CombinedEditor)
        ]
        if not all(page.config_editor.confirm_close() for page in editors):
            event.ignore()
            return
        for page in editors:
            page.shutdown()
        super().closeEvent(event)
