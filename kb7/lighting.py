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
Values are plain 0-255.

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
    """Send one frame and wait for the six acknowledgements."""
    for p in frame_packets(frame):
        transport.write(b"\x00" + p)
        r = transport.read(timeout)
        if r is None or bytes(r[:2]) != bytes([0x32, p[1]]):
            raise IOError(f"no acknowledgement for lighting packet {p[1]}")
