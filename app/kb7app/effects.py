"""Live lighting effects streamed by the service (frames for kb7.lighting)."""
from __future__ import annotations

import colorsys
import math

from kb7.lighting import COLS, LED_POSITIONS, Frame

MODES = {
    "off": "Off (keyboard runs its onboard effect after a power cycle)",
    "static": "Solid colour",
    "breathe": "Breathing",
    "rainbow": "Rainbow wave",
    "spectrum": "Colour cycle",
    "custom": "Per-key colours (from the editor above)",
}


def _hsv(h: float, s: float = 1.0, v: float = 1.0) -> tuple[int, int, int]:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, s, v)
    return round(r * 255), round(g * 255), round(b * 255)


def frame(mode: str, t: float, color=(0, 128, 255), speed: int = 5, keys: dict | None = None) -> Frame | None:
    """Frame for time t (seconds). speed 1-10. None for mode "off".
    keys: {"row,col": [r, g, b]} for mode "custom"."""
    rate = 0.05 + 0.06 * max(1, min(10, speed))     # cycles per second
    color = tuple(color)
    if mode == "custom":
        f = Frame()
        for pos, rgb in (keys or {}).items():
            r, c = (int(x) for x in pos.split(","))
            f.set(r, c, tuple(rgb))
        return f
    if mode == "static":
        return Frame.solid(color)
    if mode == "breathe":
        k = 0.1 + 0.9 * (0.5 - 0.5 * math.cos(2 * math.pi * rate * t))
        return Frame.solid(tuple(round(c * k) for c in color))
    if mode == "spectrum":
        return Frame.solid(_hsv(rate * t * 0.5))
    if mode == "rainbow":
        f = Frame()
        for r, c in LED_POSITIONS:
            f.set(r, c, _hsv(c / COLS - rate * t))
        return f
    return None
