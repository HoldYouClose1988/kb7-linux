"""Physical keys: layers, per-key actuation, per-key Hall-effect modes, dynamic input.

Every physical key has a *matrix index* (0-84). The same index is used by:

  * the Primary layer (report 0x20), byte 5 + i: the HID usage the key sends
  * per-key actuation (0x26 / 0x27), bytes 4 + 2i and 5 + 2i (0xff = use overall)
  * per-key Hall-effect mode (0x2b / 0x2c), byte 5 + i
  * dynamic input (0x31), 8 bytes at 8 + 8i
  * vendor key events (input report 0x03, group 0x02, code = matrix index)

Confirmed with Swarm II captures (firmware 1.41): remapping K to L and F8 to F7
changed exactly the matching Primary-layer bytes; setting W's actuation changed
bytes 0x7e/0x7f of 0x26 (W = index 61); rapid trigger on W set 0x2b[5 + 61] = 1;
dynamic input on E (index 45) with R set 0x2b[5 + 45] = 5 and E's 0x31 entry.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .protocol import check, seal

KEY_COUNT = 85

# Factory Primary layer: matrix index -> HID usage (US layout, firmware 1.41).
def _factory() -> list[int]:
    hexstr = (
        "29 1f 39 64 3b 21 07 06 3e 25 0c 05 40 27 0f 37 43 2a 28 e4 3a 2b 04 1d 3c 22 09"
        " 19 3f 17 0b 11 41 2d 33 38 44 2f e5 50 35 14 16 e0 3d 08 0a e2 23 1c 0d 10 42 12"
        " 34 e6 45 30 52 51 1e 1a e1 e3 20 15 1b 2c 24 18 0e 36 26 13 32 65 2e 31 f1 4f 8a"
        " 87 8b 88 89")
    return [int(x, 16) for x in hexstr.split()]


FACTORY_LAYOUT: list[int] = _factory()

# Standard HID keyboard usage names (usage page 0x07).
USAGE_NAMES: dict[int, str] = {
    **{0x04 + i: chr(ord("A") + i) for i in range(26)},
    **{0x1E + i: str((i + 1) % 10) for i in range(10)},
    0x28: "Enter", 0x29: "Esc", 0x2A: "Backspace", 0x2B: "Tab", 0x2C: "Space",
    0x2D: "-", 0x2E: "=", 0x2F: "[", 0x30: "]", 0x31: "\\", 0x32: "#(ISO)", 0x33: ";",
    0x34: "'", 0x35: "`", 0x36: ",", 0x37: ".", 0x38: "/", 0x39: "CapsLock",
    **{0x3A + i: f"F{i + 1}" for i in range(12)},
    0x46: "PrintScreen", 0x47: "ScrollLock", 0x48: "Pause", 0x49: "Insert",
    0x4A: "Home", 0x4B: "PageUp", 0x4C: "Delete", 0x4D: "End", 0x4E: "PageDown",
    0x4F: "Right", 0x50: "Left", 0x51: "Down", 0x52: "Up", 0x53: "NumLock",
    0x64: "\\(ISO)", 0x65: "Menu",
    **{0x68 + i: f"F{13 + i}" for i in range(12)},
    0x87: "Intl1", 0x88: "Intl2", 0x89: "Intl3", 0x8A: "Intl4", 0x8B: "Intl5",
    0xE0: "LCtrl", 0xE1: "LShift", 0xE2: "LAlt", 0xE3: "LMeta",
    0xE4: "RCtrl", 0xE5: "RShift", 0xE6: "RAlt", 0xE7: "RMeta",
    0xF1: "Fn",
}
USAGE_BY_NAME: dict[str, int] = {v.lower(): k for k, v in USAGE_NAMES.items()}


def usage(name_or_code: str | int) -> int:
    """'F13', 'rctrl', 'k', 0x68 or '0x68' -> HID usage."""
    if isinstance(name_or_code, int):
        return name_or_code
    s = name_or_code.strip()
    if s.lower().startswith("0x"):
        return int(s, 16)
    try:
        return USAGE_BY_NAME[s.lower()]
    except KeyError:
        raise KeyError(f"unknown key name {name_or_code!r}") from None


def matrix_index(key: str | int) -> int:
    """Matrix index of a physical key, named by its factory label ('W', 'F8', 'Esc')."""
    try:
        return FACTORY_LAYOUT.index(usage(key))
    except ValueError:
        raise KeyError(f"no physical key is labelled {key!r}") from None


# ---- Primary layer (0x20, confirmed) ----------------------------------------

PRIMARY_ID, PRIMARY_SIZE, PRIMARY_AT = 0x20, 92, 5


@dataclass
class PrimaryLayer:
    """Report 0x20: the HID usage each physical key sends (index = matrix index)."""

    profile: int
    usages: list[int]
    raw: bytes = field(repr=False)

    @classmethod
    def decode(cls, report: bytes) -> "PrimaryLayer":
        check(report, PRIMARY_ID, PRIMARY_SIZE)
        return cls(report[2], list(report[PRIMARY_AT:PRIMARY_AT + KEY_COUNT]), bytes(report))

    def remap(self, key: str | int, to: str | int) -> None:
        """Make physical key `key` (factory label) send `to`."""
        self.usages[matrix_index(key)] = usage(to)

    def encode(self) -> bytes:
        b = bytearray(self.raw)
        b[2] = self.profile
        b[PRIMARY_AT:PRIMARY_AT + KEY_COUNT] = bytes(self.usages)
        return seal(b)


# ---- Per-key actuation (0x26 Game Mode / 0x27 Easy-Shift, confirmed) --------

ACT_SIZE, ACT_AT = 176, 4
ACT_DEFAULT = 0xFF


@dataclass
class KeyActuation:
    """Reports 0x26/0x27: two bytes per key; 0xff means 'use the overall value'.

    Swarm II wrote the same value to both bytes (0x0d for its slider position), so
    the pair is probably press/release points. Units match report 0x24 (overall).
    """

    report_id: int
    profile: int
    pairs: list[tuple[int, int]]
    raw: bytes = field(repr=False)

    @classmethod
    def decode(cls, report: bytes) -> "KeyActuation":
        check(report, None, ACT_SIZE)
        pairs = [(report[ACT_AT + 2 * i], report[ACT_AT + 2 * i + 1]) for i in range(KEY_COUNT)]
        return cls(report[0], report[2], pairs, bytes(report))

    def set(self, key: str | int, value: int, release: int | None = None) -> None:
        self.pairs[matrix_index(key)] = (value, value if release is None else release)

    def reset(self, key: str | int) -> None:
        self.pairs[matrix_index(key)] = (ACT_DEFAULT, ACT_DEFAULT)

    def encode(self) -> bytes:
        b = bytearray(self.raw)
        b[2] = self.profile
        for i, (p, r) in enumerate(self.pairs):
            b[ACT_AT + 2 * i], b[ACT_AT + 2 * i + 1] = p, r
        return seal(b)


# ---- Per-key Hall-effect mode (0x2b Game Mode / 0x2c Easy-Shift) ------------

HALL_SIZE, HALL_AT = 92, 5
HALL_MODES = {0: "normal", 1: "rapid_trigger", 5: "dynamic_input"}


@dataclass
class HallModes:
    """Reports 0x2b/0x2c: one mode byte per key (0 normal, 1 rapid trigger, 5 dynamic input)."""

    report_id: int
    profile: int
    modes: list[int]
    raw: bytes = field(repr=False)

    @classmethod
    def decode(cls, report: bytes) -> "HallModes":
        check(report, None, HALL_SIZE)
        return cls(report[0], report[2], list(report[HALL_AT:HALL_AT + KEY_COUNT]), bytes(report))

    def set(self, key: str | int, mode: int | str) -> None:
        if isinstance(mode, str):
            mode = {v: k for k, v in HALL_MODES.items()}[mode]
        self.modes[matrix_index(key)] = mode

    def encode(self) -> bytes:
        b = bytearray(self.raw)
        b[2] = self.profile
        b[HALL_AT:HALL_AT + KEY_COUNT] = bytes(self.modes)
        return seal(b)


# ---- Dynamic input (0x31, "Directional Input" in Swarm II's code) -----------

DI_SIZE, DI_AT, DI_ENTRY = 688, 8, 8


@dataclass
class DynamicInputEntry:
    usage: int        # the key's own usage
    kind: int         # 0x0c
    partner: int      # usage of the paired key (0 = none)
    param: int        # observed 0x06 when pairing E with R

    def to_bytes(self) -> bytes:
        return bytes([self.usage, self.kind, 0, self.partner, 0, self.param, 0, 0])


@dataclass
class DynamicInput:
    """Report 0x31 (sub 0 Game Mode, sub 1 Easy-Shift): 8-byte entry per key.

    Seen once: dynamic input on E paired with R turned E's entry from
    `08 0c 00 00 00 00 00 00` into `08 0c 00 15 00 06 00 00`, and set E's mode in
    0x2b to 5. What `param` means (and other partner modes) is not known yet.
    """

    profile: int
    sub: int
    entries: list[DynamicInputEntry]
    raw: bytes = field(repr=False)

    @classmethod
    def decode(cls, report: bytes) -> "DynamicInput":
        check(report, 0x31, DI_SIZE)
        es = []
        for i in range(KEY_COUNT):
            e = report[DI_AT + DI_ENTRY * i: DI_AT + DI_ENTRY * (i + 1)]
            es.append(DynamicInputEntry(e[0], e[1], e[3], e[5]))
        return cls(report[3], report[4], es, bytes(report))

    def pair(self, key: str | int, partner: str | int, param: int = 0x06) -> None:
        e = self.entries[matrix_index(key)]
        e.partner, e.param = usage(partner), param

    def encode(self) -> bytes:
        b = bytearray(self.raw)
        b[3], b[4] = self.profile, self.sub
        for i, e in enumerate(self.entries):
            b[DI_AT + DI_ENTRY * i: DI_AT + DI_ENTRY * (i + 1)] = e.to_bytes()
        return seal(b)


# ---- FN / Game Mode / Easy-Shift layers (0x21 / 0x22 / 0x23) --------------------

LAYER_SIZE, LAYER_AT = 348, 8
KIND_NONE = 0x00       # key disabled (factory: Win key in Game Mode / Easy-Shift)
KIND_FN = 0x06         # the FN key itself
KIND_MACRO = 0x07      # macro key (Swarm II runs the macro on the PC)
KIND_INTERNAL = 0x08   # keyboard function (lighting, Win lock, ...), code is firmware-defined
KIND_EASY_SHIFT = 0x0A # Easy-Shift key (factory: Caps Lock in Game Mode)
KIND_KEY = 0x0C        # plain HID keyboard usage
LAYER_KINDS = {KIND_NONE: "disabled", KIND_FN: "fn", KIND_MACRO: "macro", KIND_INTERNAL: "internal",
               KIND_EASY_SHIFT: "easy_shift", KIND_KEY: "key"}


@dataclass
class Layer:
    """Reports 0x21 (FN), 0x22 (Game Mode), 0x23 (Easy-Shift).

    Four bytes per key at 8 + 4*index: [code][kind][00][00]. kind 0x0c means
    `code` is a HID usage; see LAYER_KINDS for the others seen in factory data.
    """

    report_id: int
    profile: int
    entries: list[tuple[int, int]]   # (code, kind) per matrix index
    raw: bytes = field(repr=False)

    @classmethod
    def decode(cls, report: bytes) -> "Layer":
        check(report, None, LAYER_SIZE)
        if report[0] not in (0x21, 0x22, 0x23):
            raise ValueError("not a layer report (0x21/0x22/0x23)")
        e = [(report[LAYER_AT + 4 * i], report[LAYER_AT + 4 * i + 1]) for i in range(KEY_COUNT)]
        return cls(report[0], report[3], e, bytes(report))

    def remap(self, key: str | int, to: str | int) -> None:
        """Make physical key `key` send HID usage `to` while this layer is active."""
        self.entries[matrix_index(key)] = (usage(to), KIND_KEY)

    def disable(self, key: str | int) -> None:
        self.entries[matrix_index(key)] = (0, KIND_NONE)

    def set_raw(self, key: str | int, code: int, kind: int) -> None:
        self.entries[matrix_index(key)] = (code, kind)

    def encode(self) -> bytes:
        b = bytearray(self.raw)
        for i, (code, kind) in enumerate(self.entries):
            b[LAYER_AT + 4 * i] = code
            b[LAYER_AT + 4 * i + 1] = kind
        return seal(b)


# ---- Reactap (0x30), structure guessed from factory data -------------------------

REACTAP_SIZE, REACTAP_AT = 180, 8


@dataclass
class Reactap:
    """Report 0x30: Reactap key pairs (Swarm II: "BIND SECOND KEY").

    Factory data is two bytes per key at 8 + 2*index holding (index, 0), i.e.
    every key paired with itself. A bound pair is expected to point each key at
    the other; the second byte is not known. Read-only until a capture of
    Swarm II editing it confirms the layout.
    """

    profile: int
    entries: list[tuple[int, int]]
    raw: bytes = field(repr=False)

    @classmethod
    def decode(cls, report: bytes) -> "Reactap":
        check(report, 0x30, REACTAP_SIZE)
        e = [(report[REACTAP_AT + 2 * i], report[REACTAP_AT + 2 * i + 1]) for i in range(KEY_COUNT)]
        return cls(report[2], e, bytes(report))

    @property
    def factory(self) -> bool:
        return all(e == (i, 0) for i, e in enumerate(self.entries))

    def changed(self) -> dict[int, tuple[int, int]]:
        """Matrix indexes whose entry differs from the factory (index, 0)."""
        return {i: e for i, e in enumerate(self.entries) if e != (i, 0)}
