"""Device-wide and smaller per-profile settings.

Status (firmware 1.41, from Swarm II captures):
  0x24 overall actuation   one byte per profile at 2 + profile      (confirmed)
  0x16 profile names       20-byte slots, Swarm II writes them      (confirmed)
  0x0d misc / display      byte 2 and 3 change with screen timeout and brightness; no checksum
  0x17 wheel (dial)        4-byte action entries from offset 8      (decoded)
  0x28 volume mixer        live list of apps and volumes            (confirmed)
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field

from .protocol import check, seal

# ---- 0x24 overall actuation (global) ----------------------------------------

OVERALL_ID, OVERALL_SIZE, OVERALL_AT = 0x24, 16, 2


def decode_overall_actuation(report: bytes) -> list[int]:
    """Overall actuation value per profile (raw units; factory 0x0c)."""
    check(report, OVERALL_ID, OVERALL_SIZE)
    return list(report[OVERALL_AT:OVERALL_AT + 5])


def encode_overall_actuation(report: bytes, profile: int, value: int) -> bytes:
    b = bytearray(check(report, OVERALL_ID, OVERALL_SIZE))
    b[OVERALL_AT + profile] = value
    return seal(b)


# ---- 0x16 profile names (global) ---------------------------------------------

NAMES_ID, NAMES_SIZE, NAME_AT, NAME_STRIDE = 0x16, 104, 2, 20


def encode_profile_name(report: bytes, profile: int, name: str) -> bytes:
    """Swarm II zero-fills the whole 20-byte slot and writes the new name."""
    raw = name.encode("ascii")
    if len(raw) > NAME_STRIDE - 1:
        raise ValueError(f"profile name longer than {NAME_STRIDE - 1} characters")
    b = bytearray(check(report, NAMES_ID, NAMES_SIZE))
    off = NAME_AT + profile * NAME_STRIDE
    b[off:off + NAME_STRIDE] = raw.ljust(NAME_STRIDE, b"\0")
    return seal(b)


# ---- 0x0d misc / display (global) ---------------------------------------------

MISC_ID, MISC_SIZE = 0x0D, 20


@dataclass
class Misc:
    """Report 0x0d, display settings (no checksum).

    Byte 2 is the screen timeout in minutes (0 = never, up to 30 in Swarm II).
    Byte 3 is the screen brightness in tens of percent (2 = 20 % ... 10 = 100 %;
    Swarm II's slider goes from 20 to 100). Factory: 00 08 (never, 80 %).
    Confirmed with Swarm II at 20/60/100 % and 0/30 min. Bytes 5-6 (0f 64) are
    unknown."""

    raw: bytes

    @classmethod
    def decode(cls, report: bytes) -> "Misc":
        # 0x0d carries no checksum: only id and length are checked.
        if report[0] != MISC_ID or len(report) != MISC_SIZE or report[1] != MISC_SIZE:
            raise ValueError("not a 0x0d misc report")
        return cls(bytes(report))

    @property
    def display_a(self) -> int:
        return self.raw[2]

    @property
    def display_b(self) -> int:
        return self.raw[3]

    @property
    def screen_timeout(self) -> int:
        """Minutes before the screen turns off; 0 = never."""
        return self.raw[2]

    @property
    def screen_brightness(self) -> int:
        """Percent, 20-100 in steps of 10."""
        return self.raw[3] * 10

    def with_display(self, brightness: int | None = None, timeout: int | None = None) -> bytes:
        """Copy with brightness (percent, 20-100, rounded to tens) and/or timeout (minutes, 0-30)."""
        b = bytearray(self.raw)
        if brightness is not None:
            if not 20 <= brightness <= 100:
                raise ValueError("brightness is 20-100 %")
            b[3] = round(brightness / 10)
        if timeout is not None:
            if not 0 <= timeout <= 30:
                raise ValueError("timeout is 0 (never) to 30 minutes")
            b[2] = timeout
        return bytes(b)

    def with_bytes(self, **offsets: int) -> bytes:
        """Return a copy with raw bytes changed, e.g. with_bytes(b3=0x0a). No checksum."""
        b = bytearray(self.raw)
        for k, v in offsets.items():
            b[int(k[1:])] = v
        return bytes(b)


# ---- 0x17 wheel / dial actions (per profile) ----------------------------------

WHEEL_ID, WHEEL_SIZE, WHEEL_AT = 0x17, 44, 8


@dataclass
class WheelAction:
    code: int
    type: int    # 0x03 and 0x08 seen; see PROTOCOL.md


@dataclass
class Wheel:
    """Report 0x17: action entries for the dial and its buttons.

    Factory entries 1 and 2 are (07, 03) and (08, 03), the dial's volume down/up,
    handled by the keyboard itself (it sends consumer volume keys). Type 08 makes the
    dial a PC-side control: with (0f, 08)/(0e, 08) ("change tracks" in Swarm II) the
    keyboard only reports turns as vendor events 03 00 cc 01 / ff, and the PC
    software performs the action. Type 03 entries act on the keyboard by themselves.
    """

    profile: int
    actions: list[WheelAction]
    raw: bytes = field(repr=False)

    @classmethod
    def decode(cls, report: bytes) -> "Wheel":
        check(report, WHEEL_ID, WHEEL_SIZE)
        acts = [WheelAction(report[o], report[o + 1]) for o in range(WHEEL_AT, WHEEL_SIZE - 6, 4)]
        return cls(report[2], acts, bytes(report))

    def encode(self) -> bytes:
        b = bytearray(self.raw)
        b[2] = self.profile
        for i, a in enumerate(self.actions):
            b[WHEEL_AT + 4 * i], b[WHEEL_AT + 4 * i + 1] = a.code, a.type
        return seal(b)


# ---- 0x28 volume mixer (live) --------------------------------------------------

MIXER_ID, MIXER_SIZE, MIXER_AT, MIXER_ENTRY, MIXER_NAME = 0x28, 308, 5, 43, 41


def encode_mixer(apps: list[tuple[str, int]]) -> bytes:
    """Report 0x28 with up to 7 (name, volume 0-100) entries, as Swarm II sends it.

    Layout: 28 34 01 <count> 00, then 43-byte entries [index][name, 41 bytes][volume].
    """
    if not 1 <= len(apps) <= (MIXER_SIZE - MIXER_AT - 2) // MIXER_ENTRY:
        raise ValueError("1 to 7 mixer entries")
    b = bytearray(MIXER_SIZE)
    b[0] = MIXER_ID
    b[3] = len(apps)
    for i, (name, vol) in enumerate(apps):
        raw = name.encode("ascii", "replace")[:MIXER_NAME]
        if not 0 <= vol <= 100:
            raise ValueError("volume must be 0-100")
        off = MIXER_AT + MIXER_ENTRY * i
        b[off] = i
        b[off + 1:off + 1 + len(raw)] = raw
        b[off + 1 + MIXER_NAME] = vol
    return seal(b)


# ---- 0x11 onboard backlight (per profile) ---------------------------------------

BACKLIGHT_ID, BACKLIGHT_SIZE, BACKLIGHT_DATA, BACKLIGHT_ROWS = 0x11, 348, 10, 7

# Byte 4, from Swarm II's effect table (snake and heartbeat confirmed by capture).
BACKLIGHT_MODES = {
    0x01: "fully_lit",   # static colour
    0x06: "snake",
    0x07: "breath",
    0x08: "heartbeat",
    0x09: "aimo",
    0x0A: "colorwave",   # factory default
    0x0B: "custom",      # per-key colours from the row data
    0x11: "fade_fx",
    0x12: "ripple",
}


@dataclass
class Backlight:
    """Report 0x11: the onboard lighting effect, used when no PC is streaming.

    11 5c 01 <profile> <mode> <speed> <brightness> <?> 01 00, then 7 rows of
    48 bytes [16 red][16 green][16 blue] in the same grid as kb7.lighting
    (rows 0-5 keys, row 6 light bar), then sum16. Swarm II only changes the LED
    positions and leaves the other grid bytes as they were.
    speed: 1-11 (Swarm II slider 0 -> 1, 100 -> 11).
    brightness: 0-100 % (Swarm II's 100 sends 0x63).
    """

    raw: bytes

    @classmethod
    def decode(cls, report: bytes) -> "Backlight":
        check(report, BACKLIGHT_ID, BACKLIGHT_SIZE)
        return cls(bytes(report))

    @property
    def mode(self) -> int:
        return self.raw[4]

    @property
    def mode_name(self) -> str:
        return BACKLIGHT_MODES.get(self.mode, f"0x{self.mode:02x}")

    @property
    def speed(self) -> int:
        return self.raw[5]

    @property
    def brightness(self) -> int:
        return self.raw[6]

    def color(self, row: int, col: int) -> tuple[int, int, int]:
        """Stored colour of one grid position (see kb7.lighting.LED_LAYOUT)."""
        o = BACKLIGHT_DATA + 48 * row + col
        return self.raw[o], self.raw[o + 16], self.raw[o + 32]

    def encode(self, mode: int | str | None = None, speed: int | None = None,
               brightness: int | None = None, colors=None) -> bytes:
        """Copy with mode (number or name), speed (1-11), brightness (0-100) and/or
        colours changed. `colors` is one (r, g, b) for every LED, or a
        kb7.lighting.Frame for per-key colours (use mode "custom" or "fully_lit")."""
        b = bytearray(self.raw)
        if colors is not None:
            from .lighting import LED_POSITIONS
            for r, c in LED_POSITIONS:
                if r >= BACKLIGHT_ROWS:
                    continue
                rgb = colors if isinstance(colors, tuple) else colors.grid[r][c]
                for ch in range(3):
                    b[BACKLIGHT_DATA + 48 * r + 16 * ch + c] = rgb[ch]
        if mode is not None:
            if isinstance(mode, str):
                names = {v: k for k, v in BACKLIGHT_MODES.items()}
                if mode not in names:
                    raise ValueError(f"unknown mode {mode!r}; known: {sorted(names)}")
                mode = names[mode]
            b[4] = mode
        if speed is not None:
            if not 1 <= speed <= 11:
                raise ValueError("speed is 1-11")
            b[5] = speed
        if brightness is not None:
            if not 0 <= brightness <= 100:
                raise ValueError("brightness is 0-100")
            b[6] = brightness
        return seal(b)
