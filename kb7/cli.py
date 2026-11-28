"""kb7ctl: backup, restore and inspect a KB7 from the command line."""
from __future__ import annotations

import argparse
import json
import sys

from . import KB7, KB7Error, find_nodes
from .protocol import BLOCKS


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="kb7ctl", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("nodes", help="show the hidraw nodes found for the keyboard")
    sub.add_parser("info", help="profile names and global status reports")
    d = sub.add_parser("dump", help="print one block as hex")
    d.add_argument("profile", type=int)
    d.add_argument("block", help="block code (e.g. b8) or name (e.g. screen_layout)")
    s = sub.add_parser("screen", help="decode the touchscreen layout and key table")
    s.add_argument("profile", type=int, nargs="?", default=0)
    b = sub.add_parser("backup", help="save every block of every profile to a JSON file")
    b.add_argument("file")
    r = sub.add_parser("restore", help="write blocks back from a backup file")
    r.add_argument("file")
    r.add_argument("--profile", type=int, action="append", help="limit to profile(s)")
    r.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    m = sub.add_parser("remap", help="EXPERIMENTAL: make a screen cell send a key")
    m.add_argument("profile", type=int)
    m.add_argument("cell", type=int, help="cell number (0-2 top icons, 3-11 key tiles on page 1)")
    m.add_argument("usage", help="HID keyboard usage, e.g. 0x48 (Pause) or 0x68 (F13)")
    m.add_argument("label", nargs="?", default="")
    m.add_argument("--yes", action="store_true")
    k = sub.add_parser("remap-key", help="make a physical key send another key (Primary layer)")
    k.add_argument("profile", type=int)
    k.add_argument("key", help="physical key by factory label, e.g. CapsLock, K, F8")
    k.add_argument("to", help="key to send, e.g. Esc, L, F13, 0x68")
    k.add_argument("--layer", default="primary", choices=["primary", "fn", "game_mode", "easy_shift"])
    k.add_argument("--yes", action="store_true")
    g = sub.add_parser("background", help="upload a custom screen background (needs Pillow)")
    g.add_argument("picture", help="any image file; scaled and centre-cropped to 480x800")
    li = sub.add_parser("light", help="set all LEDs to one colour (live, like Swarm II)")
    li.add_argument("r", type=int); li.add_argument("g", type=int); li.add_argument("b", type=int)
    li.add_argument("--seconds", type=float, default=0, help="keep streaming this long")
    fr = sub.add_parser("factory-reset", help="restore factory settings (firmware 1.41)")
    fr.add_argument("--profile", type=int, action="append", help="limit to profile(s)")
    fr.add_argument("--yes", action="store_true")
    bl = sub.add_parser("backlight", help="onboard lighting effect: show or set mode/speed/brightness")
    bl.add_argument("--profile", type=int, default=0)
    bl.add_argument("--mode", help="fully_lit, snake, breath, heartbeat, aimo, colorwave, custom, fade_fx, ripple, or a number")
    bl.add_argument("--speed", type=int, help="1-11")
    bl.add_argument("--brightness", type=int, help="0-100")
    bl.add_argument("--color", help="r,g,b for every LED, e.g. 0,255,0")
    dp = sub.add_parser("display", help="screen brightness (20-100) and timeout (minutes, 0 = never)")
    dp.add_argument("--brightness", type=int)
    dp.add_argument("--timeout", type=int)
    sub.add_parser("session", help="switch the keyboard to PC mode (needed for live lighting after power-up)")
    sub.add_parser("tiles", help="list every tile the driver can place (kb7.catalog)")
    wg = sub.add_parser("widget", help="put a tile in a screen cell (see 'kb7ctl tiles')")
    wg.add_argument("cell", type=int)
    wg.add_argument("type", help="tile name (cpu, cs2_health, obs_record, ...) or type number")
    wg.add_argument("tile_id", type=lambda x: int(x, 0), nargs="?", help="tile id (default from the catalog)")
    wv = sub.add_parser("widget-value", help="show a value on a live widget")
    wv.add_argument("cell", type=int)
    wv.add_argument("value", type=int)
    wv.add_argument("state", type=int, nargs="?", default=0)
    wv.add_argument("--kind", type=lambda x: int(x, 0), default=0x0B,
                    help="entry kind: 0x0b number (default), 0x02 on/off status")
    sub.add_parser("listen", help="print decoded input events until Ctrl+C")
    a = ap.parse_args(argv)

    if a.cmd == "tiles":
        from .catalog import TILES
        for t in TILES:
            live = "live" if t.live else ""
            print(f"{t.name:26} type 0x{t.type:02x} id {t.tile_id:<3} {t.size}  {live:4}  {t.group}: {t.label}")
        return 0

    if a.cmd == "nodes":
        for role, n in find_nodes().items():
            print(f"{role:8} {n.path}")
        return 0

    with KB7() as kb:
        if a.cmd == "info":
            for i, name in enumerate(kb.profile_names()):
                print(f"profile {i}: {name}")
        elif a.cmd == "dump":
            blk = int(a.block, 16) if all(c in "0123456789abcdefABCDEF" for c in a.block) else a.block
            print(kb.read_block(a.profile, blk).hex(" "))
        elif a.cmd == "screen":
            layout, keys = kb.screen_layout(a.profile), kb.screen_keys(a.profile)
            print("cells (layout):")
            for i, c in enumerate(layout.cells):
                if c.type:
                    print(f"  {i:2}: {c.name} (type 0x{c.type:02x}, id 0x{c.function:02x})")
            print("remap table:")
            for e in keys.used():
                print(f"  cell {e.cell:2}: usage 0x{e.usage:02x} kind 0x{e.kind:02x} {e.label!r}")
        elif a.cmd == "backup":
            data = kb.backup(progress=lambda p, c: print(f"  profile {p} block {c:02x}", file=sys.stderr))
            with open(a.file, "w") as f:
                json.dump({"device": "10f5:5038", "blocks": data}, f, indent=1)
            print(f"saved {len(data)} reports to {a.file}")
        elif a.cmd == "restore":
            with open(a.file) as f:
                data = json.load(f)["blocks"]
            profiles = a.profile or range(5)
            if not a.yes and input(f"Write changed blocks for profiles {list(profiles)}? [y/N] ").lower() != "y":
                return 1
            written = kb.restore(data, profiles=profiles)
            print("wrote:", ", ".join(written) or "nothing (already identical)")
        elif a.cmd == "remap":
            usage = int(a.usage, 0)
            if not a.yes and input(f"EXPERIMENTAL: remap profile {a.profile} cell {a.cell} to usage "
                                   f"0x{usage:02x}? Make a backup first. [y/N] ").lower() != "y":
                return 1
            kb.remap_cell(a.profile, a.cell, usage, a.label)
            print("done")
        elif a.cmd == "remap-key":
            from .keys import usage as _u
            if not a.yes and input(f"Remap {a.key} -> {a.to} on profile {a.profile}, {a.layer} layer? [y/N] ").lower() != "y":
                return 1
            layer = kb.primary_layer(a.profile) if a.layer == "primary" else kb.layer(a.profile, a.layer)
            layer.remap(a.key, a.to)
            kb.write(layer.encode())
            print(f"done: {a.key} now sends 0x{_u(a.to):02x}")
        elif a.cmd == "background":
            import os
            if not os.path.isfile(a.picture):
                print(f"kb7ctl: no such file: {a.picture}", file=sys.stderr)
                return 2
            kb.upload_background(a.picture, progress=lambda i, n: print(
                f"\r  {i * 100 // n:3d}%", end="", file=sys.stderr, flush=True))
            print("\nuploaded. Choose it in the keyboard's display settings.")
        elif a.cmd == "light":
            kb.solid_color((a.r, a.g, a.b), seconds=a.seconds)
            print("sent")
        elif a.cmd == "factory-reset":
            profiles = a.profile or range(5)
            if not a.yes and input(f"Reset profiles {list(profiles)} to factory settings? [y/N] ").lower() != "y":
                return 1
            written = kb.factory_reset(profiles)
            print("reset:", ", ".join(written) or "nothing (already factory)")
        elif a.cmd == "backlight":
            if any(x is not None for x in (a.mode, a.speed, a.brightness, a.color)):
                mode = int(a.mode, 0) if a.mode and a.mode[0].isdigit() else a.mode
                color = tuple(int(x) for x in a.color.split(",")) if a.color else None
                kb.set_backlight(a.profile, mode, a.speed, a.brightness, color)
            b = kb.backlight(a.profile)
            print(f"profile {a.profile}: {b.mode_name}, speed {b.speed}, brightness {b.brightness}")
        elif a.cmd == "session":
            print("PC mode on" if kb.start_session() else "no confirmation from the keyboard")
        elif a.cmd == "display":
            if a.brightness is not None or a.timeout is not None:
                kb.set_display(a.brightness, a.timeout)
            m = kb.misc()
            print(f"brightness {m.screen_brightness} %, timeout "
                  + (f"{m.screen_timeout} min" if m.screen_timeout else "never"))
        elif a.cmd == "widget":
            kb.place_widget(a.cell, int(a.type, 0) if a.type[0].isdigit() else a.type, a.tile_id)
            print("placed")
        elif a.cmd == "widget-value":
            kb.push_widget_values([(a.cell, a.value, a.state, a.kind)])
            print("sent")
        elif a.cmd == "listen":
            print("listening; Ctrl+C to stop")
            try:
                for ev in kb.events():
                    detail = ev.pressed if ev.kind in ("consumer", "system") else (
                        f"cell {ev.cell} {'down' if ev.is_down else 'up'}" if ev.kind == "tile" else
                        f"row {ev.row} volume {ev.volume}" if ev.kind == "mixer" else
                        f"step {ev.step:+d}" if ev.kind == "dial" else
                        f"mods={ev.modifiers} usages={[hex(u) for u in ev.usages]}" if ev.kind == "keys" else
                        (f"key {ev.key} {'down' if ev.value[0] else 'up'}" if ev.key else
                         f"group=0x{ev.group:02x} code=0x{ev.code:02x} value={ev.value.hex(' ')}") if ev.group is not None else
                        ev.raw.hex(" "))
                    print(f"{ev.kind:8} {detail}", flush=True)
            except KeyboardInterrupt:
                pass
    return 0


def run() -> int:
    try:
        return main()
    except KB7Error as e:
        print(f"kb7ctl: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(run())
