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
