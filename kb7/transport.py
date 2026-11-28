"""Low-level access to the KB7's HID interfaces through Linux hidraw.

The KB7 (USB 10f5:5038) exposes four HID interfaces. They are identified here by
the content of their report descriptors rather than by interface number, so the
driver keeps working if the kernel numbers hidraw nodes differently.

Roles:
    control  - usage page 0xFF03 feature reports (all configuration) and the
               consumer / system / N-key-rollover / vendor-event input reports
    stream   - usage page 0xFF00, raw 64-byte in/out reports (lighting stream)
    aux      - usage page 0xFF90, 64-byte in/out + feature (purpose unknown)
    boot     - standard boot keyboard (plain typing; never opened by this driver)
"""
from __future__ import annotations

import fcntl
import glob
import os
import select
import time
from dataclasses import dataclass

from .errors import DeviceNotFound

VID = 0x10F5
PID = 0x5038


def _ioc(direction: int, nr: int, size: int) -> int:
    return (direction << 30) | (size << 16) | (ord("H") << 8) | nr


def _hidiocsfeature(n: int) -> int:
    return _ioc(3, 0x06, n)


def _hidiocgfeature(n: int) -> int:
    return _ioc(3, 0x07, n)


@dataclass
class HidNode:
    path: str
    role: str
    descriptor: bytes


def _classify(rd: bytes) -> str:
    if b"\x06\x03\xff" in rd:
        return "control"
    if rd.startswith(b"\x06\x00\xff"):
        return "stream"
    if rd.startswith(b"\x06\x90\xff"):
        return "aux"
    if rd.startswith(b"\x05\x01\x09\x06"):
        return "boot"
    return "unknown"


def find_nodes(vid: int = VID, pid: int = PID) -> dict[str, HidNode]:
    """Return {role: HidNode} for the first matching keyboard."""
    want = f"HID_ID=0003:{vid:08X}:{pid:08X}"
    nodes: dict[str, HidNode] = {}
    for sysdir in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        try:
            with open(f"{sysdir}/device/uevent") as f:
                if want not in f.read().upper():
                    continue
            with open(f"{sysdir}/device/report_descriptor", "rb") as f:
                rd = f.read()
        except OSError:
            continue
        role = _classify(rd)
        nodes.setdefault(role, HidNode("/dev/" + os.path.basename(sysdir), role, rd))
    return nodes


class HidrawTransport:
    """Feature-report and input-report access to one hidraw node."""

    def __init__(self, path: str):
        self.path = path
        self.fd = os.open(path, os.O_RDWR)

    def close(self) -> None:
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1

    RETRIES = 4

    def _ioctl(self, req, buf):
        # The keyboard stalls requests (EPIPE) while it is busy, e.g. right after a
        # tile change or while it redraws the screen; a short wait and retry works.
        for attempt in range(self.RETRIES + 1):
            try:
                return fcntl.ioctl(self.fd, req, buf, True)
            except BrokenPipeError:
                if attempt == self.RETRIES:
                    raise
                time.sleep(0.15 * (attempt + 1))

    def get_feature(self, report_id: int, size: int) -> bytes:
        buf = bytearray(size)
        buf[0] = report_id
        n = self._ioctl(_hidiocgfeature(size), buf)
        return bytes(buf[:n])

    def set_feature(self, data: bytes) -> None:
        buf = bytearray(data)
        self._ioctl(_hidiocsfeature(len(buf)), buf)

    def read(self, timeout: float | None = None) -> bytes | None:
        """Read one input report, or None on timeout."""
        r, _, _ = select.select([self.fd], [], [], timeout)
        if not r:
            return None
        return os.read(self.fd, 1024)

    def write(self, data: bytes) -> None:
        os.write(self.fd, bytes(data))


class FakeTransport:
    """In-memory stand-in for the keyboard, for tests and offline development.

    `blocks` maps (profile, block_code) -> raw report bytes, and `globals_`
    maps report_id -> raw report bytes. Writes are recorded in `self.writes`
    and stored so a following read returns them, like the real device.
    """

    def __init__(self, blocks: dict | None = None, globals_: dict | None = None):
        self.blocks = dict(blocks or {})
        self.globals = dict(globals_ or {})
        self.selected: tuple[int, int] | None = None
        self.writes: list[bytes] = []
        self.inputs: list[bytes] = []

    def close(self) -> None:
        pass

    def get_feature(self, report_id: int, size: int) -> bytes:
        if report_id == 0x05:
            return bytes([0x05, 0x01, 0x00, 0x00])
        data = None
        if self.selected and self.selected in self.blocks and self.blocks[self.selected][0] == report_id:
            data = self.blocks[self.selected]
        elif report_id in self.globals:
            data = self.globals[report_id]
        if data is None:
            return bytes([report_id]) + bytes(size - 1)
        return bytes(data[:size])

    def set_feature(self, data: bytes) -> None:
        from .protocol import locate_report

        data = bytes(data)
        if data[0] == 0x05:
            self.selected = (data[1], data[2])
            return
        self.writes.append(data)
        loc = locate_report(data)
        if loc is not None:
            self.blocks[loc] = data
        else:
            self.globals[data[0]] = data

    def read(self, timeout: float | None = None) -> bytes | None:
        return self.inputs.pop(0) if self.inputs else None

    def write(self, data: bytes) -> None:
        self.writes.append(bytes(data))


def open_control(path: str | None = None) -> HidrawTransport:
    if path is None:
        node = find_nodes().get("control")
        if node is None:
            raise DeviceNotFound(
                "KB7 control interface not found. Is it plugged in, not in use "
                "elsewhere, and readable (see udev/70-kb7.rules)?"
            )
        path = node.path
    return HidrawTransport(path)
