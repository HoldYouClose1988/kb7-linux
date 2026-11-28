"""The KB7 device object: the main entry point of the driver."""
from __future__ import annotations

import time
from typing import Iterator

from . import events as _events
from .errors import ChecksumError, DeviceNotFound, NotReady, ProtocolError
from .profiles import decode_profile_names
from .protocol import (BLOCK_BY_NAME, BLOCKS, GLOBAL_SELECT, GLOBALS, PROFILES,
                       SELECT_ID, Block, check, locate_report, seal)
from .keys import DynamicInput, HallModes, KeyActuation, PrimaryLayer
from .screen import ScreenKeys, ScreenLayout, encode_cell_mode
from .settings import (Misc, Wheel, decode_overall_actuation, encode_mixer,
                       encode_overall_actuation, encode_profile_name)
from .transport import open_control


def _block(block: int | str | Block) -> Block:
    if isinstance(block, Block):
        return block
    if isinstance(block, str):
        return BLOCK_BY_NAME[block]
    return BLOCKS[block]


class KB7:
    """A connected Command Series KB7.

    >>> kb = KB7()                       # finds the keyboard through hidraw
    >>> kb.profile_names()
    ['DEFAULT 01', ...]
    >>> layout = kb.screen_layout(0)
    >>> layout.swap(0, 3); kb.write(layout.encode())
    """

    SELECT_DELAY = 0.15      # the device needs ~150 ms after a select
    READY_TIMEOUT = 3.0
    WRITE_SETTLE = 0.2       # Swarm II leaves ~200 ms between writes

    @classmethod
    def open(cls, path: str | None = None) -> "KB7":
        """Same as KB7(): open the keyboard's control interface (auto-detected)."""
        if path is None:
            return cls()
        from .transport import HidrawTransport
        return cls(HidrawTransport(path))

    def __init__(self, transport=None):
        self.t = transport if transport is not None else open_control()

    def close(self) -> None:
        self.t.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ---- raw access -------------------------------------------------------

    def read_global(self, report_id: int) -> bytes:
        size, _ = GLOBALS[report_id]
        if report_id in GLOBAL_SELECT:
            self._select(0, GLOBAL_SELECT[report_id])
        return self.t.get_feature(report_id, size)

    def _select(self, profile: int, code: int) -> None:
        self.t.set_feature(bytes([SELECT_ID, profile, code, 0x00]))
        time.sleep(self.SELECT_DELAY)
        self._wait_ready()

    def _wait_ready(self) -> None:
        deadline = time.monotonic() + self.READY_TIMEOUT
        while time.monotonic() < deadline:
            if self.t.get_feature(SELECT_ID, 4)[:2] == b"\x05\x01":
                return
            time.sleep(0.03)
        raise NotReady("keyboard did not report ready")

    def read_block(self, profile: int, block: int | str | Block) -> bytes:
        """Read one per-profile block and validate it."""
        if profile not in PROFILES:
            raise ValueError("profile must be 0-4")
        b = _block(block)
        self._select(profile, b.code)
        return check(self.t.get_feature(b.report_id, b.size), b.report_id, b.size)

    def write(self, report: bytes, verify: bool = True) -> None:
        """Write one complete per-profile report (as returned by read_block or an encoder).

        The report is validated first. With verify=True the block is read back and
        compared, and ProtocolError is raised if the keyboard did not store it.
        """
        check(report)
        loc = locate_report(report)
        if loc is None:
            raise ProtocolError(f"report 0x{report[0]:02x} is not a known per-profile block")
        self.t.set_feature(report)
        time.sleep(self.WRITE_SETTLE)
        if verify:
            back = self.read_block(*loc)
            if back != bytes(report):
                raise ProtocolError(f"read-back mismatch for block 0x{loc[1]:02x}")

    # ---- backup / restore -------------------------------------------------

    def backup(self, progress=None) -> dict[str, str]:
        """Read every known block of every profile. Returns {key: hex}."""
        out: dict[str, str] = {}
        for rid in GLOBALS:
            try:
                out[f"global_{rid:02x}"] = self.read_global(rid).hex()
            except OSError as e:          # the keyboard stalls reports it won't return
                out[f"global_{rid:02x}"] = f"error: {e.strerror}"
        for p in PROFILES:
            for code in BLOCKS:
                out[f"p{p}_{code:02x}"] = self.read_block(p, code).hex()
                if progress:
                    progress(p, code)
        return out

    def restore(self, backup: dict[str, str], profiles=PROFILES, blocks=None,
                only_changed: bool = True) -> list[str]:
        """Write blocks from a backup() dict. Returns the keys written."""
        written = []
        for key, hexdata in backup.items():
            if not key.startswith("p"):
                continue          # global reports are never written
            p, code = int(key[1]), int(key.split("_")[1], 16)
            if p not in profiles or (blocks is not None and code not in blocks):
                continue
            data = check(bytes.fromhex(hexdata))
            if only_changed:
                try:
                    if self.read_block(p, code) == data:
                        continue
                except (ProtocolError, ChecksumError):
                    pass                  # unreadable or corrupt: rewrite it

            self.write(data)
            written.append(key)
        return written

    def factory_reset(self, profiles=PROFILES, include_globals: bool = True) -> list[str]:
        """Write factory settings (firmware 1.41) back to the given profiles.

        Uses the factory snapshot shipped with the driver. With include_globals the
        overall actuation (0x24) and profile names (0x16) are reset too. The display
        settings, custom background and streamed lighting are not touched.
        """
        import json
        from importlib import resources
        data = json.loads(resources.files("kb7").joinpath("data/factory_fw141.json").read_text())
        blocks = data["blocks"]
        written = self.restore(blocks, profiles=profiles)
        if include_globals:
            for rid in (0x24, 0x16):
                factory = bytes.fromhex(blocks[f"global_{rid:02x}"])
                current = bytearray(self.read_global(rid))
                if rid == 0x24:
                    for p in profiles:
                        current[2 + p] = factory[2 + p]
                else:
                    for p in profiles:
                        o = 2 + 20 * p
                        current[o:o + 20] = factory[o:o + 20]
                new = seal(current)
                if new != self.read_global(rid):
                    self._write_global(new)
                    written.append(f"global_{rid:02x}")
        return written

    # ---- typed helpers ----------------------------------------------------

    def profile_names(self) -> list[str]:
        return decode_profile_names(self.read_global(0x16))

    def screen_layout(self, profile: int) -> ScreenLayout:
        return ScreenLayout.decode(self.read_block(profile, "screen_layout"))

    def screen_keys(self, profile: int) -> ScreenKeys:
        return ScreenKeys.decode(self.read_block(profile, "screen_keys"))

    def remap_cell(self, profile: int, cell: int, usage: int, label: str = "") -> None:
        """Experimental: make a touchscreen cell send a HID keyboard usage.

        Does what Swarm II does: writes the cell's entry in report 0x29, then sends
        report 0x35 to switch the cell to remap mode. Tested on profile 0,
        page 1, cells 3 and 5. The label is shown for keys the firmware has no
        name for (e.g. F13), up to 12 ASCII characters.
        """
        keys = self.screen_keys(profile)
        keys.set_key(cell, usage, label)
        self.write(keys.encode())
        time.sleep(self.WRITE_SETTLE)
        self.t.set_feature(encode_cell_mode(cell))
        time.sleep(self.WRITE_SETTLE)

    def push_mixer_entry(self, name: str, volume: int, index: int = 1) -> None:
        """Single-entry form of push_mixer()."""
        self.push_mixer([(name, volume)])

    # ---- keys and actuation -------------------------------------------------

    _LAYER_CODES = {"game_mode": (0xA5, 0xAB, 0xB4), "easy_shift": (0xA6, 0xAC, 0xB5)}

    def primary_layer(self, profile: int) -> PrimaryLayer:
        """What each physical key sends (report 0x20). Edit, then write(layer.encode())."""
        return PrimaryLayer.decode(self.read_block(profile, "primary_layer"))

    def layer(self, profile: int, which: str = "fn"):
        """FN (0x21), Game Mode (0x22) or Easy-Shift (0x23) layer: which = "fn",
        "game_mode" or "easy_shift". Edit, then write(layer.encode())."""
        from .keys import Layer
        names = {"fn": "fn_layer", "game_mode": "game_mode_layer", "easy_shift": "easy_shift_layer"}
        if which not in names:
            raise ValueError(f"layer is one of {sorted(names)}")
        return Layer.decode(self.read_block(profile, names[which]))

    def reactap(self, profile: int):
        """Reactap key pairs (0x30); read-only, layout partly guessed."""
        from .keys import Reactap
        return Reactap.decode(self.read_block(profile, "reactap"))

    def key_actuation(self, profile: int, layer: str = "game_mode") -> KeyActuation:
        """Per-key actuation points (0x26 game_mode / 0x27 easy_shift)."""
        return KeyActuation.decode(self.read_block(profile, self._LAYER_CODES[layer][0]))

    def hall_modes(self, profile: int, layer: str = "game_mode") -> HallModes:
        """Per-key mode: normal / rapid trigger / dynamic input (0x2b / 0x2c)."""
        return HallModes.decode(self.read_block(profile, self._LAYER_CODES[layer][1]))

    def dynamic_input(self, profile: int, layer: str = "game_mode") -> DynamicInput:
        """Per-key dynamic-input pairing (0x31)."""
        return DynamicInput.decode(self.read_block(profile, self._LAYER_CODES[layer][2]))

    def wheel(self, profile: int) -> Wheel:
        """Dial and dial-button actions (0x17)."""
        return Wheel.decode(self.read_block(profile, "wheel_button"))

    def backlight(self, profile: int):
        """Onboard lighting effect (0x11), used when no program streams lighting."""
        from .settings import Backlight
        return Backlight.decode(self.read_block(profile, "backlight"))

    def set_backlight(self, profile: int, mode=None, speed: int | None = None,
                      brightness: int | None = None, colors=None) -> None:
        """Change the onboard effect: mode (name or number), speed 1-11, brightness
        0-100, colors = (r, g, b) for all LEDs or a kb7.lighting.Frame."""
        self.write(self.backlight(profile).encode(mode, speed, brightness, colors))

    # ---- global settings ----------------------------------------------------

    def _write_global(self, report: bytes, verify: bool = True) -> None:
        self.t.set_feature(report)
        time.sleep(self.WRITE_SETTLE)
        if verify and self.read_global(report[0]) != bytes(report):
            raise ProtocolError(f"read-back mismatch for report 0x{report[0]:02x}")

    def overall_actuation(self) -> list[int]:
        """Overall actuation value of each profile (raw units, factory 0x0c)."""
        return decode_overall_actuation(self.read_global(0x24))

    def set_overall_actuation(self, profile: int, value: int) -> None:
        self._write_global(encode_overall_actuation(self.read_global(0x24), profile, value))

    def set_profile_name(self, profile: int, name: str) -> None:
        self._write_global(encode_profile_name(self.read_global(0x16), profile, name))

    def misc(self) -> Misc:
        return Misc.decode(self.read_global(0x0D))

    def set_display(self, brightness: int | None = None, timeout: int | None = None) -> None:
        """Screen brightness (percent, 20-100) and/or timeout (minutes, 0 = never, max 30)."""
        self.write_misc(self.misc().with_display(brightness, timeout))

    def write_misc(self, report: bytes) -> None:
        """Write report 0x0d (no checksum; see settings.Misc)."""
        Misc.decode(report)
        self._write_global(report)

    def push_mixer(self, apps: list[tuple[str, int]]) -> None:
        """Show (app name, volume) entries in the screen's volume mixer (live data)."""
        self.t.set_feature(encode_mixer(apps))

    def push_master_volume(self, volume: int, muted: bool = False, app_levels=None,
                           stream_transport=None) -> None:
        """Show the PC's volumes on the keyboard's mixer: master (0-100) and, if given,
        the app rows in the order of the last push_mixer() list (without SystemVolume)."""
        from .live import encode_app_volumes, encode_master_volume
        t = stream_transport or self._stream()
        try:
            t.write(b"\x00" + encode_master_volume(volume, muted))
            if app_levels:
                t.write(b"\x00" + encode_app_volumes(app_levels))
        finally:
            if stream_transport is None:
                t.close()

    # ---- live widgets ---------------------------------------------------------

    def place_widget(self, cell: int, widget, tile_id: int | None = None) -> None:
        """Put a tile in a screen cell (report 0x35).

        `widget` is a name from kb7.catalog.TILES ("cpu", "cs2_health",
        "obs_record", ...), a Tile, a Swarm II app id (>= 1000), a firmware type,
        or a (type, tile_id) pair. `tile_id` overrides the catalog's id.
        """
        from .catalog import lookup
        t, tid = lookup(widget)
        if tile_id is not None:
            tid = tile_id
        self.t.set_feature(encode_cell_mode(cell, 1, tid, tile_type=t))
        time.sleep(self.WRITE_SETTLE)

    def push_widget_values(self, values, stream_transport=None) -> None:
        """Send values to widgets: [(cell, value), (cell, value, state), (cell, value, state, kind)].

        kind defaults to 0x0b (number). Swarm II uses 0x02 for on/off status
        tiles such as Stream/Record (see kb7.live).

        The keyboard shows them until the next update; Swarm II sends one roughly
        every second. Not acknowledged by the keyboard.
        """
        from .live import WIDGET_MAX, encode_widget_values
        values = list(values)
        t = stream_transport or self._stream()
        try:
            for i in range(0, len(values), WIDGET_MAX):
                t.write(b"\x00" + encode_widget_values(values[i:i + WIDGET_MAX]))
                time.sleep(0.05)
        finally:
            if stream_transport is None:
                t.close()

    # ---- PC session ------------------------------------------------------------

    SESSION_ID = 0x0E

    def start_session(self, timeout: float = 4.0, mixer: bool = True) -> bool:
        """Switch the keyboard into PC mode, as Swarm II does when it connects.

        Needed once per power-up before the keyboard accepts live lighting frames:
        it answers report 0x0e after about 1.8 s with vendor event 03 00 31 20 ...,
        and frames sent before that are refused. Like Swarm II this then sends a
        one-entry volume mixer report. Returns True when the confirmation arrived.
        """
        self.read_global(0x09)
        self.t.set_feature(bytes([self.SESSION_ID, 0x05, 0x01, 0x00, 0x00]))
        ok = False
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            r = self.t.read(max(0.0, end - time.monotonic()))
            if r is None:
                break
            r = bytes(r)
            if len(r) >= 4 and r[0] == 0x03 and r[2] == 0x31 and r[3] == 0x20:
                ok = True
                break
        if mixer:
            self.push_mixer([("SystemVolume", 100)])
            time.sleep(0.3)
        return ok

    # ---- live lighting ---------------------------------------------------------

    def _stream(self):
        from .transport import HidrawTransport, find_nodes
        node = find_nodes().get("stream")
        if node is None:
            raise DeviceNotFound("KB7 stream interface not found")
        return HidrawTransport(node.path)

    def show_lighting(self, frames, fps: float = 20.0, stream_transport=None) -> None:
        """Stream lighting frames (kb7.lighting.Frame or 360-byte data) to the LEDs.

        `frames` is one frame or an iterable of frames; they are sent at `fps`.
        Swarm II streams continuously while it controls the lighting.
        """
        from .lighting import Frame, send_frame
        t = stream_transport or self._stream()
        try:
            if isinstance(frames, (Frame, bytes, bytearray)):
                frames = [frames]
            retried = False
            for f in frames:
                start = time.monotonic()
                try:
                    send_frame(t, f)
                except IOError:
                    if retried:
                        raise
                    # not in PC mode yet (fresh power-up): switch, then resend
                    retried = True
                    self.start_session()
                    send_frame(t, f)
                time.sleep(max(0.0, 1.0 / fps - (time.monotonic() - start)))
        finally:
            if stream_transport is None:
                t.close()

    def solid_color(self, rgb: tuple[int, int, int], seconds: float = 0.0, fps: float = 20.0) -> None:
        """All LEDs one colour; with seconds > 0 keep streaming it that long."""
        from .lighting import Frame
        f = Frame.solid(rgb)
        n = max(1, int(seconds * fps))
        self.show_lighting((f for _ in range(n)), fps)

    # ---- touchscreen background ---------------------------------------------

    def upload_background(self, picture, progress=None, stream_transport=None) -> bool:
        """Upload a custom background (any picture; needs Pillow) and its thumbnail.

        Takes about 40 seconds. Do not unplug or restart the keyboard before this
        returns. Afterwards pick the background in the keyboard's own display settings. `picture` can also be a (background, thumbnail) tuple of raw
        data (480x800 RGB565 LE, and 142x148 RGB565 + A8).
        """
        from .images import (TARGET_BACKGROUND, TARGET_THUMBNAIL, Uploader,
                             background_from_image)
        from .transport import HidrawTransport, find_nodes
        if isinstance(picture, tuple):
            bg, thumb = picture
        else:
            bg, thumb = background_from_image(picture)
        t = stream_transport
        if t is None:
            node = find_nodes().get("stream")
            if node is None:
                raise DeviceNotFound("KB7 stream interface not found")
            t = HidrawTransport(node.path)
        try:
            up = Uploader(t)
            up.send(TARGET_BACKGROUND, bg, progress)
            time.sleep(5.0)                 # Swarm II waits 5 s between the two transfers
            up.send(TARGET_THUMBNAIL, thumb, progress)
        finally:
            if stream_transport is None:
                t.close()
        return True

    # ---- events -------------------------------------------------------------

    def events(self, timeout: float | None = None) -> Iterator[_events.Event]:
        """Yield decoded input events (dial, media keys, tiles, vendor events).

        Stops after `timeout` seconds without input, or runs forever if None.
        """
        while True:
            r = self.t.read(timeout)
            if r is None:
                return
            yield _events.decode(r)
