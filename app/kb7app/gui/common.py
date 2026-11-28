"""Shared GUI helpers: background device jobs, the fake keyboard, small widgets."""
from __future__ import annotations

import json
import os
import threading
import traceback

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from kb7 import KB7  # noqa: E402
from kb7.errors import DeviceNotFound, KB7Error  # noqa: E402

from .. import locks  # noqa: E402

FAKE = os.environ.get("KB7_FAKE") == "1"
_fake_transport = None


def _fake():
    """A pretend keyboard loaded with factory settings (KB7_FAKE=1), for testing."""
    global _fake_transport
    if _fake_transport is None:
        from importlib import resources
        from kb7.transport import FakeTransport
        data = json.loads(resources.files("kb7").joinpath("data/factory_fw141.json").read_text())
        blocks, globs = {}, {}
        for k, v in data["blocks"].items():
            if k.startswith("global_"):
                globs[int(k[7:], 16)] = bytes.fromhex(v)
            else:
                blocks[(int(k[1]), int(k.split("_")[1], 16))] = bytes.fromhex(v)
        _fake_transport = FakeTransport(blocks, globs)
        _fake_transport.close = lambda: None
    return _fake_transport


def open_kb() -> KB7:
    if FAKE:
        kb = KB7(_fake())
        kb.SELECT_DELAY = kb.WRITE_SETTLE = 0
        return kb
    return KB7()


def friendly_error(e: BaseException) -> str:
    if isinstance(e, DeviceNotFound):
        return "Keyboard not found. Is it plugged in and not in use by another computer?"
    if isinstance(e, PermissionError):
        return "No permission to open the keyboard. Re-run install.sh (udev rule), then unplug and replug it."
    if isinstance(e, (KB7Error, OSError, ValueError, KeyError)):
        return str(e) or e.__class__.__name__
    return "".join(traceback.format_exception_only(type(e), e)).strip()


class Jobs:
    """Run keyboard work off the GTK thread, one job at a time."""

    def __init__(self, window):
        self.window = window
        self._lock = threading.Lock()
        self.busy = False

    def run(self, work, done=None, status: str = "Working…", error=None):
        """work(kb) runs in a thread with the keyboard open; done(result) runs on the GTK thread."""
        def thread():
            with self._lock:
                GLib.idle_add(self.window.set_busy, status)
                try:
                    with locks.hold("control"):
                        kb = open_kb()
                        try:
                            res = work(kb)
                        finally:
                            kb.close()
                except BaseException as e:      # report every failure in the window
                    msg = friendly_error(e)
                    GLib.idle_add(self.window.set_busy, None)
                    GLib.idle_add(error or self.window.show_error, msg)
                    return
                GLib.idle_add(self.window.set_busy, None)
                if done:
                    GLib.idle_add(done, res)
        threading.Thread(target=thread, daemon=True).start()


def label(text: str, xalign: float = 0.0, markup: bool = False, wrap: bool = False) -> Gtk.Label:
    lb = Gtk.Label()
    if markup:
        lb.set_markup(text)
    else:
        lb.set_text(text)
    lb.set_xalign(xalign)
    lb.set_line_wrap(wrap)
    return lb


def heading(text: str) -> Gtk.Label:
    return label(f"<b>{GLib.markup_escape_text(text)}</b>", markup=True)


def note(text: str) -> Gtk.Label:
    lb = label(f"<small>{GLib.markup_escape_text(text)}</small>", markup=True, wrap=True)
    lb.get_style_context().add_class("dim-label")
    lb.set_max_width_chars(70)
    return lb


def combo(items: list[tuple[str, str]], active: str | None = None) -> Gtk.ComboBoxText:
    """items: (id, text)."""
    c = Gtk.ComboBoxText()
    for i, t in items:
        c.append(i, t)
    if active is not None:
        c.set_active_id(active)
    elif items:
        c.set_active(0)
    return c


def grid() -> Gtk.Grid:
    g = Gtk.Grid(column_spacing=12, row_spacing=8)
    return g


def page_box() -> Gtk.Box:
    b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    b.set_border_width(16)
    return b


def scrolled(child) -> Gtk.ScrolledWindow:
    s = Gtk.ScrolledWindow()
    s.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    s.add(child)
    return s


def confirm(parent, text: str, secondary: str = "") -> bool:
    d = Gtk.MessageDialog(transient_for=parent, modal=True, message_type=Gtk.MessageType.QUESTION,
                          buttons=Gtk.ButtonsType.OK_CANCEL, text=text)
    if secondary:
        d.format_secondary_text(secondary)
    ok = d.run() == Gtk.ResponseType.OK
    d.destroy()
    return ok


def rgb_to_gdk(rgb):
    from gi.repository import Gdk
    c = Gdk.RGBA()
    c.red, c.green, c.blue, c.alpha = rgb[0] / 255, rgb[1] / 255, rgb[2] / 255, 1
    return c


def gdk_to_rgb(c) -> tuple[int, int, int]:
    return round(c.red * 255), round(c.green * 255), round(c.blue * 255)
