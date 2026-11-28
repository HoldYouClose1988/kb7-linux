"""Read and set volumes through pactl (PulseAudio or PipeWire's pulse server)."""
from __future__ import annotations

import json
import re
import subprocess

SYSTEM = "SystemVolume"     # the name Swarm II uses for the master volume entry


def _pactl(*args, timeout: float = 3) -> str:
    try:
        return subprocess.run(["pactl", *args], capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _percent(vol: dict) -> int:
    vals = [int(str(ch.get("value_percent", "0")).rstrip("%")) for ch in vol.values()] if vol else [0]
    return round(sum(vals) / len(vals))


def mixer() -> list[dict]:
    """[{"name", "volume", "muted", "id"}] - the master volume first, then playing apps."""
    out = []
    m = re.search(r"(\d+)%", _pactl("get-sink-volume", "@DEFAULT_SINK@"))
    muted = "yes" in _pactl("get-sink-mute", "@DEFAULT_SINK@")
    out.append({"name": SYSTEM, "volume": int(m.group(1)) if m else 0, "muted": muted, "id": None})
    try:
        inputs = json.loads(_pactl("-f", "json", "list", "sink-inputs") or "[]")
    except ValueError:
        inputs = []
    by_name: dict[str, dict] = {}
    for s in inputs:
        props = s.get("properties", {})
        name = props.get("application.name") or props.get("media.name") or f"stream {s.get('index')}"
        if props.get("application.id") == "org.PulseAudio.pavucontrol":
            continue
        if name in by_name:                 # one row per app; it may play several streams
            by_name[name]["ids"].append(s.get("index"))
            continue
        by_name[name] = {"name": name[:40], "volume": _percent(s.get("volume", {})),
                         "muted": bool(s.get("mute")), "id": s.get("index"), "ids": [s.get("index")]}
        out.append(by_name[name])
    return out


def set_volume(entry: dict, percent: int) -> None:
    percent = max(0, min(150, int(percent)))
    if entry.get("id") is None:
        _pactl("set-sink-volume", "@DEFAULT_SINK@", f"{percent}%")
    else:
        for i in entry.get("ids") or [entry["id"]]:
            _pactl("set-sink-input-volume", str(i), f"{percent}%")


def toggle_mute(entry: dict) -> None:
    if entry.get("id") is None:
        _pactl("set-sink-mute", "@DEFAULT_SINK@", "toggle")
    else:
        for i in entry.get("ids") or [entry["id"]]:
            _pactl("set-sink-input-mute", str(i), "toggle")
