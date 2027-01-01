"""Build the demo page for the web: the same page, but it plays recorded checks and has nothing to run.

    python tools/make_site.py site

GitHub does this after every push, see .github/workflows/test-and-publish.yml.
"""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from preflight.app import HERE, IN_THE_BROWSER


def make(site):
    """What the server would answer becomes a file with the same name."""
    site = Path(site)
    for folder in ("api", "lab"): (site / folder).mkdir(parents=True)
    shutil.copytree(HERE / "static", site / "static")
    shutil.move(site / "static" / "index.html", site / "index.html")
    shutil.copy(HERE / "example.json", site / "api" / "example")
    for name in IN_THE_BROWSER: shutil.copy(HERE / name, site / "lab")
    shutil.copy(ROOT / "docs" / "demo.mp4", site)
    (site / "api" / "about").write_text(json.dumps({"public": True, "key": False, "example": True, "recorded": True}), encoding="utf8")


if __name__ == "__main__": make(sys.argv[1])
