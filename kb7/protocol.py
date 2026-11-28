"""Report framing, checksums and the block map (firmware 1.41).

Every configuration report looks like:

    [report_id] [length] [profile] [...payload...] [sum16 LE]

* length is the total report size in bytes, including id and checksum. It is
  one byte for reports up to 255 bytes and two bytes (little endian) above.
* profile (0-4) follows the length field in per-profile reports.
* sum16 is the 16-bit sum of every preceding byte, stored little endian.

Reading a per-profile block:
    SET_FEATURE 0x05 [05, profile, block_code, 00]
    poll GET_FEATURE 0x05 until it returns [05 01 00 00]  (~150 ms)
    GET_FEATURE <report_id>

Writing: SET_FEATURE with the complete report. No select step is needed.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass

from .errors import ChecksumError, ProtocolError


@dataclass(frozen=True)
class Block:
    code: int          # selector written to report 0x05
    report_id: int     # report that returns the data
    size: int          # total report size in bytes
    name: str
    sub: int | None = None   # index byte after the profile byte, when two codes share an id
    confirmed: bool = False  # meaning verified on real hardware


# Per-profile blocks, in the order Swarm II reads them.
BLOCKS: dict[int, Block] = {b.code: b for b in [
    Block(0xA0, 0x20, 92,  "key_order"),
    Block(0xA2, 0x22, 348, "keymap_22"),
    Block(0xA3, 0x23, 348, "keymap_23"),
    Block(0xA1, 0x21, 348, "keymap_21"),
    Block(0xA5, 0x26, 176, "unknown_26"),
    Block(0xA6, 0x27, 176, "unknown_27"),
    Block(0xB3, 0x30, 180, "led_index"),
    Block(0xAB, 0x2B, 92,  "unknown_2b"),
    Block(0xAC, 0x2C, 92,  "unknown_2c"),
    Block(0xA8, 0x2D, 16,  "unknown_2d"),
    Block(0xB0, 0x11, 348, "unknown_11"),
    Block(0xAF, 0x17, 44,  "unknown_17"),
    Block(0xB8, 0x25, 164, "screen_layout", confirmed=True),
    Block(0xB9, 0x29, 584, "screen_keys", confirmed=True),
    Block(0xB4, 0x31, 688, "unknown_31", sub=0),
    Block(0xB5, 0x31, 688, "unknown_31", sub=1),
    Block(0xB6, 0x32, 176, "unknown_32", sub=0),
    Block(0xB7, 0x32, 176, "unknown_32", sub=1),
]}

BLOCK_BY_NAME: dict[str, Block] = {}
for _b in BLOCKS.values():
    BLOCK_BY_NAME.setdefault(_b.name if _b.sub is None else f"{_b.name}_{_b.sub}", _b)

# Device-wide reports, in a safe read order (0x09 first, as Swarm II does).
GLOBALS: dict[int, tuple[int, str]] = {
    0x09: (13, "status_09"),
    0x06: (4, "unknown_06"),
    0x0D: (20, "unknown_0d"),
    0x24: (16, "unknown_24"),
    0x16: (104, "profile_names"),
}

# Globals that the keyboard only returns after a select (it stalls otherwise).
GLOBAL_SELECT: dict[int, int] = {
    0x16: 0xBA,   # SET 05 [05 00 ba 00] before GET 0x16
}

PROFILES = range(5)
SELECT_ID = 0x05


def header_len(size: int) -> int:
    """Bytes before the profile byte: id + 1- or 2-byte length."""
    return 3 if size > 255 else 2


def checksum(data: bytes) -> int:
    return sum(data) & 0xFFFF


def verify(report: bytes) -> bool:
    if len(report) < 4:
        return False
    return checksum(report[:-2]) == struct.unpack_from("<H", report, len(report) - 2)[0]


def seal(report: bytes | bytearray) -> bytes:
    """Return a copy with the length field and trailing checksum recomputed."""
    b = bytearray(report)
    n = len(b)
    if n > 255:
        struct.pack_into("<H", b, 1, n)
    else:
        b[1] = n
    struct.pack_into("<H", b, n - 2, checksum(b[:-2]))
    return bytes(b)


def check(report: bytes, report_id: int | None = None, size: int | None = None) -> bytes:
    """Validate id, length field, size and checksum; return the report."""
    if report_id is not None and report[0] != report_id:
        raise ProtocolError(f"expected report 0x{report_id:02x}, got 0x{report[0]:02x}")
    if size is not None and len(report) != size:
        raise ProtocolError(f"report 0x{report[0]:02x}: expected {size} bytes, got {len(report)}")
    n = len(report)
    declared = struct.unpack_from("<H", report, 1)[0] if n > 255 else report[1]
    if declared != n:
        raise ProtocolError(f"report 0x{report[0]:02x}: length field {declared} != {n}")
    if not verify(report):
        raise ChecksumError(f"report 0x{report[0]:02x}: bad checksum")
    return report


def profile_of(report: bytes) -> int:
    return report[header_len(len(report))]


def locate_report(report: bytes) -> tuple[int, int] | None:
    """Map a per-profile report to (profile, block_code), or None for globals."""
    rid, n = report[0], len(report)
    candidates = [b for b in BLOCKS.values() if b.report_id == rid and b.size == n]
    if not candidates:
        return None
    hl = header_len(n)
    profile = report[hl]
    if len(candidates) > 1:
        sub = report[hl + 1]
        candidates = [b for b in candidates if b.sub == sub] or candidates
    return profile, candidates[0].code
