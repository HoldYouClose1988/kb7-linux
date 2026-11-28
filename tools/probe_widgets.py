#!/usr/bin/env python3
"""Interactive probe: discover which widget each firmware type number shows.

Puts widget type N into one screen cell (report 0x35), sends a test value, and asks
you what the screen shows. Answers are saved to a JSON file as you go, so you can
stop with Ctrl+C and continue later (already answered types are skipped).

    python3 tools/probe_widgets.py --cell 3 --start 0x30 --end 0x60 --out widgets.json

Back up first (kb7ctl backup). Afterwards `kb7ctl restore` or `kb7ctl factory-reset`
puts the screen back. Run from the repository folder, with the keyboard on Linux.
"""
import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from kb7 import KB7  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cell", type=int, default=3, help="cell to use (default 3, first key tile)")
    ap.add_argument("--start", type=lambda x: int(x, 0), default=0x30)
    ap.add_argument("--end", type=lambda x: int(x, 0), default=0x60)
    ap.add_argument("--value", type=int, default=42, help="test value to send")
    ap.add_argument("--out", default="widgets.json")
    a = ap.parse_args()

    found = {}
    if os.path.exists(a.out):
        with open(a.out) as f:
            found = json.load(f)

    print("For each type, look at the screen and type a short description.")
    print("Just Enter = nothing / blank tile.  End with ' s' (e.g. 'obs stream s') to also")
    print("try states 0-4.  'q' = quit.\n")
    with KB7() as kb:
        for t in range(a.start, a.end + 1):
            key = f"0x{t:02x}"
            if key in found:
                continue
            kb.place_widget(a.cell, t)
            time.sleep(0.3)
            kb.push_widget_values([(a.cell, a.value, 0)])
            ans = input(f"type {key}: ").strip()
            if ans == "q":
                break
            entry = {"shows": ans or "(nothing)"}
            if ans == "s" or ans.endswith(" s"):
                entry["shows"] = ans[:-1].strip() or "(see states)"
                states = {}
                for st in range(5):
                    kb.push_widget_values([(a.cell, a.value, st)])
                    states[st] = input(f"   state {st}: ").strip() or "(same)"
                entry["states"] = states
            found[key] = entry
            with open(a.out, "w") as f:
                json.dump(found, f, indent=1)
    print(f"saved {len(found)} answers to {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
