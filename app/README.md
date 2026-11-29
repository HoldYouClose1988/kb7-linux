# KB7 app for Linux

A settings window (`kb7-app`) and a background service (`kb7d`) for the Turtle Beach
KB7, built on the driver in this repository. GTK 3, Python, no other dependencies
(Pillow for background pictures).

## Install

```bash
git clone https://github.com/HoldYouClose1988/kb7-linux
cd kb7-linux && ./install.sh
```

Or download `kb7-linux-<version>.tar.gz` from the
[Releases](https://github.com/HoldYouClose1988/kb7-linux/releases) page, extract it
and run `./install.sh` inside.

The installer:
- installs missing packages with apt (python3-gi, GTK 3, python3-pil)
- installs into `~/.local`: a **KB7 Keyboard** menu entry and the `kb7-app`, `kb7d`
  and `kb7ctl` commands. They run the driver straight from your checkout, so
  `git pull` updates the driver; run `./install.sh` again to update the app itself.
  (From a release tarball, extract the new one and run its `./install.sh`.)
- adds the udev rule so you don't need root (asks for sudo once)
- sets up the service as a systemd user unit, starts it, and starts it at login

`./uninstall.sh` removes it again (it asks before deleting your settings or the
udev rule). Settings live in `~/.config/kb7/config.json`. To try the window without
a keyboard: `KB7_FAKE=1 kb7-app`.

Tested on Linux Mint 22 (Cinnamon, PipeWire) with keyboard firmware 1.41.

## The window

| Page | What you can do |
|---|---|
| Keys & layers | Click a key on the picture to remap it on the primary, FN, Game Mode or Easy-Shift layer, disable it, give it its own actuation point or rapid trigger; overall actuation; make the dial run commands |
| Lighting | Onboard effect (9 effects, speed, brightness, one colour); per-key colours: select keys, the light bar or the buttons above the keys (several at once), paint, then save as the onboard Custom effect or stream them live; live effects (solid, breathing, rainbow wave, colour cycle) |
| Touchscreen | Brightness and timeout; all tiles on the 3 screen pages: key tiles, command tiles, widgets and app tiles from a categorised picker, built-in key tiles; drag a tile onto another to swap, right-click to delete; live data and a tap command per tile; background upload; the volume mixer switch |
| Profiles & backup | Rename profiles, back up and restore to a file, factory reset |
| Service | Start, stop, start at login, status and log |

## The service

`kb7d` runs in the background and:
- feeds live tiles: CPU, RAM, CPU and GPU temperature, GPU usage, microphone mute
  state, or the number any shell command prints; optional colour change above a limit
- runs commands when command tiles or app tiles are tapped, or the dial is turned
- shows this PC's audio in the keyboard's volume mixer (master plus every playing
  app, kept in sync both ways: the keyboard's sliders set the PC volumes)
- streams live lighting (it switches the keyboard to PC mode first, as Swarm II does)
- waits while the keyboard is unplugged or unavailable and picks it up again when
  it comes back

The **This PC → Mic mute** tile toggles the default microphone with `pactl` and turns
green while muted.

## Things to know

- Live lighting and the onboard effect don't show at the same time: once anything
  has streamed colours, the onboard effect comes back only after the keyboard is
  unplugged and plugged in again. Set live lighting to Off to use the onboard one.
- Solid and per-key live colours are sent only when they change (the keyboard keeps
  the last frame); animated effects stream at 20 frames a second, adjustable on the
  Service page if key presses get lost.
- The keyboard can miss a key press while it redraws a tile, so the service only
  sends a widget when its value changes (CPU and GPU ignore wobble under 3 %) and
  refreshes all of them once a minute. Fewer live widgets means fewer redraws.
- Only one program should stream lighting at a time (the service, Swarm II,
  or `kb7ctl light`).
- App tiles (Discord, OBS, Streamlabs…) only report the release of a tap; key and
  command tiles report press and release.
- Macros are not stored on the keyboard; use a command tile instead.
