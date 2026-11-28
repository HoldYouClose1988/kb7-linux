"""Touchscreen configuration: page layout (report 0x25) and key table (report 0x29).

Status (firmware 1.41):
  * ScreenLayout is confirmed. Swapping two tiles in Swarm II changed exactly the
    two slot ids this class exposes, and nothing else.
  * ScreenKeys decodes correctly (labels and key codes match the screen), but how
    its entries map to slots is not known yet. Treat writes to it as experimental.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field

from .protocol import check, seal

LAYOUT_ID, LAYOUT_SIZE, LAYOUT_SLOTS_AT = 0x25, 164, 0x16
KEYS_ID, KEYS_SIZE, KEYS_AT, KEY_ENTRY = 0x29, 584, 0x08, 16

# Slot size types seen so far. 3 and 2 are confirmed; others are unverified.
SLOT_SIZES = {3: "1x1", 2: "2x1"}

# Function ids used by built-in keyboard tiles (Swarm II app_id minus 1).
BUILTIN_FUNCTIONS = {
    0x00: "0", 0x01: "1", 0x02: "2", 0x03: "3", 0x04: "4", 0x05: "5",
    0x06: "6", 0x07: "7", 0x08: "8", 0x09: "9", 0x0A: "Dot", 0x0B: "Print",
    0x0C: "Scroll Lock", 0x0D: "Break", 0x0E: "Insert", 0x0F: "Home",
    0x10: "End", 0x11: "Delete", 0x12: "Page Up", 0x13: "Page Down",
    0x14: "Plus", 0x15: "Minus", 0x16: "Num Lock",
}


@dataclass
class Slot:
    type: int        # 0 = empty; 3 = 1x1 tile; 2 = 2x1 tile
    function: int    # built-in function id (see BUILTIN_FUNCTIONS)

    @property
    def name(self) -> str:
        if self.type == 0:
            return "(empty)"
        if self.type not in SLOT_SIZES:
            return f"(unknown slot type {self.type})"
        return BUILTIN_FUNCTIONS.get(self.function, f"function 0x{self.function:02x}")


@dataclass
class ScreenLayout:
    """Report 0x25: which tile sits in each touchscreen slot for one profile."""

    profile: int
    slots: list[Slot]
    raw: bytes = field(repr=False)

    @classmethod
    def decode(cls, report: bytes) -> "ScreenLayout":
        check(report, LAYOUT_ID, LAYOUT_SIZE)
        slots = [Slot(*struct.unpack_from("<HH", report, off))
                 for off in range(LAYOUT_SLOTS_AT, LAYOUT_SIZE - 2, 4)]
        return cls(profile=report[2], slots=slots, raw=bytes(report))

    def encode(self) -> bytes:
        b = bytearray(self.raw)
        b[2] = self.profile
        for i, s in enumerate(self.slots):
            struct.pack_into("<HH", b, LAYOUT_SLOTS_AT + 4 * i, s.type, s.function)
        return seal(b)

    def swap(self, a: int, b: int) -> None:
        self.slots[a], self.slots[b] = self.slots[b], self.slots[a]

    def index_of(self, function: int) -> int:
        for i, s in enumerate(self.slots):
            if s.type and s.function == function:
                return i
        raise KeyError(f"function 0x{function:02x} is not on this layout")


@dataclass
class ScreenKey:
    offset: int      # byte offset of this entry inside report 0x29
    usage: int       # HID keyboard usage sent when the tile is pressed
    kind: int        # 0x0c for plain keyboard keys
    label: str       # text shown on the tile (max 13 ASCII chars)


@dataclass
class ScreenKeys:
    """Report 0x29: key code + label entries for touchscreen tiles (experimental)."""

    profile: int
    entries: list[ScreenKey]
    raw: bytes = field(repr=False)

    @classmethod
    def decode(cls, report: bytes) -> "ScreenKeys":
        check(report, KEYS_ID, KEYS_SIZE)
        entries = []
        for off in range(KEYS_AT, KEYS_SIZE - KEY_ENTRY, KEY_ENTRY):
            e = report[off:off + KEY_ENTRY]
            label = e[3:].split(b"\0")[0].decode("ascii", "replace")
            entries.append(ScreenKey(off, e[0], e[1], label))
        return cls(profile=report[3], entries=entries, raw=bytes(report))

    def used(self) -> list[ScreenKey]:
        return [e for e in self.entries if e.usage or e.kind or e.label]

    def encode(self) -> bytes:
        b = bytearray(self.raw)
        b[3] = self.profile
        for e in self.entries:
            label = e.label.encode("ascii")
            if len(label) > 12:
                raise ValueError(f"label too long (12 chars max): {e.label!r}")
            b[e.offset:e.offset + KEY_ENTRY] = (
                bytes([e.usage, e.kind, 0]) + label.ljust(13, b"\0"))
        return seal(b)
