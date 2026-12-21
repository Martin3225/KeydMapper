"""Tests for background keyd syntax checks."""

import shutil
import time

import pytest
from PySide6.QtTest import QTest
from ui.keyd_check import KeydSyntaxChecker

VALID = "[ids]\n*\n\n[main]\na = b\n"
INVALID = "[ids]\n*\n\n[main]\na = layer(\n"


def _check(*texts: str) -> list[tuple]:
    """Request checks back to back and collect what is reported."""
    checker = KeydSyntaxChecker()
    results: list[tuple] = []
    checker.finished.connect(lambda *result: results.append(result))
    for text in texts:
        checker.check(text)
    deadline = time.monotonic() + 5
    while checker.busy and time.monotonic() < deadline:
        QTest.qWait(5)
    assert not checker.busy
    return results


@pytest.mark.skipif(shutil.which("keyd") is None, reason="keyd is not installed")
def test_only_the_newest_text_is_reported(tmp_path, monkeypatch):
    """Typing faster than keyd answers never shows a stale verdict."""
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))

    results = _check(VALID, INVALID, VALID)

    assert results == [(VALID, True, "keyd syntax valid")]
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(shutil.which("keyd") is None, reason="keyd is not installed")
def test_keyd_errors_are_reported(tmp_path, monkeypatch):
    """A rejected config reports keyd's message."""
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))

    results = _check(INVALID)

    assert len(results) == 1
    text, valid, message = results[0]
    assert (text, valid) == (INVALID, False)
    assert message != "keyd syntax valid"


def test_missing_keyd_is_reported_as_unknown(tmp_path, monkeypatch):
    """Without keyd the editor stays usable and says why it cannot check."""
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))

    results = _check(VALID)

    assert results == [(VALID, None, "keyd check unavailable")]
    assert not list(tmp_path.iterdir())
