"""Module for detecting input devices."""

from __future__ import annotations

import re
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass

from constants import KEYD_MONITOR_TIMEOUT

INPUT_DEVICES_PATH = "/proc/bus/input/devices"
_PROC_ID_RE = re.compile(r"Vendor=([0-9a-f]{4}) Product=([0-9a-f]{4})")
_PROC_NAME_RE = re.compile(r'^N: Name="(.*)"$', re.MULTILINE)
_DEVICE_ID_RE = re.compile(
    r"(?:(?P<kind>[km]):)?(?P<vendor_product>[0-9a-fA-F]{4}:[0-9a-fA-F]{4})"
    r"(?::[0-9a-fA-F]{8})?"
)


@dataclass(frozen=True)
class DeviceId:
    """One explicit device in a keyd ``[ids]`` section."""

    vendor_product: str
    # "k" or "m" limits the id to keyboard or mouse nodes; "" matches both.
    kind: str = ""

    @classmethod
    def parse(cls, text: str) -> DeviceId | None:
        """Parse ``[k:|m:]vvvv:pppp[:xxxxxxxx]``; wildcards and exclusions are None."""
        match = _DEVICE_ID_RE.fullmatch(text.strip())
        if match is None:
            return None
        return cls(match.group("vendor_product").lower(), match.group("kind") or "")

    def overlaps(self, other: DeviceId) -> bool:
        """Return whether keyd could match both ids to the same input node."""
        return self.vendor_product == other.vendor_product and (
            self.kind == other.kind or "" in (self.kind, other.kind)
        )


def get_devices() -> dict[str, str]:
    """Return unique (device_name, vendor:product) pairs from keyd monitor."""
    try:
        subprocess.run(
            ["keyd", "monitor"],
            capture_output=True,
            text=True,
            timeout=KEYD_MONITOR_TIMEOUT,
            check=False,
        )
        output = ""
    except subprocess.TimeoutExpired as exc:
        output = (exc.stdout or b"").decode("utf-8", errors="ignore")
    except FileNotFoundError:
        return {}

    pattern = re.compile(r"device added: (\w+:\w+):\w+ (.+?) \(/dev/input/event.*")

    # vendor:product, device name
    devices: dict[str, str] = {}

    for line in output.splitlines():
        match = pattern.search(line)
        if match:
            device_id, name = match.group(1), match.group(2).strip()
            devices[device_id] = name

    return devices


def _tidy_name(name: str) -> str:
    """Drop the vendor some drivers repeat, as in ``Razer Razer Basilisk``."""
    words = name.split(" ", 2)
    if len(words) > 1 and words[0] == words[1]:
        return " ".join(words[1:])
    return name


def connected_device_names() -> dict[str, str]:
    """Map ``vendor:product`` of connected input devices to readable names.

    A device registers one input node per interface (``… Keyboard``,
    ``… Consumer Control``); the shortest name is the device itself.
    """
    try:
        with open(INPUT_DEVICES_PATH, "r", encoding="utf-8", errors="replace") as file:
            blocks = file.read().split("\n\n")
    except OSError:
        return {}

    names: dict[str, str] = {}
    for block in blocks:
        ids = _PROC_ID_RE.search(block)
        name = _PROC_NAME_RE.search(block)
        if ids is None or name is None:
            continue
        device_id = f"{ids.group(1)}:{ids.group(2)}"
        tidy = _tidy_name(name.group(1).strip())
        if device_id not in names or len(tidy) < len(names[device_id]):
            names[device_id] = tidy
    return names


def describe_devices(device_ids: Iterable[str], names: dict[str, str]) -> str:
    """Return a readable summary of keyd ``[ids]`` entries.

    ``names`` comes from :func:`connected_device_names`; devices missing from
    it are reported as not connected.
    """
    parts = []
    for text in device_ids:
        if text == "*":
            parts.append("All keyboards")
            continue
        device = DeviceId.parse(text)
        if device is None:
            # Exclusions (-id) and unknown entries are not devices to name.
            continue
        name = names.get(device.vendor_product)
        parts.append(f"{name} ({text})" if name else f"{text} (not connected)")
    return ", ".join(parts) if parts else "No device ids"
