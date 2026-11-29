"""Tile picker: categories on the left, the tiles of the chosen category as cards."""
from __future__ import annotations

from gi.repository import Gdk, GObject, Gtk

from kb7.catalog import TILES

# Ready-made tiles: a firmware tile plus live data and a tap command for this PC.
PRESETS = {
    "preset:mic": {
        "title": "Mic mute", "tile": "discord_mute_mic", "size": "1x1",
        "feed": {"source": "mic_muted", "command": "", "red_above": 0.5, "kind": 2},
        "command": "pactl set-source-mute @DEFAULT_SOURCE@ toggle",
        "tip": "Discord's mic tile driving this PC's microphone: tap toggles mute, the tile turns green while muted",
    },
}

CATEGORIES = [
    ("presets", "This PC", "computer-symbolic", ["__presets__"]),
    ("monitor", "System monitor", "utilities-system-monitor-symbolic", ["performance"]),
    ("media", "Media & volume", "audio-volume-high-symbolic", ["multimedia"]),
    ("shortcuts", "Shortcuts", "input-keyboard-symbolic", ["shortcuts", "windows"]),
    ("tools", "Tools & actions", "preferences-system-symbolic", ["tools", "device", "functions"]),
    ("games", "Games", "applications-games-symbolic", ["steam", "cs2"]),
    ("streaming", "Streaming", "camera-video-symbolic", ["obs", "streamlabs"]),
    ("chat", "Discord", "user-available-symbolic", ["discord"]),
]
PREFIX = {"cs2": "CS2 ", "obs": "OBS ", "streamlabs": "Streamlabs ", "steam": "", "discord": ""}

CSS = b"""
.kb7-card { padding: 8px; min-width: 120px; min-height: 64px; }
.kb7-card.chosen { background-image: none; background-color: #2b6cb0; color: white; }
.kb7-chip { font-size: 8pt; opacity: 0.75; }
"""


CLEAR_NAMES = {"cpu": "CPU usage %", "gpu": "GPU usage %", "ram": "RAM usage %",
               "cpu_temp": "CPU temp °C", "gpu_temp": "GPU temp °C"}


def tile_title(t) -> str:
    if t.name in CLEAR_NAMES:
        return CLEAR_NAMES[t.name]
    label = t.label.replace("Discord ", "") if t.group == "discord" else t.label
    return PREFIX.get(t.group, "") + label


class TilePicker(Gtk.Box):
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, current: str | None = None):
        super().__init__(spacing=0)
        prov = Gtk.CssProvider()
        prov.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.selected = current
        self.cards: dict[str, Gtk.Button] = {}
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        cats = Gtk.ListBox()
        cats.set_selection_mode(Gtk.SelectionMode.SINGLE)
        cats.set_size_request(170, -1)
        start_row = None
        for cid, title, icon, groups in CATEGORIES:
            tiles = list(PRESETS) if groups == ["__presets__"] else [t for t in TILES if t.group in groups]
            row = Gtk.ListBoxRow()
            hb = Gtk.Box(spacing=8)
            hb.set_border_width(8)
            hb.pack_start(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.MENU), False, False, 0)
            hb.pack_start(Gtk.Label(label=title, xalign=0), True, True, 0)
            hb.pack_start(Gtk.Label(label=str(len(tiles))), False, False, 0)
            row.add(hb)
            row.cid = cid
            cats.add(row)
            if current and any(getattr(t, "name", t) == current for t in tiles):
                start_row = row
            flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4,
                               min_children_per_line=2, homogeneous=True, row_spacing=6, column_spacing=6)
            flow.set_border_width(8)
            for t in tiles:
                flow.add(self._preset_card(t) if isinstance(t, str) else self._card(t))
            sw = Gtk.ScrolledWindow()
            sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            sw.add(flow)
            self.stack.add_named(sw, cid)
        cats.connect("row-selected", lambda _lb, row: row and self.stack.set_visible_child_name(row.cid))
        frame = Gtk.Frame()
        frame.add(cats)
        self.pack_start(frame, False, False, 0)
        self.pack_start(self.stack, True, True, 0)
        self.set_size_request(640, 300)
        first = start_row or cats.get_row_at_index(0)
        cats.select_row(first)
        # the stack ignores a child that is not shown yet; switch again once mapped
        self.connect("map", lambda *_: self.stack.set_visible_child_name(first.cid))
        if current in self.cards:
            self.cards[current].get_style_context().add_class("chosen")

    def _card(self, t) -> Gtk.Button:
        b = Gtk.Button()
        b.get_style_context().add_class("kb7-card")
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        title = Gtk.Label(label=tile_title(t), wrap=True, justify=Gtk.Justification.CENTER, max_width_chars=14)
        v.pack_start(title, True, True, 0)
        chips = [t.size if t.size != "1x1" else "", "live" if t.live else ""]
        chip = Gtk.Label(label="  ".join(c for c in chips if c))
        chip.get_style_context().add_class("kb7-chip")
        v.pack_start(chip, False, False, 0)
        b.add(v)
        b.set_tooltip_text(f"{t.label} (type 0x{t.type:02x}, id {t.tile_id})")
        b.connect("clicked", lambda *_: self.choose(t.name))
        self.cards[t.name] = b
        return b

    def _preset_card(self, key: str) -> Gtk.Button:
        p = PRESETS[key]
        b = Gtk.Button()
        b.get_style_context().add_class("kb7-card")
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        v.pack_start(Gtk.Label(label=p["title"], wrap=True, justify=Gtk.Justification.CENTER), True, True, 0)
        chip = Gtk.Label(label="live + tap" if p["feed"] else "tap")
        chip.get_style_context().add_class("kb7-chip")
        v.pack_start(chip, False, False, 0)
        b.add(v)
        b.set_tooltip_text(p["tip"])
        b.connect("clicked", lambda *_: self.choose(key))
        self.cards[key] = b
        return b

    def choose(self, name: str):
        if self.selected in self.cards:
            self.cards[self.selected].get_style_context().remove_class("chosen")
        self.selected = name
        self.cards[name].get_style_context().add_class("chosen")
        self.emit("changed")
