"""Tests for the configuration library and its /etc/keyd counterpart."""
# pylint: disable=redefined-outer-name

from unittest.mock import patch

import pytest
from keyd import library
from keyd.library import SyncState
from keyd.system_helper import SystemHelperError

SOURCE = "[ids]\n1234:5678\n\n[main]\na = b\n"


def test_entries_describe_device_and_sync_state(config_dirs):
    """Each library file is compared with the copy keyd reads."""
    local, system = config_dirs
    for name in ("applied.conf", "changed.conf", "new.disabled"):
        (local / name).write_text(SOURCE)
    (local / "notes.txt").write_text("not a config")
    (system / "applied.conf").write_text(SOURCE)
    (system / "changed.conf").write_text(SOURCE + "b = c\n")
    (system / "system-only.conf").write_text(SOURCE)

    entries = {entry.name: entry for entry in library.library_entries()}

    assert list(entries) == ["applied.conf", "changed.conf", "new.disabled"]
    assert entries["applied.conf"].state is SyncState.APPLIED
    assert entries["changed.conf"].state is SyncState.MODIFIED
    assert entries["new.disabled"].state is SyncState.NOT_APPLIED
    assert entries["new.disabled"].enabled is False
    assert entries["applied.conf"].device_ids == ("1234:5678",)
    assert library.system_only_configs() == ["system-only.conf"]
    assert library.diverged_configs() == ["changed.conf"]


def test_import_from_system_copies_and_replaces(config_dirs):
    """Refreshing pulls the system version over a diverged local one."""
    local, system = config_dirs
    (local / "changed.conf").write_text("local edit")
    (system / "changed.conf").write_text(SOURCE)
    (system / "missing.conf").write_text(SOURCE)

    library.import_from_system(["changed.conf", "missing.conf"])

    assert (local / "changed.conf").read_text() == SOURCE
    assert (local / "missing.conf").read_text() == SOURCE


def test_initialize_library_seeds_only_a_new_library(config_dirs, monkeypatch):
    """A deliberately removed local config is not resurrected on startup."""
    local, system = config_dirs
    (system / "keyboard.conf").write_text(SOURCE)
    fresh = local.parent / "fresh"
    monkeypatch.setattr("keyd.library.CONFIGS_PATH", str(fresh))

    library.initialize_library()
    (fresh / "keyboard.conf").unlink()
    library.initialize_library()

    assert fresh.is_dir()
    assert not (fresh / "keyboard.conf").exists()


def test_duplicate_config_never_overwrites(config_dirs):
    """A copy is a new file; an existing target is left untouched."""
    local, _ = config_dirs
    (local / "base.conf").write_text(SOURCE)
    (local / "taken.disabled").write_text("keep me")

    library.duplicate_config("base.conf", "base-copy.disabled")
    with pytest.raises(FileExistsError):
        library.duplicate_config("base.conf", "taken.disabled")

    assert (local / "base-copy.disabled").read_text() == SOURCE
    assert (local / "taken.disabled").read_text() == "keep me"


def test_copy_name_skips_names_used_with_either_suffix(config_dirs):
    """Enabling swaps suffixes, so a stem used anywhere is taken."""
    local, system = config_dirs
    (local / "kb.conf").write_text(SOURCE)
    (local / "kb-copy.conf").write_text(SOURCE)
    (system / "kb-copy2.disabled").write_text(SOURCE)

    assert library.copy_name_for("kb.conf") == "kb-copy3.disabled"


@pytest.mark.parametrize(
    ("name", "error"),
    [
        ("", "empty"),
        ("my config.conf", "letters"),
        ("-dash.conf", "letters"),
        ("kb.disabled", "already exists"),
        ("system.conf", "already exists"),
        ("fresh.conf", None),
    ],
)
def test_config_name_error(config_dirs, name, error):
    """Names follow the privileged helper's rule and stay unique per stem."""
    local, system = config_dirs
    (local / "kb.conf").write_text(SOURCE)
    (system / "system.disabled").write_text(SOURCE)

    message = library.config_name_error(name)

    if error is None:
        assert message is None
    else:
        assert error in message


