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

Per-profile blocks, in the order Swarm II reads them. Sizes include id and checksum.

| Code | Report | Size | Name in driver | Status |
|---|---|---|---|---|
| `a0` | `0x20` | 92 | key_order | observed: list of HID usages in matrix order |
| `a2` | `0x22` | 348 | keymap_22 | observed: 4-byte entries `[usage][0c][00 00]` |
| `a3` | `0x23` | 348 | keymap_23 | observed: same format |
| `a1` | `0x21` | 348 | keymap_21 | observed: same format, some entries type `08` (likely Fn layer) |
| `a5` | `0x26` | 176 | unknown_26 | observed: all `ff` on default profiles |
| `a6` | `0x27` | 176 | unknown_27 | observed: all `ff` on default profiles |
| `b3` | `0x30` | 180 | led_index | observed: sequential u16 values 0, 1, 2, ... |
| `ab` | `0x2b` | 92 | unknown_2b | observed: zeros |
| `ac` | `0x2c` | 92 | unknown_2c | observed: zeros |
| `a8` | `0x2d` | 16 | unknown_2d | observed: `00 0a 14 1e 00 0a 14 1e` |
| `b0` | `0x11` | 348 | unknown_11 | observed: ramps such as `10 1c 22 29 2f 3b ...` (lighting or analog curves?) |
| `af` | `0x17` | 44 | unknown_17 | observed |
| `b8` | `0x25` | 164 | screen_layout | **confirmed**, section 6.1 |
| `b9` | `0x29` | 584 | screen_keys | **decoded**, section 6.2 |
| `b4`/`b5` | `0x31` | 688 | unknown_31 (sub 0/1) | observed: 8-byte entries starting with a HID usage |
| `b6`/`b7` | `0x32` | 176 | unknown_32 (sub 0/1) | observed: repeating `0c 05` pairs (actuation / rapid-trigger depths?) |

Global reports. Read `0x09` first: a cold GET of other reports can stall (EPIPE).

| Report | Size | Status |
|---|---|---|
| `0x16` | 104 | **decoded**: five profile names, 20-byte slots from offset 2, NUL-terminated. Needs `SET 05 [05 00 ba 00]` first, otherwise the keyboard stalls the request |
| `0x09` | 13 | observed: status, read first by Swarm II, e.g. `09 0d 8d 64 64 00 ff 03 01 00 0f 00 00` |
| `0x06` | 4 | observed: e.g. `06 04 00 05` |
| `0x0d` | 20 | observed |
| `0x24` | 16 | observed |

Swarm II also writes these at session start (meaning unknown):
`SET 0x0e: 0e 05 01 00 00` and `SET 0xa5: a5 f2 00 00`.

## 6. Touchscreen

### 6.1 Page layout, report 0x25 (confirmed)

```
offset 0x00  25 a4 <profile> 00 00 00
offset 0x06  4 x u32 page header, e.g. 1, 0x3b, 0x3e, 0x48 (unknown)
offset 0x16  35 slots of [u16 type][u16 function id], little-endian
offset 0xa2  sum16
```

* **type**: `0` empty, `3` 1x1 tile, `2` 2x1 tile. Other values appear in unused
  trailing slots and are not understood.
* **function id**: Swarm II's `app_id` minus 1 for built-in keyboard tiles:
  `0x00`-`0x09` digits 0-9, `0x0a` Dot, `0x0b` Print, `0x0c` Scroll Lock,
  `0x0d` Break, `0x0e` Insert, `0x0f` Home, `0x10` End, `0x11` Delete,
  `0x12` Page Up, `0x13` Page Down, `0x14` Plus, `0x15` Minus, `0x16` Num Lock.

Proof: swapping the Print and Insert tiles in Swarm II wrote this report with
exactly two bytes changed (the two function ids). `ScreenLayout.swap()` reproduces
that write byte for byte.

### 6.2 Key table, report 0x29 (decoded)

```
offset 0x000  29 48 02 <profile> 00 00 00 00
offset 0x008  35 entries of 16 bytes: [usage] [kind] [00] [label, 13 bytes ASCII, NUL-padded]
offset 0x238  trailing bytes (unknown), then sum16 at 0x246
```

Default profile 0, matching the default screen:

```
46 PRINT  47 SCR LK  48 BREAK  49 INS  4a HOME  4b PGUP  4c DEL  4d END  4e PGDOWN
5f 7  60 8  61 9  5c 4  5d 5  5e 6  59 1  5a 2  5b 3  63 .
```

`usage` is a standard HID keyboard usage and `kind 0x0c` marks a plain key.
Swapping tiles did **not** change this report, so how entries map to slots is
still unknown. Remapped or custom tiles are expected to live here (not yet captured).

### 6.3 Live data from the PC (observed)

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
| `0x03` | vendor: `03 00 <group> <code> <value...>`. Seen: group `02` codes `80`-`83` with value `01` press / `00` release; group `31` and `08` from the device itself |
| `0x04` | N-key rollover: modifier byte + bitmap of usages from 0x00 (F13-F24 included) |
| `0x33` | vendor, 11 bytes, not seen yet |

The volume dial sends consumer volume up/down. Built-in tiles send ordinary key
reports, so they work on Linux with no driver at all.

## 9. How this was captured

* Windows VM with the keyboard passed through (`virsh attach-device`, USB `hostdev`).
* `sudo modprobe usbmon; sudo tshark -i usbmonN -w capture.pcapng` on the host.
* One action per capture (e.g. "swap two tiles"), then diff the reports.

To help: capture one Swarm II action at a time and diff it against a backup made
with `kb7ctl backup`.
