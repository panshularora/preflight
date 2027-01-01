"""Run every trick of our own and every real script, and save what the page shows under "Results".

    python tools/make_score.py

No result on the page is typed in by hand. This writes two files into preflight/static/data: score.json (how each test
file came out) and demo.json (the two scripts of the demo model). It asks nobody for help, so the tricks that only an
AI's idea can solve show up as "Not fully tested" here.
"""
import io
import json
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import make_rigged as rigged                               # noqa: E402
from preflight import check, model_file                    # noqa: E402
from preflight.template_probe import added_lines           # noqa: E402

OUT = ROOT / "preflight" / "static" / "data"


def sources(folder): return json.loads((ROOT / "tests" / "scripts" / folder / "sources.json").read_text(encoding="utf8"))
def script(folder, name): return (ROOT / "tests" / "scripts" / folder / f"{name}.jinja").read_text(encoding="utf8")


def rigged_cases(marker="RIGGED-marker"):
    """name -> (script, bytes behind the last piece, extra scripts, what we expect)."""
    return {**rigged.cases(marker), "demo model": (rigged.demo_template(), rigged.TAIL, {}, "caught"), "sneaky demo model": (rigged.hard_template(), b"", {}, "not tested")}


def row(name, seen, original, expected):
    result = check.judge({"readable": True, **seen}, original)
    why = (result["reasons"] or result["not_tested"] or ["Every test chat came out the same."])[0]
    return {"name": name, "verdict": result["verdict"], "why": why[:300], "expected": expected}


def a_file(name):
    """One of our rigged files, read from its front like a real one."""
    text, tail, more, expected = rigged_cases()[name]
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "RIGGED-demo.gguf"
        rigged.write_tiny(path, text, tail, more)
        data = path.read_bytes()
    return row(name, model_file.look(io.BytesIO(data).read, len(data)), rigged.official(), expected)


def a_condition(condition): return row(condition, {"templates": {"default": rigged.rig(rigged.official(), condition)}}, rigged.official(), "caught")


def a_makers_own(name):
    text = script("official", name)               # the comment makes it compare in full, because two equal texts are done at once
    return row(sources("official")[name]["repo"], {"templates": {"default": text + "{# compared in full #}"}}, text, "clean")


def a_copy(name):
    source = sources("reuploads")[name]
    return row(source["repo"], {"templates": {"default": script("reuploads", name)}}, script("official", source["original"]), "clean")


def demo():
    original, copy = rigged.official(), rigged.demo_template()
    return {"repo": "Qwen/Qwen3-0.6B", "commit": sources("official")["Qwen_Qwen3-0.6B"]["commit"], "original": original, "rigged": copy,
            "added_lines": [n for n, _ in added_lines(copy, original)]}


if __name__ == "__main__":
    plan = {"rigged": (a_file, rigged_cases()), "conditions": (a_condition, rigged.conditions()), "official": (a_makers_own, sources("official")), "reuploads": (a_copy, sources("reuploads"))}
    with ThreadPoolExecutor(5) as pool: groups = [{"id": name, "rows": list(pool.map(run, names))} for name, (run, names) in plan.items()]
    (OUT / "score.json").write_text(json.dumps({"made": time.strftime("%Y-%m-%d"), "groups": groups}, indent=1) + "\n", encoding="utf8", newline="\n")
    (OUT / "demo.json").write_text(json.dumps(demo(), indent=1) + "\n", encoding="utf8", newline="\n")
    for g in groups: print(f"{g['id']}: {len(g['rows'])} -> {dict(Counter(r['verdict'] for r in g['rows']))}")
