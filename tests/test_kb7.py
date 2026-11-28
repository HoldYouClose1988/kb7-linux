"""Offline tests built from real reports captured from a KB7 on firmware 1.41."""
import json
import pathlib
import unittest

from kb7 import KB7, FakeTransport, ScreenKeys, ScreenLayout
from kb7 import events, protocol
from kb7.screen import encode_cell_mode
from kb7.live import encode_mixer_entry
from kb7.profiles import decode_profile_names

RAW = json.loads((pathlib.Path(__file__).parent / "fixtures.json").read_text())
FIX = {k: bytes.fromhex(v) for k, v in RAW.items() if isinstance(v, str)}
PER_PROFILE = {"20", "21", "22", "23", "25", "26", "27", "29", "2b", "2c", "2d",
               "11", "17", "30", "31", "32"}


class Framing(unittest.TestCase):
    def test_every_captured_report_has_valid_checksum(self):
        for key, data in FIX.items():
            if key.split("_")[0] in ("09", "0d", "06") or key.startswith("a3"):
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
        self.assertEqual(events.decode(bytes.fromhex("03 00 02 02 01 00 00 00")).key, "CapsLock")
        self.assertEqual(events.decode(bytes.fromhex("03 00 cc ff 00 00 00 00")).step, -1)
        ev = events.decode(bytes.fromhex("33 01 05 05 00 00 01 01 00 00 00 00"))
        self.assertEqual((ev.kind, ev.cell, ev.is_down), ("tile", 5, True))
        ev = events.decode(bytes.fromhex("04 01 00 00 00 10" + "00" * 15))
        self.assertEqual((ev.modifiers, ev.usages), (["lctrl"], [0x1C]))


class SwarmWritesReproduced(unittest.TestCase):
    """Each encoder must produce exactly what Swarm II sent for the same change."""

    def test_primary_remaps(self):
        from kb7.keys import PrimaryLayer
        lay = PrimaryLayer.decode(FIX["20"])
        lay.remap("K", "L")
        self.assertEqual(lay.encode(), FIX["20k"])
        lay.remap("F8", "F7")
        self.assertEqual(lay.encode(), FIX["20f8"])

    def test_key_actuation(self):
        from kb7.keys import KeyActuation
        act = KeyActuation.decode(FIX["26"])
        act.set("W", 0x0D)
        self.assertEqual(act.encode(), FIX["26w"])

    def test_hall_modes(self):
        from kb7.keys import HallModes
        hm = HallModes.decode(FIX["2b"])
        hm.set("W", "rapid_trigger")
        self.assertEqual(hm.encode(), FIX["2b_rt"])
        hm.set("E", "dynamic_input")
        self.assertEqual(hm.encode(), FIX["2b_di"])

    def test_dynamic_input(self):
        from kb7.keys import DynamicInput
        di = DynamicInput.decode(FIX["31"])
        di.pair("E", "R")
        self.assertEqual(di.encode(), FIX["31di"])

    def test_globals(self):
        from kb7.settings import encode_overall_actuation, encode_profile_name
        self.assertEqual(encode_overall_actuation(FIX["24"], 0, 0x10), FIX["24act"])
        self.assertEqual(encode_profile_name(FIX["16"], 0, "lol"), FIX["16lol"])

    def test_wheel(self):
        from kb7.settings import Wheel, WheelAction
        w = Wheel.decode(FIX["17"])
        w.actions[1], w.actions[2] = WheelAction(0x0F, 0x08), WheelAction(0x0E, 0x08)
        self.assertEqual(w.encode(), FIX["17b"])

    def test_mixer_two_apps(self):
        from kb7.settings import encode_mixer
        self.assertEqual(encode_mixer([("SystemVolume", 100), ("Mozilla Firefox", 100)]), FIX["28two"])

    def test_macro_cell_mode(self):
        from kb7.screen import MODE_MACRO
        self.assertEqual(encode_cell_mode(2, MODE_MACRO, 2), FIX["35macro"])
        keys = ScreenKeys.decode(FIX["29macro"])
        e = keys.entries[2]
        self.assertEqual((e.kind, e.label, e.tag), (0x07, "T AWP weap", 1))
        self.assertEqual(keys.encode(), FIX["29macro"])


