"""Keys & layers: remap keys on every layer, per-key actuation, rapid trigger, dial."""
from __future__ import annotations

from gi.repository import Gtk

from kb7.keys import (FACTORY_LAYOUT, HALL_MODES, KIND_KEY, KIND_NONE, LAYER_KINDS, USAGE_NAMES)
from kb7.settings import WheelAction

from .. import config
from .common import combo, heading, label, note, page_box, scrolled
from .keyboard_view import KeyboardView, short

LAYERS = [("primary", "Primary (normal typing)"), ("fn", "FN layer (hold FN)"),
          ("game_mode", "Game Mode layer"), ("easy_shift", "Easy-Shift layer (hold Easy-Shift)")]
NAME_ITEMS = sorted(USAGE_NAMES.items(), key=lambda kv: (len(kv[1]) > 1, kv[1]))
DIAL_ONBOARD = [(0x07, 0x03), (0x08, 0x03)]     # volume down / up, done by the keyboard
DIAL_PC = [(0x0F, 0x08), (0x0E, 0x08)]          # report turns to the PC (kb7d runs commands)


def uname(u: int) -> str:
    return USAGE_NAMES.get(u, f"0x{u:02x}")


class KeysPage(Gtk.Box):
    def __init__(self, win):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.win = win
        self.data = None
        self.orig = {}
        self._updating = False
        box = page_box()

        top = Gtk.Box(spacing=12)
        top.pack_start(label("Layer:"), False, False, 0)
        self.layer_cb = combo(LAYERS, "primary")
        self.layer_cb.connect("changed", lambda *_: self.refresh_view())
        top.pack_start(self.layer_cb, False, False, 0)
        top.pack_start(label("Overall actuation:"), False, False, 12)
        self.overall = Gtk.SpinButton.new_with_range(0.1, 4.0, 0.1)
        self.overall.set_digits(1)
        self.overall.connect("value-changed", self._overall_changed)
        top.pack_start(self.overall, False, False, 0)
        top.pack_start(label("mm"), False, False, 0)
        box.pack_start(top, False, False, 0)

        self.kv = KeyboardView()
        self.kv.connect("key-selected", lambda _w, i: self.show_key(i))
        box.pack_start(self.kv, False, False, 0)
        box.pack_start(note("Blue = changed from factory, purple = special function, grey = disabled. "
                            "Click a key to edit it, then press Apply."), False, False, 0)

        # ---- selected key editor -------------------------------------------
        frame = Gtk.Frame(label=" Selected key ")
        g = Gtk.Grid(column_spacing=12, row_spacing=8)
        g.set_border_width(12)
        self.key_title = label("Click a key above.")
        g.attach(self.key_title, 0, 0, 4, 1)
        g.attach(label("Sends:"), 0, 1, 1, 1)
        self.sends = Gtk.ComboBoxText()
        self.sends.append("disabled", "(disabled)")
        for u, n in NAME_ITEMS:
            self.sends.append(f"u{u}", n)
        self.sends.connect("changed", self._sends_changed)
        g.attach(self.sends, 1, 1, 1, 1)
        self.special = label("")
        g.attach(self.special, 2, 1, 2, 1)
        self.custom_act = Gtk.CheckButton(label="Own actuation point:")
        self.custom_act.connect("toggled", self._act_changed)
        g.attach(self.custom_act, 0, 2, 1, 1)
        self.act = Gtk.SpinButton.new_with_range(0.1, 4.0, 0.1)
        self.act.set_digits(1)
        self.act.connect("value-changed", self._act_changed)
        g.attach(self.act, 1, 2, 1, 1)
        g.attach(label("mm"), 2, 2, 1, 1)
        g.attach(label("Mode:"), 0, 3, 1, 1)
        self.mode = combo([("0", "Normal"), ("1", "Rapid trigger")])
        self.mode.connect("changed", self._mode_changed)
        g.attach(self.mode, 1, 3, 1, 1)
        self.act_note = note("")
        g.attach(self.act_note, 0, 4, 4, 1)
        self.key_widgets = [self.sends, self.custom_act, self.act, self.mode]
        for w in self.key_widgets:
            w.set_sensitive(False)
        frame.add(g)
        box.pack_start(frame, False, False, 0)

        # ---- dial ---------------------------------------------------------
        dframe = Gtk.Frame(label=" Dial ")
        dg = Gtk.Grid(column_spacing=12, row_spacing=8)
        dg.set_border_width(12)
        self.dial_mode = combo([("onboard", "Volume (handled by the keyboard)"),
                                ("pc", "Run commands on this PC (needs the service)"),
                                ("other", "Other (set by Swarm II)")])
        dg.attach(label("Dial turns:"), 0, 0, 1, 1)
        dg.attach(self.dial_mode, 1, 0, 2, 1)
        cfg = config.load()
        self.dial_left = Gtk.Entry(text=cfg["dial"].get("left", ""), hexpand=True,
                                   placeholder_text="e.g. pactl set-sink-volume @DEFAULT_SINK@ -5%")
        self.dial_right = Gtk.Entry(text=cfg["dial"].get("right", ""), hexpand=True,
                                    placeholder_text="e.g. pactl set-sink-volume @DEFAULT_SINK@ +5%")
        dg.attach(label("Turn left:"), 0, 1, 1, 1)
        dg.attach(self.dial_left, 1, 1, 2, 1)
        dg.attach(label("Turn right:"), 0, 2, 1, 1)
        dg.attach(self.dial_right, 1, 2, 2, 1)
        dframe.add(dg)
        box.pack_start(dframe, False, False, 0)

        btns = Gtk.Box(spacing=8)
        rb = Gtk.Button(label="Reload from keyboard")
        rb.connect("clicked", lambda *_: self.load())
        ab = Gtk.Button(label="Apply")
        ab.get_style_context().add_class("suggested-action")
        ab.connect("clicked", lambda *_: self.apply())
        btns.pack_end(ab, False, False, 0)
        btns.pack_end(rb, False, False, 0)
        box.pack_start(btns, False, False, 0)
        self.pack_start(scrolled(box), True, True, 0)

    # ---- loading -----------------------------------------------------------
    def load(self):
        p = self.win.profile

        def work(kb):
            d = {"primary": kb.primary_layer(p)}
            for name in ("fn", "game_mode", "easy_shift"):
                d[name] = kb.layer(p, name)
            d["act"] = {s: kb.key_actuation(p, s) for s in ("game_mode", "easy_shift")}
            d["hall"] = {s: kb.hall_modes(p, s) for s in ("game_mode", "easy_shift")}
            d["overall"] = kb.overall_actuation()
            d["wheel"] = kb.wheel(p)
            return d

        self.win.jobs.run(work, self._loaded, "Reading keys…")

    def _encoded(self, d) -> dict:
        out = {k: d[k].encode() for k in ("primary", "fn", "game_mode", "easy_shift", "wheel")}
        for s in ("game_mode", "easy_shift"):
            out["act_" + s] = d["act"][s].encode()
            out["hall_" + s] = d["hall"][s].encode()
        return out

    def _loaded(self, d):
        self.data = d
        self.orig = self._encoded(d)
        self.orig_overall = d["overall"][self.win.profile]
        self._updating = True
        self.overall.set_value(self.orig_overall / 10)
        w = [(a.code, a.type) for a in d["wheel"].actions[1:3]]
        self.dial_mode.set_active_id("onboard" if w == DIAL_ONBOARD else "pc" if w == DIAL_PC else "other")
        self._updating = False
        self.refresh_view()
        if self.kv.selected is not None:
            self.show_key(self.kv.selected)

    # ---- view --------------------------------------------------------------
    @property
    def layer(self) -> str:
        return self.layer_cb.get_active_id()

    @property
    def act_set(self) -> str:
        return "easy_shift" if self.layer == "easy_shift" else "game_mode"

    def entry(self, i: int) -> tuple[int, int]:
        if self.layer == "primary":
            return self.data["primary"].usages[i], KIND_KEY
        return self.data[self.layer].entries[i]

    def refresh_view(self):
        if not self.data:
            return
        act, hall = self.data["act"][self.act_set], self.data["hall"][self.act_set]
        for i in self.kv.buttons:
            code, kind = self.entry(i)
            name = self.kv.names[i]
            extra = []
            if act.pairs[i][0] != 0xFF:
                extra.append(f"{act.pairs[i][0] / 10:.1f}")
            if hall.modes[i] == 1:
                extra.append("RT")
            sub = f"\n<small>{' '.join(extra)}</small>" if extra else ""
            if kind == KIND_KEY:
                if code == FACTORY_LAYOUT[i]:
                    self.kv.set_text(i, short(name) + sub)
                    self.kv.set_state(i, None)
                else:
                    self.kv.set_text(i, f"<small>{short(name)}→</small>\n{short(uname(code))}{sub}",
                                     f"{name} sends {uname(code)}")
                    self.kv.set_state(i, "changed")
            elif kind == KIND_NONE:
                self.kv.set_text(i, f"<s>{short(name)}</s>{sub}", f"{name} is disabled on this layer")
                self.kv.set_state(i, "disabled")
            else:
                k = LAYER_KINDS.get(kind, f"0x{kind:02x}")
                self.kv.set_text(i, f"{short(name)}\n<small>{k}</small>", f"{name}: {k} 0x{code:02x}")
                self.kv.set_state(i, "special")
            if extra and kind == KIND_KEY and code == FACTORY_LAYOUT[i]:
                self.kv.set_state(i, "changed")
        self.act_note.set_text(
            "Actuation point and mode belong to the " +
            ("Easy-Shift set." if self.act_set == "easy_shift" else
             "standard set, used for normal typing and Game Mode. Pick the Easy-Shift layer to edit that set."))

    def show_key(self, i: int):
        if not self.data:
            return
        self._updating = True
        code, kind = self.entry(i)
        self.key_title.set_markup(f"<b>{self.kv.names[i]}</b>  (matrix index {i})")
        if kind == KIND_KEY:
            self.sends.set_active_id(f"u{code}")
            self.special.set_text("")
        elif kind == KIND_NONE:
            self.sends.set_active_id("disabled")
            self.special.set_text("")
        else:
            self.sends.set_active(-1)
            self.special.set_text(f"currently: {LAYER_KINDS.get(kind, hex(kind))} function 0x{code:02x}")
        act = self.data["act"][self.act_set].pairs[i][0]
        self.custom_act.set_active(act != 0xFF)
        self.act.set_value((act if act != 0xFF else self.data["overall"][self.win.profile]) / 10)
        hm = self.data["hall"][self.act_set].modes[i]
        self.mode.set_active_id(str(hm) if hm in (0, 1) else None)
        if hm not in (0, 1):
            self.special.set_text(f"mode: {HALL_MODES.get(hm, hm)}")
        for w in self.key_widgets:
            w.set_sensitive(True)
        self.act.set_sensitive(self.custom_act.get_active())
        self._updating = False

    # ---- edits -------------------------------------------------------------
    def _sends_changed(self, *_):
        i = self.kv.selected
        if self._updating or i is None or not self.data:
            return
        sid = self.sends.get_active_id()
        if not sid:
            return
        if self.layer == "primary":
            if sid == "disabled":
                self.win.show_error("The primary layer cannot disable a key; use another layer, "
                                    "or remap it to an unused key like F24.")
                self.show_key(i)
                return
            self.data["primary"].usages[i] = int(sid[1:])
        else:
            self.data[self.layer].entries[i] = (0, KIND_NONE) if sid == "disabled" else (int(sid[1:]), KIND_KEY)
        self.special.set_text("")
        self.refresh_view()

    def _act_changed(self, *_):
        i = self.kv.selected
        if self._updating or i is None or not self.data:
            return
        self.act.set_sensitive(self.custom_act.get_active())
        act = self.data["act"][self.act_set]
        if self.custom_act.get_active():
            v = round(self.act.get_value() * 10)
            act.pairs[i] = (v, v)
        else:
            act.pairs[i] = (0xFF, 0xFF)
        self.refresh_view()

    def _mode_changed(self, *_):
        i = self.kv.selected
        if self._updating or i is None or not self.data or self.mode.get_active_id() is None:
            return
        self.data["hall"][self.act_set].modes[i] = int(self.mode.get_active_id())
        self.refresh_view()

    def _overall_changed(self, *_):
        if not self._updating and self.data:
            self.data["overall"][self.win.profile] = round(self.overall.get_value() * 10)

    # ---- apply -------------------------------------------------------------
    def apply(self):
        if not self.data:
            return
        p = self.win.profile
        dial = self.dial_mode.get_active_id()
        if dial in ("onboard", "pc"):
            pairs = DIAL_ONBOARD if dial == "onboard" else DIAL_PC
            for k, (c, t) in enumerate(pairs, start=1):
                self.data["wheel"].actions[k] = WheelAction(c, t)
        cfg = config.load()
        cfg["dial"] = {"left": self.dial_left.get_text(), "right": self.dial_right.get_text()}
        config.save(cfg)
        new = self._encoded(self.data)
        changed = [k for k in new if new[k] != self.orig.get(k)]
        overall = self.data["overall"][p]
        overall_changed = overall != self.orig_overall

        def work(kb):
            for k in changed:
                kb.write(new[k])
            if overall_changed:
                kb.set_overall_actuation(p, overall)
            return len(changed) + overall_changed

        def done(n):
            self.win.toast(f"Saved to profile {p + 1} ({n} block{'s' if n != 1 else ''} written)." if n
                           else "Nothing to change on the keyboard; settings saved.")
            self.load()

        self.win.jobs.run(work, done, "Writing to keyboard…")
