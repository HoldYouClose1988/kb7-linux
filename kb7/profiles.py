"""Profile names (global report 0x16). Decode only; writing has not been observed."""
from __future__ import annotations

from .protocol import check

NAMES_ID, NAMES_SIZE, NAME_AT, NAME_STRIDE, NAME_MAX = 0x16, 104, 2, 20, 19


def decode_profile_names(report: bytes) -> list[str]:
    check(report, NAMES_ID, NAMES_SIZE)
    names = []
    for p in range(5):
        off = NAME_AT + p * NAME_STRIDE
        names.append(report[off:off + NAME_MAX].split(b"\0")[0].decode("ascii", "replace"))
    return names
