#!/usr/bin/env python3
"""Find out what each firmware widget type looks like on the KB7 screen.

How it works, one widget type at a time:
  1. The type is placed in one screen tile (the "test tile").
  2. The number 42 is sent to it.
  3. You look at the test tile and type what you see.
  4. If the tile reacted, you can also step it through 5 "states" (colours/pictures).

Answers are saved after every step; run it again to continue where you stopped.

    python3 tools/probe_widgets.py --out ~/swarm-re/widgets.json

WARNING: unknown type numbers can crash the screen. A run starting at 0x30 froze
the keyboard and scrambled its tiles; unplugging and `kb7ctl factory-reset`
recovered it. Prefer type numbers seen in Swarm II captures (kb7.screen.WIDGETS).
This tool refuses to run without --i-understand.

Back up first (kb7ctl backup). Afterwards `kb7ctl restore <backup>` or
`kb7ctl factory-reset` puts the screen back.
"""
import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from kb7 import KB7  # noqa: E402

KNOWN = {0x37: "GPU temperature", 0x3A: "CPU usage", 0x3B: "lock PC (top row icon)",
         0x3E: "screenshot (top row icon)", 0x41: "RAM usage", 0x45: "media controls (wide)",
         0x46: "countdown timer", 0x48: "volume (top row icon)"}

CELL_NAMES = {0: "top row, left icon", 1: "top row, middle icon", 2: "top row, right icon",
              3: "first key tile (row 2, left)", 4: "row 2, middle", 5: "row 2, right"}


def ask(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except EOFError:
        return "q"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cell", type=int, default=3, help="test tile (default 3: first key tile)")
    ap.add_argument("--start", type=lambda x: int(x, 0), default=0x30)
    ap.add_argument("--end", type=lambda x: int(x, 0), default=0x60)
    ap.add_argument("--value", type=int, default=42, help="number sent to the tile (default 42)")
    ap.add_argument("--out", default="widgets.json")
    ap.add_argument("--i-understand", action="store_true",
                    help="confirm you know unknown types can freeze the screen")
    a = ap.parse_args()
    if not a.i_understand:
        print(__doc__)
        print("Refusing to run without --i-understand.")
        return 2

    found = {}
    if os.path.exists(a.out):
        with open(a.out) as f:
            found = json.load(f)
    todo = [t for t in range(a.start, a.end + 1) if f"0x{t:02x}" not in found]

    where = CELL_NAMES.get(a.cell, f"cell {a.cell}")
    print(f"""
=== KB7 widget probe ===
Watch the TEST TILE: {where}.
For each type you'll be asked what the test tile shows. Examples of answers:
    blank            the tile is empty / nothing changed
    cpu 42%          it shows CPU usage with our number 42
    discord logo     it shows an icon or app picture
Just press Enter if the tile is blank. Type q to stop (progress is saved).
{len(todo)} types to check ({a.start:#04x} to {a.end:#04x}).
""")

    with KB7() as kb:
        for n, t in enumerate(todo, 1):
            key = f"0x{t:02x}"
            kb.place_widget(a.cell, t)
            time.sleep(0.3)
            kb.push_widget_values([(a.cell, a.value, 0)])
            hint = f"  (known: {KNOWN[t]})" if t in KNOWN else ""
            print(f"[{n}/{len(todo)}] type {key}{hint}")
            ans = ask("   What does the test tile show? > ")
            if ans.lower() == "q":
                break
            entry = {"shows": ans or "blank"}
            if ans:
                more = ask("   Try its 5 states (colours/pictures)? [y/N] > ").lower()
                if more == "y":
                    states = {}
                    for st in range(5):
                        kb.push_widget_values([(a.cell, a.value, st)])
                        states[str(st)] = ask(f"      state {st}: what changed? (Enter = same) > ") or "same"
                    entry["states"] = states
            found[key] = entry
            with open(a.out, "w") as f:
                json.dump(found, f, indent=1)
    print(f"\nSaved {len(found)} answers to {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
