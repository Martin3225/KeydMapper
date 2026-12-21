"""Tests for the configuration file management in KeydMapper."""

from unittest.mock import mock_open, patch

import pytest
from keyd.config import Config, ConfigSaveError, interpret_keyd_check
from keyd.system_helper import SystemHelperError


def test_config_initialization_with_no_file():
    """
    This test checks what happens when we create a Config object for a file
    that doesn't exist yet. It should automatically create a 'main' layer.
    """

    with (
        # Arrange
        patch("os.path.exists", return_value=False),
        patch("keyd.config.get_device_id_from_config", return_value="1234:5678"),
    ):
        # Act
        config = Config("new_test_config.conf")

        # Assert
        assert config.name == "new_test_config.conf"
        assert config.device_id == "1234:5678"

        assert "main" in config.layers
        assert config.layer_order == ["main"]


def test_config_loads_existing_file():
    """
    This test checks if the Config class can correctly read and understand
    an existing configuration file.
    """
    # Arrange (simple keyd config)
    sample_content = """[ids]
1234:5678

[main]
capslock = layer(control)
esc = capslock

[control]
h = left
j = down
"""

    with (
        patch("os.path.exists", return_value=True),
        patch("builtins.open", mock_open(read_data=sample_content)),
        patch("keyd.config.get_device_id_from_config", return_value="1234:5678"),
    ):
        # Act
        config = Config("existing_config.conf")

        # Assert
        # Check for layers we defined
        assert "main" in config.layers
        assert "control" in config.layers

        # Check if the keys and their values are correct
        assert config.layers["main"]["capslock"] == "layer(control)"
        assert config.layers["main"]["esc"] == "capslock"
        assert config.layers["control"]["h"] == "left"
        assert config.layers["control"]["j"] == "down"

        # Check if the order of layers was preserved
        assert config.layer_order == ["main", "control"]


SOURCE = "[ids]\n1234:5678\n\n[main]\na = b\n"


def test_write_saves_the_library_file_only(config_dirs):
    """Saving never touches /etc/keyd; the config is then not applied."""
    local, _ = config_dirs
    config = Config("draft.conf", "1234:5678")

    with patch("keyd.config.apply_config") as apply:
        config.write(SOURCE)

    assert (local / "draft.conf").read_text() == SOURCE
    assert config.saved_text == SOURCE
    assert config.is_applied is False
    apply.assert_not_called()


def test_apply_installs_saved_text_and_drops_the_other_suffix(config_dirs):
    """keyd must never see an enabled and a disabled copy of one config."""
    local, system = config_dirs
    (local / "kb.conf").write_text(SOURCE)
    (system / "kb.disabled").write_text("old")
    config = Config("kb.conf")

    with patch("keyd.config.apply_config") as apply:
        config.apply()

    apply.assert_called_once_with(SOURCE, "kb.conf", "kb.disabled")
    assert config.is_applied is True


def test_apply_requires_a_saved_file(config_dirs):
    """Only what is saved in the library can be installed."""
    del config_dirs
    config = Config("unsaved.conf", "1234:5678")

    with (
        patch("keyd.config.apply_config") as apply,
        pytest.raises(ConfigSaveError),
    ):
        config.apply()

    apply.assert_not_called()


def test_apply_wraps_system_helper_error(config_dirs):
    """A privileged helper failure is exposed as a ConfigSaveError."""
    local, _ = config_dirs
    (local / "kb.conf").write_text(SOURCE)
    config = Config("kb.conf")

    with (
        patch(
            "keyd.config.apply_config",
            side_effect=SystemHelperError("pkexec was not found"),
        ),
        pytest.raises(ConfigSaveError, match="pkexec was not found"),
    ):
        config.apply()

    assert config.is_applied is False


def test_rename_moves_the_installed_copy_without_applying_edits(config_dirs):
    """Disabling a config must not install its unapplied library changes."""
    local, system = config_dirs
    (local / "kb.conf").write_text(SOURCE + "c = d\n")
    (system / "kb.conf").write_text(SOURCE)
    config = Config("kb.conf")

    with patch("keyd.library.apply_config") as apply:
        config.rename("kb.disabled")

    apply.assert_called_once_with(SOURCE, "kb.disabled", "kb.conf")
    assert config.name == "kb.disabled"
    assert (local / "kb.disabled").read_text() == SOURCE + "c = d\n"
    assert not (local / "kb.conf").exists()


