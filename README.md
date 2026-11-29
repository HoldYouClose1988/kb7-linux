# kb7-linux

An unofficial Linux driver library for the **Turtle Beach Command Series KB7**
(USB `10f5:5038`), the TKL Hall-effect keyboard with a 4.3" touchscreen.

It talks to the keyboard directly through Linux `hidraw`, with no Swarm II and no
Windows. Two parts:

- **The driver** (`kb7/`, `kb7ctl`): a Python library for everything the keyboard
  accepts. Build your own tools on it, or point your AI assistant at
  [`docs/API.md`](docs/API.md) and [`docs/PROTOCOL.md`](docs/PROTOCOL.md).
- **The app** ([`app/`](app/README.md)): a GTK settings window and a background
  service built on the driver, a Linux stand-in for Swarm II. Install with
  `./install.sh`.

> Not affiliated with or endorsed by Turtle Beach. Use at your own risk.
> This project contains no Turtle Beach software, firmware or artwork, and it
> never flashes firmware. Use Swarm II for firmware updates.

## Features

**Keys**
- Remap any key on all four layers (primary, FN, Game Mode, Easy-Shift), or disable it
- Per-key and overall actuation points, rapid trigger
- Dial: keep it as volume, or run your own commands on turns

**Touchscreen**
- **Command tiles**: tap a tile to run any shell command (lock the screen, open
  btop, open an app, run a script…)
- Key tiles: any key, with your own label (F13–F24 for hotkeys, modifiers, …)
- Live widgets fed from Linux: CPU / RAM / GPU usage, CPU and GPU temperature,
  mic mute state, or any number a shell command prints; optional colour change
  above a limit
- App tiles (Steam, CS2, OBS, Streamlabs, Discord) that you can drive yourself
- Volume mixer: shows the PC's master volume and every playing app; the
  keyboard's sliders set the volumes, and PC changes show up on the keyboard
- Mic mute tile that toggles and shows the PC microphone
- Arrange tiles by drag and drop, delete them, restore built-in tiles
- Custom background picture, screen brightness and timeout

**Lighting**
- Onboard effects (9 effects, speed, brightness) stored on the keyboard
- Per-key colours: pick keys, the light bar and the top buttons, paint them,
  save to the keyboard or stream them live
- Live effects streamed from Linux (solid, breathing, rainbow, colour cycle)

**Everything else**
- 5 profiles: rename, back up to a file, restore, factory reset
- Input events: dial turns, tile taps, mixer sliders, per-key presses
- GTK settings window and a background service that reconnects by itself,
  with a one-command installer (udev rule, menu entry, systemd user service)
- A documented protocol and Python API to build your own tools

## Status (keyboard firmware 1.41)

| Feature | State |
|---|---|
| Find the keyboard, read every config block, backup/restore | working |
| Touchscreen layout (move/swap built-in tiles) | working, write confirmed |
| Remap a touchscreen cell to any key | working (tested: cell 5 -> F13), experimental beyond page 1 |
| Profile names | read |
| Dial, media keys, tile presses, touch, vendor events | decoded |
| Volume mixer: app list, master and app levels, slider events | working, tested |
| PC mode (needed for live lighting after power-up) | working, tested (`kb7ctl session`) |
| Remap physical keys (Primary layer) | working, tested |
| Remap keys on the FN / Game Mode / Easy-Shift layers | working, tested (FN layer) |
| Reactap key pairs | read-only, layout guessed |
| Per-key and overall actuation, rapid trigger | working, tested |
| Dynamic input pairing | matches Swarm II's writes, not yet tested from Linux |
| Dial actions (onboard or as raw PC events), profile names | working, tested |
| Live widgets (CPU, RAM, GPU temp, countdown) with your own values | working, tested |
| Third-party tiles (Steam, CS2, OBS, Streamlabs, Discord): place and feed values | ids from Swarm II's table; Steam, CS2, Streamlabs checked against a capture |
| Display brightness / timeout | decoded (`kb7ctl display`) |
| Per-LED RGB lighting, key to LED map | working, tested (one frame sticks) |
| Onboard lighting (0x11): effect, speed, brightness, per-key colours | working (`kb7ctl backlight`) |
| Custom background image | working, tested (pick it on the keyboard afterwards) |
| Macros | played by Swarm II on the PC, not stored on the keyboard |

The library has only been tested on firmware 1.41. Check yours with
`lsusb -v -d 10f5:5038 | grep bcdDevice`.

## Install

```bash
git clone https://github.com/HoldYouClose1988/kb7-linux && cd kb7-linux
# pure Python, no dependencies (Pillow only for `background`): run from the folder
# with `python3 -m kb7.cli ...`
pipx install .                      # or install the kb7ctl command (Debian/Mint: apt install pipx)
sudo cp udev/70-kb7.rules /etc/udev/rules.d/
sudo udevadm control --reload && sudo udevadm trigger
```

Or install the app, which sets up the driver, the udev rule, `kb7ctl`, a menu entry
and the background service in one go (see [`app/README.md`](app/README.md)).
From a clone, or from the `kb7-linux-<version>.tar.gz` on the
[Releases](https://github.com/HoldYouClose1988/kb7-linux/releases) page:

```bash
cd kb7-linux && ./install.sh
```

## Quick start

```bash
kb7ctl backup kb7-backup.json   # do this first
kb7ctl info                     # profile names
kb7ctl screen 0                 # touchscreen cells + remap table, profile 0
kb7ctl remap 0 3 0x68           # touchscreen cell 3 sends F13
kb7ctl remap-key 0 CapsLock Esc # physical Caps Lock sends Esc
kb7ctl background picture.jpg   # custom screen background (needs Pillow)
kb7ctl light 0 0 255            # all LEDs blue (switches to PC mode first if needed)
kb7ctl backlight --mode ripple  # onboard effect
kb7ctl listen                   # dial, tiles, media keys as they happen
kb7ctl restore kb7-backup.json  # undo anything
kb7ctl factory-reset            # back to factory settings (firmware 1.41)
```

```python
from kb7 import KB7

with KB7() as kb:
    layout = kb.screen_layout(0)
    layout.swap(layout.index_of(0x0B), layout.index_of(0x0E))   # Print <-> Insert
    kb.write(layout.encode())                                    # verified by read-back
```

## Safety

* Every report is checked (id, size, length field, checksum) before it is sent.
* `KB7.write()` reads the block back and raises if the keyboard did not store it.
* Per-profile configuration blocks are written in full and verified. Of the global
  reports only display settings, overall actuation, profile names and PC mode are
  written. Firmware and bootloader modes are out of scope.
* Run `kb7ctl backup` before writing anything.

## Contributing

Captures from other firmware versions, or from the KB5 / KP7 / MC-series, are very
welcome. `docs/PROTOCOL.md` explains how the protocol was worked out. Please do not
submit Swarm II binaries, firmware images, or captures of firmware updates.

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
