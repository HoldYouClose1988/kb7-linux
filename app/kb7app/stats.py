"""System readings for the live widgets, from /proc and /sys only (no extra packages)."""
from __future__ import annotations

import glob
import os
import subprocess

SOURCES = {
    "cpu": "CPU usage %",
    "ram": "RAM usage %",
    "cpu_temp": "CPU temperature °C (smoothed, like btop)",
    "gpu_temp": "GPU temperature °C (smoothed)",
    "gpu": "GPU usage %",
    "mic_muted": "Microphone muted (1 = muted)",
    "mic_live": "Microphone on (1 = not muted)",
    "command": "Shell command (prints a number)",
}


class Stats:
    def __init__(self):
        self._cpu_prev = None

    # ---- CPU / RAM ---------------------------------------------------------
    def cpu(self) -> int:
        with open("/proc/stat") as f:
            parts = [int(x) for x in f.readline().split()[1:]]
        idle, total = parts[3] + parts[4], sum(parts)
        prev, self._cpu_prev = self._cpu_prev, (idle, total)
        if prev is None or total == prev[1]:
            return 0
        return round(100 * (1 - (idle - prev[0]) / (total - prev[1])))

    @staticmethod
    def ram() -> int:
        info = {}
        with open("/proc/meminfo") as f:
            for line in f:
                k, v = line.split(":", 1)
                info[k] = int(v.split()[0])
        total, avail = info["MemTotal"], info.get("MemAvailable", info["MemFree"])
        return round(100 * (total - avail) / total)

    # ---- temperatures ------------------------------------------------------
    @staticmethod
    def _sensor_temps(names: tuple[str, ...]) -> dict[str, float]:
        """{label: degrees} for the first hwmon device whose name is in `names`."""
        for hw in sorted(glob.glob("/sys/class/hwmon/hwmon*")):
            try:
                with open(f"{hw}/name") as f:
                    if f.read().strip() not in names:
                        continue
            except OSError:
                continue
            out = {}
            for inp in sorted(glob.glob(f"{hw}/temp*_input")):
                try:
                    with open(inp.replace("_input", "_label")) as f:
                        label = f.read().strip()
                except OSError:
                    label = inp.rsplit("/", 1)[-1].replace("_input", "")
                try:
                    with open(inp) as f:
                        out[label] = int(f.read()) / 1000
                except (OSError, ValueError):
                    pass
            if out:
                return out
        return {}

    def _smooth(self, key: str, value: float) -> int:
        """Exponential smoothing (like monitoring tools show), so spikes don't flicker."""
        prev = getattr(self, "_ema", {}).get(key)
        self._ema = getattr(self, "_ema", {})
        v = value if prev is None else prev + 0.3 * (value - prev)
        self._ema[key] = v
        return round(v)

    def cpu_temp(self) -> int:
        """Die temperature, smoothed. On AMD this averages the Tccd sensors (what btop and
        most tools show); Tctl is a control value that spikes and on some chips is offset."""
        t = self._sensor_temps(("k10temp", "zenpower", "coretemp", "cpu_thermal"))
        if not t:
            return 0
        ccd = [v for k, v in t.items() if k.startswith("Tccd")]
        if ccd:
            raw = sum(ccd) / len(ccd)
        else:
            raw = next((t[k] for k in ("Tdie", "Package id 0", "Tctl") if k in t), next(iter(t.values())))
        return self._smooth("cpu_temp", raw)

    def gpu_temp(self) -> int:
        t = self._sensor_temps(("amdgpu", "nouveau", "radeon", "i915", "xe"))
        if t:
            raw = next((t[k] for k in ("edge", "junction") if k in t), next(iter(t.values())))
            return self._smooth("gpu_temp", raw)
        v = _nvidia("temperature.gpu")
        return self._smooth("gpu_temp", v) if v else 0

    @staticmethod
    def gpu() -> int:
        for p in sorted(glob.glob("/sys/class/drm/card*/device/gpu_busy_percent")):
            try:
                with open(p) as f:
                    return int(f.read())
            except (OSError, ValueError):
                continue
        return _nvidia("utilization.gpu")

    # ---- audio ---------------------------------------------------------------
    @staticmethod
    def mic_muted() -> int:
        try:
            out = subprocess.run(["pactl", "get-source-mute", "@DEFAULT_SOURCE@"],
                                 capture_output=True, text=True, timeout=2).stdout
        except (OSError, subprocess.TimeoutExpired):
            return 0
        return 1 if "yes" in out else 0

    def mic_live(self) -> int:
        return 1 - self.mic_muted()

    # ---- dispatch ----------------------------------------------------------
    def read(self, spec: dict) -> int:
        src = spec.get("source", "")
        try:
            if src == "command":
                return run_number(spec.get("command", ""))
            fn = getattr(self, src, None)
            return int(fn()) if fn else 0
        except (OSError, ValueError, KeyError, IndexError):
            return 0


def _nvidia(field: str) -> int:
    try:
        out = subprocess.run(["nvidia-smi", f"--query-gpu={field}", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=2).stdout
        return int(out.split()[0])
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return 0


def run_number(command: str) -> int:
    """Run a shell command and return the first number it prints (0 on failure)."""
    if not command:
        return 0
    try:
        out = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=5,
                             env=dict(os.environ)).stdout.split()
        return int(float(out[0])) if out else 0
    except (ValueError, subprocess.TimeoutExpired, OSError):
        return 0
