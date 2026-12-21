"""The user's configuration library and the copies keyd reads in /etc/keyd.

The library (``CONFIGS_PATH``) holds the documents KeydMapper edits. Applying
a config installs a copy into ``KEYD_CONFIG_PATH``. This module compares both
folders, copies files into the library, and keeps a config's installed copy
in step when it is renamed, enabled, disabled or deleted.
"""

from __future__ import annotations

import filecmp
import os
import shutil
from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum

from constants import CONFIGS_PATH, KEYD_CONFIG_PATH
from keyd.devices import DeviceId
from keyd.system_helper import apply_config, is_valid_config_name, remove_config

CONFIG_SUFFIXES = (".conf", ".disabled")


class SyncState(Enum):
    """How a library config relates to its copy in /etc/keyd."""

    APPLIED = "applied"
    MODIFIED = "modified"
    NOT_APPLIED = "not_applied"


@dataclass(frozen=True)
class LibraryEntry:
    """One config file in the library."""

    name: str
    device_ids: tuple[str, ...]
    state: SyncState
    # Other enabled configs that claim one of this config's devices.
    conflicts: tuple[str, ...] = ()

    @property
    def enabled(self) -> bool:
        """Return whether keyd loads this config once it is applied."""
        return is_enabled(self.name)


def is_enabled(name: str) -> bool:
    """Return whether keyd loads a config with this filename."""
    return name.endswith(".conf")


def with_enabled(name: str, enabled: bool) -> str:
    """Return ``name`` with the suffix for the requested enabled state."""
    return f"{name.rsplit('.', 1)[0]}{'.conf' if enabled else '.disabled'}"


def config_names(directory: str) -> list[str]:
    """Return the sorted keyd config filenames in ``directory``."""
    try:
        names = os.listdir(directory)
    except OSError:
        return []
    return sorted(name for name in names if name.endswith(CONFIG_SUFFIXES))


def ids_from_lines(lines: Iterable[str]) -> tuple[str, ...]:
    """Return the device ids written in the body of an ``[ids]`` section."""
    return tuple(
        device_id
        for line in lines
        for device_id in line.split("#", 1)[0].split()
    )


def config_device_ids(name: str) -> tuple[str, ...]:
    """Return the entries of a library config's ``[ids]`` section."""
    try:
        with open(os.path.join(CONFIGS_PATH, name), "r", encoding="utf-8") as file:
            lines = file.read().splitlines()
    except (OSError, UnicodeDecodeError):
        return ()
    body: list[str] = []
    in_ids = False
    for line in lines:
        text = line.strip()
        if text.startswith("[") and text.endswith("]"):
            in_ids = text == "[ids]"
        elif in_ids:
            body.append(text)
    return ids_from_lines(body)


def _devices(device_ids: Iterable[str]) -> list[DeviceId]:
    return [
        device
        for device in map(DeviceId.parse, device_ids)
        if device is not None
    ]


def _share_device(first: Iterable[str], second: Iterable[str]) -> bool:
    second_devices = _devices(second)
    return any(
        device.overlaps(other)
        for device in _devices(first)
        for other in second_devices
    )


def system_text(name: str) -> str | None:
    """Return the content keyd reads for ``name``, or None when not installed."""
    try:
        with open(
            os.path.join(KEYD_CONFIG_PATH, name), "r", encoding="utf-8"
        ) as file:
            return file.read()
    except (OSError, UnicodeDecodeError):
        return None


def _matches_system(name: str) -> bool:
    try:
        return filecmp.cmp(
            os.path.join(CONFIGS_PATH, name),
            os.path.join(KEYD_CONFIG_PATH, name),
            shallow=False,
        )
    except OSError:
        return False


def library_entries() -> list[LibraryEntry]:
    """Describe every library config, its sync state and device conflicts."""
    system_names = set(config_names(KEYD_CONFIG_PATH))
    names = config_names(CONFIGS_PATH)
    device_ids = {name: config_device_ids(name) for name in names}
    enabled = [name for name in names if is_enabled(name)]

    entries = []
    for name in names:
        if name not in system_names:
            state = SyncState.NOT_APPLIED
        elif _matches_system(name):
            state = SyncState.APPLIED
        else:
            state = SyncState.MODIFIED
        conflicts = (
            tuple(
                other
                for other in enabled
                if other != name and _share_device(device_ids[name], device_ids[other])
            )
            if is_enabled(name)
            else ()
        )
        entries.append(LibraryEntry(name, device_ids[name], state, conflicts))
    return entries


