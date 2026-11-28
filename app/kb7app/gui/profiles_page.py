"""Profiles: names, backup / restore to a file, factory reset."""
from __future__ import annotations

import json
import time

from gi.repository import GLib, Gtk

from .common import confirm, heading, label, note, page_box, scrolled


class ProfilesPage(Gtk.Box):
    def __init__(self, win):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.win = win
        box = page_box()
        box.pack_start(heading("Profile names"), False, False, 0)
        box.pack_start(note("The keyboard holds 5 profiles; switch between them on the keyboard itself. "
                            "The profile picker at the top chooses which one this window edits."),
                       False, False, 0)
        g = Gtk.Grid(column_spacing=12, row_spacing=6)
        self.entries = []
        for p in range(5):
            e = Gtk.Entry(max_length=19, hexpand=True)
            b = Gtk.Button(label="Rename")
            b.connect("clicked", lambda _b, p=p: self.rename(p))
            g.attach(label(f"Profile {p + 1}:"), 0, p, 1, 1)
            g.attach(e, 1, p, 1, 1)
            g.attach(b, 2, p, 1, 1)
            self.entries.append(e)
        box.pack_start(g, False, False, 0)

        box.pack_start(Gtk.Separator(), False, False, 8)
        box.pack_start(heading("Backup and restore"), False, False, 0)
        box.pack_start(note("A backup holds every setting of all 5 profiles (about 20 seconds to read). "
                            "Restore writes back only what differs."), False, False, 0)
        hb = Gtk.Box(spacing=8)
        b1 = Gtk.Button(label="Back up to file…")
        b1.connect("clicked", lambda *_: self.backup())
        b2 = Gtk.Button(label="Restore from file…")
        b2.connect("clicked", lambda *_: self.restore())
        hb.pack_start(b1, False, False, 0)
        hb.pack_start(b2, False, False, 0)
        box.pack_start(hb, False, False, 0)

        box.pack_start(Gtk.Separator(), False, False, 8)
        box.pack_start(heading("Factory reset"), False, False, 0)
        box.pack_start(note("Puts keys, actuation, lighting, dial and tiles of all profiles back to factory "
                            "(firmware 1.41). Display brightness, background and live lighting are not touched. "
                            "Service settings (widgets, commands) stay; clear tiles you no longer use."),
                       False, False, 0)
        hb2 = Gtk.Box(spacing=8)
        b3 = Gtk.Button(label="Factory reset…")
        b3.get_style_context().add_class("destructive-action")
        b3.connect("clicked", lambda *_: self.factory())
        hb2.pack_start(b3, False, False, 0)
        box.pack_start(hb2, False, False, 0)
        self.pack_start(scrolled(box), True, True, 0)

    def set_names(self, names):
        for e, n in zip(self.entries, names):
            e.set_text(n)

    def rename(self, p: int):
        name = self.entries[p].get_text().strip()
        try:
            name.encode("ascii")
        except UnicodeEncodeError:
            self.win.show_error("Profile names can only use plain ASCII characters.")
            return

        def work(kb):
            kb.set_profile_name(p, name)
            return kb.profile_names()
        self.win.jobs.run(work, lambda names: (self.win.set_profile_names(names),
                                               self.win.toast(f"Profile {p + 1} renamed.")), "Renaming…")

    def _file(self, action, title):
        d = Gtk.FileChooserDialog(title=title, transient_for=self.win, action=action)
        d.add_buttons("Cancel", Gtk.ResponseType.CANCEL,
                      "Save" if action == Gtk.FileChooserAction.SAVE else "Open", Gtk.ResponseType.OK)
        flt = Gtk.FileFilter()
        flt.set_name("KB7 backups (*.json)")
        flt.add_pattern("*.json")
        d.add_filter(flt)
        if action == Gtk.FileChooserAction.SAVE:
            d.set_do_overwrite_confirmation(True)
            d.set_current_name(time.strftime("kb7-backup-%Y%m%d-%H%M.json"))
        path = d.get_filename() if d.run() == Gtk.ResponseType.OK else None
        d.destroy()
        return path

    def backup(self):
        path = self._file(Gtk.FileChooserAction.SAVE, "Save KB7 backup")
        if not path:
            return

        def work(kb):
            kb.read_global(0x09)
            data = kb.backup()
            with open(path, "w") as f:
                json.dump(data, f, indent=1)
            return path
        self.win.jobs.run(work, lambda p: self.win.toast(f"Backup saved: {p}"), "Reading every setting (about 20 s)…")

    def restore(self):
        path = self._file(Gtk.FileChooserAction.OPEN, "Restore KB7 backup")
        if not path:
            return
        try:
            with open(path) as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            self.win.show_error(f"Could not read the backup: {e}")
            return
        if not confirm(self.win, "Restore this backup to the keyboard?", path):
            return
        self.win.jobs.run(lambda kb: kb.restore(data),
                          lambda w: (self.win.toast(f"Restored {len(w)} block(s)."), self.win.reload_pages()),
                          "Restoring…")

    def factory(self):
        if not confirm(self.win, "Reset every profile to factory settings?",
                       "Tip: make a backup first. This cannot be undone without one."):
            return
        self.win.jobs.run(lambda kb: kb.factory_reset(),
                          lambda w: (self.win.toast(f"Factory reset done ({len(w)} block(s) written)."),
                                     self.win.reload_pages()),
                          "Resetting…")
