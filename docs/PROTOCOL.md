# KB7 USB protocol

What is known about how the Turtle Beach Command Series KB7 talks to the PC,
worked out by watching Swarm II (in a Windows VM with USB passthrough) through
Linux `usbmon`. Everything here applies to **keyboard firmware 1.41**.

Each section says whether it is **confirmed** (checked against real hardware
behaviour), **decoded** (structure understood, meaning partly guessed) or
**observed** (seen on the wire, not understood).

## 1. USB layout

The keyboard is a small hub with the keyboard behind it:

| Device | ID | Role |
|---|---|---|
| Hub | `10f5:503d` | 4-port hub inside the keyboard (likely also serves the KP7 keypad dock) |
| Keyboard | `10f5:5038` | keys, touchscreen, dial, lighting: one composite HID device |
| Keyboard, controller mode | `10f5:5049` | listed by Swarm II; not examined |

Inside are two microcontrollers: a Sonix SNC7320 (main chip, drives the screen)
and an Artery AT32F423 (reads the Hall-effect switches). Both sit behind the single
`5038` USB device. Firmware updates switch the keyboard to other USB IDs. That is
out of scope for this project.

## 2. HID interfaces of `10f5:5038`

| USB interface | Endpoints | Report descriptor | Driver role |
|---|---|---|---|
| 0 | EP1 IN, EP6 OUT, 64 B | usage page `0xFF90`, 64-byte in/out/feature | `aux`, purpose unknown |
| 1 | EP5 IN, EP13 OUT, 64 B | usage page `0xFF00`, 64-byte in/out/feature | `stream`, see section 7 |
| 2 | EP12 IN, EP15 OUT, 64 B | consumer + system + NKRO keyboard + vendor inputs + `0xFF03` feature reports | `control` |
| 3 | EP14 IN | boot keyboard, 6KRO | `boot`, normal typing |

Linux numbers hidraw nodes unpredictably, so the driver finds them by descriptor
content: the `control` node is the one whose descriptor contains `06 03 FF`.

## 3. Report framing (confirmed)

All configuration lives in vendor **feature reports** on the control interface:

```
[report id] [length] [profile] [payload ...] [sum16]
```

* **length**: total report size in bytes, including the id and checksum. One byte
  for reports up to 255 bytes, two bytes little-endian for larger ones.
* **profile**: 0-4, directly after the length field, in per-profile reports.
  Reports shared by two block codes (0x31, 0x32) have a sub-index byte after it.
* **sum16**: 16-bit sum of every byte before it, little-endian. Verified on all
  21 report types captured.

Exceptions: short status reports `0x05`, `0x06`, `0x09`, `0x0d` carry no checksum.

## 4. Reading and writing (confirmed)

Read a per-profile block:

```
SET_FEATURE 0x05   05 <profile> <block code> 00
(wait ~150 ms, then poll)
GET_FEATURE 0x05   -> 05 01 00 00   means ready
GET_FEATURE <report id for that block>
```

Write a block: `SET_FEATURE` with the complete report. No select or poll is
needed. Swarm II leaves about 200 ms between writes. The ~150 ms per read is the
keyboard's flash latency, not USB bandwidth.

## 5. Block map (firmware 1.41)

Block names come from Swarm II itself: its KB7 module logs "Try to read profile %1
<name> setting..." before each select, and names its defaults the same way
(`default_rapid_trigger_data`, `default_lcd_data`, ...). "Layout" says how much of
each report's content is understood.

Per-profile blocks, in the order Swarm II reads them:

| Code | Report | Size | Swarm II name | Driver name | Layout |
|---|---|---|---|---|---|
| `a0` | `0x20` | 92 | Primary Layer | primary_layer | observed: HID usages in key-matrix order |
| `a2` | `0x22` | 348 | Game Mode Layer | game_mode_layer | observed: 4-byte entries from offset 6, `[usage][kind][flag][type]`; type `7` marks a macro key |
| `a3` | `0x23` | 348 | Easy-Shift Layer | easy_shift_layer | observed: same format |
| `a1` | `0x21` | 348 | FN1 Layer | fn_layer | observed: same format, some kind `08` entries |
| `a5` | `0x26` | 176 | Game Mode per-key Actuation Point | game_mode_actuation | observed: `ff` = use the overall value |
| `a6` | `0x27` | 176 | Easy-Shift per-key Actuation Point | easy_shift_actuation | observed: same |
| `b3` | `0x30` | 180 | Reactap (rapid trigger) | reactap | observed |
| `ab` | `0x2b` | 92 | Game Mode Hall Effect | game_mode_hall_effect | observed: zeros by default |
| `ac` | `0x2c` | 92 | Easy-Shift Hall Effect | easy_shift_hall_effect | observed: zeros by default |
| `a8` | `0x2d` | 16 | Multiple Input Actuation Point | multi_input_actuation | observed: `00 0a 14 1e 00 0a 14 1e` |
| `b0` | `0x11` | 348 | Backlight | backlight | observed |
| `af` | `0x17` | 44 | Wheel Button | wheel_button | observed |
| `b8` | `0x25` | 164 | LCD | screen_layout | **confirmed**, section 6.1 |
| `b9` | `0x29` | 584 | Screen Key | screen_keys | **confirmed**, section 6.2 |
| `b4` | `0x31` | 688 | Game Mode Directional Input | game_mode_directional_input | observed (sub-index byte `00`) |
| `b5` | `0x31` | 688 | Easy-Shift Directional Input | easy_shift_directional_input | observed (sub-index byte `01`) |
| `b6` | `0x32` | 176 | Game Mode Directional Input Actuation Point | game_mode_directional_actuation | observed (sub `00`) |
| `b7` | `0x32` | 176 | Easy-Shift Directional Input Actuation Point | easy_shift_directional_actuation | observed (sub `01`) |

Global reports. Read `0x09` first: a cold GET of other reports can stall (EPIPE).

| Report | Size | Swarm II name | Layout |
|---|---|---|---|
| `0x16` | 104 | Profile Name | **decoded**: five names, 20-byte slots from offset 2, NUL-terminated. Read after `SET 05 [05 00 ba 00]`. Swarm II also writes it ("Write profile name") |
| `0x0d` | 20 | Misc | observed |
| `0x24` | 16 | Overall Actuation Point | observed: e.g. `24 10 0c 0c 0c 0c 0c ...` (one value per profile?) |
| `0x09` | 13 | status | observed: read first by Swarm II, e.g. `09 0d 8d 64 64 00 ff 03 01 00 0f 00 00` |
| `0x06` | 4 | ? | observed: e.g. `06 04 00 05` |

Other reports the KB7 module builds (sizes from its code; contents not studied yet):

| Report | Size | Use |
|---|---|---|
| `0x0e` | 5 | sent at session start: `0e 05 01 00 00` |
| `0xa5` | 4 | sent at session start: `a5 f2 00 00` |
| `0x28` | 308 | live volume-mixer entry (section 6.4) |
| `0x2a` | 17 | unknown |
| `0x2e` | 1044 | macro data, read per macro key |
| `0x35` | 12 | screen cell mode (section 6.3) |
| `0x36` | 8 | one-byte setting command, `36 08 <value> ...` |
| `0x37` | 264 | unknown |
| `0x38` | 520 | unknown |

Swarm II's default-setting list also mentions analog curve, angle snapping, SOCD and
"directional input" (DI) data, which live in the blocks above.

## 6. Touchscreen

The screen is a grid of **cells**, three per row, numbered left to right and top
to bottom from 0. On the stock page 1, cells 0-2 are the row of icon widgets at the
top (lock, snip, volume) and cells 3-11 are the nine key tiles under them. Later
cells hold pages 2 and 3.

### 6.1 Layout, report 0x25 (confirmed)

```
offset 0x00  25 a4 <profile> 00 00 00
offset 0x06  header entry [u16][u16], e.g. 1, 0
offset 0x0a  34 cells of [u16 type][u16 function id], little-endian
offset 0xa2  sum16
```

* **type**: `0` empty, `3` 1x1 key tile, `2` 2x1 key tile. Icon widgets use other
  values (`0x3b`, `0x3e`, `0x48` on the stock top row), not decoded yet.
* **function id** for key tiles: Swarm II's `app_id` minus 1:
  `0x00`-`0x09` digits 0-9, `0x0a` Dot, `0x0b` Print, `0x0c` Scroll Lock,
  `0x0d` Break, `0x0e` Insert, `0x0f` Home, `0x10` End, `0x11` Delete,
  `0x12` Page Up, `0x13` Page Down, `0x14` Plus, `0x15` Minus, `0x16` Num Lock.

Proof: swapping the Print and Insert tiles in Swarm II rewrote only this report,
with exactly the two function ids changed. `ScreenLayout.swap()` reproduces that
write byte for byte.

### 6.2 Remap table, report 0x29 (confirmed for cell 3)