def test_normalise_config_name_adds_default_suffix():
    """Typing a bare name produces a keyd config filename."""
    assert library.normalise_config_name(" kb ") == "kb.conf"
    assert library.normalise_config_name("kb", ".disabled") == "kb.disabled"
    assert library.normalise_config_name("kb.disabled") == "kb.disabled"
    assert library.normalise_config_name("  ") == ""


def test_entries_report_enabled_configs_sharing_a_device(config_dirs):
    """keyd uses one config per device, so two enabled claims conflict."""
    local, _ = config_dirs
    (local / "a.conf").write_text("[ids]\n# desk\n1234:5678\n")
    (local / "b.conf").write_text("[ids]\nk:1234:5678\n")
    (local / "c.disabled").write_text("[ids]\n1234:5678\n")
    (local / "mouse.conf").write_text("[ids]\nm:aaaa:bbbb\n")
    (local / "keyboard.conf").write_text("[ids]\nk:aaaa:bbbb\n")
    (local / "all.conf").write_text("[ids]\n*\n-1234:5678\n")

    entries = {entry.name: entry for entry in library.library_entries()}

    assert entries["a.conf"].conflicts == ("b.conf",)
    assert entries["b.conf"].conflicts == ("a.conf",)
    assert entries["c.disabled"].conflicts == ()
    assert entries["mouse.conf"].conflicts == ()
    assert entries["all.conf"].conflicts == ()
    assert library.conflicting_configs("c.disabled") == ["a.conf", "b.conf"]
    assert library.conflicting_configs("a.conf") == ["b.conf"]


def test_set_enabled_renames_library_file_and_installed_copy(config_dirs):
    """The installed copy keeps its own content when it is renamed."""
    local, system = config_dirs
    (local / "kb.conf").write_text(SOURCE + "c = d\n")
    (system / "kb.conf").write_text(SOURCE)

    with patch("keyd.library.apply_config") as apply:
        assert library.set_enabled("kb.conf", False) == "kb.disabled"

    apply.assert_called_once_with(SOURCE, "kb.disabled", "kb.conf")
    assert (local / "kb.disabled").read_text() == SOURCE + "c = d\n"
    assert not (local / "kb.conf").exists()


def test_rename_leaves_library_untouched_when_helper_fails(config_dirs):
    """A refused authentication must not split library and /etc/keyd."""
    local, system = config_dirs
    (local / "kb.conf").write_text(SOURCE)
    (system / "kb.conf").write_text(SOURCE)

    with (
        patch(
            "keyd.library.apply_config", side_effect=SystemHelperError("denied")
        ),
        pytest.raises(SystemHelperError),
    ):
        library.rename_config("kb.conf", "desk.conf")

    assert (local / "kb.conf").exists()
    assert not (local / "desk.conf").exists()


def test_rename_refuses_to_overwrite(config_dirs):
    """An existing library file is never replaced by a rename."""
    local, _ = config_dirs
    (local / "kb.conf").write_text(SOURCE)
    (local / "kb.disabled").write_text("keep me")

    with pytest.raises(FileExistsError):
        library.set_enabled("kb.conf", False)

    assert (local / "kb.disabled").read_text() == "keep me"


def test_delete_removes_installed_copy_only_when_present(config_dirs):
    """Deleting an unapplied config needs no privileges."""
    local, system = config_dirs
    (local / "installed.conf").write_text(SOURCE)
    (system / "installed.conf").write_text(SOURCE)
    (local / "draft.conf").write_text(SOURCE)

    with patch("keyd.library.remove_config") as remove:
        library.delete_config("draft.conf")
        remove.assert_not_called()
        library.delete_config("installed.conf")

    remove.assert_called_once_with("installed.conf")
    assert not list(local.iterdir())
