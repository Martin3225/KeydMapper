"""Parsing and formatting of keyd layer headings such as ``[nav:A]``."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

# keyd sends unbound keys of a ``[name:X]`` layer with one modifier held.
MODIFIER_LABELS: Final = {
    "C": "Ctrl",
    "A": "Alt",
    "M": "Meta",
    "S": "Shift",
    "G": "AltGr",
}
LAYOUT_SUFFIX: Final = "layout"
MAX_LAYER_NAME_LENGTH: Final = 64

_BASE_NAME_RE: Final = re.compile(r"[A-Za-z0-9_-]+")


@dataclass(frozen=True)
class LayerName:
    """A layer heading split into its referenced name and optional suffix.

    ``base`` is the name used by actions such as ``layer(nav)``; ``suffix`` is
    empty, one modifier code from :data:`MODIFIER_LABELS`, or ``layout``.
    """

    base: str
    suffix: str = ""

    @classmethod
    def parse(cls, heading: str) -> LayerName | None:
        """Parse ``name[:modifier|:layout]``; return None for other headings."""
        base, _, suffix = heading.partition(":")
        if not _BASE_NAME_RE.fullmatch(base):
            return None
        if suffix and suffix != LAYOUT_SUFFIX and suffix not in MODIFIER_LABELS:
            return None
        return cls(base, suffix)

    @property
    def label(self) -> str:
        """Return a readable suffix such as ``Alt`` or ``Layout``."""
        if self.suffix == LAYOUT_SUFFIX:
            return "Layout"
        return MODIFIER_LABELS.get(self.suffix, "")

    @property
    def is_valid(self) -> bool:
        """Return whether keyd accepts this heading."""
        return (
            _BASE_NAME_RE.fullmatch(self.base) is not None
            and len(str(self)) <= MAX_LAYER_NAME_LENGTH
        )

    def __str__(self) -> str:
        return f"{self.base}:{self.suffix}" if self.suffix else self.base
