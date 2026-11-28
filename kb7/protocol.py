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


# Per-profile blocks, in the order Swarm II reads them. Names come from Swarm II's
# own log messages and default-setting names ("Try to read profile %1 ... setting").
# `confirmed` means the field layout has been verified on hardware, not just the name.
BLOCKS: dict[int, Block] = {b.code: b for b in [
    Block(0xA0, 0x20, 92,  "primary_layer"),
    Block(0xA2, 0x22, 348, "game_mode_layer"),
    Block(0xA3, 0x23, 348, "easy_shift_layer"),
    Block(0xA1, 0x21, 348, "fn_layer"),
    Block(0xA5, 0x26, 176, "game_mode_actuation"),
    Block(0xA6, 0x27, 176, "easy_shift_actuation"),
    Block(0xB3, 0x30, 180, "reactap"),
    Block(0xAB, 0x2B, 92,  "game_mode_hall_effect"),
    Block(0xAC, 0x2C, 92,  "easy_shift_hall_effect"),
    Block(0xA8, 0x2D, 16,  "multi_input_actuation"),
    Block(0xB0, 0x11, 348, "backlight"),
    Block(0xAF, 0x17, 44,  "wheel_button"),
    Block(0xB8, 0x25, 164, "screen_layout", confirmed=True),
    Block(0xB9, 0x29, 584, "screen_keys", confirmed=True),
    Block(0xB4, 0x31, 688, "game_mode_directional_input", sub=0),
    Block(0xB5, 0x31, 688, "easy_shift_directional_input", sub=1),
    Block(0xB6, 0x32, 176, "game_mode_directional_actuation", sub=0),
    Block(0xB7, 0x32, 176, "easy_shift_directional_actuation", sub=1),
]}

BLOCK_BY_NAME: dict[str, Block] = {b.name: b for b in BLOCKS.values()}

# Device-wide reports, in a safe read order (0x09 first, as Swarm II does).
GLOBALS: dict[int, tuple[int, str]] = {
    0x09: (13, "status"),
    0x06: (4, "unknown_06"),
    0x0D: (20, "misc"),
    0x24: (16, "overall_actuation"),
    0x16: (104, "profile_names"),
}

# Reports Swarm II knows about that this driver does not read yet (id: size, name).
# Found in COMMAND_KB7's setting code; meaning from its default-setting names.
KNOWN_UNREAD: dict[int, tuple[int, str]] = {
    0x0E: (5, "session / mode command"),
    0x28: (308, "live volume-mixer entry"),
    0x2A: (17, "unknown (default with profile names / analog curve)"),
    0x2E: (1044, "macro data (per macro key)"),
    0x35: (12, "screen cell mode"),
    0x36: (8, "one-byte setting command"),
    0x37: (264, "unknown"),
    0x38: (520, "unknown"),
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