def test_rename_of_an_unsaved_config_only_changes_its_name(config_dirs):
    """A config that is not on disk yet has nothing to move."""
    local, _ = config_dirs
    config = Config("new.conf", "1234:5678")

    with patch("keyd.library.apply_config") as apply:
        config.rename("new.disabled")

    apply.assert_not_called()
    assert config.name == "new.disabled"
    assert config.path == str(local / "new.disabled")


def test_visual_mapping_change_preserves_comments_and_directives():
    """Patching a visual binding must leave authored source context untouched."""
    sample_content = """# Keyboard used at work
[ids]
1234:5678
# Keep this device note

[main]
# Home-row navigation
include common
a = b
# This stays below the binding

[global]
# Deliberately tuned
macro_timeout = 700
"""

    with (
        patch("os.path.exists", return_value=True),
        patch("builtins.open", mock_open(read_data=sample_content)),
        patch("keyd.config.get_device_id_from_config", return_value="1234:5678"),
    ):
        config = Config("comments.conf")

    config.set_mapping("main", "a", "left")
    config.set_mapping("main", "j", "down")
    rendered = config.source()

    assert "# Keyboard used at work" in rendered
    assert "# Keep this device note" in rendered
    assert "# Home-row navigation" in rendered
    assert "# This stays below the binding" in rendered
    assert "# Deliberately tuned" in rendered
    assert "include common" in rendered
    assert "a = left" in rendered
    assert "j = down" in rendered
    assert "macro_timeout = 700" in rendered


def test_new_binding_stays_before_section_trailing_whitespace():
    """Structural formatting keeps blank separators after inserted bindings."""
    sample_content = (
        "[ids]\r\n"
        "1234:5678\r\n"
        "\r\n"
        "[main]\r\n"
        "    a    =    b\r\n"
        "   \r\n"
        "\r\n"
        "[nav]\r\n"
        "h = left\r\n"
    )
    with (
        patch("os.path.exists", return_value=True),
        patch("builtins.open", mock_open(read_data=sample_content)),
        patch("keyd.config.get_device_id_from_config", return_value="1234:5678"),
    ):
        config = Config("format-insert.conf")

    config.set_mapping("main", "j", "down")
    rendered = config.source()

    assert (
        "    a    =    b\r\n"
        "    j    =    down\r\n"
        "\r\n"
        "[nav]"
    ) in rendered
    assert "   \r\n" not in rendered


def test_structural_format_removes_binding_gaps_and_collapses_section_gap():
    """Generated source keeps bindings together and one line between sections."""
    sample_content = """[ids]
*

[main]
volumeup = noop

playpause = M-3


[RightShift:S]
rightshift = M-5
[NoGap]
"""
    with (
        patch("os.path.exists", return_value=True),
        patch("builtins.open", mock_open(read_data=sample_content)),
        patch("keyd.config.get_device_id_from_config", return_value="*"),
    ):
        config = Config("section-format.conf")

    assert config.source() == """[ids]
*

[main]
volumeup = noop
playpause = M-3

[RightShift:S]
rightshift = M-5

[NoGap]
"""


def test_rename_layer_preserves_comments_and_updates_action_references():
    """Renaming a layer patches headers and nested references losslessly."""
    sample_content = """# Keep the document heading
[ids]
1234:5678

[main]
capslock = layer(nav)
space = overload(nav, oneshot(nav))
x = layerm(nav, macro(C-a))
# Example remains literal: layer(nav)

[nav:C]
# Keep this layer note
h = left
"""
    with (
        patch("os.path.exists", return_value=True),
        patch("builtins.open", mock_open(read_data=sample_content)),
        patch("keyd.config.get_device_id_from_config", return_value="1234:5678"),
    ):
        config = Config("rename.conf")

    config.rename_layer("nav:C", "movement:C")
    rendered = config.source()

    assert "[movement:C]" in rendered
    assert "[nav:C]" not in rendered
    assert "layer(movement)" in rendered
    assert "overload(movement, oneshot(movement))" in rendered
    assert "layerm(movement, macro(C-a))" in rendered
    assert "# Keep the document heading" in rendered
    assert "# Keep this layer note" in rendered
    assert "# Example remains literal: layer(nav)" in rendered


