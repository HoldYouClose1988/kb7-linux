# kb7 API guide

A compact reference for writing programs against the `kb7` library. It is
written so a person or an AI assistant can build tools on it without reading the
source. Python 3.9+, Linux only, no third-party dependencies.

For a complete program built on it, see [`app/`](../app/README.md):
`app/kb7app/service.py` (live widgets, tile and dial commands, volume mixer both
ways, live lighting with PC mode and frame recovery, reconnects) and
`app/kb7app/gui/` (GTK settings window).

## Requirements

* Keyboard: Turtle Beach Command Series KB7, USB `10f5:5038`, firmware 1.41.
* Access to its hidraw nodes: install `udev/70-kb7.rules` or run as root.
* The keyboard must be attached to the Linux host. If it is passed through to a
  VM, `KB7()` raises `DeviceNotFound`.

## Core object

```python
from kb7 import KB7

with KB7() as kb:            # auto-detects the control hidraw node
    ...
kb = KB7.open()              # same thing, without a with-block
KB7(transport)               # or pass a transport (HidrawTransport(path) / FakeTransport)
```

| Method | Returns | Notes |
|---|---|---|
| `kb.read_block(profile, block)` | `bytes` | `block` = code (`0xb8`), name (`"screen_layout"`) or `Block`. Validated. ~0.2 s each. |
| `kb.write(report, verify=True)` | `None` | full per-profile report; validated, then read back and compared |
| `kb.read_global(report_id)` | `bytes` | `0x16`, `0x09`, `0x06`, `0x0d`, `0x24` |
| `kb.backup(progress=None)` | `dict[str, str]` | every block of all 5 profiles, hex strings. ~20 s. |
| `kb.restore(backup, profiles=range(5), blocks=None, only_changed=True)` | `list[str]` | writes only blocks that differ |
| `kb.factory_reset(profiles=range(5), include_globals=True)` | `list[str]` | factory settings from the snapshot in `kb7/data` |
| `kb.profile_names()` | `list[str]` | 5 names |
| `kb.screen_layout(profile)` | `ScreenLayout` | touchscreen page layout |
| `kb.screen_keys(profile)` | `ScreenKeys` | per-cell remap key table |
| `kb.remap_cell(profile, cell, usage, label='')` | `None` | experimental: cell sends any key |
| `kb.events(timeout=None)` | iterator of `Event` | blocks; stops after `timeout` s of silence |
| `kb.primary_layer(p)` / `kb.key_actuation(p, layer)` / `kb.hall_modes(p, layer)` / `kb.dynamic_input(p, layer)` | decoders | see "Keys and actuation" |
| `kb.wheel(p)` | `Wheel` | dial actions |
| `kb.overall_actuation()` / `kb.set_overall_actuation(p, v)` | | per-profile overall actuation |
| `kb.set_profile_name(p, name)` | `None` | |
| `kb.set_backlight(profile, mode=, speed=, brightness=)` | | onboard effect (fully_lit, snake, breath, heartbeat, aimo, colorwave, custom, fade_fx, ripple), speed 1-11, brightness 0-100, `colors=` an (r,g,b) or a lighting `Frame` |
| `kb.set_display(brightness=, timeout=)` | | screen brightness 20-100 %, timeout 0 (never) to 30 min |
| `kb.misc()` / `kb.write_misc(report)` | | raw display report 0x0d |
| `kb.push_mixer([(name, volume), ...])` | `None` | live volume-mixer data on the screen |

Profiles are numbered 0-4. Profile names come from `profile_names()`.

## Screen cells

The touchscreen is a grid of cells, three per row, numbered from 0. On the stock
page 1, cells 0-2 are the icon widgets at the top and cells 3-11 the key tiles.

### ScreenLayout (report 0x25, confirmed)

