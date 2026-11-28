"""Live per-LED lighting over the stream interface (interface 1).

This is how Swarm II shows custom RGB colours: it streams frames ~20 times a second.
A frame is 360 bytes, sent as six 64-byte OUT reports:

    a1 01 68 01 <60 bytes>      (0x0168 = 360, total frame length)
    a1 02 00 00 <60 bytes>
    ...
    a1 06 00 00 <60 bytes>

and the keyboard acknowledges each with `32 0n 00 00 ...`.

The 360 bytes are rows of 48: [16 x red][16 x green][16 x blue], so the LEDs form
a grid of 16 columns: rows 0-5 are the key rows (top to bottom), row 6 the light
bar (10 LEDs), and a half row 7 is unused. 94 LEDs are lit by a full-colour frame.
Values are plain 0-255. KEY_LEDS / key_led() give each key's grid position,
BUTTON_LEDS the buttons above the keys and LIGHTBAR_LEDS the light bar.

The onboard lighting modes (report 0x11) are separate; see PROTOCOL.md.
"""
from __future__ import annotations

ROWS, COLS, FRAME = 8, 16, 360
PACKET = 64

# Positions lit when Swarm II paints everything one colour (firmware 1.41).
LED_LAYOUT = [
    "#############.##",
    "################",
    "################",
    "######.##.######",
    "####.#####.#..##",
    "###########.....",
    "##########......",
    "........",
]
LED_POSITIONS = [(r, c) for r, row in enumerate(LED_LAYOUT) for c, ch in enumerate(row) if ch == "#"]


class Frame:
    """A full lighting frame. Colours are (r, g, b) tuples of 0-255."""

    def __init__(self, fill: tuple[int, int, int] = (0, 0, 0)):
        self.grid = [[fill for _ in range(COLS)] for _ in range(ROWS)]

    @classmethod
    def solid(cls, rgb: tuple[int, int, int]) -> "Frame":
        """Every LED one colour (non-LED grid cells stay 0, like Swarm II)."""
        f = cls()
        for r, c in LED_POSITIONS:
            f.grid[r][c] = rgb
        return f

    def set(self, row: int, col: int, rgb: tuple[int, int, int]) -> None:
        self.grid[row][col] = rgb

    def to_bytes(self) -> bytes:
        out = bytearray()
        for r in range(ROWS):
            for ch in range(3):
                out += bytes(self.grid[r][c][ch] for c in range(COLS))
        return bytes(out[:FRAME])


def frame_packets(frame: Frame | bytes) -> list[bytes]:
    data = frame.to_bytes() if isinstance(frame, Frame) else bytes(frame)
    if len(data) != FRAME:
        raise ValueError("a frame is 360 bytes")
    pk = []
    for i in range(6):
        head = bytes([0xA1, i + 1]) + (FRAME.to_bytes(2, "little") if i == 0 else b"\0\0")
        pk.append(head + data[60 * i:60 * (i + 1)])
    return pk


def send_frame(transport, frame: Frame | bytes, timeout: float = 0.5) -> None:
    """Send one frame and wait for the six acknowledgements.

    The keyboard refuses frames (answers 32 ff, or nothing) until it is in PC
    mode: call KB7.start_session() once after it powers up.
    """
    if not send_frame_lenient(transport, frame, timeout):
        raise IOError("lighting frame not acknowledged")


def send_frame_lenient(transport, frame: Frame | bytes, timeout: float = 0.3) -> bool:
    """Send all six packets of a frame, like Swarm II; True if each was acknowledged.

    Never stops halfway: if the keyboard missed a packet it answers 32 ff until it
    gets the packet number it is waiting for, so finishing the frame puts both
    sides back in step. Stopping early leaves it waiting, and it then refuses
    every new frame (and has been seen to restart).
    """
    while transport.read(0) is not None:      # drop late answers from earlier frames
        pass
    ok = True
    for p in frame_packets(frame):
        transport.write(b"\x00" + p)
        r = transport.read(timeout)
        if r is None or bytes(r[:2]) != bytes([0x32, p[1]]):
            ok = False
    return ok


# ---- which LED belongs to which key (from Swarm II's KB7 tables) ------------------
# matrix index (see kb7.keys) -> (row, col) in the lighting grid. Keys that only
# exist on ISO/JIS boards map to positions that have no LED on a US board.
KEY_LEDS: dict[int, tuple[int, int]] = {0: (0, 0), 1: (1, 0), 2: (2, 10), 3: (3, 9), 4: (0, 2), 5: (1, 2), 6: (2, 13), 7: (3, 12), 8: (0, 5), 9: (1, 6), 10: (2, 4), 11: (3, 14), 12: (0, 7), 13: (1, 8), 14: (3, 3), 15: (4, 2), 16: (0, 10), 17: (1, 11), 18: (3, 7), 19: (5, 1), 20: (0, 1), 21: (1, 12), 22: (2, 11), 23: (3, 10), 24: (0, 3), 25: (1, 3), 26: (2, 14), 27: (3, 13), 28: (0, 6), 29: (2, 1), 30: (3, 0), 31: (3, 15), 32: (0, 8), 33: (1, 9), 34: (3, 4), 35: (4, 3), 36: (0, 11), 37: (2, 7), 38: (4, 5), 39: (5, 2), 40: (0, 14), 41: (1, 13), 42: (2, 12), 43: (4, 7), 44: (0, 4), 45: (1, 15), 46: (2, 15), 47: (4, 9), 48: (1, 4), 49: (2, 2), 50: (3, 1), 51: (4, 0), 52: (0, 9), 53: (2, 5), 54: (3, 5), 55: (4, 14), 56: (0, 12), 57: (2, 8), 58: (4, 6), 59: (5, 3), 60: (0, 15), 61: (1, 14), 62: (3, 8), 63: (4, 8), 64: (1, 1), 65: (2, 0), 66: (3, 11), 67: (4, 11), 68: (1, 5), 69: (2, 3), 70: (3, 2), 71: (4, 1), 72: (1, 7), 73: (2, 6), 74: (3, 6), 75: (5, 0), 76: (1, 10), 77: (2, 9), 78: (4, 15), 79: (5, 4), 80: (4, 12), 81: (4, 4), 82: (4, 10), 83: (4, 13), 84: (0, 13)}

# LEDs that are not keys: the buttons above the keys and the light bar.
BUTTON_LEDS = {"prev_track": (5, 5), "next_track": (5, 6), "game_mode": (5, 7),
               "profile": (5, 8), "mute_mic": (5, 9), "light_off": (5, 10)}
LIGHTBAR_LEDS = [(6, c) for c in range(10)]


def key_led(key) -> tuple[int, int]:
    """Grid position of a key's LED; key is a factory label ("W") or matrix index."""
    from .keys import matrix_index
    return KEY_LEDS[key if isinstance(key, int) else matrix_index(key)]