def test_rename_layer_rejects_main_and_existing_name():
    """Layer identity remains unambiguous after a visual rename."""
    with (
        patch("os.path.exists", return_value=False),
        patch("keyd.config.get_device_id_from_config", return_value="1234:5678"),
    ):
        config = Config("rename-invalid.conf")
    config.add_layer("nav")

    with pytest.raises(ValueError, match="main"):
        config.rename_layer("main", "base")
    with pytest.raises(ValueError, match="already exists"):
        config.rename_layer("nav", "main")


def test_duplicate_binding_updates_only_effective_occurrence():
    """keyd uses the latest duplicate binding, so that is the one to patch."""
    sample_content = """[ids]
*

[main]
a = first
# Override kept for a reason
a    =    second
"""

    with (
        patch("os.path.exists", return_value=True),
        patch("builtins.open", mock_open(read_data=sample_content)),
        patch("keyd.config.get_device_id_from_config", return_value="*"),
    ):
        config = Config("duplicates.conf")

    config.set_mapping("main", "a", "third")
    rendered = config.source()

    assert "a = first" in rendered
    assert "a    =    third" in rendered
    assert "# Override kept for a reason" in rendered


def test_source_edit_rebuilds_visual_model_and_keeps_aliases_special():
    """Live source edits immediately become the semantic visual model."""
    with (
        patch("os.path.exists", return_value=False),
        patch("keyd.config.get_device_id_from_config", return_value="1234:5678"),
    ):
        config = Config("live.conf")

    config.update_from_text(
        """[ids]
1234:5678

[aliases]
rightmeta = alt

[main]
capslock = layer(nav)

[nav:C]
h = left
"""
    )

    assert config.layers["main"]["capslock"] == "layer(nav)"
    assert config.layers["nav:C"]["h"] == "left"
    assert "aliases" not in config.layers
    assert config.special_sections["aliases"] == ["rightmeta = alt\n", "\n"]
    assert config.layer_order == ["main", "nav:C"]


def test_deleting_layer_retains_its_comments():
    """Intentional layer deletion still honours the no-comment-loss guarantee."""
    sample_content = """[ids]
*

[main]
a = b

[nav]
# Explain why nav existed
h = left
"""

    with (
        patch("os.path.exists", return_value=True),
        patch("builtins.open", mock_open(read_data=sample_content)),
        patch("keyd.config.get_device_id_from_config", return_value="*"),
    ):
        config = Config("delete.conf")

    config.delete_layer("nav")
    rendered = config.source()

    assert "[nav]" not in rendered
    assert "h = left" not in rendered
    assert "# Explain why nav existed" in rendered


@pytest.mark.parametrize(
    ("exit_code", "output", "expected"),
    [
        (0, "Parsing /tmp/c.conf\n\nNo errors found.\n", (True, "keyd syntax valid")),
        (
            1,
            "Parsing /tmp/c.conf\nERROR: line 4: invalid action\n",
            (False, "ERROR: line 4: invalid action"),
        ),
        (1, "Parsing /tmp/c.conf\n", (False, "Invalid keyd syntax")),
    ],
)
def test_interpret_keyd_check_reports_the_last_error(exit_code, output, expected):
    """The generated-config panel receives keyd's concise verdict."""
    assert interpret_keyd_check(exit_code, output) == expected


def test_poll_disk_change_reports_only_external_writes(config_dirs):
    """Saving is not an external change; another program's write is, once."""
    local, _ = config_dirs
    path = local / "watched.conf"
    path.write_text("[ids]\n1234:5678\n\n[main]\na = b\n")
    config = Config("watched.conf")

    assert config.poll_disk_change() is False

    config.set_mapping("main", "a", "c")
    config.write(config.source())

    assert config.poll_disk_change() is False

    path.write_text("[ids]\n1234:5678\n\n[main]\na = d\n")

    assert config.poll_disk_change() is True
    assert config.poll_disk_change() is False
    config.load()
    assert config.layers["main"]["a"] == "d"