```python
lay = kb.screen_layout(0)
lay.cells                  # list[Cell]; Cell(type, function), .name e.g. "Insert"
lay.index_of(0x0e)         # cell index of a function id
lay.swap(i, j)             # move tiles
lay.cells[i] = Cell(3, 0x0f)   # put Home (1x1) in cell i
kb.write(lay.encode())     # encode() fixes the checksum
```

Function ids (built-in keyboard tiles): `0x00`-`0x09` digits, `0x0a` Dot,
`0x0b` Print, `0x0c` Scroll Lock, `0x0d` Break, `0x0e` Insert, `0x0f` Home,
`0x10` End, `0x11` Delete, `0x12` Page Up, `0x13` Page Down, `0x14` Plus,
`0x15` Minus, `0x16` Num Lock. Types: `0` empty, `3` 1x1, `2` 2x1; other values
are icon widgets.

### Remapping a cell to any key (experimental)

```python
kb.remap_cell(profile=0, cell=5, usage=0x68, label="VM")   # cell 5 sends F13, shows "VM"
```

This writes the cell's entry in report 0x29 and switches the cell to remap mode
(report 0x35), exactly like Swarm II. For keys the firmware has its own name for
(e.g. Pause shows "BRK") the label is ignored; for others (e.g. F13) the label is
shown, up to 12 ASCII characters. Tested on profile 0, page 1, cells 3 and 5. Back up before trying others.

Lower level: `keys = kb.screen_keys(0)`, `keys.entries[cell]` (`usage`, `kind`,
`label`), `keys.set_key(cell, usage, label)`, `kb.write(keys.encode())`, and
`kb7.screen.encode_cell_mode(cell)`.

HID usages worth knowing: F13-F24 `0x68`-`0x73`, Pause `0x48`, Scroll Lock `0x47`,
Print `0x46`, Insert `0x49`. Modifiers work as cell keys too: Left Ctrl `0xe0`,
Left Shift `0xe1`, Left Alt `0xe2`, Left Meta `0xe3`, Right Ctrl `0xe4`,
Right Shift `0xe5`, Right Alt `0xe6`, Right Meta `0xe7`.

## Keys and actuation

Physical keys are named by their **factory label** ("W", "CapsLock", "F8", "Esc")
or matrix index 0-84. Keys to send are names ("F13", "rctrl", "L") or HID usages.

```python
lay = kb.primary_layer(0)              # what each physical key sends (report 0x20)
lay.remap("CapsLock", "Esc")
kb.write(lay.encode())

act = kb.key_actuation(0, "game_mode") # per-key actuation (0x26; "easy_shift" = 0x27)
act.set("W", 0x0d)                     # same raw units as the overall value
act.reset("W")                         # back to the profile's overall value
kb.write(act.encode())

kb.overall_actuation()                 # [p0, p1, p2, p3, p4], factory 0x0c each
kb.set_overall_actuation(0, 0x10)

hm = kb.hall_modes(0, "game_mode")     # per-key mode (0x2b / 0x2c)
hm.set("W", "rapid_trigger")           # "normal" | "rapid_trigger" | "dynamic_input"
kb.write(hm.encode())

fn = kb.layer(0, "fn")                 # "fn" (0x21), "game_mode" (0x22), "easy_shift" (0x23)
fn.remap("J", "Home")                  # J sends Home while FN is held
fn.disable("K")                        # or set_raw(key, code, kind); see keys.LAYER_KINDS
kb.write(fn.encode())

kb.reactap(0).changed()                # Reactap pairs (0x30), read-only for now

di = kb.dynamic_input(0, "game_mode")  # dynamic-input pairs (0x31)
di.pair("E", "R")                      # also set E's hall mode to "dynamic_input"
kb.write(di.encode())
```

All of the above reproduce Swarm II's own writes byte for byte (see tests), except
the FN / Game Mode / Easy-Shift layers, which follow the factory data layout
(FN layer remap tested from Linux).
`kb7ctl remap-key 0 J K --layer fn` does a layer remap from the shell.
`kb7.keys.FACTORY_LAYOUT` maps matrix index to factory usage, `kb7.keys.usage()`
and `kb7.keys.matrix_index()` convert names.

