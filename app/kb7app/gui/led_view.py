"""Per-key colour editor: the keyboard, the buttons above it and the light bar,
each showing its colour; click to select (several at once), then paint."""
from __future__ import annotations

from gi.repository import Gdk, GObject, Gtk

from kb7.keys import matrix_index
from kb7.lighting import BUTTON_LEDS, KEY_LEDS, LIGHTBAR_LEDS

from .keyboard_view import GAP, ROWS, UNIT, short

BUTTON_NAMES = {"prev_track": "⏮", "next_track": "⏭", "game_mode": "Game", "profile": "Prof",
                "mute_mic": "Mic", "light_off": "Light"}

GROUPS = {
    "All": None,
    "WASD": ["W", "A", "S", "D"],
    "Arrows": ["Up", "Down", "Left", "Right"],
    "F-keys": ["Esc"] + [f"F{i}" for i in range(1, 13)],
    "Numbers": ["`", "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "-", "=", "Backspace"],
    "Light bar": "lightbar",
    "Top buttons": "buttons",
}

BASE_CSS = b"""
.kb7-led { background-image: none; padding: 0; font-size: 9pt; border: 1px solid #222; }
.kb7-led.selected { border: 3px solid #f6ad55; }
"""


def _contrast(rgb) -> str:
    return "black" if (0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]) > 140 else "white"


class LedView(Gtk.Box):
    __gsignals__ = {"selection-changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        base = Gtk.CssProvider()
        base.load_from_data(BASE_CSS)
        screen = Gdk.Screen.get_default()
        Gtk.StyleContext.add_provider_for_screen(screen, base, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.colors_css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(screen, self.colors_css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
        self.buttons: dict[tuple[int, int], Gtk.Button] = {}
        self.colors: dict[tuple[int, int], tuple[int, int, int]] = {}
        self.selected: set[tuple[int, int]] = set()

        top = Gtk.Box(spacing=GAP)
        top.pack_start(Gtk.Label(label="Buttons above the keys:"), False, False, 0)
        for name, pos in BUTTON_LEDS.items():
            top.pack_start(self._button(pos, BUTTON_NAMES[name], 1.1, name.replace("_", " ")), False, False, 0)
        self.pack_start(top, False, False, 0)

        fixed = Gtk.Fixed()
        for r, row in enumerate(ROWS):
            x = 0.0
            for name, w in row:
                if name is not None:
                    pos = KEY_LEDS[matrix_index(name)]
                    fixed.put(self._button(pos, short(name), w, name), int(x * UNIT), r * UNIT + (8 if r else 0))
                x += w
        self.pack_start(fixed, False, False, 0)

        bar = Gtk.Box(spacing=GAP)
        bar.pack_start(Gtk.Label(label="Light bar:"), False, False, 0)
        for i, pos in enumerate(LIGHTBAR_LEDS):
            bar.pack_start(self._button(pos, str(i + 1), 1.4, f"light bar {i + 1}"), False, False, 0)
        self.pack_start(bar, False, False, 0)

    def _button(self, pos, text, w, tip) -> Gtk.Button:
        b = Gtk.Button(label=text)
        b.set_name(f"led-{pos[0]}-{pos[1]}")
        b.get_style_context().add_class("kb7-led")
        b.set_size_request(int(w * UNIT) - GAP, UNIT - GAP)
        b.set_tooltip_text(tip)
        b.connect("clicked", lambda *_: self.toggle(pos))
        self.buttons[pos] = b
        self.colors[pos] = (0, 0, 0)
        return b

    # ---- selection -------------------------------------------------------
    def toggle(self, pos):
        if pos in self.selected:
            self.selected.discard(pos)
            self.buttons[pos].get_style_context().remove_class("selected")
        else:
            self.selected.add(pos)
            self.buttons[pos].get_style_context().add_class("selected")
        self.emit("selection-changed")

    def select(self, positions, add: bool = False):
        if not add:
            self.clear_selection(emit=False)
        for p in positions:
            if p in self.buttons:
                self.selected.add(p)
                self.buttons[p].get_style_context().add_class("selected")
        self.emit("selection-changed")

    def select_group(self, group: str):
        g = GROUPS[group]
        if g is None:
            self.select(self.buttons.keys())
        elif g == "lightbar":
            self.select(LIGHTBAR_LEDS)
        elif g == "buttons":
            self.select(BUTTON_LEDS.values())
        else:
            self.select(KEY_LEDS[matrix_index(k)] for k in g)

    def clear_selection(self, emit: bool = True):
        for p in self.selected:
            self.buttons[p].get_style_context().remove_class("selected")
        self.selected.clear()
        if emit:
            self.emit("selection-changed")

    # ---- colours ---------------------------------------------------------
    def set_colors(self, colors: dict):
        self.colors.update({p: tuple(c) for p, c in colors.items() if p in self.buttons})
        self._restyle()

    def paint_selected(self, rgb):
        for p in self.selected:
            self.colors[p] = tuple(rgb)
        self._restyle()

    def _restyle(self):
        css = []
        for (r, c), rgb in self.colors.items():
            css.append(f"#led-{r}-{c} {{ background-color: rgb({rgb[0]},{rgb[1]},{rgb[2]}); "
                       f"color: {_contrast(rgb)}; }}")
        self.colors_css.load_from_data("\n".join(css).encode())
