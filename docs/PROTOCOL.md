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
| `a0` | `0x20` | 92 | Primary Layer | primary_layer | **confirmed**: section 7.1 |
| `a2` | `0x22` | 348 | Game Mode Layer | game_mode_layer | observed: 4-byte entries from offset 6, `[usage][kind][flag][type]`; type `7` marks a macro key |
| `a3` | `0x23` | 348 | Easy-Shift Layer | easy_shift_layer | observed: same format |
| `a1` | `0x21` | 348 | FN1 Layer | fn_layer | observed: same format, some kind `08` entries |
| `a5` | `0x26` | 176 | Game Mode per-key Actuation Point | game_mode_actuation | **confirmed**: section 7.2 |
| `a6` | `0x27` | 176 | Easy-Shift per-key Actuation Point | easy_shift_actuation | same format as `0x26` |
| `b3` | `0x30` | 180 | Reactap (rapid trigger) | reactap | observed |
| `ab` | `0x2b` | 92 | Game Mode Hall Effect | game_mode_hall_effect | **confirmed**: per-key mode, section 7.3 |
| `ac` | `0x2c` | 92 | Easy-Shift Hall Effect | easy_shift_hall_effect | same format as `0x2b` |
| `a8` | `0x2d` | 16 | Multiple Input Actuation Point | multi_input_actuation | observed: `00 0a 14 1e 00 0a 14 1e` |
| `b0` | `0x11` | 348 | Backlight | backlight | partly decoded, section 7.6 |
| `af` | `0x17` | 44 | Wheel Button | wheel_button | **decoded**: section 7.5 |
| `b8` | `0x25` | 164 | LCD | screen_layout | **confirmed**, section 6.1 |
| `b9` | `0x29` | 584 | Screen Key | screen_keys | **confirmed**, section 6.2 |
| `b4` | `0x31` | 688 | Game Mode Directional Input | game_mode_directional_input | **confirmed** (Swarm II calls it "dynamic input"), section 7.4 |
| `b5` | `0x31` | 688 | Easy-Shift Directional Input | easy_shift_directional_input | observed (sub-index byte `01`) |
| `b6` | `0x32` | 176 | Game Mode Directional Input Actuation Point | game_mode_directional_actuation | observed (sub `00`) |
| `b7` | `0x32` | 176 | Easy-Shift Directional Input Actuation Point | easy_shift_directional_actuation | observed (sub `01`) |

Global reports. Read `0x09` first: a cold GET of other reports can stall (EPIPE).

| Report | Size | Swarm II name | Layout |
|---|---|---|---|
| `0x16` | 104 | Profile Name | **confirmed**: five names, 20-byte slots from offset 2, NUL-terminated. Read after `SET 05 [05 00 ba 00]`. Renaming writes the whole report with the slot zero-filled |
| `0x0d` | 20 | Misc | bytes 2-3 follow screen timeout / brightness; **no checksum**; section 7.7 |
| `0x24` | 16 | Overall Actuation Point | **confirmed**: one byte per profile at `2 + profile`, factory `0x0c` |
| `0x09` | 13 | status | observed: read first by Swarm II, e.g. `09 0d 8d 64 64 00 ff 03 01 00 0f 00 00` |
| `0x06` | 4 | ? | observed: e.g. `06 04 00 05` |

Other reports the KB7 module builds (sizes from its code; contents not studied yet):

| Report | Size | Use |
|---|---|---|
| `0x0e` | 5 | sent at session start: `0e 05 01 00 00` |
| `0xa5` | 4 | sent at session start: `a5 f2 00 00` |
| `0x28` | 308 | live volume mixer (section 6.4) |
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
offset 0x008  one 16-byte entry per cell: [usage] [kind] [00] [label, NUL-padded]
              (Swarm II writes labels of up to 10 characters; the last byte of each
              entry is a tag for the next cell, 01 before a macro tile)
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
a two-letter label the tile showed that label (confirmed). Modifiers work too: a cell
remapped to Right Ctrl (`0xe4`) with a label showed the label and acted as a real
Right Ctrl.
The key itself is sent through the boot-keyboard interface like a normal keypress
(confirmed with `evtest`: `KEY_F13`, scan code `0x70068`), and the control
interface also reports a `0x33` tile event. Pressing it sent Pause through the boot keyboard
interface, plus vendor event `03 00 02 1c 01` / `... 00`.

