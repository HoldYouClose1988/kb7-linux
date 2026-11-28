"""Clickable picture of the KB7 key layout (US ANSI TKL plus the extra matrix keys)."""
from __future__ import annotations

from gi.repository import Gdk, GObject, Gtk

from kb7.keys import matrix_index

UNIT = 46
GAP = 4

# (label, width in key units); None = blank space of that width
ROWS = [
    [("Esc", 1), (None, 1), ("F1", 1), ("F2", 1), ("F3", 1), ("F4", 1), (None, .5),
     ("F5", 1), ("F6", 1), ("F7", 1), ("F8", 1), (None, .5), ("F9", 1), ("F10", 1), ("F11", 1), ("F12", 1)],
    [("`", 1), ("1", 1), ("2", 1), ("3", 1), ("4", 1), ("5", 1), ("6", 1), ("7", 1), ("8", 1), ("9", 1),
     ("0", 1), ("-", 1), ("=", 1), ("Backspace", 2)],
    [("Tab", 1.5), ("Q", 1), ("W", 1), ("E", 1), ("R", 1), ("T", 1), ("Y", 1), ("U", 1), ("I", 1), ("O", 1),
     ("P", 1), ("[", 1), ("]", 1), ("\\", 1.5)],
    [("CapsLock", 1.75), ("A", 1), ("S", 1), ("D", 1), ("F", 1), ("G", 1), ("H", 1), ("J", 1), ("K", 1),
     ("L", 1), (";", 1), ("'", 1), ("Enter", 2.25)],
    [("LShift", 2.25), ("Z", 1), ("X", 1), ("C", 1), ("V", 1), ("B", 1), ("N", 1), ("M", 1), (",", 1),
     (".", 1), ("/", 1), ("RShift", 2.75), (None, .25), ("Up", 1)],
    [("LCtrl", 1.25), ("LMeta", 1.25), ("LAlt", 1.25), ("Space", 6.25), ("RAlt", 1.25), ("Fn", 1.25),
     ("Menu", 1.25), ("RCtrl", 1.25), (None, .25), ("Left", 1), ("Down", 1), ("Right", 1)],
]
EXTRA = ["\\(ISO)", "#(ISO)", "Intl1", "Intl2", "Intl3", "Intl4", "Intl5"]

SHORT = {"Backspace": "Bksp", "CapsLock": "Caps", "LShift": "Shift", "RShift": "Shift",
         "LCtrl": "Ctrl", "RCtrl": "Ctrl", "LAlt": "Alt", "RAlt": "Alt", "LMeta": "Super",
         "RMeta": "Super", "PageUp": "PgUp", "PageDown": "PgDn", "PrintScreen": "PrtSc",
         "ScrollLock": "ScrLk", "Delete": "Del", "Insert": "Ins", "\\(ISO)": "ISO \\",
         "#(ISO)": "ISO #", "Left": "←", "Right": "→", "Up": "↑", "Down": "↓", "Space": "Space",
         "NumLock": "NumLk"}


def short(name: str) -> str:
    return SHORT.get(name, name)


CSS = b"""
.kb7-key { padding: 0; font-size: 9pt; }
.kb7-key.changed { background-image: none; background-color: #2b6cb0; color: white; }
.kb7-key.special { background-image: none; background-color: #6b46c1; color: white; }
.kb7-key.disabled { background-image: none; background-color: #555; color: #bbb; }
.kb7-key.selected { border: 2px solid #f6ad55; }
"""


class KeyboardView(Gtk.Box):
    __gsignals__ = {"key-selected": (GObject.SignalFlags.RUN_FIRST, None, (int,))}

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        prov = Gtk.CssProvider()
        prov.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.buttons: dict[int, Gtk.Button] = {}
        self.names: dict[int, str] = {}
        self.selected: int | None = None
        fixed = Gtk.Fixed()
        for r, row in enumerate(ROWS):
            x = 0.0
            for name, w in row:
                if name is not None:
                    self._add(fixed, name, x, r, w)
                x += w
        self.pack_start(fixed, False, False, 0)
        extra = Gtk.Box(spacing=GAP)
        extra.pack_start(Gtk.Label(label="Extra matrix keys (ISO / international, not on US boards):"), False, False, 0)
        for name in EXTRA:
            extra.pack_start(self._button(name, 1.2), False, False, 0)
        self.pack_start(extra, False, False, 0)

    def _button(self, name: str, w: float) -> Gtk.Button:
        idx = matrix_index(name)
        b = Gtk.Button()
        b.get_style_context().add_class("kb7-key")
        b.set_size_request(int(w * UNIT) - GAP, UNIT - GAP)
        lb = Gtk.Label()
        lb.set_justify(Gtk.Justification.CENTER)
        b.add(lb)
        b.connect("clicked", lambda *_: self.select(idx))
        self.buttons[idx] = b
        self.names[idx] = name
        self.set_text(idx, short(name))
        return b

    def _add(self, fixed: Gtk.Fixed, name: str, x: float, row: int, w: float) -> None:
        fixed.put(self._button(name, w), int(x * UNIT), row * UNIT + (8 if row else 0))

    def set_text(self, idx: int, text: str, tooltip: str | None = None) -> None:
        b = self.buttons[idx]
        b.get_child().set_markup(text)
        b.set_tooltip_text(tooltip or self.names[idx])

    def set_state(self, idx: int, state: str | None) -> None:
        ctx = self.buttons[idx].get_style_context()
        for c in ("changed", "special", "disabled"):
            ctx.remove_class(c)
        if state:
            ctx.add_class(state)

    def select(self, idx: int) -> None:
        if self.selected is not None:
            self.buttons[self.selected].get_style_context().remove_class("selected")
        self.selected = idx
        self.buttons[idx].get_style_context().add_class("selected")
        self.emit("key-selected", idx)
