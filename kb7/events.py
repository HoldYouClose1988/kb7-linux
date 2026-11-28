"""Decoding of input reports from the control interface.

Report ids (firmware 1.41):
  0x01  consumer control: 18 one-bit media/app keys (dial, media keys, some tiles)
  0x02  system control: power down / sleep / wake
  0x03  vendor event, 7 bytes: [00][group][code][value...]. Groups seen:
          0x02  tile / control press: code = control id, value[0] 1 press, 0 release
                (remapped cell 3 sent code 0x1c; other controls sent 0x80-0x83)
          0xfa  touchscreen drag: code = position (0x00-0x20), value = [?, 0x4e]
          0xfc  touchscreen contact: code 1 = finger down, 0 = finger up
          0x31  acknowledgement from the keyboard after some config writes
  0x04  N-key-rollover keyboard: modifier byte + bitmap of usages 0x00-0x97
  0x33  remapped-cell tile event, 11 bytes:
        33 01 <cell> <cell> 00 00 01 <pressed> 00 00 00 00
        (seen for cell 5 remapped to F13: pressed 1 on touch, 0 on release)
"""
from __future__ import annotations

from dataclasses import dataclass

CONSUMER_BITS = [
    "play_pause", "stop", "previous", "next", "mute", "volume_down", "volume_up",
    "media_select", "mail", "calculator", "my_computer", "search", "home",
    "back", "forward", "browser_stop", "refresh", "bookmarks",
]
SYSTEM_BITS = ["power_down", "sleep", "wake_up"]
MODIFIERS = ["lctrl", "lshift", "lalt", "lmeta", "rctrl", "rshift", "ralt", "rmeta"]


@dataclass
class Event:
    report_id: int
    kind: str                 # consumer | system | keys | vendor | tile | touch | touch_move | unknown
    raw: bytes
    pressed: list[str] | None = None     # consumer/system: active controls
    modifiers: list[str] | None = None   # keys
    usages: list[int] | None = None      # keys: HID keyboard usages held down
    group: int | None = None             # vendor
    code: int | None = None              # vendor
    value: bytes | None = None           # vendor
    cell: int | None = None              # tile: touchscreen cell
    is_down: bool | None = None          # tile: True on press, False on release


def _bits(data: bytes, names: list[str]) -> list[str]:
    out = []
    for i, n in enumerate(names):
        if data[i // 8] >> (i % 8) & 1:
            out.append(n)
    return out


def decode(report: bytes) -> Event:
    rid = report[0]
    if rid == 0x01 and len(report) >= 4:
        return Event(rid, "consumer", report, pressed=_bits(report[1:], CONSUMER_BITS))
    if rid == 0x02 and len(report) >= 2:
        return Event(rid, "system", report, pressed=_bits(report[1:], SYSTEM_BITS))
    if rid == 0x03 and len(report) >= 4:
        group = report[2]
        kind = {0xFA: "touch_move", 0xFC: "touch"}.get(group, "vendor")
        return Event(rid, kind, report, group=group, code=report[3], value=report[4:])
    if rid == 0x04 and len(report) >= 3:
        mods = [m for i, m in enumerate(MODIFIERS) if report[1] >> i & 1]
        usages = [(i - 2) * 8 + bit for i in range(2, len(report))
                  for bit in range(8) if report[i] >> bit & 1]
        return Event(rid, "keys", report, modifiers=mods, usages=usages)
    if rid == 0x33 and len(report) >= 8:
        return Event(rid, "tile", report, cell=report[2], is_down=bool(report[7]))
    return Event(rid, "unknown", report)