## Dial, display, profiles, live data

```python
w = kb.wheel(0)                        # dial actions (0x17)
from kb7 import WheelAction
w.actions[1], w.actions[2] = WheelAction(0x0f, 0x08), WheelAction(0x0e, 0x08)  # PC-side
# type 0x03 = the keyboard acts itself (factory 0x07/0x08 = volume down/up);
# type 0x08 = the dial only reports turns as events (kind "dial", ev.step = +1 / -1),
# so your program decides what a turn does.
kb.write(w.encode())

kb.set_profile_name(0, "Gaming")       # max 19 ASCII chars
kb.set_display(brightness=60, timeout=5)   # 60 %, off after 5 minutes (0 = never)
m = kb.misc()                          # m.screen_brightness, m.screen_timeout

kb.push_mixer([("SystemVolume", 80), ("Firefox", 100)])   # live volume-mixer entries
```

## Live lighting

After the keyboard powers up it only accepts live frames in PC mode:
`kb.start_session()` (about 2 s; `show_lighting()` does it automatically when needed).

`kb7.lighting.key_led("W")` gives the LED grid position of a key (`KEY_LEDS` maps every
matrix index), `BUTTON_LEDS` the six buttons above the keys and `LIGHTBAR_LEDS` the
light bar. Use them with `Frame.set()` for live colours, or with
`kb.set_backlight(p, "custom", colors=frame)` for per-key onboard colours.


```python
kb.solid_color((0, 0, 255))                    # all LEDs blue (one frame)
kb.solid_color((255, 0, 0), seconds=5)         # stream for 5 s (for animations)

from kb7.lighting import Frame, LED_POSITIONS
f = Frame()                                     # 8 x 16 grid, rows top to bottom
f.set(0, 0, (255, 255, 255))                    # row 0, column 0
kb.show_lighting(f)                             # or an iterable of frames, at fps=20
```

One frame is enough: the LEDs keep it until the next frame or a power cycle.
Animations need a program that keeps sending frames (that is what Swarm II does);
after a power cycle the keyboard runs its onboard effect again.
This is the same live stream Swarm II uses for custom colours. `LED_POSITIONS`
lists the grid cells that have an LED (row 6 is the light bar).
`kb7ctl light 0 0 255` does it from the shell.

## Live widgets

```python
kb.place_widget(3, "cpu")                 # cell 3 becomes a CPU widget
kb.push_widget_values([(3, 42)])          # it shows 42
kb.push_widget_values([(3, 7, 2)])        # value 7, shown red (state picks the colour)
```

Values are any integer; send a new one whenever it changes. The optional `state`
sets the widget's colour independently of the value (0 = white/normal, 2 = red on
the CPU widget).
`kb7ctl widget 3 cpu` and `kb7ctl widget-value 3 42` do the same from the shell.

### Tile catalog, including third-party tiles

`kb7.catalog.TILES` lists every tile Swarm II can place whose firmware type is
known: PC performance, shortcuts, Steam, Counter-Strike 2, OBS, Streamlabs and
Discord. Each `Tile` has `name`, `type`, `tile_id`, `size`, `live` and Swarm II's
`app_id`. `kb7ctl tiles` prints the list.

```python
kb.place_widget(5, "cs2_health")          # by name
kb.place_widget(5, 3104)                  # by Swarm II app id (same tile)
kb.place_widget(5, (0x3D, 3))             # by firmware (type, tile id)
kb.push_widget_values([(5, 87)])          # your program supplies the value

from kb7.live import WIDGET_STATUS
kb.place_widget(9, "obs_record")
kb.push_widget_values([(9, 1, 0, WIDGET_STATUS)])   # on/off tiles use kind 0x02
```

