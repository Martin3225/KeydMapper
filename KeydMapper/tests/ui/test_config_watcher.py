"""Tests for debounced config-folder change notifications."""

import os
import time

from PySide6.QtTest import QTest
from ui.config_watcher import ConfigFolderWatcher


def _wait_for_changes(counter: list[int], expected: int) -> bool:
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline and counter[0] < expected:
        QTest.qWait(20)
    return counter[0] >= expected


def test_watcher_follows_atomic_replace_then_in_place_edit(tmp_path) -> None:
    """Editors that save via rename must not stop later notifications."""
    config = tmp_path / "kb.conf"
    config.write_text("one")
    watcher = ConfigFolderWatcher([str(tmp_path)])
    changes = [0]
    watcher.changed.connect(lambda: changes.__setitem__(0, changes[0] + 1))

    staged = tmp_path / ".kb.conf.tmp"
    staged.write_text("two")
    os.replace(staged, config)
    assert _wait_for_changes(changes, 1)

    with open(config, "w", encoding="utf-8") as file:
        file.write("three")
    assert _wait_for_changes(changes, 2)


def test_watcher_ignores_missing_folders(tmp_path) -> None:
    """A folder that does not exist (e.g. no keyd installed) is skipped."""
    watcher = ConfigFolderWatcher([str(tmp_path / "missing"), str(tmp_path)])
    changes = [0]
    watcher.changed.connect(lambda: changes.__setitem__(0, changes[0] + 1))

    (tmp_path / "new.conf").write_text("[ids]\n")

    assert _wait_for_changes(changes, 1)
