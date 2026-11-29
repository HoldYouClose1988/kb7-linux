"""Touchscreen: tiles, widgets and their live data, tap commands, display, background."""
from __future__ import annotations

from gi.repository import Gdk, GLib, Gtk

from kb7.catalog import TILES
from kb7.keys import USAGE_NAMES, usage
from kb7.live import WIDGET_NUMBER, WIDGET_STATUS
from kb7.screen import BUILTIN_FUNCTIONS, CELL_CUSTOM, CELL_SIZES, KIND_MACRO, Cell

from .. import config, locks
from ..stats import SOURCES
from .common import combo, heading, label, note, page_box, scrolled
from .tile_picker import PRESETS, TilePicker

PAGES, PER_PAGE, COLS = 3, 12, 3
COMMAND_KEY = 0x73          # F24: what a command tile sends; the service reacts to the tap
BY_TYPE_ID = {(t.type, t.tile_id): t for t in TILES}
DEFAULT_SOURCE = {"cpu": "cpu", "ram": "ram", "cpu_temp": "cpu_temp", "gpu_temp": "gpu_temp", "gpu": "gpu"}
STATUS_TILES = {"obs_stream", "obs_record", "obs_pause_record", "obs_studio_mode",
                "streamlabs_stream", "streamlabs_record"}

GROUP_NAMES = {"cs2": "CS2", "obs": "OBS", "pc": "PC", "functions": "PC function"}


# What a fed tile measures, with its unit (format: name, unit)
SOURCE_LABELS = {
    "cpu": ("CPU", "%"), "ram": ("RAM", "%"), "gpu": ("GPU", "%"),
    "cpu_temp": ("CPU", "°C"), "gpu_temp": ("GPU", "°C"),
    "mic_muted": ("Mic muted", ""), "mic_live": ("Mic on", ""), "command": ("Command", ""),
}


def live_values() -> dict:
    """Latest values the service sent, if it is running."""
    import json
    import time
    from ..service import STATUS_FILE
    try:
        st = json.loads(STATUS_FILE.read_text())
    except (OSError, ValueError):
        return {}
    return st.get("values") or {} if time.time() - st.get("time", 0) < 30 else {}


def feed_text(spec: dict, value) -> str:
    name, unit = SOURCE_LABELS.get(spec.get("source", ""), (spec.get("source", "?"), ""))
    if value is None:
        return f"📈 {name}{' ' + unit if unit else ''}"
    if spec.get("source") in ("mic_muted", "mic_live"):
        return f"📈 {name}: {'yes' if value else 'no'}"
    return f"📈 {name} {value}{unit}"


def cell_text(cell: Cell, key, cfg, i: int, values: dict | None = None) -> str:
    s = str(i)
    if cell.type == 0:
        txt = "<i>empty</i>"
    elif cell.type in CELL_SIZES:
        txt = BUILTIN_FUNCTIONS.get(cell.function, f"key 0x{cell.function:02x}")
        if cell.type == 2:
            txt += " (2 wide)"
    elif cell.type == CELL_CUSTOM:
        if key is not None and key.kind == KIND_MACRO:
            txt = f"Macro {GLib.markup_escape_text(key.label)}"
        elif key is not None:
            name = USAGE_NAMES.get(key.usage, f"0x{key.usage:02x}")
            txt = GLib.markup_escape_text(key.label or name)
            if key.label and key.usage != COMMAND_KEY:
                txt += f"\n<small>sends {GLib.markup_escape_text(name)}</small>"
        else:
            txt = "custom tile"
    else:
        t = BY_TYPE_ID.get((cell.type, cell.function))
        txt = GLib.markup_escape_text(t.label if t else f"widget 0x{cell.type:02x}/{cell.function}")
        if t and t.size != "1x1":
            txt += f" ({t.size})"
    extra = []
    if s in cfg["widgets"]:
        extra.append(feed_text(cfg["widgets"][s], (values or {}).get(s)))
    if s in cfg["tile_actions"]:
        extra.append("▶ command")
    if extra:
        txt += "\n<small>" + GLib.markup_escape_text(", ".join(extra)) + "</small>"
    return f"<small>{s}</small>\n{txt}"


