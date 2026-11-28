"""Data the PC pushes to the screen while it runs (experimental).

Only one message type has been observed so far: Swarm II sending a volume-mixer
entry through feature report 0x28. The encoder reproduces that capture byte for
byte, but other fields of the report are not understood yet.
"""
from __future__ import annotations

from .protocol import seal

MIXER_ID, MIXER_SIZE, MIXER_NAME_AT, MIXER_NAME_MAX, MIXER_VOLUME_AT = 0x28, 308, 6, 40, 0x2F


def encode_mixer_entry(name: str, volume: int, index: int = 1) -> bytes:
    """Build a single-entry report 0x28, e.g. ("SystemVolume", 100). See settings.encode_mixer."""
    from .settings import encode_mixer
    return encode_mixer([(name, volume)])


# ---- widget values (stream interface, "a3" messages) -------------------------

WIDGET_NUMBER = 0x0B         # entry kind for numeric widgets (CPU %, temperature, countdown)
WIDGET_STATUS = 0x02         # on/off status tiles; Swarm II sends value 0 to an idle
                             # Streamlabs Stream tile (cell 9 in capture 12)
WIDGET_PROGRESS = 0x04       # seen on the media tile only; layout not decoded
WIDGET_PACKET = 64
WIDGET_ENTRY = 9
WIDGET_MAX = (WIDGET_PACKET - 3) // WIDGET_ENTRY   # 6 entries per message


def encode_widget_values(values) -> bytes:
    """One 64-byte message updating up to 6 screen widgets.

    `values` is a list of (cell, value) or (cell, value, state) tuples. Format:
        a3 00 <count>, then per widget: 01 <cell> 0b <state> 00 <value u32 LE>
    `state` selects the widget's status image (0 normal); a countdown sent 1-4 as
    it ran down. Captured: CPU 2 % on cell 0, GPU 35 C on cell 2, RAM 20 % on cell 1:
        a3 00 03 01 00 0b 00 00 02 00 00 00 01 02 0b 00 00 23 00 00 00 01 01 0b 00 00 14 ...
    A 4-tuple (cell, value, state, kind) sets the kind byte; Swarm II sends
    kind 0x02 to status tiles: a3 00 01 01 09 02 00 00 00 00 00 00
    """
    values = list(values)
    if not 1 <= len(values) <= WIDGET_MAX:
        raise ValueError(f"1 to {WIDGET_MAX} widget values per message")
    b = bytearray(WIDGET_PACKET)
    b[0], b[2] = 0xA3, len(values)
    for i, v in enumerate(values):
        v = tuple(v) + (0, WIDGET_NUMBER)[len(v) - 2:]
        cell, value, state, kind = v[:4]
        off = 3 + WIDGET_ENTRY * i
        b[off:off + 5] = bytes([0x01, cell, kind, state, 0])
        b[off + 5:off + 9] = int(value).to_bytes(4, "little", signed=False)
    return bytes(b)


# ---- volume mixer level (stream interface, "a3" global entry) ----------------------

def encode_master_volume(volume: int, muted: bool = False) -> bytes:
    """64-byte message setting the master level shown in the keyboard's volume mixer.

    The volume inside report 0x28 is not used for this: the keyboard shows the
    level from this message (seen from Swarm II as 00 00 0d 5e 00 01 00 5e, i.e.
    94 %; tested from Linux with 30 and 75). Send it whenever the PC volume changes.
    Byte 8 is 1 while not muted (Swarm II writes it from the mute state).
    """
    v = max(0, min(100, int(volume)))
    b = bytearray(WIDGET_PACKET)
    b[0], b[2] = 0xA3, 1
    b[3:12] = bytes([0x00, 0x00, 0x0D, v, 0x00, 0 if muted else 1, 0x00, v, 0x00])
    return bytes(b)


APP_LEVELS_MAX = (WIDGET_PACKET - 6) // 3      # 19


def encode_app_volumes(levels) -> bytes:
    """64-byte message setting the app rows of the keyboard's volume mixer.

    `levels` are the app volumes (0-100) in mixer-row order, i.e. the entries after
    SystemVolume in the last 0x28 report. Layout (from Swarm II's code):
        a3 00 01 00 <count> 0e, then per app 00 <level> <level>
    Swarm II sent 00 03 0e 00 64 64 ... for three apps.
    """
    levels = [max(0, min(100, int(v))) for v in levels][:APP_LEVELS_MAX]
    b = bytearray(WIDGET_PACKET)
    b[0], b[2] = 0xA3, 1
    b[4], b[5] = len(levels), 0x0E
    for i, v in enumerate(levels):
        b[6 + 3 * i:9 + 3 * i] = bytes([0x00, v, v])
    return bytes(b)