On Windows, Swarm II feeds these tiles from the apps (CS2 game-state data,
obs-websocket, Streamlabs, Discord). This driver only talks to the keyboard, so on
Linux your program reads the app and pushes the values. The tile ids for Steam,
eight CS2 tiles and the three Streamlabs tiles were checked against a Swarm II
capture; the rest come from Swarm II's table and have not been placed from Linux
yet. Tapping a third-party tile sends the same tile event as a remapped cell
(`kind == "tile"`, with the cell and down/up), so your program decides what the tap
does (tested from Linux on an OBS Record tile; its status value 0/1 switched the icon). `kb7.catalog.CS2_WEAPONS` is Swarm II's icon order for
the Equipped tile (unverified).

Tiles use 1x1, 2x1 or 3x1 slots on the 3-wide grid; nothing larger exists. For
full-screen pictures use the custom background below.

## Custom background

```python
kb.upload_background("bird.jpg", progress=lambda i, n: print(i, n))   # needs Pillow
```

Any picture is scaled to cover the 480 x 800 portrait screen and centre-cropped;
the picker thumbnail is generated too. Takes about 30 seconds. Afterwards choose the
background on the keyboard's own display settings. Raw data can be passed instead
as `(background_rgb565, thumbnail_rgb565_a8)`; see `kb7.images`.
`kb7ctl background bird.jpg` does the same from the shell.

## Events

Volume-mixer sliders arrive as `kind == "mixer"` events with `row` (entry index of the
last `push_mixer()` list) and `volume` (0-100).


```python
for ev in kb.events():
    if ev.kind == "consumer":   print(ev.pressed)          # ["volume_up"]
    elif ev.kind == "keys":     print(ev.modifiers, ev.usages)   # HID usages held
    elif ev.kind == "vendor":   print(ev.group, ev.code, ev.value)  # tiles with no HID meaning
```

Every physical key press also arrives as `kind == "vendor"` with `group == 2` and
`key` set to its factory label (e.g. "CapsLock"), whatever it is remapped to.
A tap on a remapped cell arrives as `kind == "tile"` with `cell` and `is_down`
(the remapped key itself goes to the OS as a normal keypress).
Touchscreen contact arrives as `kind == "touch"` (`code` 1 down, 0 up) and drags as
`kind == "touch_move"` (`code` = position 0x00-0x20).

`Event` fields: `report_id`, `kind` (`consumer`/`system`/`keys`/`vendor`/`tile`/`touch`/`touch_move`/`unknown`),
`raw`, plus `pressed`, `modifiers`, `usages`, `group`, `code`, `value` depending on kind.
Ordinary keys are also delivered by the kernel as normal keyboard input. Use
`events()` for things the OS ignores (vendor events) or to watch a specific control.

## Errors

All derive from `KB7Error`: `DeviceNotFound`, `ChecksumError`, `ProtocolError`
(wrong size/id, read-back mismatch, unknown block), `NotReady` (no ready reply).

## Lower level

```python
from kb7 import protocol
protocol.BLOCKS            # code -> Block(code, report_id, size, name, sub, confirmed)
protocol.check(report)     # validate; raises
protocol.seal(report)      # recompute length + checksum
protocol.locate_report(r)  # -> (profile, block code)
from kb7 import find_nodes # {role: HidNode(path, role, descriptor)}
```

## Testing without hardware

```python
from kb7 import KB7, FakeTransport
kb = KB7(FakeTransport(blocks={(0, 0xb8): layout_bytes}, globals_={0x16: names_bytes}))
kb.SELECT_DELAY = kb.WRITE_SETTLE = 0
```

`tests/fixtures.json` contains real reports from a stock keyboard.

## Rules for tools built on this

1. Call `kb.backup()` (or `kb7ctl backup`) before your first write.
2. Change reports only through the decoders or `protocol.seal()`, never by hand
   without fixing the checksum.
3. Leave about 200 ms between writes (`write()` already does).
4. Do not run alongside Swarm II on the same keyboard.