class Widgets(unittest.TestCase):
    def test_place_cpu_widget(self):
        self.assertEqual(encode_cell_mode(0, 1, 0, tile_type=0x3A), FIX["w35cpu"])

    def test_widget_values_match_swarm(self):
        from kb7.live import encode_widget_values
        self.assertEqual(encode_widget_values([(0, 2), (2, 0x23), (1, 0x14)]), FIX["a3three"])
        self.assertEqual(encode_widget_values([(3, 9, 1)]), FIX["a3count"])


class Display(unittest.TestCase):
    def test_display_matches_swarm(self):
        from kb7.settings import Misc
        base = Misc.decode(bytes.fromhex("0d141e0a000f64") + bytes(13))
        self.assertEqual(base.screen_timeout, 30)
        self.assertEqual(base.screen_brightness, 100)
        self.assertEqual(base.with_display(brightness=20).hex(), "0d141e02000f64" + "00" * 13)
        self.assertEqual(base.with_display(brightness=60, timeout=0).hex(), "0d140006000f64" + "00" * 13)
        with self.assertRaises(ValueError):
            base.with_display(brightness=10)


class Backlight(unittest.TestCase):
    def test_backlight_edits_match_swarm(self):
        # capture 13b: snake, heartbeat, brightness 0 then 100, speed 0 then 100
        from kb7.settings import Backlight
        f = [bytes.fromhex(h) for h in RAW["11_13b"]]
        b = Backlight.decode(f[0])
        self.assertEqual((b.mode_name, b.speed, b.brightness), ("snake", 6, 0x32))
        steps = [dict(mode="heartbeat"), dict(brightness=0), dict(brightness=99),
                 dict(speed=1), dict(speed=11)]
        for want, kw in zip(f[1:], steps):
            got = Backlight.decode(b.raw).encode(**kw)
            self.assertEqual(got, want, kw)
            b = Backlight.decode(got)


class BacklightColour(unittest.TestCase):
    def test_solid_colours_match_swarm(self):
        # capture 13b2: Fully Lit set to green, blue, white
        from kb7.settings import Backlight
        f = [bytes.fromhex(h) for h in RAW["11_colour"]]
        for (before, after), rgb in zip([f[0:2], f[2:4], f[4:6]],
                                        [(0, 255, 0), (0, 0, 255), (255, 255, 255)]):
            self.assertEqual(Backlight.decode(before).encode(colors=rgb), after, rgb)
        self.assertEqual(Backlight.decode(f[5]).color(0, 0), (255, 255, 255))


class Layers(unittest.TestCase):
    def test_layer_decode_and_remap(self):
        from kb7.keys import KIND_EASY_SHIFT, KIND_KEY, KIND_NONE, Layer, matrix_index, usage
        g = Layer.decode(FIX["22"])
        self.assertEqual(g.entries[matrix_index("CapsLock")], (0x0B, KIND_EASY_SHIFT))
        self.assertEqual(g.entries[matrix_index("LMeta")], (0, KIND_NONE))
        g.remap("J", "L")
        out = g.encode()
        diff = [i for i in range(len(out) - 2) if out[i] != FIX["22"][i]]
        self.assertEqual(diff, [8 + 4 * matrix_index("J")])
        self.assertEqual(Layer.decode(out).entries[matrix_index("J")], (usage("L"), KIND_KEY))

    def test_layer_via_device(self):
        kb = KB7(FakeTransport(blocks={(0, 0xA1): FIX["21"]}))
        fn = kb.layer(0, "fn")
        fn.remap("J", "K")
        kb.write(fn.encode())
        from kb7.keys import KIND_KEY, matrix_index, usage
        self.assertEqual(kb.layer(0, "fn").entries[matrix_index("J")], (usage("K"), KIND_KEY))


