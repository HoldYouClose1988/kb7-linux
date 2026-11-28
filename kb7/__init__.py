"""kb7: a Linux driver library for the Turtle Beach Command Series KB7 keyboard.

Not affiliated with or endorsed by Turtle Beach. See docs/PROTOCOL.md.
"""
from .device import KB7
from .errors import (ChecksumError, DeviceNotFound, KB7Error, NotReady,
                     ProtocolError)
from .events import Event
from .keys import (DynamicInput, HallModes, KeyActuation, PrimaryLayer, matrix_index,
                   usage)
from .settings import Misc, Wheel, WheelAction
from .catalog import TILES, Tile
from .screen import Cell, ScreenKey, ScreenKeys, ScreenLayout, Slot
from .transport import FakeTransport, HidrawTransport, find_nodes

__version__ = "0.4.0"
__all__ = [
    "TILES", "Tile",
    "KB7", "Event", "Cell", "PrimaryLayer", "KeyActuation", "HallModes", "DynamicInput",
    "Wheel", "WheelAction", "Misc", "usage", "matrix_index", "ScreenLayout", "ScreenKeys", "ScreenKey", "Slot",
    "FakeTransport", "HidrawTransport", "find_nodes",
    "KB7Error", "DeviceNotFound", "ChecksumError", "ProtocolError", "NotReady",
]
