"""Confirmation shown before enabling a config that competes for a device."""

from keyd import library
from PySide6.QtWidgets import QMessageBox, QWidget


def confirm_enable(parent: QWidget, name: str) -> bool:
    """Return whether ``name`` may be enabled, asking when it would conflict."""
    conflicts = library.conflicting_configs(name)
    if not conflicts:
        return True
    others = ", ".join(conflicts)
    verb = "is" if len(conflicts) == 1 else "are"
    answer = QMessageBox.question(
        parent,
        "Device already configured",
        f"{others} {verb} already enabled for the same device. keyd uses only "
        f"one configuration per device.\n\nEnable {name} anyway?",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    return answer == QMessageBox.StandardButton.Yes