class KeyLeds(unittest.TestCase):
    def test_key_leds_cover_us_layout(self):
        from kb7.lighting import BUTTON_LEDS, KEY_LEDS, LED_POSITIONS, LIGHTBAR_LEDS, key_led
        self.assertEqual(len(KEY_LEDS), 85)
        self.assertEqual(len(set(KEY_LEDS.values())), 85)
        self.assertEqual(key_led("Esc"), (0, 0))
        iso = {"\\(ISO)", "#(ISO)", "Intl1", "Intl2", "Intl3", "Intl4", "Intl5"}
        from kb7.keys import FACTORY_LAYOUT, USAGE_NAMES
        us = {KEY_LEDS[i] for i, u in enumerate(FACTORY_LAYOUT) if USAGE_NAMES[u] not in iso}
        rest = set(BUTTON_LEDS.values()) | set(LIGHTBAR_LEDS)
        self.assertEqual(us | rest, set(LED_POSITIONS))


class MixerEvents(unittest.TestCase):
    def test_mixer_slider_and_tile(self):
        from kb7.events import decode
        e = decode(bytes.fromhex("330000060000033c00000000"))
        self.assertEqual((e.kind, e.row, e.volume), ("mixer", 0, 0x3C))
        a = decode(bytes.fromhex("330003070002033700000000"))
        self.assertEqual((a.kind, a.row, a.volume), ("mixer", 2, 0x37))
        t = decode(bytes.fromhex("3301090900000100000000"))
        self.assertEqual((t.kind, t.cell, t.is_down), ("tile", 9, False))


class MasterVolume(unittest.TestCase):
    def test_master_volume_matches_swarm(self):
        from kb7.live import encode_master_volume
        self.assertEqual(encode_master_volume(94)[:12].hex(), "a3000100000d5e0001005e00")
        self.assertEqual(encode_master_volume(94, muted=True)[8], 0)
        from kb7.live import encode_app_volumes
        self.assertEqual(encode_app_volumes([100, 100, 100])[:15].hex(), "a30001000" + "30e006464006464006464")


class Session(unittest.TestCase):
    def test_start_session_waits_for_confirmation(self):
        t = FakeTransport(globals_={0x09: FIX["09"]})
        t.inputs = [bytes.fromhex("0300 3120eae90100".replace(" ", ""))]
        kb = KB7(t)
        self.assertTrue(kb.start_session(timeout=0.1))
        self.assertIn(bytes([0x0E, 0x05, 0x01, 0x00, 0x00]), t.writes)
        self.assertEqual(t.writes[-1][0], 0x28)

    def test_start_session_without_answer(self):
        kb = KB7(FakeTransport(globals_={0x09: FIX["09"]}))
        self.assertFalse(kb.start_session(timeout=0.05, mixer=False))


class Catalog(unittest.TestCase):
    # Swarm II placing Steam, eight CS2 tiles and three Streamlabs tiles (capture 12)
    CAPTURED = [
        (0, "steam", "350c0100010042000000850000"),
        (1, "cs2_rounds_won", "350c01010100" "3d000100820000"),
        (2, "cs2_rounds_lost", "350c01020100" "3d000200840000"),
        (3, "cs2_equipped", "350c01030100" "3d0007008a0000"),
        (4, "cs2_ammo", "350c01040100" "3d000a008e0000"),
        (5, "cs2_health", "350c01050100" "3d000300880000"),
        (6, "cs2_armour", "350c01060100" "3d0005008b0000"),
        (7, "cs2_kda", "350c01070100" "3d0008008f0000"),
        (8, "cs2_played", "350c01080100" "3d000000880000"),
        (9, "streamlabs_stream", "350c01090100" "44000000900000"),
        (10, "streamlabs_record", "350c010a0100" "44000100920000"),
        (11, "streamlabs_save_replay", "350c010b0100" "44000200940000"),
    ]

    def test_third_party_tiles_match_swarm(self):
        from kb7.catalog import lookup
        for cell, name, hexstr in self.CAPTURED:
            t, tid = lookup(name)
            self.assertEqual(encode_cell_mode(cell, 1, tid, tile_type=t).hex(), hexstr[:24], name)

    def test_place_widget_by_name_and_app_id(self):
        kb = KB7(FakeTransport())
        kb.WRITE_SETTLE = 0
        kb.place_widget(4, "cs2_ammo")
        kb.place_widget(5, 3109)
        kb.place_widget(6, (0x3D, 10))
        sent = [r for r in kb.t.writes if r[0] == 0x35]
        self.assertEqual([r[3] for r in sent], [4, 5, 6])
        self.assertEqual({r[6] for r in sent}, {0x3D})
        self.assertEqual({r[8] for r in sent}, {10})

    def test_status_entry_matches_swarm(self):
        from kb7.live import WIDGET_STATUS, encode_widget_values
        b = encode_widget_values([(9, 0, 0, WIDGET_STATUS)])
        self.assertEqual(b[:12].hex(), "a300010109020000000000" "00")

    def test_names_unique(self):
        from kb7.catalog import TILES
        self.assertEqual(len({t.name for t in TILES}), len(TILES))
        self.assertEqual(len({(t.type, t.tile_id) for t in TILES}), len(TILES))


