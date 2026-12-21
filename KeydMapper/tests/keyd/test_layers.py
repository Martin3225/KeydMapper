"""Tests for keyd layer heading parsing."""

import pytest
from keyd.layers import LayerName


@pytest.mark.parametrize(
    ("heading", "suffix", "label"),
    [
        ("nav", "", ""),
        ("nav:A", "A", "Alt"),
        ("nav:G", "G", "AltGr"),
        ("qwerty:layout", "layout", "Layout"),
    ],
)
def test_layer_headings_split_into_name_and_suffix(heading, suffix, label):
    """Actions reference the base name; the suffix is one modifier or layout."""
    name = LayerName.parse(heading)

    assert name is not None
    assert name.base == heading.split(":", 1)[0]
    assert name.suffix == suffix
    assert name.label == label
    assert str(name) == heading


@pytest.mark.parametrize(
    "heading",
    ["my.layer", "nav:a", "nav:C-A", "nav:C-", "nav:C-layout", ":A", "nav:X"],
)
def test_headings_with_unsupported_suffixes_are_not_editable(heading):
    """keyd takes one modifier per layer; other suffixes are left as text."""
    assert LayerName.parse(heading) is None


def test_layer_name_length_includes_the_suffix():
    """keyd limits the whole heading, modifier included, to 64 characters."""
    assert LayerName("n" * 62, "A").is_valid is True
    assert LayerName("n" * 63, "A").is_valid is False
    assert LayerName("").is_valid is False