```
offset 0x000  29 48 02 <profile> 00 00 00 00
offset 0x008  one 16-byte entry per cell: [usage] [kind] [00] [label, 13 bytes, NUL-padded]
offset 0x238  trailing bytes (unknown), then sum16 at 0x246
```

Entry for cell `c` is at `0x08 + 16 * c`. `usage` is a HID keyboard usage and
`kind 0x0c` marks a plain key. The factory table is pre-filled with values for
the default tiles. Moving tiles does not update it: it only matters for cells
switched to remap mode (6.3).

### 6.3 Remapping a cell (confirmed: Swarm II on cell 3, this driver on cell 5)

Swarm II remapping cell 3 (top-left key tile on page 1) to Pause/Break sent:

```
SET 0x29  entry for cell 3 changed: 46 0c 00 "PRINT" -> 48 0c 00 "Pause"
SET 0x35  35 0c 01 03 01 00 05 00 00 00 4b 00
keyboard  vendor event 03 00 31 01 03 (acknowledgement)
```

Report 0x35 is `[35][len 0c][01][cell][01][00][05][00 00 00][sum16]`. Only the
cell byte is known for sure. The `01` before the cell may be the page and the `01`
after it the remap mode. The layout (0x25) was **not** changed.

The screen then showed **BRK / REMAP**: the firmware draws the tile from the key
code when it has its own name for that key. For keys it has no name for, the stored
label is shown: F13 (`0x68`) with an empty label gave a **blank** tile, and with the
label `VM` the tile read **VM** (confirmed). Modifiers work too: a cell remapped
to Right Ctrl (`0xe4`) with label `VM` showed **VM** and acted as a real Right Ctrl.
The key itself is sent through the boot-keyboard interface like a normal keypress
(confirmed with `evtest`: `KEY_F13`, scan code `0x70068`), and the control
interface also reports a `0x33` tile event. Pressing it sent Pause through the boot keyboard
interface, plus vendor event `03 00 02 1c 01` / `... 00`.

### 6.4 Live data from the PC (observed)

While running, Swarm II pushed a volume-mixer entry as feature report `0x28`
(308 bytes): `28 34 01 01 00 00` + `"SystemVolume"` at offset 6 + volume `0x64`
at offset 0x2f + sum16. Swarm II's widget list (CPU, RAM, OBS, Discord, CS2 stats,
battery...) suggests other live widgets use similar pushes.

## 7. Interface 1 stream (observed)

With Swarm II running, interface 1 carries a steady 20 frames per second:
six OUT reports per frame, `a1 01 68 01 <60 bytes>` then `a1 02 00 00 <60 bytes>`
through `a1 06`, i.e. 360 bytes per frame (`0x0168`). Each is acknowledged with
`32 0n 00 00`. The data is smooth 8-bit ramps that shift each frame. Probably a
software lighting effect (360 = 120 keys x RGB), not yet confirmed.

Occasional commands on the same channel: `a3 00 01 00 00 0d 5e 00 01 00 5e`,
`a3 00 01 01 02 02`, `a3 00 01 01 02 04 00 00 02 00 00 60`.

## 8. Input events on the control interface (decoded)

| Report | Content |
|---|---|
| `0x01` | consumer, 18 bits: play/pause, stop, previous, next, mute, vol-, vol+, media select, mail, calculator, my computer, search, home, back, forward, stop, refresh, bookmarks |
| `0x02` | system: power down, sleep, wake |
| `0x03` | vendor: `03 00 <group> <code> <value...>`. Group `02`: control press (`01`) / release (`00`), code = control id (`1c` for a remapped cell 3, `80`-`83` for other controls). Group `fa`: touch drag, code = position `00`-`20`. Group `fc`: finger down (`01`) / up (`00`). Group `31`: acknowledgement after config writes. Group `08`: seen once from the device |
| `0x04` | N-key rollover: modifier byte + bitmap of usages from 0x00 (F13-F24 included) |
| `0x33` | remapped-cell tile event: `33 01 <cell> <cell> 00 00 01 <1 press / 0 release> 00 00 00 00`. Seen for cell 5 remapped to F13 by this driver |

The volume dial sends consumer volume up/down. Built-in tiles send ordinary key
reports, so they work on Linux with no driver at all.

## 9. How this was captured

* Windows VM with the keyboard passed through (`virsh attach-device`, USB `hostdev`).
* `sudo modprobe usbmon; sudo tshark -i usbmonN -w capture.pcapng` on the host.
* One action per capture (e.g. "swap two tiles"), then diff the reports.

To help: capture one Swarm II action at a time and diff it against a backup made
with `kb7ctl backup`.