class Lighting(unittest.TestCase):
    def test_red_frame_matches_swarm(self):
        from kb7.lighting import Frame, frame_packets
        captured = [bytes.fromhex(h) for h in RAW["light_red_packets"]]
        self.assertEqual(frame_packets(Frame.solid((255, 0, 0))), captured)


class Images(unittest.TestCase):
    def test_packetisation(self):
        from kb7.images import packets
        data = bytes(range(256)) * 32 + b"\x01\x02"           # 2 sectors + 2 bytes
        pk = list(packets(0x00, data))
        self.assertEqual(pk[0][:2], b"\xa5\x00")
        self.assertEqual(pk[1][:2], b"\xa5\xf1")
        self.assertEqual(pk[2][:2], b"\xa5\x3e")
        self.assertEqual(pk[2][2:64], data[:62])
        self.assertTrue(all(len(p) == 64 for p in pk))
        # sector 1: f1, 66x62 + 1x4 bytes, f2
        self.assertEqual(pk[68][:6], b"\xa5\x04" + data[4092:4096])
        self.assertEqual(pk[69][:2], b"\xa5\xf2")
        self.assertEqual(pk[-3][:4], b"\xa5\x02\x01\x02")
        self.assertEqual(pk[-1][:2], b"\xa5\xff")
        payload = b"".join(p[2:2 + p[1]] for p in pk if 0 < p[1] <= 0x3e)
        self.assertEqual(payload, data)

    def test_rgb565(self):
        from kb7.images import rgb565
        self.assertEqual(rgb565(bytes([255, 0, 0, 0, 255, 0, 0, 0, 255])), bytes.fromhex("00f8e0071f00"))

    def test_uploader_handshake(self):
        from kb7.images import Uploader

        class Echo:
            def __init__(self):
                self.out, self.last = [], None
            def write(self, d):
                self.out.append(d)
                p = d[1:]
                self.last = p[:2] if (len(self.out) == 1 or p[1] in (0xf1, 0xf2, 0xff)) else b"\xff\xff"
            def read(self, timeout=None):
                r, self.last = self.last, None
                return r

        t = Echo()
        Uploader(t).send(0x40, bytes(100))
        self.assertEqual(t.out[0][:3], b"\x00\xa5\x40")
        self.assertEqual(t.out[-1][:3], b"\x00\xa5\xff")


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

    def test_factory_reset_restores_changed_block(self):
        self.fake.globals[0x24] = FIX["24act"]
        self.fake.blocks[(0, 0xB8)] = FIX["25swap"]
        written = self.kb.factory_reset(profiles=[0])
        self.assertIn("p0_b8", written)            # the swapped layout goes back
        self.assertIn("global_24", written)
        self.assertEqual(self.fake.globals[0x24][2], 0x0C)
        self.assertEqual(self.fake.blocks[(0, 0xB8)], FIX["25"])

    def test_restore_writes_only_changes(self):
        backup = {"p0_b8": FIX["25swap"].hex(), "p0_b9": FIX["29"].hex()}
        self.assertEqual(self.kb.restore(backup, profiles=[0]), ["p0_b8"])


if __name__ == "__main__":
    unittest.main()
