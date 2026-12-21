"""Dialog asking for a library configuration filename (duplicate, rename)."""

from keyd import library
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)
from ui.theme import Tone, set_tone


class ConfigNameDialog(QDialog):
    """Ask for an unused config filename, validating it while typing."""

    def __init__(  # pylint: disable=too-many-arguments,too-many-positional-arguments
        self,
        title: str,
        prompt: str,
        initial_name: str,
        default_suffix: str,
        parent: QWidget | None = None,
        hint: str = "",
    ) -> None:
        super().__init__(parent)
        self._default_suffix = default_suffix
        self.setWindowTitle(title)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(prompt))

        self._name_input = QLineEdit(initial_name)
        self._name_input.selectAll()
        layout.addWidget(self._name_input)

        self._hint_label = QLabel(hint)
        self._hint_label.setWordWrap(True)
        self._hint_label.setVisible(bool(hint))
        set_tone(self._hint_label, Tone.MUTED)
        layout.addWidget(self._hint_label)

        self._error_label = QLabel()
        self._error_label.setWordWrap(True)
        set_tone(self._error_label, Tone.NEGATIVE)
        layout.addWidget(self._error_label)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self._ok_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        layout.addWidget(buttons)

        self._name_input.textChanged.connect(self._validate)
        self._validate()

    @property
    def config_name(self) -> str:
        """Return the entered filename, adding the default suffix if missing."""
        return library.normalise_config_name(
            self._name_input.text(), self._default_suffix
        )

    def _validate(self) -> None:
        error = library.config_name_error(self.config_name)
        self._error_label.setText(error or "")
        self._ok_button.setEnabled(error is None)
