"""Background ``keyd check`` runs for unsaved configuration text."""

import os
import tempfile

from keyd.config import interpret_keyd_check
from PySide6.QtCore import QObject, QProcess, QTimer, Signal

CHECK_TIMEOUT_MS = 5000


class KeydSyntaxChecker(QObject):
    """Validate text with keyd's parser without blocking the GUI thread.

    ``finished(text, valid, message)`` reports the newest requested text;
    ``valid`` is None when keyd is not installed. A request made while an
    older check runs replaces any queued one and starts when it ends.
    """

    finished = Signal(str, object, str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._process: QProcess | None = None
        self._text = ""
        self._path = ""
        self._queued: str | None = None
        self._timed_out = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(CHECK_TIMEOUT_MS)
        self._timer.timeout.connect(self._on_timeout)

    @property
    def busy(self) -> bool:
        """Return whether a check is running."""
        return self._process is not None

    def check(self, text: str) -> None:
        """Validate ``text``, after the running check if there is one."""
        if self._process is None:
            self._start(text)
        else:
            self._queued = text

    def cancel(self) -> None:
        """Stop checking and drop queued text; nothing is reported."""
        self._queued = None
        process = self._process
        if process is None:
            return
        process.blockSignals(True)
        process.kill()
        process.waitForFinished(1000)
        self._finish_process()

    def _start(self, text: str) -> None:
        descriptor, self._path = tempfile.mkstemp(
            prefix="keydmapper-check-", suffix=".conf"
        )
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(text)
        self._text = text
        self._timed_out = False
        self._process = QProcess(self)
        self._process.setProcessChannelMode(
            QProcess.ProcessChannelMode.MergedChannels
        )
        self._process.finished.connect(self._on_finished)
        self._process.errorOccurred.connect(self._on_error)
        self._timer.start()
        self._process.start("keyd", ["check", self._path])

    def _on_timeout(self) -> None:
        if self._process is not None:
            self._timed_out = True
            self._process.kill()

    def _on_error(self, error: QProcess.ProcessError) -> None:
        # Other errors are followed by ``finished``.
        if error is QProcess.ProcessError.FailedToStart:
            self._complete(None, "keyd check unavailable")

    def _on_finished(self, exit_code: int, _status: QProcess.ExitStatus) -> None:
        if self._process is None:
            return
        if self._timed_out:
            self._complete(False, "keyd syntax check timed out")
            return
        output = bytes(self._process.readAll().data()).decode(
            "utf-8", errors="replace"
        )
        self._complete(*interpret_keyd_check(exit_code, output))

    def _complete(self, valid: bool | None, message: str) -> None:
        text = self._text
        self._finish_process()
        if self._queued is not None:
            queued, self._queued = self._queued, None
            self._start(queued)
        else:
            self.finished.emit(text, valid, message)

    def _finish_process(self) -> None:
        self._timer.stop()
        if self._process is not None:
            self._process.deleteLater()
            self._process = None
        if self._path:
            try:
                os.unlink(self._path)
            except FileNotFoundError:
                pass
            self._path = ""
