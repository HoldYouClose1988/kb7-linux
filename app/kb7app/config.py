"""Settings shared by the window and the service (~/.config/kb7/config.json).

The window writes this file; the service notices the new modification time and
reloads it within a second.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "kb7"
CONFIG_FILE = CONFIG_DIR / "config.json"
STATE_DIR = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "kb7"

DEFAULTS = {
    "interval": 1.0,          # seconds between widget updates
    "light_fps": 20,          # frames per second for animated live lighting
    # cell -> {"source": "cpu" | "ram" | "cpu_temp" | "gpu_temp" | "gpu" | "command",
    #          "command": "...", "kind": 11, "red_above": null}
    "widgets": {},
    # cell -> {"label": "LOCK", "command": "...", "on": "press" | "release"}
    "tile_actions": {},
    # dial turned while set to "PC commands" in the window
    "dial": {"left": "", "right": ""},
    # live lighting streamed by the service (overrides the onboard effect until a power cycle)
    # show this PC's audio apps in the keyboard's volume mixer (report 0x28)
    "mixer": {"enabled": False},
    "lighting": {"mode": "off", "color": [0, 128, 255], "speed": 5, "keys": {}},
}


def load() -> dict:
    cfg = copy.deepcopy(DEFAULTS)
    try:
        with open(CONFIG_FILE) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return cfg
    for k, v in data.items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k].update(v)
        else:
            cfg[k] = v
    return cfg


def save(cfg: dict) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_FILE.with_suffix(".tmp")
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=2, sort_keys=True)
    os.replace(tmp, CONFIG_FILE)


def mtime() -> float:
    try:
        return CONFIG_FILE.stat().st_mtime
    except OSError:
        return 0.0
