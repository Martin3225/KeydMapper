# KeydMapper

KeydMapper is a visual editor for
[keyd](https://github.com/rvaiya/keyd) configuration files. It provides a
keyboard and mouse layout editor while keeping the generated keyd config
available as a live, editable preview.

## Features

- Visual editing for layers, bindings, macros, overloads, oneshots, and other
  keyd actions
- Layer modifiers (`[nav:A]`) shown next to each layer and changed from the
  layer's context menu or rename dialog
- A configuration library in `~/.config/keydmapper/configs` that follows
  files you add or edit there, with Duplicate, Rename, Enable/Disable, Delete
  and Refresh from /etc/keyd
- Device names for connected keyboards and mice, and a warning when two
  enabled configurations target the same device
- Icons for mouse, media, brightness, navigation and other action keys, on the
  layout and in the key menu
- The whole layout fits the window, with bound keys highlighted and labelled
  with their physical key
- Key-name suggestions while typing literal bindings and shortcuts
- Live config preview with syntax highlighting and completion
- Round-trip text editing without removing comments or unsupported directives
- Custom physical keyboard and mouse layouts
- Safe Apply, Enable, Disable, and physical-input recording operations through
  a restricted Polkit helper

KeydMapper is intended for Linux systems running keyd. A bad mapping can make
input unusable; keyd's emergency stop sequence is
`Backspace` + `Escape` + `Enter`.

## Installation

### Arch Linux (AUR)

```bash
yay -S keyd-mapper
sudo systemctl enable --now keyd
```

### From source

Install keyd, Python 3.10 or newer, Qt/PySide6, and Polkit first. Then run:

```bash
git clone https://github.com/Martin3225/KeydMapper.git
cd KeydMapper
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
sudo ./scripts/install-system-helper.sh
sudo systemctl enable --now keyd
keyd-mapper
```

The first system change or physical-key recording in each KeydMapper session
opens a Polkit authentication dialog. The restricted helper remains available
only for that application session and exits when KeydMapper closes.

## Configuration library

KeydMapper edits the files in `~/.config/keydmapper/configs`. **Save** writes
the library file only. **Apply** saves, validates the config and installs a
copy in `/etc/keyd`, then restarts keyd; the home screen and the editor mark
each config as *Applied* or *Not applied* accordingly. Leaving the editor or
quitting with unsaved changes asks first. Files added to or changed in the
library by other programs appear immediately, and an open editor reloads them
(asking first if you have unsaved changes).

Enabling, disabling, renaming and deleting a config also renames or removes
its installed copy in `/etc/keyd`, without applying unsaved or unapplied
changes. After updating KeydMapper from source, rerun
`sudo ./scripts/install-system-helper.sh`; an older helper cannot rename or
delete installed configs.

On first start the library is seeded from `/etc/keyd`. Later, **Refresh from
/etc/keyd** copies configs that are missing from the library and, after
confirmation, replaces local versions that differ from the system copies.
**Duplicate** creates a `.disabled` copy, which keyd ignores until you enable
it.

Physical-key recording briefly stops the keyd service so `keyd monitor` sees
the device's original events instead of keyd's remapped virtual output. The
helper restores the service after a key is captured, when recording is
cancelled, or after the 30-second timeout.

## Keyboard shortcuts

- `Ctrl+N`: create a configuration
- `Ctrl+S`: save the current configuration or physical layout
- `Ctrl+Enter`: apply the current configuration to keyd
- `Ctrl+Shift+F`: format the generated keyd configuration
- `Ctrl+Z` / `Ctrl+Shift+Z`: undo / redo configuration changes
- `Esc`: return to the configuration list, or leave physical-layout mode
- Configuration list: `Enter` open, `Ctrl+D` duplicate, `F2` rename,
  `Ctrl+E` enable/disable, `Delete` delete the selected configuration
- `F2` or double-click: rename a layer and choose its modifier
- `Ctrl+0` on the canvas: fit the whole layout again after zooming or panning
- `Ctrl+Q`: quit KeydMapper
- `F1` or `Ctrl+?`: show the complete in-app shortcut reference

On the physical-layout canvas, use `Insert` to add a key, `Delete` to remove
selected keys, `Ctrl+A` to select all keys, and `Ctrl+C` / `Ctrl+V` to copy or
paste them.

## Development

```bash
python -m pip install -e ".[dev]"
QT_QPA_PLATFORM=offscreen pytest KeydMapper/tests
```

See [RELEASING.md](RELEASING.md) for the GitHub and AUR release checklist.

## License

[MIT](LICENSE). The bundled key icons come from [Lucide](https://lucide.dev)
(partly redrawn) under the
[ISC license](KeydMapper/src/ui/resources/icons/LICENSE).
