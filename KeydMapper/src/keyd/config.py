"""Module for lossless handling of keyd configuration files."""

from __future__ import annotations

import os
import re
from copy import deepcopy

from constants import CONFIGS_PATH
from keyd import library
from keyd.layout import get_device_id_from_config
from keyd.system_helper import SystemHelperError, apply_config


_SECTION_RE = re.compile(r"^\s*\[([^\]]+)\]\s*$")
_BINDING_RE = re.compile(
    r"^(?P<indent>\s*)(?P<key>[^#=\r\n][^=\r\n]*?)"
    r"(?P<separator>\s*=\s*)(?P<value>[^\r\n]*)(?P<newline>\r?\n)?$"
)
_SPECIAL_SECTIONS = frozenset({"ids", "global", "aliases"})
_LAYER_ACTIONS = (
    "layer",
    "oneshot",
    "swap",
    "toggle",
    "setlayout",
    "layerm",
    "oneshotm",
    "oneshotk",
    "swapm",
    "togglem",
    "overload",
    "overloadt",
    "overloadt2",
    "lettermod",
)


class ConfigSaveError(Exception):
    """Exception raised when saving the configuration fails."""


class Config:  # pylint: disable=too-many-instance-attributes
    """A library config (``CONFIGS_PATH``) that retains its original source text.

    The library file is the document being edited. :meth:`write` saves it;
    :meth:`apply` installs the saved file into ``/etc/keyd`` through the
    privileged helper.
    """

    def __init__(self, name: str, device_id: str | None = None) -> None:
        self.name = name
        self.device_id = (
            device_id if device_id else get_device_id_from_config(self.name)
        )
        self.path = os.path.join(CONFIGS_PATH, self.name)

        self.layers: dict[str, dict[str, str]] = {}
        self.special_sections: dict[str, list[str]] = {}
        self.layer_order: list[str] = []
        self.source_text = ""
        # Last text read from or written to ``path`` (None: never saved); it
        # tells unsaved edits and other programs' writes apart.
        self.saved_text: str | None = None
        # Content of the installed copy in /etc/keyd (None: not installed).
        self.applied_text: str | None = None

        self.load()

    def load(self) -> None:
        """Load and parse the library file, or start an empty config."""
        self.refresh_applied_text()
        if not os.path.exists(self.path):
            self.saved_text = None
            self._reset_model()
            self._ensure_main_layer()
            return

        with open(self.path, "r", encoding="utf-8") as file:
            text = file.read()
        self.saved_text = text
        self.update_from_text(text)

    def poll_disk_change(self) -> bool:
        """Return True once for each file version written by another program."""
        try:
            with open(self.path, "r", encoding="utf-8") as file:
                text = file.read()
        except OSError:
            return False
        if text == self.saved_text:
            return False
        self.saved_text = text
        return True

    def update_from_text(self, text: str) -> None:
        """Replace the live source and rebuild the visual-editor model from it."""
        layers, special_sections, layer_order = self._parse_text(text)
        self.source_text = text
        self.layers = layers
        self.special_sections = special_sections
        self.layer_order = layer_order
        self._ensure_main_layer()

    @staticmethod
    def _parse_text(
        text: str,
    ) -> tuple[
        dict[str, dict[str, str]],
        dict[str, list[str]],
        list[str],
    ]:
        """Parse source without normalising or modifying it."""
        layers: dict[str, dict[str, str]] = {}
        special_sections: dict[str, list[str]] = {}
        layer_order: list[str] = []
        current_section: str | None = None

        for line in text.splitlines(keepends=True):
            stripped = line.strip()
            section_match = _SECTION_RE.match(stripped)
            if section_match:
                current_section = section_match.group(1)
                if current_section in _SPECIAL_SECTIONS:
                    special_sections.setdefault(current_section, [])
                else:
                    if current_section not in layers:
                        layers[current_section] = {}
                        layer_order.append(current_section)
                continue

            if current_section in _SPECIAL_SECTIONS:
                special_sections[current_section].append(line)
            elif current_section is not None:
                binding_match = _BINDING_RE.match(line)
                if binding_match:
                    key = binding_match.group("key").strip()
                    layers[current_section][key] = binding_match.group("value").strip()

        return layers, special_sections, layer_order

    def _reset_model(self) -> None:
        self.layers = {}
        self.special_sections = {}
        self.layer_order = []

    def _ensure_main_layer(self) -> None:
        """Ensure that the visual editor always has a main layer."""
        if "main" not in self.layers:
            self.layers["main"] = {}
            if "main" not in self.layer_order:
                self.layer_order.insert(0, "main")

    def source(self) -> str:
        """Return source reflecting the current visual model."""
        self.source_text = self._render_model_into_source()
        return self.source_text

    def set_mapping(self, layer: str, key: str, value: str) -> None:
        """Update one binding and patch only that binding in the source."""
        self.layers.setdefault(layer, {})
        if layer not in self.layer_order:
            self.layer_order.append(layer)

        if value:
            self.layers[layer][key] = value
        else:
            self.layers[layer].pop(key, None)

        self.source_text = self._set_mapping_in_text(
            self._initial_source(), layer, key, value or None
        )

    def add_layer(self, name: str) -> None:
        """Add a layer to the model and source."""
        if name in self.layers:
            return
        self.layers[name] = {}
        self.layer_order.append(name)
        self.source_text = self._append_layer(self._initial_source(), name, {})

    def layer_with_base(self, base: str) -> str | None:
        """Return the layer heading that actions reference as ``base``."""
        return next(
            (
                layer
                for layer in self.layer_order
                if layer.split(":", 1)[0] == base
            ),
            None,
        )

    def rename_layer(self, old_name: str, new_name: str) -> None:
        """Rename a layer and its action references without losing source context.

        Changing only the suffix (``nav:A`` to ``nav:C-A``) keeps references.
        """
        if old_name == new_name or old_name not in self.layers:
            return
        if old_name == "main":
            raise ValueError("The main layer cannot be renamed")
        if not new_name:
            raise ValueError("Layer name cannot be empty")
        existing = self.layer_with_base(new_name.split(":", 1)[0])
        if existing not in (None, old_name):
            raise ValueError(f"Layer '{existing}' already exists")

        source = self._initial_source()
        lines = source.splitlines(keepends=True)
        for index, line in enumerate(lines):
            match = _SECTION_RE.match(line.strip())
            if match and match.group(1) == old_name:
                newline = "\n" if line.endswith("\n") else ""
                if line.endswith("\r\n"):
                    newline = "\r\n"
                indent = line[: len(line) - len(line.lstrip())]
                lines[index] = f"{indent}[{new_name}]{newline}"
        source = "".join(lines)

        old_reference = old_name.split(":", 1)[0]
        new_reference = new_name.split(":", 1)[0]
        action_names = "|".join(_LAYER_ACTIONS)
        reference_pattern = re.compile(
            rf"(?P<prefix>\b(?:{action_names})\(\s*)"
            rf"{re.escape(old_reference)}(?=\s*[,)])"
        )
        updated_lines: list[str] = []
        for line in source.splitlines(keepends=True):
            binding = _BINDING_RE.match(line)
            if binding is None:
                updated_lines.append(line)
                continue
            value = reference_pattern.sub(
                lambda match: f"{match.group('prefix')}{new_reference}",
                binding.group("value"),
            )
            updated_lines.append(
                f"{binding.group('indent')}{binding.group('key')}"
                f"{binding.group('separator')}{value}"
                f"{binding.group('newline') or ''}"
            )
        source = "".join(updated_lines)
        self.update_from_text(source)

    def delete_layer(self, name: str) -> None:
        """Delete a layer while retaining every comment in the file."""
        if name == "main":
            return
        self.layers.pop(name, None)
        if name in self.layer_order:
            self.layer_order.remove(name)
        self.source_text = self._delete_layer_from_text(self._initial_source(), name)

    def _initial_source(self) -> str:
        if self.source_text:
            return self.source_text
        device_line = f"{self.device_id}\n" if self.device_id else ""
        return f"[ids]\n{device_line}\n"

    def _render_model_into_source(self) -> str:
        """Patch model differences into source instead of regenerating the file."""
        text = self._initial_source()
        source_layers, _, source_order = self._parse_text(text)
        desired_layers = deepcopy(self.layers)

        for layer in source_order:
            if layer not in desired_layers:
                text = self._delete_layer_from_text(text, layer)

        for layer in self.layer_order:
            if layer not in source_layers:
                text = self._append_layer(text, layer, desired_layers.get(layer, {}))
                continue

            source_bindings = source_layers[layer]
            desired_bindings = desired_layers.get(layer, {})
            for key in source_bindings.keys() - desired_bindings.keys():
                text = self._set_mapping_in_text(text, layer, key, None)
            for key, value in desired_bindings.items():
                if source_bindings.get(key) != value:
                    text = self._set_mapping_in_text(text, layer, key, value)

        return self.format_source_structure(text)

    @staticmethod
    def _section_spans(lines: list[str], name: str) -> list[tuple[int, int]]:
        headers: list[tuple[int, str]] = []
        for index, line in enumerate(lines):
            match = _SECTION_RE.match(line.strip())
            if match:
                headers.append((index, match.group(1)))

        spans: list[tuple[int, int]] = []
        for header_index, (start, section_name) in enumerate(headers):
            end = (
                headers[header_index + 1][0]
                if header_index + 1 < len(headers)
                else len(lines)
            )
            if section_name == name:
                spans.append((start, end))
        return spans

    @staticmethod
    def format_source_structure(text: str) -> str:
        """Normalize only blank lines that affect keyd section structure.

        Binding spelling, comments, indentation and separators remain
        untouched. Runs before a section become one blank line, while blank
        lines directly between two bindings in the same section are removed.
        """
        lines = text.splitlines(keepends=True)
        if not lines:
            return text

        newline = "\r\n" if "\r\n" in text else "\n"
        formatted: list[str] = []
        index = 0
        while index < len(lines):
            line = lines[index]
            if line.strip():
                if (
                    _SECTION_RE.match(line.strip())
                    and formatted
                    and formatted[-1].strip()
                ):
                    if not formatted[-1].endswith(("\n", "\r")):
                        formatted[-1] += newline
                    formatted.append(newline)
                formatted.append(line)
                index += 1
                continue

            blank_start = index
            while index < len(lines) and not lines[index].strip():
                index += 1
            blank_run = lines[blank_start:index]
            next_line = lines[index] if index < len(lines) else None
            previous_line = formatted[-1] if formatted else None

            next_is_section = bool(
                next_line and _SECTION_RE.match(next_line.strip())
            )
            between_bindings = bool(
                previous_line
                and next_line
                and _BINDING_RE.match(previous_line)
                and _BINDING_RE.match(next_line)
            )
            if next_is_section and formatted:
                if not formatted[-1].endswith(("\n", "\r")):
                    formatted[-1] += newline
                formatted.append(newline)
            elif not between_bindings:
                formatted.extend(blank_run)

        return "".join(formatted)

    @classmethod
    def _set_mapping_in_text(
        cls, text: str, layer: str, key: str, value: str | None
    ) -> str:
        lines = text.splitlines(keepends=True)
        spans = cls._section_spans(lines, layer)
        matches: list[int] = []

        for start, end in spans:
            for index in range(start + 1, end):
                binding_match = _BINDING_RE.match(lines[index])
                if binding_match and binding_match.group("key").strip() == key:
                    matches.append(index)

        if value is None:
            for index in reversed(matches):
                del lines[index]
            return "".join(lines)

        if matches:
            index = matches[-1]
            binding_match = _BINDING_RE.match(lines[index])
            assert binding_match is not None
            newline = binding_match.group("newline") or ""
            lines[index] = (
                f"{binding_match.group('indent')}{binding_match.group('key')}"
                f"{binding_match.group('separator')}{value}{newline}"
            )
            return "".join(lines)

        if not spans:
            return cls._append_layer(text, layer, {key: value})

        section_start, section_end = spans[-1]
        insertion_index = section_end
        while (
            insertion_index > section_start + 1
            and not lines[insertion_index - 1].strip()
        ):
            insertion_index -= 1

        if insertion_index and not lines[insertion_index - 1].endswith(("\n", "\r")):
            lines[insertion_index - 1] += "\n"

        indent = ""
        separator = " = "
        for index in range(section_start + 1, insertion_index):
            binding_match = _BINDING_RE.match(lines[index])
            if binding_match is not None:
                indent = binding_match.group("indent")
                separator = binding_match.group("separator")

        newline = "\r\n" if "\r\n" in text else "\n"
        lines.insert(
            insertion_index,
            f"{indent}{key}{separator}{value}{newline}",
        )
        return "".join(lines)

    @staticmethod
    def _append_layer(
        text: str, layer: str, bindings: dict[str, str]
    ) -> str:
        if text and not text.endswith("\n"):
            text += "\n"
        if text and not text.endswith("\n\n"):
            text += "\n"
        text += f"[{layer}]\n"
        for key, value in bindings.items():
            text += f"{key} = {value}\n"
        return text

    @classmethod
    def _delete_layer_from_text(cls, text: str, layer: str) -> str:
        """Remove layer semantics but deliberately retain its comment lines."""
        lines = text.splitlines(keepends=True)
        spans = cls._section_spans(lines, layer)
        remove_indices: set[int] = set()

        for start, end in spans:
            remove_indices.add(start)
            for index in range(start + 1, end):
                stripped = lines[index].lstrip()
                if stripped.startswith("#") or not stripped.strip():
                    continue
                remove_indices.add(index)

        return "".join(
            line for index, line in enumerate(lines) if index not in remove_indices
        )

    @staticmethod
    def diagnostics(text: str) -> list[str]:
        """Return lightweight diagnostics suitable for live editing."""
        significant_lines = [
            line.strip()
            for line in text.splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        if not significant_lines:
            return ["Configuration is empty"]
        if significant_lines[0] != "[ids]":
            return ["The first section must be [ids]"]

        current_section: str | None = None
        for line_number, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            section_match = _SECTION_RE.match(stripped)
            if section_match:
                current_section = section_match.group(1)
                continue
            if stripped.startswith("[") and not section_match:
                return [f"Malformed section header on line {line_number}"]
            if current_section is None:
                return [f"Content outside a section on line {line_number}"]
        return []

    @property
    def device_ids(self) -> tuple[str, ...]:
        """Return the devices listed in the live ``[ids]`` section."""
        ids = library.ids_from_lines(self.special_sections.get("ids", ()))
        if not ids and self.device_id:
            # A new config has no parsed source yet, only its target device.
            return (self.device_id,)
        return ids

    @property
    def is_applied(self) -> bool:
        """Return whether keyd reads exactly the saved library file."""
        return self.saved_text is not None and self.saved_text == self.applied_text

    def refresh_applied_text(self) -> None:
        """Re-read the installed copy after /etc/keyd changed."""
        self.applied_text = library.system_text(self.name)

    def write(self, text: str) -> None:
        """Save ``text`` as the library file without touching /etc/keyd."""
        try:
            os.makedirs(CONFIGS_PATH, exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as file:
                file.write(text)
        except OSError as exc:
            raise ConfigSaveError(f"Could not save {self.path}:\n{exc}") from exc
        self.saved_text = text

    def apply(self) -> None:
        """Install the saved library file in /etc/keyd and restart keyd.

        The privileged helper validates the file with ``keyd check`` first.
        An installed copy with the other suffix is removed, so keyd never
        sees both an enabled and a disabled version.
        """
        if self.saved_text is None:
            raise ConfigSaveError("Save the configuration before applying it.")
        sibling = library.with_enabled(self.name, not library.is_enabled(self.name))
        old_name = sibling if library.system_text(sibling) is not None else None
        try:
            apply_config(self.saved_text, self.name, old_name)
        except SystemHelperError as exc:
            raise ConfigSaveError(
                f"Failed to apply config to system:\n{exc}"
            ) from exc
        self.applied_text = self.saved_text

    def rename(self, new_name: str) -> None:
        """Rename the library file and its installed copy, if they exist."""
        if self.saved_text is not None:
            try:
                library.rename_config(self.name, new_name)
            except (OSError, SystemHelperError) as exc:
                raise ConfigSaveError(
                    f"Could not rename {self.name}:\n{exc}"
                ) from exc
        self.name = new_name
        self.path = os.path.join(CONFIGS_PATH, new_name)
        self.refresh_applied_text()


def interpret_keyd_check(exit_code: int, output: str) -> tuple[bool, str]:
    """Turn ``keyd check`` output into a validity flag and a short message."""
    output = output.strip()
    if exit_code == 0 and "No errors found." in output:
        return True, "keyd syntax valid"
    error_lines = [
        line.strip()
        for line in output.splitlines()
        if line.strip() and not line.startswith("Parsing ")
    ]
    return False, error_lines[-1] if error_lines else "Invalid keyd syntax"
