"""Offline tests built from real reports captured from a KB7 on firmware 1.41."""
import json
import pathlib
import unittest

from kb7 import KB7, FakeTransport, ScreenKeys, ScreenLayout
from kb7 import events, protocol
from kb7.screen import encode_cell_mode
from kb7.live import encode_mixer_entry
from kb7.profiles import decode_profile_names

FIX = {k: bytes.fromhex(v) for k, v in
       json.loads((pathlib.Path(__file__).parent / "fixtures.json").read_text()).items()}
PER_PROFILE = {"20", "21", "22", "23", "25", "26", "27", "29", "2b", "2c", "2d",
               "11", "17", "30", "31", "32"}


class Framing(unittest.TestCase):
    def test_every_captured_report_has_valid_checksum(self):
        for key, data in FIX.items():
            if key in ("09", "0d", "06"):
                continue   # these short status reports carry no checksum
            with self.subTest(report=key):
                protocol.check(data)

    def test_seal_is_identity_on_valid_reports(self):
        for key in ("25", "29", "16", "28set"):
            self.assertEqual(protocol.seal(FIX[key]), FIX[key])

    def test_locate_report(self):
        self.assertEqual(protocol.locate_report(FIX["25"]), (0, 0xB8))
        self.assertEqual(protocol.locate_report(FIX["29"]), (0, 0xB9))
        self.assertEqual(protocol.locate_report(FIX["31"]), (0, 0xB4))


class Screen(unittest.TestCase):
    def test_layout_decodes_default_page(self):
        lay = ScreenLayout.decode(FIX["25"])
        names = [c.name for c in lay.cells[3:12]]
        self.assertEqual(names, ["Print", "Scroll Lock", "Break", "Insert", "Home",
                                 "Page Up", "Delete", "End", "Page Down"])

    def test_swap_reproduces_swarm_write(self):
        lay = ScreenLayout.decode(FIX["25"])
        lay.swap(lay.index_of(0x0B), lay.index_of(0x0E))     # Print <-> Insert
        self.assertEqual(lay.encode(), FIX["25swap"])

    def test_keys_decode(self):
        keys = ScreenKeys.decode(FIX["29"])
        first = keys.used()[0]
        self.assertEqual((first.cell, first.usage, first.kind, first.label), (3, 0x46, 0x0C, "PRINT"))
        self.assertEqual(keys.encode(), FIX["29"])

    def test_remap_reproduces_swarm_write(self):
        keys = ScreenKeys.decode(FIX["29"])
        keys.set_key(3, 0x48, "Pause")                 # cell 3 -> Pause/Break
        self.assertEqual(keys.encode(), FIX["29remap"])
        self.assertEqual(encode_cell_mode(3), FIX["35remap"])

    def test_label_length_enforced(self):
        keys = ScreenKeys.decode(FIX["29"])
        keys.used()[0].label = "THIS IS TOO LONG"
        with self.assertRaises(ValueError):
            keys.encode()


class Other(unittest.TestCase):
    def test_profile_names(self):
        self.assertEqual(decode_profile_names(FIX["16"]),
                         [f"DEFAULT 0{i}" for i in range(1, 6)])

    def test_mixer_encoder_matches_capture(self):
        self.assertEqual(encode_mixer_entry("SystemVolume", 100), FIX["28set"])

    def test_events(self):
        self.assertEqual(events.decode(bytes.fromhex("01 20 00 00")).pressed, ["volume_down"])
        ev = events.decode(bytes.fromhex("03 00 02 80 01 00 00 00"))
        self.assertEqual((ev.kind, ev.group, ev.code, ev.value[0]), ("vendor", 2, 0x80, 1))
        self.assertEqual(events.decode(bytes.fromhex("03 00 fc 01 00 00 00 00")).kind, "touch")
        ev = events.decode(bytes.fromhex("33 01 05 05 00 00 01 01 00 00 00 00"))
        self.assertEqual((ev.kind, ev.cell, ev.is_down), ("tile", 5, True))
        ev = events.decode(bytes.fromhex("04 01 00 00 00 10" + "00" * 15))
        self.assertEqual((ev.modifiers, ev.usages), (["lctrl"], [0x1C]))


class DeviceWithFake(unittest.TestCase):
    def setUp(self):
        blocks = {(0, 0xB8): FIX["25"], (0, 0xB9): FIX["29"]}
        self.fake = FakeTransport(blocks=blocks, globals_={0x16: FIX["16"]})
        self.kb = KB7(self.fake)
        self.kb.SELECT_DELAY = self.kb.WRITE_SETTLE = 0

    def test_read_and_write_roundtrip(self):
        lay = self.kb.screen_layout(0)
        lay.swap(lay.index_of(0x0B), lay.index_of(0x0E))
        self.kb.write(lay.encode())
        self.assertEqual(self.fake.writes[-1], FIX["25swap"])
        self.assertEqual(self.kb.screen_layout(0).cells[3].name, "Insert")

    def test_write_rejects_bad_checksum(self):
        bad = bytearray(FIX["25"])
        bad[20] ^= 1
        with self.assertRaises(Exception):
            self.kb.write(bytes(bad))
        self.assertEqual(self.fake.writes, [])

    def test_remap_cell(self):
        self.kb.remap_cell(0, 3, 0x48, "Pause")
        self.assertEqual(self.fake.writes[-2:], [FIX["29remap"], FIX["35remap"]])

    def test_restore_writes_only_changes(self):
        backup = {"p0_b8": FIX["25swap"].hex(), "p0_b9": FIX["29"].hex()}
        self.assertEqual(self.kb.restore(backup, profiles=[0]), ["p0_b8"])


if __name__ == "__main__":
    unittest.main()
