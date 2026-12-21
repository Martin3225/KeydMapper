"""Debounced notifications about keyd config files changing on disk."""

import os
from collections.abc import Iterable

from keyd.library import config_names
from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer, Signal


class ConfigFolderWatcher(QObject):
    """Emit ``changed`` after configs in the folders are added, removed or edited.

    Folder notifications cover created, deleted and atomically replaced files;
    per-file notifications cover in-place edits. Qt stops watching a replaced
    file, so every settled change re-registers the current files.
    """

    changed = Signal()

    def __init__(
        self, directories: Iterable[str], parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self._directories = tuple(directories)
        self._watcher = QFileSystemWatcher(self)
        self._watcher.directoryChanged.connect(self._schedule)
        self._watcher.fileChanged.connect(self._schedule)
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(150)
        self._debounce.timeout.connect(self._emit_changed)
        self._watch_current_paths()

    def _watch_current_paths(self) -> None:
        wanted = {path for path in self._directories if os.path.isdir(path)}
        wanted.update(
            os.path.join(directory, name)
            for directory in self._directories
            for name in config_names(directory)
        )
        watched = set(self._watcher.files()) | set(self._watcher.directories())
        if wanted - watched:
            self._watcher.addPaths(sorted(wanted - watched))

    def _schedule(self, _path: str) -> None:
        """Coalesce the burst of events a single save produces."""
        self._debounce.start()

    def _emit_changed(self) -> None:
        self._watch_current_paths()
        self.changed.emit()
