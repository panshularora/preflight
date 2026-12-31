"""The demo page for the web: everything it asks for is a file, and it says it is a recording."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import make_site


def test_everything_the_page_asks_for_is_there(tmp_path):
    make_site.make(tmp_path / "site")
    site, script = tmp_path / "site", (ROOT / "preflight/static/app.js").read_text(encoding="utf8")
    linked = re.findall(r'(?:src|href)="([^"#]+)"', (site / "index.html").read_text(encoding="utf8"))
    assert linked and all(not a.startswith("/") and (site / a).exists() for a in linked)                 # it must also work below a folder
    assert not re.search(r"""['"`]/(api|static)/""", script)
    about = json.loads((site / "api/about").read_text(encoding="utf8"))
    assert about["recorded"] and not about["key"] and (site / "demo.mp4").stat().st_size > 1e6
    assert json.loads((site / "api/example").read_text(encoding="utf8"))["events"]
    verdicts = {f.name: json.loads(f.read_text(encoding="utf8"))["verdict"] for f in (site / "api/sample").iterdir()}
    assert verdicts == {"word": "Tampered", "date": "Tampered", "code": "Dangerous", "bytes": "Tampered"}
    assert set(verdicts) == set(re.findall(r'data-sample="(\w+)"', (site / "index.html").read_text(encoding="utf8")))
