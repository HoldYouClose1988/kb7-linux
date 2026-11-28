"""Decoding of input reports from the control interface.

Report ids (firmware 1.41):
  0x01  consumer control: 18 one-bit media/app keys (dial, media keys, some tiles)
  0x02  system control: power down / sleep / wake
  0x03  vendor event, 7 bytes: [00][group][code][value...]. Tiles and controls that
        have no standard HID meaning arrive here, e.g. group 0x02 codes 0x80-0x83
        with value 1 on press and 0 on release.
  0x04  N-key-rollover keyboard: modifier byte + bitmap of usages 0x00-0x97
  0x33  vendor event, 11 bytes (not observed yet)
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
    kind: str                 # "consumer" | "system" | "vendor" | "keys" | "unknown"
    raw: bytes
    pressed: list[str] | None = None     # consumer/system: active controls
    modifiers: list[str] | None = None   # keys
    usages: list[int] | None = None      # keys: HID keyboard usages held down
    group: int | None = None             # vendor
    code: int | None = None              # vendor
    value: bytes | None = None           # vendor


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
        return Event(rid, "vendor", report, group=report[2], code=report[3], value=report[4:])
    if rid == 0x04 and len(report) >= 3:
        mods = [m for i, m in enumerate(MODIFIERS) if report[1] >> i & 1]
        usages = [(i - 2) * 8 + bit for i in range(2, len(report))
                  for bit in range(8) if report[i] >> bit & 1]
        return Event(rid, "keys", report, modifiers=mods, usages=usages)
    return Event(rid, "unknown", report)
