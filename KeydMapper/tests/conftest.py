"""Global pytest fixtures for KeydMapper tests."""

import sys

import pytest
from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="session", autouse=True)
def qapp():
    """Provides a global QApplication instance for UI tests."""
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    yield app


@pytest.fixture(autouse=True)
def config_dirs(tmp_path_factory, monkeypatch):
    """Point the config library and /etc/keyd at empty temporary folders.

    Autouse: no test may read or write the user's real configurations. The
    folders live outside ``tmp_path``, which stays empty for the test.
    """
    root = tmp_path_factory.mktemp("configs")
    library = root / "library"
    system = root / "etc-keyd"
    library.mkdir()
    system.mkdir()
    for module in (
        "keyd.library",
        "keyd.config",
        "keyd.layout",
        "ui.config_selector",
        "ui.main_window",
    ):
        monkeypatch.setattr(f"{module}.CONFIGS_PATH", str(library))
    for module in ("keyd.library", "ui.config_selector", "ui.main_window"):
        monkeypatch.setattr(f"{module}.KEYD_CONFIG_PATH", str(system))
    return library, system
