"""kb7-app: settings window for the Turtle Beach KB7 on Linux."""
from __future__ import annotations

import sys

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from .common import FAKE, Jobs, combo  # noqa: E402
from .keys_page import KeysPage  # noqa: E402
from .lighting_page import LightingPage  # noqa: E402
from .profiles_page import ProfilesPage  # noqa: E402
from .screen_page import ScreenPage  # noqa: E402
from .service_page import ServicePage, running  # noqa: E402

APP_ID = "io.github.kb7linux.App"


class Window(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="KB7")
        self.set_default_size(1000, 760)
        self.set_icon_name("input-keyboard")
        self.jobs = Jobs(self)
        self.profile = 0
        self._loaded_pages = set()

        hb = Gtk.HeaderBar(show_close_button=True, title="KB7" + (" (pretend keyboard)" if FAKE else ""))
        self.set_titlebar(hb)
        self.profile_cb = combo([(str(p), f"Profile {p + 1}") for p in range(5)], "0")
        self.profile_cb.connect("changed", self._profile_changed)
        hb.pack_start(self.profile_cb)
        self.spinner = Gtk.Spinner()
        hb.pack_end(self.spinner)
        self.status = Gtk.Label()
        hb.pack_end(self.status)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.infobar = Gtk.InfoBar(show_close_button=True)
        self.info_label = Gtk.Label(wrap=True, xalign=0)
        self.infobar.get_content_area().add(self.info_label)
        self.retry_btn = self.infobar.add_button("Retry", 1)
        self.infobar.connect("response", self._info_response)
        self.infobar.set_no_show_all(True)
        outer.pack_start(self.infobar, False, False, 0)

        body = Gtk.Box()
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.pages = {
            "keys": KeysPage(self), "lighting": LightingPage(self), "screen": ScreenPage(self),
            "profiles": ProfilesPage(self), "service": ServicePage(self),
        }
        titles = {"keys": "Keys & layers", "lighting": "Lighting", "screen": "Touchscreen",
                  "profiles": "Profiles & backup", "service": "Service"}
        for name, page in self.pages.items():
            self.stack.add_titled(page, name, titles[name])
        side = Gtk.StackSidebar(stack=self.stack)
        side.set_size_request(170, -1)
        body.pack_start(side, False, False, 0)
        body.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 0)
        body.pack_start(self.stack, True, True, 0)
        outer.pack_start(body, True, True, 0)
        self.add(outer)
        self.stack.connect("notify::visible-child-name", lambda *_: self._page_shown())
        self.show_all()
        self.connect_keyboard()

    # ---- startup / profiles ----------------------------------------------
    def connect_keyboard(self):
        def work(kb):
            kb.read_global(0x09)        # first read; avoids a stalled cold read of other reports
            return kb.profile_names()
        self.jobs.run(work, self._connected, "Connecting…", error=self._connect_failed)

    def _connected(self, names):
        self.infobar.hide()
        self.set_profile_names(names)
        self.pages["profiles"].set_names(names)
        self._loaded_pages.clear()
        self._page_shown()

    def _connect_failed(self, msg):
        self.show_error(msg, retry=True)

    def set_profile_names(self, names):
        self.profile_cb.handler_block_by_func(self._profile_changed)
        active = self.profile_cb.get_active_id()
        self.profile_cb.remove_all()
        for p, n in enumerate(names):
            self.profile_cb.append(str(p), f"{p + 1}: {n}" if n else f"Profile {p + 1}")
        self.profile_cb.set_active_id(active or "0")
        self.profile_cb.handler_unblock_by_func(self._profile_changed)
        self.pages["profiles"].set_names(names)

    def _profile_changed(self, *_):
        pid = self.profile_cb.get_active_id()
        if pid is None:
            return
        self.profile = int(pid)
        self.reload_pages()

    def reload_pages(self):
        self._loaded_pages.clear()
        self._page_shown()

    def _page_shown(self):
        name = self.stack.get_visible_child_name()
        page = self.pages.get(name)
        if name == "service":
            page.refresh()
            return
        if name not in self._loaded_pages and hasattr(page, "load"):
            self._loaded_pages.add(name)
            page.load()

    # ---- feedback --------------------------------------------------------
    def set_busy(self, text):
        if text:
            self.spinner.start()
            self.status.set_text(text)
        else:
            self.spinner.stop()
            self.status.set_text("")
        return False

    def show_error(self, msg, retry: bool = False):
        self.infobar.set_message_type(Gtk.MessageType.ERROR)
        self.info_label.set_text(msg)
        self.retry_btn.set_visible(retry)
        self.infobar.show()
        self.infobar.show_all() if retry else self.info_label.show()
        if not retry:
            self.retry_btn.hide()
        return False

    def toast(self, msg):
        self.infobar.set_message_type(Gtk.MessageType.INFO)
        self.info_label.set_text(msg)
        self.infobar.show()
        self.info_label.show()
        self.retry_btn.hide()
        GLib.timeout_add_seconds(6, self._hide_toast, msg)
        return False

    def _hide_toast(self, msg):
        if self.info_label.get_text() == msg and self.infobar.get_message_type() == Gtk.MessageType.INFO:
            self.infobar.hide()
        return False

    def _info_response(self, bar, resp):
        bar.hide()
        if resp == 1:
            self.connect_keyboard()

    def service_running(self) -> bool:
        return running()


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)

    def do_activate(self):
        win = self.get_active_window() or Window(self)
        win.present()


def main() -> int:
    return App().run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
