"""Lighting: the onboard effect stored on the keyboard, and live effects from the service."""
from __future__ import annotations

from gi.repository import Gtk

from kb7.lighting import Frame
from kb7.settings import BACKLIGHT_MODES

from .. import config, effects
from .common import combo, gdk_to_rgb, heading, label, note, page_box, rgb_to_gdk, scrolled
from .led_view import GROUPS, LedView

ONBOARD_NAMES = {"fully_lit": "Fully Lit (one colour)", "snake": "Snake", "breath": "Breath",
                 "heartbeat": "Heartbeat", "aimo": "AIMO", "colorwave": "Colorwave (factory)",
                 "custom": "Custom (per-key colours)", "fade_fx": "Fade FX", "ripple": "Ripple"}


class LightingPage(Gtk.Box):
    def __init__(self, win):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.win = win
        self.bl = None
        box = page_box()

        # ---- onboard -------------------------------------------------------
        box.pack_start(heading("Onboard effect (stored on the keyboard)"), False, False, 0)
        box.pack_start(note("Runs whenever no program is streaming colours, for example on the login screen "
                            "or on another computer without Swarm II. Once something has streamed colours (live mode "
                            "below, or Swarm II), the onboard effect comes back after a power cycle."),
                       False, False, 0)
        g = Gtk.Grid(column_spacing=12, row_spacing=8)
        self.effect = combo([(str(k), ONBOARD_NAMES.get(v, v)) for k, v in BACKLIGHT_MODES.items()])
        g.attach(label("Effect:"), 0, 0, 1, 1)
        g.attach(self.effect, 1, 0, 1, 1)
        self.speed = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 11, 1)
        self.speed.set_hexpand(True)
        g.attach(label("Speed:"), 0, 1, 1, 1)
        g.attach(self.speed, 1, 1, 2, 1)
        self.bright = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        g.attach(label("Brightness:"), 0, 2, 1, 1)
        g.attach(self.bright, 1, 2, 2, 1)
        self.set_color = Gtk.CheckButton(label="Set every LED to:")
        self.color = Gtk.ColorButton.new_with_rgba(rgb_to_gdk((255, 0, 0)))
        self.color.connect("color-set", lambda *_: self.set_color.set_active(True))
        g.attach(self.set_color, 0, 3, 1, 1)
        g.attach(self.color, 1, 3, 1, 1)
        box.pack_start(g, False, False, 0)
        hb = Gtk.Box(spacing=8)
        b = Gtk.Button(label="Apply onboard effect")
        b.connect("clicked", lambda *_: self.apply_onboard())
        hb.pack_end(b, False, False, 0)
        box.pack_start(hb, False, False, 0)

        box.pack_start(Gtk.Separator(), False, False, 8)

        # ---- per-key colours ----------------------------------------------
        box.pack_start(heading("Per-key colours"), False, False, 0)
        box.pack_start(note("Click keys to select them (click again to unselect), or use the quick-select "
                            "buttons, then pick a colour and press Paint. Save stores the colours on the "
                            "keyboard as its Custom effect; Use live sends them through the service."),
                       False, False, 0)
        self.leds = LedView()
        self.leds.connect("selection-changed", lambda *_: self._sel_changed())
        box.pack_start(self.leds, False, False, 0)
        qs = Gtk.Box(spacing=6)
        qs.pack_start(label("Select:"), False, False, 0)
        for g in GROUPS:
            b = Gtk.Button(label=g)
            b.connect("clicked", lambda _b, g=g: self.leds.select_group(g))
            qs.pack_start(b, False, False, 0)
        nb = Gtk.Button(label="None")
        nb.connect("clicked", lambda *_: self.leds.clear_selection())
        qs.pack_start(nb, False, False, 0)
        box.pack_start(qs, False, False, 0)
        ps = Gtk.Box(spacing=8)
        self.paint_color = Gtk.ColorButton.new_with_rgba(rgb_to_gdk((255, 0, 0)))
        self.paint_btn = Gtk.Button(label="Paint selected")
        self.paint_btn.connect("clicked", lambda *_: self.leds.paint_selected(gdk_to_rgb(self.paint_color.get_rgba())))
        self.sel_label = label("Nothing selected")
        ps.pack_start(self.paint_color, False, False, 0)
        ps.pack_start(self.paint_btn, False, False, 0)
        ps.pack_start(self.sel_label, False, False, 8)
        save = Gtk.Button(label="Save to keyboard (Custom effect)")
        save.connect("clicked", lambda *_: self.save_custom())
        live = Gtk.Button(label="Use live")
        live.connect("clicked", lambda *_: self.use_live())
        ps.pack_end(save, False, False, 0)
        ps.pack_end(live, False, False, 0)
        box.pack_start(ps, False, False, 0)
        self._sel_changed()

        box.pack_start(Gtk.Separator(), False, False, 8)

        # ---- live ----------------------------------------------------------
        box.pack_start(heading("Live lighting (streamed by the service)"), False, False, 0)
        box.pack_start(note("The background service sends these colours about 20 times a second while it runs. "
                            "Choose Off to stop streaming."), False, False, 0)
        cfg = config.load()["lighting"]
        lg = Gtk.Grid(column_spacing=12, row_spacing=8)
        self.live_mode = combo(list(effects.MODES.items()), cfg.get("mode", "off"))
        lg.attach(label("Mode:"), 0, 0, 1, 1)
        lg.attach(self.live_mode, 1, 0, 2, 1)
        self.live_color = Gtk.ColorButton.new_with_rgba(rgb_to_gdk(cfg.get("color", (0, 128, 255))))
        lg.attach(label("Colour:"), 0, 1, 1, 1)
        lg.attach(self.live_color, 1, 1, 1, 1)
        self.live_speed = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 10, 1)
        self.live_speed.set_value(cfg.get("speed", 5))
        self.live_speed.set_hexpand(True)
        lg.attach(label("Speed:"), 0, 2, 1, 1)
        lg.attach(self.live_speed, 1, 2, 2, 1)
        box.pack_start(lg, False, False, 0)
        hb2 = Gtk.Box(spacing=8)
        b2 = Gtk.Button(label="Apply live lighting")
        b2.connect("clicked", lambda *_: self.apply_live())
        hb2.pack_end(b2, False, False, 0)
        box.pack_start(hb2, False, False, 0)
        self.pack_start(scrolled(box), True, True, 0)

    def load(self):
        p = self.win.profile
        self.win.jobs.run(lambda kb: kb.backlight(p), self._loaded, "Reading lighting…")

    def _loaded(self, bl):
        self.bl = bl
        self.effect.set_active_id(str(bl.mode))
        self.speed.set_value(bl.speed)
        self.bright.set_value(bl.brightness)
        self.color.set_rgba(rgb_to_gdk(bl.color(0, 0)))
        self.set_color.set_active(False)
        self.leds.set_colors({pos: bl.color(*pos) for pos in self.leds.buttons})

    def _sel_changed(self):
        n = len(self.leds.selected)
        self.sel_label.set_text(f"{n} selected" if n else "Nothing selected")
        self.paint_btn.set_sensitive(bool(n))

    def _frame(self) -> Frame:
        f = Frame()
        for (r, c), rgb in self.leds.colors.items():
            f.set(r, c, rgb)
        return f

    def save_custom(self):
        p = self.win.profile
        frame = self._frame()
        bright = int(self.bright.get_value()) or 100

        def work(kb):
            kb.set_backlight(p, "custom", brightness=bright, colors=frame)
            return kb.backlight(p)

        def done(bl):
            self._loaded(bl)
            msg = f"Per-key colours saved to profile {p + 1} (Custom effect)."
            if config.load()["lighting"].get("mode", "off") != "off":
                msg += " Live lighting is on; turn it off and power-cycle to see the onboard colours."
            self.win.toast(msg)
        self.win.jobs.run(work, done, "Writing colours…")

    def use_live(self):
        cfg = config.load()
        cfg["lighting"]["mode"] = "custom"
        cfg["lighting"]["keys"] = {f"{r},{c}": list(rgb) for (r, c), rgb in self.leds.colors.items()}
        config.save(cfg)
        self.live_mode.set_active_id("custom")
        self.win.toast("Per-key colours sent to the service (live)."
                       + ("" if self.win.service_running() else " The service is not running: start it on the Service page."))

    def apply_onboard(self):
        p = self.win.profile
        mode = int(self.effect.get_active_id())
        speed, bright = int(self.speed.get_value()), int(self.bright.get_value())
        colors = gdk_to_rgb(self.color.get_rgba()) if self.set_color.get_active() else None

        def work(kb):
            kb.set_backlight(p, mode, speed, bright, colors)

        def done(_):
            msg = f"Onboard effect saved to profile {p + 1}."
            if config.load()["lighting"].get("mode", "off") != "off":
                msg += " Live lighting is on, so it shows after you turn that off and power-cycle."
            self.win.toast(msg)
        self.win.jobs.run(work, done, "Writing lighting…")

    def apply_live(self):
        cfg = config.load()
        cfg["lighting"].update({"mode": self.live_mode.get_active_id(),
                                "color": list(gdk_to_rgb(self.live_color.get_rgba())),
                                "speed": int(self.live_speed.get_value())})
        config.save(cfg)
        self.win.toast("Live lighting saved; the service picks it up within a second."
                       + ("" if self.win.service_running() else " The service is not running: start it on the Service page."))