def conflicting_configs(name: str) -> list[str]:
    """Return enabled configs that would compete with ``name`` for a device."""
    stem = name.rsplit(".", 1)[0]
    ids = config_device_ids(name)
    return [
        other
        for other in config_names(CONFIGS_PATH)
        if is_enabled(other)
        and other.rsplit(".", 1)[0] != stem
        and _share_device(ids, config_device_ids(other))
    ]


def system_only_configs() -> list[str]:
    """Return configs present in /etc/keyd but missing from the library."""
    library_names = set(config_names(CONFIGS_PATH))
    return [
        name for name in config_names(KEYD_CONFIG_PATH) if name not in library_names
    ]


def diverged_configs() -> list[str]:
    """Return library configs whose /etc/keyd copy has different content."""
    system_names = set(config_names(KEYD_CONFIG_PATH))
    return [
        name
        for name in config_names(CONFIGS_PATH)
        if name in system_names and not _matches_system(name)
    ]


def import_from_system(names: Iterable[str]) -> None:
    """Copy configs from /etc/keyd into the library, replacing local files."""
    os.makedirs(CONFIGS_PATH, exist_ok=True)
    for name in names:
        shutil.copyfile(
            os.path.join(KEYD_CONFIG_PATH, name),
            os.path.join(CONFIGS_PATH, name),
        )


def initialize_library() -> None:
    """Seed a library that does not exist yet with the configs keyd uses."""
    if os.path.isdir(CONFIGS_PATH):
        return
    try:
        import_from_system(config_names(KEYD_CONFIG_PATH))
    except OSError:
        # Unreadable system configs stay listed as importable on the home
        # page, where Refresh from /etc/keyd reports the actual error.
        pass


def duplicate_config(name: str, new_name: str) -> None:
    """Copy a library config to ``new_name`` without overwriting anything."""
    with (
        open(os.path.join(CONFIGS_PATH, name), "rb") as source,
        open(os.path.join(CONFIGS_PATH, new_name), "xb") as target,
    ):
        shutil.copyfileobj(source, target)


def rename_config(name: str, new_name: str) -> None:
    """Rename a library config and its installed copy, keeping both contents.

    The installed copy is renamed with its own content, so pending library
    edits stay unapplied. Raises ``FileExistsError`` instead of overwriting,
    and ``SystemHelperError`` when /etc/keyd cannot be updated; the library is
    unchanged in both cases.
    """
    target = os.path.join(CONFIGS_PATH, new_name)
    if os.path.lexists(target):
        raise FileExistsError(f"{new_name} already exists in {CONFIGS_PATH}.")
    installed = system_text(name)
    if installed is not None:
        if os.path.lexists(os.path.join(KEYD_CONFIG_PATH, new_name)):
            raise FileExistsError(
                f"{new_name} already exists in {KEYD_CONFIG_PATH}."
            )
        apply_config(installed, new_name, name)
    os.rename(os.path.join(CONFIGS_PATH, name), target)


def set_enabled(name: str, enabled: bool) -> str:
    """Enable or disable a library config and its installed copy.

    Returns the new filename, which equals ``name`` when nothing changes.
    """
    new_name = with_enabled(name, enabled)
    if new_name != name:
        rename_config(name, new_name)
    return new_name


def delete_config(name: str) -> None:
    """Delete a library config and stop keyd from using its installed copy."""
    if system_text(name) is not None:
        remove_config(name)
    os.remove(os.path.join(CONFIGS_PATH, name))


def _taken_stems() -> set[str]:
    """Return config names without suffix used in the library or /etc/keyd."""
    return {
        name.rsplit(".", 1)[0]
        for directory in (CONFIGS_PATH, KEYD_CONFIG_PATH)
        for name in config_names(directory)
    }


def copy_name_for(name: str) -> str:
    """Suggest an unused, disabled filename for a copy of ``name``."""
    stem = name.rsplit(".", 1)[0]
    taken = _taken_stems()
    candidate = f"{stem}-copy"
    number = 2
    while candidate in taken:
        candidate = f"{stem}-copy{number}"
        number += 1
    return f"{candidate}.disabled"


def normalise_config_name(text: str, default_suffix: str = ".conf") -> str:
    """Return the filename for user input, adding a suffix when missing."""
    name = text.strip()
    if name and not name.endswith(CONFIG_SUFFIXES):
        name += default_suffix
    return name


def config_name_error(name: str) -> str | None:
    """Explain why ``name`` cannot be used for a new library config."""
    if not name:
        return "Name cannot be empty."
    if not is_valid_config_name(name):
        return (
            "Use letters, numbers, '.', '_' or '-', starting with a letter "
            "or number."
        )
    # Enabling swaps .disabled for .conf, so the stem must be unique.
    if name.rsplit(".", 1)[0] in _taken_stems():
        return "A configuration with this name already exists."
    return None
