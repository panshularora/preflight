"""The demo page for the web: everything it asks for is a file, and it says it is a recording."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import make_site
from preflight import verdict
from preflight.app import IN_THE_BROWSER

STATIC = ROOT / "preflight" / "static"
RESULTS = {*verdict.FINDINGS, verdict.NOT_FULLY, verdict.NOTHING}


def read(path): return json.loads(path.read_text(encoding="utf8"))


def test_everything_the_page_asks_for_is_there(tmp_path):
    site = tmp_path / "site"
    make_site.make(site)
    html, style = (site / "index.html").read_text(encoding="utf8"), (site / "static/style.css").read_text(encoding="utf8")
    linked = [a for a in re.findall(r'(?:src|href)="([^"#]+)"', html) if not a.startswith("https://")]
    assert linked and all(not a.startswith("/") and (site / a).exists() for a in linked), linked          # it must also work below a folder
    assert all((site / "static" / a).exists() for a in re.findall(r'url\("?([^")]+)"?\)', style) if not a.startswith("data:"))
    for script in (site / "static/js").iterdir():
        text = script.read_text(encoding="utf8")
        assert not re.search(r"""['"`]/(api|static|lab)/""", text), script.name
        assert all((script.parent / name).exists() for name in re.findall(r'from "\./([\w.-]+)"', text)), script.name
    about = read(site / "api/about")
    assert about["recorded"] and not about["key"] and (site / "demo.mp4").stat().st_size > 1e6
    assert all((site / "lab" / name).read_bytes() == (ROOT / "preflight" / name).read_bytes() for name in IN_THE_BROWSER)


def test_the_recorded_check_is_a_whole_one(tmp_path):
    recorded = read(ROOT / "preflight" / "example.json")
    steps = [e["step"] for e in recorded["events"] if e["state"] == "done"]
    assert recorded["repo"] == "panshularora/preflight" and recorded["seconds"] > 0 and sorted(steps) == ["ask", "models", "read", "software", "write"]
    models = next(e["data"]["models"] for e in recorded["events"] if e["step"] == "models" and e["state"] == "done")
    assert models and all(m["verdict"] in RESULTS and m["tried"] for m in models)


def test_the_recorded_runs_use_the_names_of_today():
    """The runs of a whole model were recorded earlier. Their results have to carry the names the page knows."""
    for run in read(STATIC / "data/runs/index.json"):
        decided = [e["data"]["verdict"] for e in read(STATIC / f"data/runs/{run['id']}.json")["events"] if e["step"] == "decide"]
        assert run["verdict"] == decided[0] and set(decided) <= RESULTS and run["title"] and run["about"]


def test_every_part_of_the_menu_exists():
    html = (STATIC / "index.html").read_text(encoding="utf8")
    for name in re.findall(r'href="#(\w+)"', html): assert f'id="{name}"' in html, name
