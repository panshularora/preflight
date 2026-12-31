"""Build the demo page for the web: the same page, but it plays a recorded check and has nothing to run.

    python tools/make_site.py site

GitHub does this after every push, see .github/workflows/test-and-publish.yml.
"""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from preflight.app import HERE, SAMPLES, try_sample


def make(site):
    """What the server would answer becomes a file with the same name."""
    api = Path(site) / "api"
    (api / "sample").mkdir(parents=True)
    shutil.copytree(HERE / "static", api.parent / "static")
    shutil.move(api.parent / "static" / "index.html", api.parent / "index.html")
    shutil.copy(HERE / "example.json", api / "example")
    shutil.copy(ROOT / "docs" / "demo.mp4", api.parent)
    (api / "about").write_text(json.dumps({"public": True, "key": False, "example": True, "recorded": True}), encoding="utf8")
    for name in SAMPLES: (api / "sample" / name).write_text(json.dumps(try_sample(name)), encoding="utf8")


if __name__ == "__main__": make(sys.argv[1])