class ScreenPage(Gtk.Box):
    def __init__(self, win):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.win = win
        self.layout = self.keys = None
        box = page_box()

        # ---- display -------------------------------------------------------
        box.pack_start(heading("Display"), False, False, 0)
        dg = Gtk.Grid(column_spacing=12, row_spacing=8)
        self.disp_bright = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 20, 100, 10)
        self.disp_bright.set_hexpand(True)
        dg.attach(label("Brightness %:"), 0, 0, 1, 1)
        dg.attach(self.disp_bright, 1, 0, 1, 1)
        self.disp_timeout = Gtk.SpinButton.new_with_range(0, 30, 1)
        dg.attach(label("Turn off after (min):"), 0, 1, 1, 1)
        tb = Gtk.Box(spacing=8)
        tb.pack_start(self.disp_timeout, False, False, 0)
        tb.pack_start(label("0 = never"), False, False, 0)
        dg.attach(tb, 1, 1, 1, 1)
        db = Gtk.Button(label="Apply display")
        db.connect("clicked", lambda *_: self.apply_display())
        dg.attach(db, 2, 1, 1, 1)
        box.pack_start(dg, False, False, 0)

        self.mixer_cb = Gtk.CheckButton(label="Show this PC's audio apps in the keyboard's volume mixer (service)")
        self.mixer_cb.set_active(config.load().get("mixer", {}).get("enabled", False))
        self.mixer_cb.connect("toggled", self._mixer_toggled)
        box.pack_start(self.mixer_cb, False, False, 0)

        # ---- tiles ---------------------------------------------------------
        box.pack_start(heading("Tiles"), False, False, 8)
        box.pack_start(note("Click a tile to change it, drag it onto another tile to swap them, right-click "
                            "to delete it. 📈 = the service feeds it live values, ▶ = the service runs a "
                            "command when it is tapped. Changes are written at once."),
                       False, False, 0)
        pages = Gtk.Box(spacing=14)
        self.cell_buttons: list[Gtk.Button] = []
        for p in range(PAGES):
            v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            v.pack_start(label(f"Screen page {p + 1}", 0.5), False, False, 0)
            g = Gtk.Grid(column_spacing=4, row_spacing=4, column_homogeneous=True)
            for k in range(PER_PAGE):
                i = p * PER_PAGE + k
                b = Gtk.Button()
                lb = Gtk.Label()
                lb.set_justify(Gtk.Justification.CENTER)
                lb.set_line_wrap(True)
                lb.set_line_wrap_mode(2)        # Pango.WrapMode.WORD_CHAR
                lb.set_max_width_chars(9)
                lb.set_width_chars(9)
                b.add(lb)
                b.set_size_request(86, 62)
                b.connect("clicked", lambda _b, i=i: self.edit_cell(i))
                b.connect("button-press-event", self._on_press, i)
                b.drag_source_set(Gdk.ModifierType.BUTTON1_MASK, [], Gdk.DragAction.MOVE)
                b.drag_source_add_text_targets()
                b.connect("drag-data-get", lambda _b, _c, data, _i, _t, i=i: data.set_text(str(i), -1))
                b.drag_dest_set(Gtk.DestDefaults.ALL, [], Gdk.DragAction.MOVE)
                b.drag_dest_add_text_targets()
                b.connect("drag-data-received", self._on_drop, i)
                g.attach(b, k % COLS, k // COLS, 1, 1)
                self.cell_buttons.append(b)
            v.pack_start(g, False, False, 0)
            pages.pack_start(v, False, False, 0)
        box.pack_start(pages, False, False, 0)

        # ---- background ----------------------------------------------------
        box.pack_start(heading("Background picture"), False, False, 8)
        box.pack_start(note("Any picture; it is scaled and cropped to 480×800 (portrait). Uploading takes about "
                            "a minute. Afterwards pick it in the keyboard's own display settings."),
                       False, False, 0)
        bb = Gtk.Box(spacing=8)
        self.bg_file = Gtk.FileChooserButton(title="Choose a picture", action=Gtk.FileChooserAction.OPEN)
        flt = Gtk.FileFilter()
        flt.set_name("Pictures")
        flt.add_mime_type("image/*")
        self.bg_file.add_filter(flt)
        self.bg_file.set_hexpand(True)
        bb.pack_start(self.bg_file, True, True, 0)
        self.bg_btn = Gtk.Button(label="Upload")
        self.bg_btn.connect("clicked", lambda *_: self.upload())
        bb.pack_start(self.bg_btn, False, False, 0)
        box.pack_start(bb, False, False, 0)
        self.bg_progress = Gtk.ProgressBar(show_text=True)
        self.bg_progress.set_no_show_all(True)
        box.pack_start(self.bg_progress, False, False, 0)

        rb = Gtk.Button(label="Reload from keyboard")
        rb.connect("clicked", lambda *_: self.load())
        hb = Gtk.Box()
        hb.pack_end(rb, False, False, 0)
        box.pack_start(hb, False, False, 0)
        self.pack_start(scrolled(box), True, True, 0)
        GLib.timeout_add_seconds(3, self._tick)

    # ---- load / draw -------------------------------------------------------
    def load(self):
        p = self.win.profile
        self.win.jobs.run(lambda kb: (kb.screen_layout(p), kb.screen_keys(p), kb.misc()),
                          self._loaded, "Reading touchscreen…")

    def _loaded(self, res):
        self.layout, self.keys, misc = res
        self.disp_bright.set_value(misc.screen_brightness)
        self.disp_timeout.set_value(misc.screen_timeout)
        self.redraw()

    def redraw(self):
        if not self.layout:
            return
        cfg = config.load()
        values = live_values()
        for i, b in enumerate(self.cell_buttons):
            if i >= len(self.layout.cells):
                b.set_sensitive(False)
                continue
            key = self.keys.entries[i] if i < len(self.keys.entries) else None
            b.get_child().set_markup(cell_text(self.layout.cells[i], key, cfg, i, values))

    def _tick(self):
        if self.get_mapped() and self.layout:
            self.redraw()          # refresh the live values shown under fed tiles
        return True

    def _mixer_toggled(self, *_):
        cfg = config.load()
        cfg["mixer"] = {"enabled": self.mixer_cb.get_active()}
        config.save(cfg)
        self.win.toast("Volume mixer " + ("on" if self.mixer_cb.get_active() else "off") + "."
                       + ("" if self.win.service_running() else " The service is not running: start it on the Service page."))

    # ---- display -----------------------------------------------------------
    def apply_display(self):
        br, to = int(self.disp_bright.get_value()), int(self.disp_timeout.get_value())
        self.win.jobs.run(lambda kb: kb.set_display(br, to),
                          lambda _: self.win.toast("Display settings saved."), "Writing display settings…")

    # ---- background --------------------------------------------------------
    def upload(self):
        path = self.bg_file.get_filename()
        if not path:
            self.win.show_error("Choose a picture first.")
            return
        try:
            import PIL  # noqa: F401
        except ImportError:
            self.win.show_error("Uploading needs Pillow: sudo apt install python3-pil")
            return
        self.bg_btn.set_sensitive(False)
        self.bg_progress.show()
        self.bg_progress.set_fraction(0)
        state = {"part": 0}

        def progress(i, n):
            frac = (state["part"] + i / max(n, 1)) / 2
            GLib.idle_add(self.bg_progress.set_fraction, min(frac, 1.0))
            if i >= n:
                state["part"] = 1

        def work(kb):
            with locks.hold("stream"):
                return kb.upload_background(path, progress)

        def finish(_=None):
            self.bg_btn.set_sensitive(True)
            self.bg_progress.hide()

        def done(_):
            finish()
            self.win.toast("Background uploaded. Select it on the keyboard: display settings → background.")

        def err(msg):
            finish()
            self.win.show_error(msg)

        self.win.jobs.run(work, done, "Uploading background (about a minute)…", error=err)

    # ---- drag and drop, delete -------------------------------------------
    def _on_press(self, _b, ev, i):
        if ev.type == Gdk.EventType.BUTTON_PRESS and ev.button == 3 and self.layout:
            m = Gtk.Menu()
            for text, fn in (("Edit…", lambda *_: self.edit_cell(i)), ("Delete tile", lambda *_: self.delete_cell(i))):
                it = Gtk.MenuItem(label=text)
                it.connect("activate", fn)
                m.append(it)
            m.show_all()
            m.popup_at_pointer(ev)
            return True
        return False

    def _on_drop(self, _b, _ctx, _x, _y, data, _info, _t, dst):
        try:
            src = int(data.get_text())
        except (TypeError, ValueError):
            return
        if src != dst and self.layout:
            self.swap_cells(src, dst)

    def _move_cfg(self, fn):
        cfg = config.load()
        for k in ("widgets", "tile_actions"):
            cfg[k] = fn(cfg[k])
        return cfg

    def swap_cells(self, a: int, b: int):
        p = self.win.profile

        def swapped(d):
            d = dict(d)
            va, vb = d.pop(str(a), None), d.pop(str(b), None)
            if va is not None:
                d[str(b)] = va
            if vb is not None:
                d[str(a)] = vb
            return d
        cfg = self._move_cfg(swapped)

        def work(kb):
            lay, keys = kb.screen_layout(p), kb.screen_keys(p)
            lay.swap(a, b)
            n = len(keys.entries)
            if a < n and b < n:
                ea, eb = keys.entries[a], keys.entries[b]
                for f in ("usage", "kind", "label", "tag"):
                    va, vb = getattr(ea, f), getattr(eb, f)
                    setattr(ea, f, vb)
                    setattr(eb, f, va)
                new = keys.encode()
                if new != keys.raw:
                    kb.write(new)
            kb.write(lay.encode())
            return kb.screen_layout(p), kb.screen_keys(p)

        def done(res):
            config.save(cfg)
            self.layout, self.keys = res
            self.redraw()
            self.win.toast(f"Swapped tiles {a} and {b}.")
        self.win.jobs.run(work, done, "Moving tile…")

    def delete_cell(self, i: int):
        p = self.win.profile
        cfg = self._move_cfg(lambda d: {k: v for k, v in d.items() if k != str(i)})

        def work(kb):
            keys = kb.screen_keys(p)
            if i < len(keys.entries):
                e = keys.entries[i]
                if e.usage or e.kind or e.label or e.tag:
                    e.usage, e.kind, e.label, e.tag = 0, 0, "", 0
                    kb.write(keys.encode())
            lay = kb.screen_layout(p)
            lay.cells[i] = Cell(0, 0)
            kb.write(lay.encode())
            return kb.screen_layout(p), kb.screen_keys(p)

        def done(res):
            config.save(cfg)
            self.layout, self.keys = res
            self.redraw()
            self.win.toast(f"Tile {i} deleted.")
        self.win.jobs.run(work, done, "Deleting tile…")

    # ---- cell editing ------------------------------------------------------
    def edit_cell(self, i: int):
        if not self.layout:
            return
        d = CellDialog(self.win, i, self.layout.cells[i], self.keys.entries[i] if i < len(self.keys.entries) else None)
        resp = d.run()
        action = d.result() if resp == Gtk.ResponseType.OK else None
        d.destroy()
        if action and action["kind"] == "empty":
            self.delete_cell(i)
        elif action:
            self.apply_cell(i, action)

    def apply_cell(self, i: int, a: dict):
        p = self.win.profile
        cfg = config.load()
        s = str(i)
        cfg["widgets"].pop(s, None)
        cfg["tile_actions"].pop(s, None)
        if a.get("feed"):
            cfg["widgets"][s] = a["feed"]
        if a.get("command"):
            cfg["tile_actions"][s] = {"command": a["command"], "on": "press"}
        kind = a["kind"]

        def work(kb):
            if kind == "key":
                kb.remap_cell(p, i, a["usage"], a["label"])
            elif kind == "command":
                kb.remap_cell(p, i, COMMAND_KEY, a["label"])
            elif kind == "tile":
                kb.place_widget(i, a["tile"])
            elif kind == "builtin":
                lay = kb.screen_layout(p)
                lay.cells[i] = Cell(3, a["function"])
                kb.write(lay.encode())
            return kb.screen_layout(p), kb.screen_keys(p)

        def done(res):
            config.save(cfg)
            self.layout, self.keys = res
            self.redraw()
            self.win.toast(f"Tile {i} updated.")

        if kind == "keep":
            config.save(cfg)
            self.redraw()
            self.win.toast(f"Tile {i}: service settings saved.")
            return
        self.win.jobs.run(work, done, "Writing tile…")


class CellDialog(Gtk.Dialog):
    def __init__(self, parent, i: int, cell: Cell, key):
        super().__init__(title=f"Tile {i}", transient_for=parent, modal=True)
        self.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Apply", Gtk.ResponseType.OK)
        self.set_default_size(720, -1)
        self.i = i
        cfg = config.load()
        self.cur_feed = cfg["widgets"].get(str(i))
        self.cur_action = cfg["tile_actions"].get(str(i))
        area = self.get_content_area()
        area.set_border_width(12)
        area.set_spacing(8)

        cur = "command" if self.cur_action and cell.type == CELL_CUSTOM else (
            "key" if cell.type == CELL_CUSTOM else "builtin" if cell.type in CELL_SIZES else
            "tile" if cell.type else "key")
        self.kind = combo([("key", "Key tile: sends a key"),
                           ("command", "Command tile: runs a command on this PC"),
                           ("tile", "Widget or app tile"),
                           ("builtin", "Built-in key tile (Insert, Home, numbers…)"),
                           ("keep", "Keep the tile, only change live data / tap command"),
                           ("empty", "Empty (delete the tile)")], cur)
        area.pack_start(self.kind, False, False, 0)
        self.stack = Gtk.Stack(vhomogeneous=False, hhomogeneous=False)
        area.pack_start(self.stack, True, True, 0)

        # key
        g = Gtk.Grid(column_spacing=8, row_spacing=8)
        self.key_cb = combo([(str(u), n) for u, n in sorted(USAGE_NAMES.items(), key=lambda kv: kv[1])],
                            str(key.usage) if key is not None and key.usage and cell.type == CELL_CUSTOM else str(usage("F13")))
        self.key_label = Gtk.Entry(max_length=10, text=key.label if key is not None and cell.type == CELL_CUSTOM else "",
                                   placeholder_text="up to 10 characters")
        g.attach(label("Key:"), 0, 0, 1, 1)
        g.attach(self.key_cb, 1, 0, 1, 1)
        g.attach(label("Label:"), 0, 1, 1, 1)
        g.attach(self.key_label, 1, 1, 1, 1)
        g.attach(note("The label shows for keys the keyboard has no own name for (F13–F24 and similar)."), 0, 2, 2, 1)
        self.stack.add_named(g, "key")

        # command
        g = Gtk.Grid(column_spacing=8, row_spacing=8)
        self.cmd_label = Gtk.Entry(max_length=10, text=(key.label if key is not None and self.cur_action else ""),
                                   placeholder_text="e.g. LOCK")
        self.cmd = Gtk.Entry(hexpand=True, text=(self.cur_action or {}).get("command", ""),
                             placeholder_text="e.g. notify-send hello")
        g.attach(label("Label:"), 0, 0, 1, 1)
        g.attach(self.cmd_label, 1, 0, 1, 1)
        g.attach(label("Command:"), 0, 1, 1, 1)
        g.attach(self.cmd, 1, 1, 1, 1)
        g.attach(note("The tile sends F24 (harmless) and the service runs the command when you tap it."), 0, 2, 2, 1)
        self.stack.add_named(g, "command")

        # tile
        cur_tile = BY_TYPE_ID.get((cell.type, cell.function))
        self.picker = TilePicker(cur_tile.name if cur_tile else None)
        self.picker.connect("changed", self._tile_changed)
        self.stack.add_named(self.picker, "tile")

        # builtin
        g = Gtk.Grid(column_spacing=8, row_spacing=8)
        self.builtin_cb = combo([(str(k), v) for k, v in BUILTIN_FUNCTIONS.items()],
                                str(cell.function) if cell.type in CELL_SIZES else "14")
        g.attach(label("Key tile:"), 0, 0, 1, 1)
        g.attach(self.builtin_cb, 1, 0, 1, 1)
        self.stack.add_named(g, "builtin")
        self.stack.add_named(Gtk.Box(), "keep")
        self.stack.add_named(note("The tile is removed and the cell left empty."), "empty")

        # live data + tap command (tile and keep)
        self.extra = Gtk.Grid(column_spacing=8, row_spacing=8)
        self.feed = combo([("none", "No live data")] + list(SOURCES.items()),
                          (self.cur_feed or {}).get("source", "none"))
        self.feed_cmd = Gtk.Entry(hexpand=True, text=(self.cur_feed or {}).get("command", ""),
                                  placeholder_text="command printing a number, e.g. cat /tmp/value")
        red = (self.cur_feed or {}).get("red_above")
        self.red = Gtk.Entry(text="" if red in (None, "") else str(red), placeholder_text="optional")
        self.status = Gtk.CheckButton(label="On/off tile (send 0 or 1 as status)")
        self.status.set_active((self.cur_feed or {}).get("kind") == WIDGET_STATUS)
        self.tap = Gtk.Entry(hexpand=True, text=(self.cur_action or {}).get("command", ""),
                             placeholder_text="optional: command to run when tapped")
        self.extra.attach(heading("Live data and tap"), 0, 0, 2, 1)
        self.extra.attach(label("Live data:"), 0, 1, 1, 1)
        self.extra.attach(self.feed, 1, 1, 1, 1)
        self.extra.attach(label("Command:"), 0, 2, 1, 1)
        self.extra.attach(self.feed_cmd, 1, 2, 1, 1)
        self.extra.attach(label("Red above:"), 0, 3, 1, 1)
        self.extra.attach(self.red, 1, 3, 1, 1)
        self.extra.attach(self.status, 1, 4, 1, 1)
        self.extra.attach(label("On tap run:"), 0, 5, 1, 1)
        self.extra.attach(self.tap, 1, 5, 1, 1)
        self.extra.attach(note("Tap commands work on app tiles (CS2, OBS, Streamlabs, Discord, Steam) and "
                               "key tiles. Built-in widgets like CPU may not report taps."), 0, 6, 2, 1)
        area.pack_start(self.extra, False, False, 0)

        self.kind.connect("changed", self._kind_changed)
        self.feed.connect("changed", lambda *_: self._sync())
        self.show_all()
        self._kind_changed()

    def _tile_changed(self, *_):
        name = self.picker.selected
        if name in PRESETS:
            pr = PRESETS[name]
            feed = pr["feed"] or {}
            self.feed.set_active_id(feed.get("source", "none"))
            self.red.set_text("" if feed.get("red_above") is None else str(feed["red_above"]))
            self.status.set_active(feed.get("kind") == WIDGET_STATUS)
            self.tap.set_text(pr["command"])
            return
        if name in DEFAULT_SOURCE and self.feed.get_active_id() == "none":
            self.feed.set_active_id(DEFAULT_SOURCE[name])
        self.status.set_active(name in STATUS_TILES)

    def _kind_changed(self, *_):
        k = self.kind.get_active_id()
        self.stack.set_visible_child_name(k)
        self.extra.set_visible(k in ("tile", "keep"))
        self._sync()

    def _sync(self):
        self.feed_cmd.set_sensitive(self.feed.get_active_id() == "command")

    def result(self) -> dict | None:
        k = self.kind.get_active_id()
        out: dict = {"kind": k}
        if k == "key":
            out.update(usage=int(self.key_cb.get_active_id()), label=self.key_label.get_text().strip())
        elif k == "command":
            if not self.cmd.get_text().strip():
                return None
            out.update(label=self.cmd_label.get_text().strip(), command=self.cmd.get_text().strip())
        elif k == "builtin":
            out["function"] = int(self.builtin_cb.get_active_id())
        if k == "tile":
            if not self.picker.selected:
                return None
            out["tile"] = PRESETS[self.picker.selected]["tile"] if self.picker.selected in PRESETS else self.picker.selected
        if k in ("tile", "keep"):
            src = self.feed.get_active_id()
            if src != "none":
                red = self.red.get_text().strip()
                out["feed"] = {"source": src, "command": self.feed_cmd.get_text().strip(),
                               "red_above": float(red) if red.replace(".", "", 1).isdigit() else None,
                               "kind": WIDGET_STATUS if self.status.get_active() else WIDGET_NUMBER}
            if self.tap.get_text().strip():
                out["command"] = self.tap.get_text().strip()
        return out
