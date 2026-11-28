"""kb7: a Linux driver library for the Turtle Beach Command Series KB7 keyboard.

Not affiliated with or endorsed by Turtle Beach. See docs/PROTOCOL.md.
"""
from .device import KB7
from .errors import (ChecksumError, DeviceNotFound, KB7Error, NotReady,
                     ProtocolError)
from .events import Event
from .screen import Cell, ScreenKey, ScreenKeys, ScreenLayout, Slot
from .transport import FakeTransport, HidrawTransport, find_nodes

__version__ = "0.2.0"
__all__ = [
    "KB7", "Event", "Cell", "ScreenLayout", "ScreenKeys", "ScreenKey", "Slot",
    "FakeTransport", "HidrawTransport", "find_nodes",
    "KB7Error", "DeviceNotFound", "ChecksumError", "ProtocolError", "NotReady",
]
