"""Record one real check, for the page to play back.

    python tools/record_check.py panshularora/preflight

It asks Produck for real and writes every event, with its time, into preflight/example.json. It starts with an empty
memory, so nothing counts as tested before. It never posts.
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as memory:
    os.environ["PREFLIGHT_DB"] = str(Path(memory) / "empty.db")
    from preflight.check import check_and_remember

    events = []

    def heard(event):
        events.append(event)
        print(f"{event['t']:6.1f} s  {event['step']} {event['state']} {str(event['data'])[:150]}", flush=True)

    done = check_and_remember(sys.argv[1], heard)
    (ROOT / "preflight" / "example.json").write_text(json.dumps({"repo": sys.argv[1], "at": time.strftime("%Y-%m-%d"), "seconds": round(done["seconds"]), "events": events},
                                                                ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf8", newline="\n")
    print(f"\n{done['issue']['title'] if done['issue'] else 'Nothing to report'}\nCouldn't check: {done['gaps']}\n{done['seconds']} s")
