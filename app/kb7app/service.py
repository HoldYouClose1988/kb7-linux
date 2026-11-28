"""kb7d: background service for the KB7.

- feeds live widget values (CPU, RAM, temperatures, GPU, or a shell command)
- runs commands when command tiles are tapped or the dial is turned (PC mode)
- streams live lighting effects
- waits for the keyboard when it is unplugged or passed to a VM, and picks it up again

Settings come from ~/.config/kb7/config.json (written by kb7-app) and are
re-read whenever the file changes.
"""
from __future__ import annotations

import json
import logging
import os
import signal
import subprocess
import threading
import time

from kb7.lighting import frame_packets
from kb7.live import WIDGET_MAX, encode_app_volumes, encode_master_volume, encode_widget_values
from kb7.transport import HidrawTransport, find_nodes

from . import audio, config, effects, locks
from .stats import Stats

log = logging.getLogger("kb7d")
STATUS_FILE = config.STATE_DIR / "status.json"
FPS = 20                    # default frame rate for animated live effects
STILL_MODES = {"static", "custom"}   # one frame sticks: resend only on change / now and then
STILL_REFRESH = 3.0


def run_command(cmd: str) -> None:
    if not cmd:
        return
    log.info("run: %s", cmd)
    try:
        subprocess.Popen(cmd, shell=True, start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as e:
        log.warning("command failed: %s", e)


class Service:
    def __init__(self):
        self.cfg = config.load()
        self.cfg_mtime = config.mtime()
        self.stats = Stats()
        self.stop = threading.Event()
        self.connected = False
        self.error = ""
        self.last_values: dict[str, int] = {}
        self.control_path = None
        self.mixer_sig = None
        self.mixer_entries: list[dict] = []
        self.tile_down: dict[int, float] = {}
        self.vol_targets: dict[int, int] = {}     # mixer row -> volume the user dragged to
        self.vol_lock = threading.Lock()
        self.slider_until = 0.0                   # don't push the mixer while dragging
        self.master_sent = (None, 0.0)            # (level, time) last shown on the keyboard
        self.mixer_pushed_at = 0.0
        self.sessions: list[float] = []       # times of PC-mode switches this connection
        self.light_paused_for = None          # lighting settings that kept failing
        self.logged_failures = 0

    # ---- status for the window ----------------------------------------------
    def write_status(self) -> None:
        config.STATE_DIR.mkdir(parents=True, exist_ok=True)
        data = {"pid": os.getpid(), "connected": self.connected, "error": self.error,
                "values": self.last_values, "time": time.time()}
        tmp = STATUS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        os.replace(tmp, STATUS_FILE)

    def reload_if_changed(self) -> None:
        m = config.mtime()
        if m != self.cfg_mtime:
            self.cfg_mtime = m
            self.cfg = config.load()
            self.widgets_sent = {}          # tiles may have changed: send everything once
            log.info("settings reloaded")

    # ---- input events (control interface) -----------------------------------
    def events_loop(self, path: str) -> None:
        try:
            t = HidrawTransport(path)
        except OSError as e:
            log.info("event reader: %s", e)
            return
        try:
            while not self.stop.is_set():
                r = t.read(0.5)
                if r is None:
                    continue
                self.handle_event(bytes(r))
        except OSError as e:
            log.info("event reader stopped: %s", e)
        finally:
            t.close()

    def handle_event(self, r: bytes) -> None:
        from kb7.events import decode
        ev = decode(r)
        if ev.kind == "tile":
            # Key tiles report press and release; app tiles (Discord, OBS...) only
            # report the release, so a release without a recent press counts as a tap.
            act = self.cfg["tile_actions"].get(str(ev.cell))
            now = time.monotonic()
            if ev.is_down:
                self.tile_down[ev.cell] = now
                if act and act.get("on", "press") == "press":
                    run_command(act.get("command", ""))
            else:
                pressed = now - self.tile_down.pop(ev.cell, 0.0) < 5.0
                if act and (act.get("on") == "release" or not pressed):
                    run_command(act.get("command", ""))
        elif ev.kind == "mixer":
            with self.vol_lock:
                self.vol_targets[ev.row] = ev.volume
            self.slider_until = time.monotonic() + 1.5
        elif ev.kind == "dial" and ev.step:
            run_command(self.cfg["dial"].get("right" if ev.step > 0 else "left", ""))
        elif ev.kind in ("vendor", "unknown") and ev.group not in (0x02, 0x31):
            log.info("event %s", r.hex(" "))     # not decoded yet (e.g. mixer sliders)

    # ---- stream: widgets + lighting -----------------------------------------
    # Every widget message makes the keyboard redraw tiles, and while it draws it can
    # miss key presses. So, like Swarm II, send a tile only when its value changes,
    # ignore small wobble on busy readings, and refresh everything once a minute.
    DEADBAND = {"cpu": 3, "gpu": 3, "ram": 1}
    WIDGET_REFRESH = 60.0

    def widget_values(self) -> list[tuple[int, int, int, int]]:
        out = []
        now = time.monotonic()
        full = now - getattr(self, "widgets_full_at", 0.0) > self.WIDGET_REFRESH
        if full:
            self.widgets_full_at = now
        sent = getattr(self, "widgets_sent", {})
        self.widgets_sent = sent
        for cell, spec in sorted(self.cfg["widgets"].items(), key=lambda kv: int(kv[0])):
            v = max(0, self.stats.read(spec))
            red = spec.get("red_above")
            state = 2 if red not in (None, "") and v > float(red) else 0
            kind = int(spec.get("kind", 0x0B))
            self.last_values[cell] = v
            prev = sent.get(cell)
            band = self.DEADBAND.get(spec.get("source", ""), 0)
            if (not full and prev is not None and prev[1:] == (state, kind)
                    and abs(prev[0] - v) < max(1, band)):
                continue
            sent[cell] = (v, state, kind)
            out.append((int(cell), v, state, kind))
        return out

    def volume_loop(self) -> None:
        """Apply mixer slider moves with pactl (latest position per row, ~20 times a second)."""
        while not self.stop.is_set():
            with self.vol_lock:
                targets, self.vol_targets = self.vol_targets, {}
            for row, vol in targets.items():
                if row < len(self.mixer_entries):
                    audio.set_volume(self.mixer_entries[row], vol)
            self.stop.wait(0.05)

    def update_mixer(self) -> None:
        """Send the PC's audio apps to the keyboard's mixer when they change."""
        if not self.cfg.get("mixer", {}).get("enabled") or not self.control_path:
            self.mixer_sig = None
            return
        if time.monotonic() < self.slider_until:
            return                      # the user is dragging a slider on the keyboard
        entries = audio.mixer()[:7]
        self.mixer_entries = entries
        # Only a change of the app list re-sends 0x28: the keyboard shows the levels
        # from the a3 level messages, and a fresh list resets them on screen.
        sig = [e["name"] for e in entries]
        if sig == self.mixer_sig:
            return
        from kb7.settings import encode_mixer
        with locks.hold("control", wait=False) as ok:
            if not ok:
                return
            t = HidrawTransport(self.control_path)
            try:
                t.set_feature(encode_mixer([(e["name"], 0 if e["muted"] else min(100, e["volume"]))
                                            for e in entries]))
            finally:
                t.close()
        self.mixer_sig = sig
        self.master_sent = (None, 0.0)     # re-send the level after a new list
        self.mixer_pushed_at = time.monotonic()
        log.info("mixer: %s", ", ".join(f"{e['name']} {e['volume']}%" for e in entries))

    def start_session(self) -> None:
        """Put the keyboard in PC mode (needed after every power-up for live lighting)."""
        from kb7 import KB7
        with locks.hold("control"):
            kb = KB7(HidrawTransport(self.control_path))
            try:
                ok = kb.start_session()
            finally:
                kb.close()
        self.mixer_sig = None        # the session sent a placeholder mixer entry
        log.info("PC mode %s", "on" if ok else "requested (no confirmation)")

    def send_frame(self, t, frame) -> bool:
        """Send one lighting frame, always all six packets (see kb7.lighting)."""
        while t.read(0) is not None:          # drop late answers
            pass
        replies, ok = [], True
        for p in frame_packets(frame):
            t.write(b"\x00" + p)
            r = t.read(0.3)
            replies.append(bytes(r[:2]).hex(" ") if r else "--")
            if not r or bytes(r[:2]) != bytes([0x32, p[1]]):
                ok = False
        if not ok and self.logged_failures < 5:
            self.logged_failures += 1
            log.info("frame not fully acknowledged: %s", ", ".join(replies))
        return ok

    def lighting_failed(self) -> None:
        """Colours keep getting refused: switch PC mode again, but rarely and only a few times."""
        now = time.monotonic()
        self.sessions = [s for s in self.sessions if now - s < 600]
        if len(self.sessions) >= 3:
            self.light_paused_for = json.dumps(self.cfg["lighting"], sort_keys=True)
            log.warning("live lighting paused: the keyboard keeps refusing frames "
                        "(change the lighting settings in the app to try again)")
            return
        if self.sessions and now - self.sessions[-1] < 30:
            return
        self.sessions.append(now)
        self.start_session()

    def update_master(self, t) -> None:
        """Show the PC master volume on the keyboard's mixer slider (sent on change, and every 10 s)."""
        if not self.cfg.get("mixer", {}).get("enabled") or not self.mixer_entries:
            return
        if time.monotonic() < self.slider_until or time.monotonic() - self.mixer_pushed_at < 0.5:
            return                      # dragging, or the keyboard is still taking a new list
        e = self.mixer_entries[0]
        apps = [0 if a["muted"] else min(100, a["volume"]) for a in self.mixer_entries[1:]]
        state = (min(100, e["volume"]), e["muted"], tuple(apps))
        last, when = self.master_sent
        if state != last or time.monotonic() - when > 10:
            t.write(b"\x00" + encode_master_volume(state[0], e["muted"]))
            if apps:
                time.sleep(0.02)
                t.write(b"\x00" + encode_app_volumes(apps))
            self.master_sent = (state, time.monotonic())

    def stream_loop(self, path: str) -> None:
        t = HidrawTransport(path)
        failures = 0
        next_widgets = 0.0
        t0 = time.monotonic()
        last_frame, last_frame_at = None, 0.0
        try:
            while not self.stop.is_set() and self.connected:
                self.reload_if_changed()
                if not os.path.exists(path):
                    raise OSError("keyboard disconnected")
                now = time.monotonic()
                light = self.cfg["lighting"]
                with locks.hold("stream", wait=False) as ok:
                    if ok:
                        if now >= next_widgets:
                            vals = self.widget_values() if self.cfg["widgets"] else []
                            if vals:
                                for i in range(0, len(vals), WIDGET_MAX):
                                    t.write(b"\x00" + encode_widget_values(vals[i:i + WIDGET_MAX]))
                                    time.sleep(0.03)     # let the keyboard take it before the next frame
                            next_widgets = now + float(self.cfg.get("interval", 1.0))
                            self.update_mixer()
                            self.update_master(t)
                            self.write_status()
                        paused = self.light_paused_for == json.dumps(light, sort_keys=True)
                        f = None if paused else effects.frame(light.get("mode", "off"), now - t0,
                                          light.get("color", (0, 128, 255)), int(light.get("speed", 5)),
                                          light.get("keys"))
                        mode = light.get("mode", "off")
                        if f is not None and mode in STILL_MODES:
                            data = f.to_bytes()
                            if data == last_frame and now - last_frame_at < STILL_REFRESH:
                                f = None             # unchanged still colours: nothing to send
                            else:
                                last_frame, last_frame_at = data, now
                        if f is not None:
                            if self.send_frame(t, f):
                                failures = 0
                            else:
                                failures += 1
                                if failures >= 20:
                                    failures = 0
                                    self.lighting_failed()
                mode = light.get("mode", "off")
                if mode == "off" or mode in STILL_MODES:
                    time.sleep(max(0.05, min(0.25, next_widgets - time.monotonic())))
                else:
                    fps = max(5, min(30, int(self.cfg.get("light_fps", FPS))))
                    time.sleep(1 / fps)
        finally:
            t.close()

    # ---- main loop ----------------------------------------------------------
    def run(self) -> None:
        log.info("kb7d started")
        threading.Thread(target=self.volume_loop, daemon=True).start()
        while not self.stop.is_set():
            nodes = find_nodes()
            if "control" not in nodes or "stream" not in nodes:
                if self.connected:
                    log.info("keyboard gone")
                self.connected, self.error = False, "keyboard not found"
                self.write_status()
                self.stop.wait(2)
                continue
            # right after the keyboard (re)appears, udev may not have granted access yet
            paths = (nodes["control"].path, nodes["stream"].path)
            for _ in range(20):
                if all(os.access(p, os.R_OK | os.W_OK) for p in paths):
                    break
                self.stop.wait(0.5)
            else:
                self.error = "no permission to open the keyboard (udev rule missing?)"
                log.warning("%s: %s", self.error, ", ".join(paths))
                self.write_status()
                self.stop.wait(5)
                continue
            log.info("keyboard found: %s, %s", nodes["control"].path, nodes["stream"].path)
            self.connected, self.error = True, ""
            self.control_path, self.mixer_sig = nodes["control"].path, None
            self.sessions, self.light_paused_for, self.logged_failures = [time.monotonic()], None, 0
            self.widgets_sent, self.widgets_full_at = {}, 0.0     # resend all after a reconnect
            try:
                self.start_session()
            except OSError as e:
                log.warning("PC mode: %s", e)
            ev = threading.Thread(target=self.events_loop, args=(nodes["control"].path,), daemon=True)
            ev.start()
            try:
                self.stream_loop(nodes["stream"].path)
            except OSError as e:
                self.error = str(e)
                log.warning("stream error: %s", e)
            self.connected = False
            self.write_status()
            ev.join(1)
            self.stop.wait(2)
        log.info("kb7d stopped")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    s = Service()
    signal.signal(signal.SIGTERM, lambda *_: s.stop.set())
    signal.signal(signal.SIGINT, lambda *_: s.stop.set())
    s.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
