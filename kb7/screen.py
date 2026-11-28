"""Touchscreen configuration.

The screen is a grid of cells, three per row, numbered left to right and top to
bottom from 0. On the stock page 1, cells 0-2 are the top row of icon widgets and
cells 3-11 are the nine key tiles below them. Later cells belong to pages 2 and 3.

Three reports describe it (firmware 1.41):

  0x25 ScreenLayout  which widget or key sits in each cell             (confirmed)
  0x29 ScreenKeys    key code + label for cells configured as "remap"  (confirmed, cells 3 and 5)
  0x35 cell mode     switches one cell to "remap" so 0x29 is used      (observed once)

Moving built-in tiles only rewrites 0x25. Remapping a cell writes its 0x29 entry
and then a 0x35 command. The firmware names some keys itself (usage 0x48 shows
"BRK / REMAP" whatever the label); for others, such as F13, the stored label is shown.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field

from .protocol import check, seal

LAYOUT_ID, LAYOUT_SIZE, LAYOUT_HEADER_AT, LAYOUT_CELLS_AT = 0x25, 164, 0x06, 0x0A
KEYS_ID, KEYS_SIZE, KEYS_AT, KEY_ENTRY, KEY_CELLS = 0x29, 584, 0x08, 16, 35
CELL_MODE_ID = 0x35
KIND_KEY = 0x0C          # entry kind for a plain keyboard key
MODE_REMAP = 0x01

# Cell types seen so far. 3 and 2 are confirmed; values like 0x3b, 0x3e, 0x48
# appear on the icon widgets in the top row and are not decoded yet.
CELL_SIZES = {3: "1x1", 2: "2x1"}

# Function ids used by built-in keyboard tiles (Swarm II app_id minus 1).
BUILTIN_FUNCTIONS = {
    0x00: "0", 0x01: "1", 0x02: "2", 0x03: "3", 0x04: "4", 0x05: "5",
    0x06: "6", 0x07: "7", 0x08: "8", 0x09: "9", 0x0A: "Dot", 0x0B: "Print",
    0x0C: "Scroll Lock", 0x0D: "Break", 0x0E: "Insert", 0x0F: "Home",
    0x10: "End", 0x11: "Delete", 0x12: "Page Up", 0x13: "Page Down",
    0x14: "Plus", 0x15: "Minus", 0x16: "Num Lock",
}


@dataclass
class Cell:
    type: int        # 0 empty; 3 = 1x1 key tile; 2 = 2x1 key tile; others = widgets
    function: int    # built-in function id for key tiles (see BUILTIN_FUNCTIONS)

    @property
    def name(self) -> str:
        if self.type == 0:
            return "(empty)"
        if self.type not in CELL_SIZES:
            return f"(widget type 0x{self.type:02x})"
        return BUILTIN_FUNCTIONS.get(self.function, f"function 0x{self.function:02x}")


Slot = Cell   # backwards-compatible name from 0.1.0


@dataclass
class ScreenLayout:
    """Report 0x25: what sits in each touchscreen cell, for one profile."""

    profile: int
    header: tuple[int, int]
    cells: list[Cell]
    raw: bytes = field(repr=False)

    @classmethod
    def decode(cls, report: bytes) -> "ScreenLayout":
        check(report, LAYOUT_ID, LAYOUT_SIZE)
        header = struct.unpack_from("<HH", report, LAYOUT_HEADER_AT)
        cells = [Cell(*struct.unpack_from("<HH", report, off))
                 for off in range(LAYOUT_CELLS_AT, LAYOUT_SIZE - 2, 4)]
        return cls(profile=report[2], header=header, cells=cells, raw=bytes(report))

    @property
    def slots(self) -> list[Cell]:
        return self.cells

    def encode(self) -> bytes:
        b = bytearray(self.raw)
        b[2] = self.profile
        for i, c in enumerate(self.cells):
            struct.pack_into("<HH", b, LAYOUT_CELLS_AT + 4 * i, c.type, c.function)
        return seal(b)

    def swap(self, a: int, b: int) -> None:
        self.cells[a], self.cells[b] = self.cells[b], self.cells[a]

    def index_of(self, function: int) -> int:
        for i, c in enumerate(self.cells):
            if c.type in CELL_SIZES and c.function == function:
                return i
        raise KeyError(f"function 0x{function:02x} is not on this layout")


@dataclass
class ScreenKey:
    cell: int        # touchscreen cell this entry belongs to
    usage: int       # HID keyboard usage sent when the remapped tile is pressed
    kind: int        # 0x0c for plain keyboard keys
    label: str       # shown on the tile when the firmware has no own name for the key (max 12)

    @property
    def offset(self) -> int:
        return KEYS_AT + KEY_ENTRY * self.cell


@dataclass
class ScreenKeys:
    """Report 0x29: the remap key code + label for every cell of one profile."""

    profile: int
    entries: list[ScreenKey]
    raw: bytes = field(repr=False)

    @classmethod
    def decode(cls, report: bytes) -> "ScreenKeys":
        check(report, KEYS_ID, KEYS_SIZE)
        entries = []
        for cell in range(KEY_CELLS):
            off = KEYS_AT + KEY_ENTRY * cell
            e = report[off:off + KEY_ENTRY]
            label = e[3:].split(b"\0")[0].decode("ascii", "replace")
            entries.append(ScreenKey(cell, e[0], e[1], label))
        return cls(profile=report[3], entries=entries, raw=bytes(report))

    def used(self) -> list[ScreenKey]:
        return [e for e in self.entries if e.usage or e.kind or e.label]

    def set_key(self, cell: int, usage: int, label: str = "") -> None:
        """Set the remap key and label for a cell (label shown for keys like F13)."""
        e = self.entries[cell]
        e.usage, e.kind, e.label = usage, KIND_KEY, label

    def encode(self) -> bytes:
        b = bytearray(self.raw)
        b[3] = self.profile
        for e in self.entries:
            label = e.label.encode("ascii")
            if len(label) > 12:
                raise ValueError(f"label too long (12 chars max): {e.label!r}")
            off = e.offset
            # Only the label bytes are rewritten up to the terminator, like Swarm II,
            # so stale bytes after it are kept and unchanged entries encode identically.
            b[off] = e.usage
            b[off + 1] = e.kind
            old = bytes(b[off + 3:off + KEY_ENTRY]).split(b"\0")[0]
            if label != old:
                b[off + 3:off + KEY_ENTRY] = label.ljust(13, b"\0")
        return seal(b)


def encode_cell_mode(cell: int, mode: int = MODE_REMAP, page: int = 1, arg: int = 0x05) -> bytes:
    """Report 0x35: switch a cell's mode (observed: page 1, cell 3, remap).

    Captured from Swarm II remapping cell 3 on page 1 of profile 0:
        35 0c 01 03 01 00 05 00 00 00 4b 00
    Only `cell` has been seen to vary with the tile; `page` and `arg` are guesses.
    """
    b = bytearray(12)
    b[0], b[2], b[3], b[4], b[6] = CELL_MODE_ID, page, cell, mode, arg
    return seal(b)
