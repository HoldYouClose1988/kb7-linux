# kb7 API guide

A compact reference for writing programs against the `kb7` library. It is
written so a person or an AI assistant can build tools on it without reading the
source. Python 3.9+, Linux only, no third-party dependencies.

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
KB7(transport)               # or pass a transport (HidrawTransport(path) / FakeTransport)
```

| Method | Returns | Notes |
|---|---|---|
| `kb.read_block(profile, block)` | `bytes` | `block` = code (`0xb8`), name (`"screen_layout"`) or `Block`. Validated. ~0.2 s each. |
| `kb.write(report, verify=True)` | `None` | full per-profile report; validated, then read back and compared |
| `kb.read_global(report_id)` | `bytes` | `0x16`, `0x09`, `0x06`, `0x0d`, `0x24` |
| `kb.backup(progress=None)` | `dict[str, str]` | every block of all 5 profiles, hex strings. ~20 s. |
| `kb.restore(backup, profiles=range(5), blocks=None, only_changed=True)` | `list[str]` | writes only blocks that differ |
| `kb.profile_names()` | `list[str]` | 5 names |
| `kb.screen_layout(profile)` | `ScreenLayout` | touchscreen page layout |
| `kb.screen_keys(profile)` | `ScreenKeys` | key code + label table (experimental) |
| `kb.events(timeout=None)` | iterator of `Event` | blocks; stops after `timeout` s of silence |
| `kb.push_mixer_entry(name, volume)` | `None` | experimental live screen data |

Profiles are numbered 0-4. Profile names come from `profile_names()`.

## ScreenLayout

```python
lay = kb.screen_layout(0)
lay.slots                  # list[Slot]; Slot(type, function), .name e.g. "Insert"
lay.index_of(0x0e)         # slot index of a function id
lay.swap(i, j)             # move tiles
lay.slots[i] = Slot(3, 0x0f)   # put Home (1x1) in slot i
kb.write(lay.encode())     # encode() fixes the checksum
```

Function ids (built-in keyboard tiles): `0x00`-`0x09` digits, `0x0a` Dot,
`0x0b` Print, `0x0c` Scroll Lock, `0x0d` Break, `0x0e` Insert, `0x0f` Home,
`0x10` End, `0x11` Delete, `0x12` Page Up, `0x13` Page Down, `0x14` Plus,
`0x15` Minus, `0x16` Num Lock. Slot types: `0` empty, `3` 1x1, `2` 2x1.

## ScreenKeys (experimental)

```python
keys = kb.screen_keys(0)
for e in keys.used():
    print(e.offset, hex(e.usage), e.label)    # e.g. 0x38 0x46 PRINT
e.usage, e.label = 0x68, "VM"                 # F13, max 12 ASCII chars
kb.write(keys.encode())
```

How entries map to on-screen slots is not confirmed yet. Back up first.

## Events

```python
for ev in kb.events():
    if ev.kind == "consumer":   print(ev.pressed)          # ["volume_up"]
    elif ev.kind == "keys":     print(ev.modifiers, ev.usages)   # HID usages held
    elif ev.kind == "vendor":   print(ev.group, ev.code, ev.value)  # tiles with no HID meaning
```

`Event` fields: `report_id`, `kind` (`consumer`/`system`/`keys`/`vendor`/`unknown`),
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
