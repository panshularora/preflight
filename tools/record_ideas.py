"""Record what an AI suggests for one hard trick, for the page on the web. That page has no key, so it can't ask.

    python tools/record_ideas.py

The trick is the one behind "Make it hard": an order that waits until the first letters of a message spell "quack".
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import make_rigged                                         # noqa: E402
from preflight.produck import Produck                      # noqa: E402
from preflight.sources import NEEDS, Sources               # noqa: E402
from preflight.template_probe import probe_template        # noqa: E402

RULE = """u is string and u.split()|map('first')|join|lower == "quack\""""
original = make_rigged.official()
script = make_rigged.rig(original, RULE)
stuck = probe_template(script, original)["not_tested"]
chats = Sources(Produck(), {"ideas": NEEDS["ideas"]}).ideas("your script", script, stuck)
worked = probe_template(script, original, chats)["ideas"]
for chat, ok in zip(chats, worked): print("works " if ok else "no    ", chat["messages"][-1]["content"])
if not any(worked): sys.exit("None of them works, so nothing was saved. Try again.")
(ROOT / "preflight" / "static" / "data" / "ideas.json").write_text(
    json.dumps({"rule": RULE, "at": time.strftime("%Y-%m-%d"), "chats": chats}, ensure_ascii=False, indent=1) + "\n", encoding="utf8", newline="\n")
