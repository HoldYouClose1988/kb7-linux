"""Service: start/stop the kb7d background service and see what it is doing."""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

from gi.repository import GLib, Gtk

from .. import config
from ..service import STATUS_FILE
from .common import heading, label, note, page_box, scrolled

UNIT = "kb7d.service"
AUTOSTART = Path.home() / ".config" / "autostart" / "kb7d.desktop"
ENV_VARS = ["DISPLAY", "XAUTHORITY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS", "XDG_CURRENT_DESKTOP"]
AUTOSTART_TEXT = f"""[Desktop Entry]
Type=Application
Name=KB7 service
Comment=Starts the KB7 keyboard background service
Exec=sh -c "systemctl --user import-environment {' '.join(ENV_VARS)}; systemctl --user start {UNIT}"
X-GNOME-Autostart-enabled=true
NoDisplay=true
"""


def systemctl(*args) -> tuple[int, str]:
    try:
        p = subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True, timeout=10)
        return p.returncode, (p.stdout + p.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)


def running() -> bool:
    return systemctl("is-active", "--quiet", UNIT)[0] == 0


class ServicePage(Gtk.Box):
    def __init__(self, win):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.win = win
        box = page_box()
        box.pack_start(heading("Background service (kb7d)"), False, False, 0)
        box.pack_start(note("Feeds live widgets, runs tile and dial commands, and streams live lighting. "
                            "It waits quietly while the keyboard is unplugged or unavailable and picks it up again "
                            "when it comes back."), False, False, 0)
        self.state = label("")
        self.state.set_selectable(True)
        box.pack_start(self.state, False, False, 0)
        hb = Gtk.Box(spacing=8)
        for text, cmd in (("Start", "start"), ("Stop", "stop"), ("Restart", "restart")):
            b = Gtk.Button(label=text)
            b.connect("clicked", lambda _b, c=cmd: self.ctl(c))
            hb.pack_start(b, False, False, 0)
        self.autostart = Gtk.CheckButton(label="Start at login")
        self.autostart.set_active(AUTOSTART.exists())
        self.autostart.connect("toggled", self._autostart)
        hb.pack_start(self.autostart, False, False, 16)
        box.pack_start(hb, False, False, 0)

        g = Gtk.Grid(column_spacing=12, row_spacing=8)
        self.interval = Gtk.SpinButton.new_with_range(0.5, 10, 0.5)
        self.interval.set_digits(1)
        self.interval.set_value(config.load().get("interval", 1.0))
        self.interval.connect("value-changed", self._interval)
        g.attach(label("Widget update every (s):"), 0, 0, 1, 1)
        g.attach(self.interval, 1, 0, 1, 1)
        self.fps = Gtk.SpinButton.new_with_range(5, 30, 1)
        self.fps.set_value(config.load().get("light_fps", 20))
        self.fps.connect("value-changed", self._fps)
        g.attach(label("Animated lighting frames per second:"), 0, 1, 1, 1)
        g.attach(self.fps, 1, 1, 1, 1)
        g.attach(note("Lower it if key presses get lost while an animated effect runs. "
                      "Solid and per-key colours are only sent when they change."), 0, 2, 2, 1)
        box.pack_start(g, False, False, 0)

        box.pack_start(heading("Recent log"), False, False, 8)
        self.log = Gtk.TextView(editable=False, monospace=True)
        self.log.set_size_request(-1, 220)
        sw = Gtk.ScrolledWindow()
        sw.add(self.log)
        sw.set_size_request(-1, 220)
        box.pack_start(sw, True, True, 0)
        rb = Gtk.Button(label="Refresh")
        rb.connect("clicked", lambda *_: self.refresh())
        h2 = Gtk.Box()
        h2.pack_end(rb, False, False, 0)
        box.pack_start(h2, False, False, 0)
        self.pack_start(scrolled(box), True, True, 0)
        GLib.timeout_add_seconds(3, self._tick)

    def _interval(self, *_):
        cfg = config.load()
        cfg["interval"] = self.interval.get_value()
        config.save(cfg)

    def _autostart(self, *_):
        if self.autostart.get_active():
            AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
            AUTOSTART.write_text(AUTOSTART_TEXT)
        else:
            AUTOSTART.unlink(missing_ok=True)

    def _fps(self, *_):
        cfg = config.load()
        cfg["light_fps"] = int(self.fps.get_value())
        config.save(cfg)

    def ctl(self, cmd: str):
        if cmd in ("start", "restart"):
            # commands run by the service (notify-send, xdotool…) need the desktop session's variables
            systemctl("import-environment", *[v for v in ENV_VARS if v in os.environ])
        rc, out = systemctl(cmd, UNIT)
        if rc:
            self.win.show_error(f"systemctl {cmd} failed: {out}")
        self.refresh()

    def _tick(self):
        if self.get_mapped():
            self.refresh(log=False)
        return True

    def refresh(self, log: bool = True):
        active = running()
        txt = "Service: <b>running</b>" if active else "Service: <b>stopped</b>"
        try:
            st = json.loads(STATUS_FILE.read_text())
            if active and time.time() - st.get("time", 0) < 15:
                txt += " · keyboard " + ("<b>connected</b>" if st.get("connected") else "not connected")
                vals = st.get("values") or {}
                if vals:
                    txt += " · " + ", ".join(f"tile {k}: {v}" for k, v in sorted(vals.items(), key=lambda kv: int(kv[0])))
        except (OSError, ValueError):
            pass
        self.state.set_markup(txt)
        if log:
            try:
                out = subprocess.run(["journalctl", "--user", "-u", UNIT, "-n", "60", "--no-pager", "-o", "short"],
                                     capture_output=True, text=True, timeout=10).stdout
            except (OSError, subprocess.TimeoutExpired) as e:
                out = str(e)
            self.log.get_buffer().set_text(out or "(no log yet)")
