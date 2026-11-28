"""Uploading a custom background to the touchscreen (interface 1, "stream" node).

Protocol (from a Swarm II capture, firmware 1.41). Every packet is a 64-byte OUT
report; the keyboard answers every packet before the next one is sent:

    a5 <target>                      start   -> echoed back
    per 4096-byte sector:
      a5 f1                          begin   -> echoed
      a5 <len> <len bytes of data>   data, len <= 0x3e   -> answered with ff ff ...
      a5 f2                          end (flash write, ~30 ms) -> echoed
    a5 ff                            finish  -> echoed

Targets seen:
    0x00  background, raw 480 x 800 (portrait) RGB565 little-endian, 768,000 bytes
    0x40  picker thumbnail, 142 x 148, RGB565 plane then 8-bit alpha plane, 63,048 bytes

After the upload the new background is chosen on the keyboard itself (its own
display settings), just like after Swarm II uploads one.
"""
from __future__ import annotations

from typing import Iterator

SCREEN_W, SCREEN_H = 480, 800
THUMB_W, THUMB_H = 142, 148
TARGET_BACKGROUND = 0x00
TARGET_THUMBNAIL = 0x40
SECTOR = 4096
CHUNK = 0x3E
PACKET = 64


def _pkt(*body: int | bytes) -> bytes:
    b = bytearray()
    for x in body:
        b += bytes([x]) if isinstance(x, int) else x
    return bytes(b.ljust(PACKET, b"\0"))


def packets(target: int, data: bytes) -> Iterator[bytes]:
    """The exact packet sequence Swarm II sends for one transfer."""
    yield _pkt(0xA5, target)
    for s in range(0, len(data), SECTOR):
        sector = data[s:s + SECTOR]
        yield _pkt(0xA5, 0xF1)
        for c in range(0, len(sector), CHUNK):
            piece = sector[c:c + CHUNK]
            yield _pkt(0xA5, len(piece), piece)
        yield _pkt(0xA5, 0xF2)
    yield _pkt(0xA5, 0xFF)


def rgb565(rgb: bytes) -> bytes:
    """Packed 8-bit RGB triples -> RGB565 little-endian."""
    out = bytearray(len(rgb) // 3 * 2)
    j = 0
    for i in range(0, len(rgb) - 2, 3):
        v = ((rgb[i] & 0xF8) << 8) | ((rgb[i + 1] & 0xFC) << 3) | (rgb[i + 2] >> 3)
        out[j] = v & 0xFF
        out[j + 1] = v >> 8
        j += 2
    return bytes(out)


def _pil():
    try:
        from PIL import Image
    except ImportError:
        raise ImportError("converting pictures needs Pillow: pip install pillow "
                          "(or pass raw RGB565 data to KB7.upload)") from None
    return Image


def background_from_image(img_or_path) -> tuple[bytes, bytes]:
    """Return (background, thumbnail) data for any picture (needs Pillow).

    The picture is scaled to cover 480x800 and centre-cropped. The thumbnail is a
    centre crop of that at 142:148, like Swarm II's.
    """
    Image = _pil()
    img = Image.open(img_or_path) if not hasattr(img_or_path, "convert") else img_or_path
    img = img.convert("RGB")
    full = _cover(Image, img, SCREEN_W, SCREEN_H)
    crop_h = round(SCREEN_W * THUMB_H / THUMB_W)
    top = (SCREEN_H - crop_h) // 2
    thumb = full.crop((0, top, SCREEN_W, top + crop_h)).resize((THUMB_W, THUMB_H), Image.LANCZOS)
    bg = rgb565(full.tobytes())
    th = rgb565(thumb.tobytes()) + bytes([0xFF]) * (THUMB_W * THUMB_H)
    return bg, th


def _cover(Image, img, w: int, h: int):
    scale = max(w / img.width, h / img.height)
    big = img.resize((max(w, round(img.width * scale)), max(h, round(img.height * scale))), Image.LANCZOS)
    left, top = (big.width - w) // 2, (big.height - h) // 2
    return big.crop((left, top, left + w, top + h))


class Uploader:
    """Sends transfers over the stream interface, waiting for each answer."""

    def __init__(self, transport, timeout: float = 1.0):
        self.t = transport
        self.timeout = timeout

    def _drain(self) -> None:
        while self.t.read(0) is not None:
            pass

    def send(self, target: int, data: bytes, progress=None) -> None:
        self._drain()
        pk = list(packets(target, data))
        last = len(pk) - 1
        for i, p in enumerate(pk):
            is_cmd = i == 0 or i == last or p[1] in (0xF1, 0xF2)
            self.t.write(b"\x00" + p)          # report id 0: the interface has no ids
            reply = self.t.read(self.timeout)
            if reply is None:
                raise TimeoutError(f"no answer to packet {i} ({p[:2].hex(' ')})")
            reply = bytes(reply)
            expect = p[:2] if is_cmd else b"\xff\xff"
            if reply[:2] != expect:
                raise IOError(f"unexpected answer {reply[:4].hex(' ')} to {p[:2].hex(' ')}")
            if progress and i % 64 == 0:
                progress(i, len(pk))
        if progress:
            progress(len(pk), len(pk))