Macro tiles work the same way but with kind `07` in the 0x29 entry and mode `03` in
0x35. Swarm II placing a macro on cell 2 sent:

```
SET 0x29  cell 2 entry: 00 07 00 "T AWP weap"   (the byte before the entry became 01)
SET 0x35  35 0c 03 02 01 00 05 00 02 00 4e 00
```

General 0x35 layout: `[35][0c][mode][cell][01][00][05][00][tile id][00][sum16]`, mode
`01` = remapped key, `03` = macro. The keyboard then shows the cell as type `05` in
0x25. The macro's key sequence is **not** sent to the keyboard: tapping the tile sends
an event and Swarm II plays the macro on the PC through its virtual HID driver
(the KB7 entry in Swarm II's device list has `VirtualHID=1`). On first use Swarm II
installed that driver, which briefly disconnected the keyboard.

### 6.4 Live data from the PC (confirmed)

Swarm II keeps the screen's volume mixer current with feature report `0x28`
(308 bytes): `28 34 01 <count> 00`, then 43-byte entries `[index][name, 41 bytes ASCII]
[volume 0-100]`, then sum16. Seen with one entry ("SystemVolume") and two
("SystemVolume", "Mozilla Firefox"). The keyboard answers with vendor event
`03 00 31 00 ...`.

Moving a slider in the keyboard's mixer sends input report
`33 00 00 06 00 00 03 <volume 0-100> ...` (master) or
`33 00 03 07 00 <row> 03 <volume> ...` (app; row = entry index in the last 0x28
report, so 1, 2, ...) on the control interface, continuously while dragging. The PC sets the volume and later sends an updated 0x28.

The keyboard does not take the level shown on the master slider from 0x28: it
takes it from an `a3` message on interface 1 with one global entry,
`a3 00 01 | 00 00 0d <vol> 00 01 00 <vol> 00` (Swarm II sends it with its current
volume, e.g. `5e` = 94; tested from Linux); byte 8 is 1 while not muted.
App rows (from Swarm II's code; it sent `00 03 0e 00 64 64 ...` for three apps):
`a3 00 01 00 <count> 0e`, then per app `00 <level> <level>` in 0x28 row order.

### 6.5 Live widgets (confirmed, tested from Linux)

Widgets such as CPU usage are placed like custom tiles, with report 0x35 carrying the
widget type in the type byte:

```
35 0c 01 <cell> 01 00 <type> 00 00 00 <sum16>
```

Types seen: CPU `3a`, RAM `41`, GPU temperature `37`, countdown `46`, media controls
`45` (3x1). The factory top row uses `3b` (lock), `3e` (screenshot) and `48` (volume).

Byte 8 is a tile id that picks one tile inside a family type. Swarm II's own
table (app id → type, id) gives the families below; the full list is
`kb7/catalog.py`. Checked against capture 12: Steam, the eight CS2 tiles shown,
and the three Streamlabs tiles.

| Family | Type | Tile ids |
|---|---|---|
| Steam | `42` | 0 |
| Counter-Strike 2 | `3d` | Played 0, RoundsWon 1, RoundsLost 2, Health 3, Armour 5, Equipped 7, KDA 8, Ammo 10 |
| OBS | `43` | Stream 0, Pause Record 1, Record 2, Filter 3, Profile 4, (3410) 5, Scene 6, ScreenShot 7, Studio Mode 9 |
| OBS launcher | `4b` | 0 |
| Streamlabs | `44` | Stream 0, Record 1, Save Replay 2 |
| Discord | `36` | Join/Leave Voice 1, Mute Mic 2, Mute Audio 3, Push To Talk 4, Switch Channels 8 |
| PC functions | `05` | remap 0, hotkey 1, macro 2, file 3, folder 4, website 5, app 6 |

Tapping a placed third-party tile sends report `0x33` tile events
(`33 01 <cell> <cell> 00 00 01 <1 down / 0 up>`), the same as a remapped cell;
the keyboard does nothing else by itself (tested: OBS Record on cell 9).

Not found yet: Discord launcher, CS2 Headshot / Weapons / Armour Display, OBS
Share Screen. The CS2 ids are not app id − 3100 (Health is 3, not 4).

The PC then sends the values over **interface 1**, about once a second and only when
something changed, as unacknowledged 64-byte messages:

```
a3 00 <count>  then per widget:  01 <cell> 0b <state> 00 <value, u32 LE>
```

Up to 6 widgets per message. Captured: `a3 00 03 | 01 00 0b 00 00 02.. | 01 02 0b 00 00 23..
| 01 01 0b 00 00 14..` = CPU 2 % (cell 0), GPU 35 °C (cell 2), RAM 20 % (cell 1). A
10-second countdown on cell 3 sent values 10 to 0 with `state` rising 0 to 4.
The colour is set by `state`, not by the value (tested from Linux on a CPU widget:
value 10 with state 2 showed red, value 99 with state 0 showed white).
Kind `02` instead of `0b` is sent to on/off tiles (value 0 to an idle Streamlabs
Stream tile, and to cell 2 in earlier captures); kind `04` appeared once on the media tile, and messages starting
`a3 00 01 00 ...` (e.g. `00 00 0d 5e 00 01 00 5e`, `00 03 0e 00 64 64`) are other
updates not decoded yet.

### 6.6 Background image upload (confirmed)

Setting a custom background in Swarm II streamed the image over **interface 1**
(the 64-byte OUT channel, report-less), not as feature reports:

```
a5 00                          start
repeat per 4096-byte sector:
  a5 f1                        begin sector
  a5 3e <62 bytes>  x66        data packets: a5 <length> <data>
  a5 04 <4 bytes>              last 4 bytes of the sector
  a5 f2                        end sector
a5 02 <2 bytes>                final partial data
a5 ff                          end
```

The device answers each packet on the IN endpoint before the next is sent: `ff ff ...`
for data, the packet's first two bytes echoed for `a5 <target>`, `f1`, `f2` and `ff`.
`f2` takes about 30 ms (sector written to flash).

Two transfers make one background:

| Target | Content | Size |
|---|---|---|
| `a5 00` | the background: raw **480 x 800 portrait RGB565 little-endian** | 768,000 bytes |
| `a5 40` | thumbnail for the keyboard's background picker: **142 x 148**, RGB565 plane followed by an 8-bit alpha plane (all `ff`), centre crop of the background | 63,048 bytes |

The upload only stores the picture. It is then selected on the keyboard itself, in
its own display settings (the keyboard then reports vendor event `03 00 31 04 ...`).
Swarm II waits 5 s between the two transfers. An upload interrupted by a restart left
the stored background unusable until a complete upload replaced it. The driver's packet generator reproduces Swarm II's
12,941-packet background transfer exactly.

## 7. Keys, actuation, lighting and dial

Every physical key has a **matrix index** 0-84. The factory Primary layer (0x20)
lists the HID usage of each index, which serves as the key map:

```
29 1f 39 64 3b 21 07 06 3e 25 0c 05 40 27 0f 37 43 2a 28 e4 3a 2b 04 1d 3c 22 09
19 3f 17 0b 11 41 2d 33 38 44 2f e5 50 35 14 16 e0 3d 08 0a e2 23 1c 0d 10 42 12
34 e6 45 30 52 51 1e 1a e1 e3 20 15 1b 2c 24 18 0e 36 26 13 32 65 2e 31 f1 4f 8a
87 8b 88 89
```

(e.g. index 0 = Esc `29`, 2 = Caps Lock `39`, 45 = E, 61 = W, 65 = R, 70 = K, 78 = Fn `f1`.)
Every key press also produces vendor event `03 00 02 <index> <1/0>`.

### 7.1 Primary layer, report 0x20 (confirmed)

`20 5c <profile> 00 00`, then 85 bytes: the usage each key sends, by matrix index,
then sum16. Remapping K to L in Swarm II changed byte `5 + 70` from `0e` to `0f`;
F8 to F7 changed byte `5 + 32` from `41` to `40`.

The FN1, Game Mode and Easy-Shift layers (0x21, 0x22, 0x23) hold 85 4-byte entries
at `8 + 4 * index`: `[code][kind][00][00]`. Kinds from factory data and captures:
`0c` HID key usage, `00` disabled (Win key in Game Mode and Easy-Shift), `06` the FN
key, `07` macro, `08` keyboard-internal function (FN layer: arrows, Win lock, lighting
keys), `0a` Easy-Shift (Caps Lock in Game Mode). Factory FN layer: F4-F12 send
navigation keys (`46`-`4e`). Editing kind `0c` entries is tested from Linux (FN + J remapped
to K on the FN layer).

### 7.1b Reactap, report 0x30 (layout guessed)

`30 b4 <profile> 00 00 00 00 00`, then two bytes per key at `8 + 2 * index`; factory
holds `(index, 00)` for every key. Swarm II binds a "second key" to a key, so a pair
probably points each key at the other. Read-only in the driver until a capture
confirms it. Swarm II has no polling-rate setting for this keyboard; the only
polling-rate control is a touchscreen tile whose type is not known.

### 7.2 Per-key actuation, reports 0x26 / 0x27 (confirmed, tested from Linux)

`26 b0 <profile> 00`, then two bytes per key at `4 + 2 * index`, `ff ff` = use the
profile's overall value (0x24). Setting W in Swarm II wrote `0d 0d` at 0x7e (W = 61).
The overall value is per profile in report 0x24 at `2 + profile` (factory `0c`;
setting it in Swarm II wrote `10`). Units are probably 0.1 mm (factory 1.2 mm).

### 7.3 Per-key Hall-effect mode, reports 0x2b / 0x2c (confirmed, tested from Linux)

`2b 5c <profile> 00 00`, then one byte per key at `5 + index`: `00` normal,
`01` rapid trigger (set for W), `05` dynamic input (set for E).

### 7.4 Dynamic input, report 0x31 (confirmed once)

`31 b0 02 <profile> <sub>` (sub 0 = Game Mode, 1 = Easy-Shift), then 85 8-byte entries
from offset 8: `[usage][0c][00][partner usage][00][param][00][00]`. Pairing E with R
made E's entry `08 0c 00 15 00 06 00 00` (and E's 0x2b mode `05`). Report 0x32 holds the
matching dynamic-input actuation points (not exercised yet).

### 7.5 Dial / wheel, report 0x17 (decoded)

`17 2c <profile> 00 ...`, 4-byte action entries `[code][type][00][00]` from offset 8.
Factory entries 1 and 2 are `07 03` and `08 03` (volume down / up). Choosing "change
tracks" made them `0f 08` and `0e 08`. Type `03` actions are performed by the keyboard
(it sends consumer volume keys). Type `08` actions are performed by the PC: with them
the dial only reports turns as vendor events `03 00 cc 01` (right) / `03 00 cc ff`
(left), and Swarm II skips the track itself (confirmed by writing it from Linux). Other entries (factory `04 03`, `02 03`, `03 03`,
`0b 08`, `01 08`, `08 0b`) belong to the dial button and action bar.

### 7.6 Backlight, report 0x11 (confirmed)

This is the onboard effect, shown when no program is streaming lighting
(section 8). The length field is 2 bytes (`5c 01` = 348).

`11 5c 01 <profile> <mode> <speed> <brightness> <?> 01 00`. Swarm II captures:
effects from Swarm II's table: `01` Fully Lit (static), `06` Snake, `07` Breath,
`08` Heartbeat, `09` AIMO, `0a` Colorwave (factory), `0b` Custom (per-key),
`11` Fade FX, `12` Ripple. Snake and Heartbeat confirmed by capture.
Speed slider 0 -> `01`, 100 -> `0b` (factory `06`). Brightness slider 0 -> `00`,
100 -> `63` (factory `32`, `64` also seen). Colours (confirmed with Fully Lit set to green, blue and white): after the
10-byte header come 7 rows of 48 bytes, `[16 red][16 green][16 blue]`, the same grid
as the live stream in section 8 (rows 0-5 keys, row 6 light bar), then sum16. Swarm
II writes only the LED positions and leaves the other bytes unchanged.

Byte 7 (`09`/`0b` seen) is unknown. The factory Colorwave report holds a
gradient in the colour rows.

### 7.7 Display settings, report 0x0d (confirmed)

`0d 14 <timeout> <brightness> 00 0f 64 00 ...` (20 bytes, no checksum).
`timeout` is minutes, 0 = never (Swarm II offers 0 to 30). `brightness` is tens of
percent: Swarm II 20 % sent `02`, 60 % `06`, 100 % `0a`. Factory is `00 08`.
Swarm II writes the whole report and waits for status `05 01 00 00`. Bytes 5-6
(`0f 64`) did not change and are unknown.

## 8. Live lighting stream, interface 1 (confirmed)

Custom RGB colours in Swarm II are not stored in the keyboard: Swarm II streams
frames to the LEDs about 20 times a second over interface 1. A frame is 360 bytes in
six 64-byte OUT reports:

```
a1 01 68 01 <60 bytes>     68 01 = 0x0168 = 360, the frame length
a1 02 00 00 <60 bytes>
...
a1 06 00 00 <60 bytes>
```

Each report is acknowledged on the IN endpoint with `32 0n 00 00 ...`.

The frame is rows of 48 bytes, `[16 x red][16 x green][16 x blue]`, plain 0-255 values,
giving a 16-column LED grid. Painting everything one colour (blue, green, red at 255
in Swarm II) lights these positions:

```
row 0  #############.##     row 4  ####.#####.#..##
row 1  ################     row 5  ###########.....
row 2  ################     row 6  ##########......   (light bar)
row 3  ######.##.######     row 7  (half row, unused)
```

94 LEDs in all. Swarm II fades between colours over a few frames, but a single
frame is enough: the LEDs keep its colours after the stream stops (tested from
Linux with one blue frame).

At power-up the keyboard runs its own onboard effect (report 0x11). Once frames are
streamed it shows only the stream and freezes on the last frame when the stream
stops; Swarm II's default animated effect is such a PC-side stream. Unplugging the
keyboard brings the onboard effect back. Other
messages on this channel: `a3 00 01 ...` commands (e.g. `a3 00 01 00 00 0d 5e 00 01
00 5e`, sent periodically; `a3 00 01 00 03 0e 00 64 64` after a display change), and
the background upload (6.6) and live widget values (6.5).

The onboard lighting modes in report 0x11 (section 7.6) are a separate mechanism.

### 8.1 Which LED is which key

Swarm II ships tables that give every key an id and every id a red-byte offset in
the 360-byte frame (`offset // 48` = row, `offset % 48` = column). Combined with its
matrix-index list (three typos fixed: F4, F6 and `'`), this gives `KEY_LEDS` in
`kb7/lighting.py`. All 78 US keys land on lit grid positions and the 7 ISO/Intl
keys on unlit ones; the remaining 16 LEDs are the six buttons above the keys
(row 5, columns 5-10: previous, next, game mode, profile, mic mute, light off) and
the 10-LED light bar (row 6). The same grid is used by the onboard report 0x11.

### 8.2 PC mode (report 0x0e, confirmed)

After a power-up the keyboard refuses lighting frames (`32 ff` or no answer) until
the PC sends feature report `0e 05 01 00 00`. About 1.8 s later the keyboard
confirms with vendor event `03 00 31 20 xx xx xx 00`; Swarm II then sends a volume
mixer report (0x28) and starts streaming. The mode lasts until the next power-up.
If the keyboard misses a packet it keeps expecting that packet number and answers
`32 ff` to everything else. Swarm II always sends all six packets of a frame anyway;
the keyboard accepts again once the numbers line up, and the next frame is normal.
Stopping a frame halfway (and retrying packet 1) keeps it refusing forever and has
been seen to make it restart.
`KB7.start_session()` / `kb7ctl session` do the start-up; `show_lighting()` calls it
by itself when the first frame is refused.

## 9. Input events on the control interface (decoded)

| Report | Content |
|---|---|
| `0x01` | consumer, 18 bits: play/pause, stop, previous, next, mute, vol-, vol+, media select, mail, calculator, my computer, search, home, back, forward, stop, refresh, bookmarks |
| `0x02` | system: power down, sleep, wake |
| `0x03` | vendor: `03 00 <group> <code> <value...>`. Group `02`: press (`01`) / release (`00`); codes 0-84 are physical keys by matrix index (section 7), higher codes other controls (`1c` for a remapped cell 3, `80`-`83`). Group `cc`: dial step when set to a PC-side action (`01` right, `ff` left). Group `fa`: touch drag, code = position `00`-`20`. Group `fc`: finger down (`01`) / up (`00`). Group `31`: acknowledgement after config writes. Group `08`: seen once from the device |
| `0x04` | N-key rollover: modifier byte + bitmap of usages from 0x00 (F13-F24 included) |
| `0x33` | remapped-cell tile event: `33 01 <cell> <cell> 00 00 01 <1 press / 0 release> 00 00 00 00`. Seen for cell 5 remapped to F13 by this driver |

The volume dial sends consumer volume up/down. Built-in tiles send ordinary key
reports, so they work on Linux with no driver at all.

## 10. How this was captured

* Windows VM with the keyboard passed through (`virsh attach-device`, USB `hostdev`).
* `sudo modprobe usbmon; sudo tshark -i usbmonN -w capture.pcapng` on the host.
* One action per capture (e.g. "swap two tiles"), then diff the reports.

To help: capture one Swarm II action at a time and diff it against a backup made
with `kb7ctl backup`.
