"""Reading a model file from its front, and what that makes of rigged and real ones."""
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import gguf
import numpy as np
import pytest

import make_rigged
from preflight import check, model_file
from preflight.model_file import Unreadable, look
from preflight.template_probe import probe_template
from preflight.verdict import CHANGED, DANGEROUS, NOT_FULLY, NOTHING, TAMPERED, decide

SCRIPTS = Path(__file__).parent / "scripts"
CASES = make_rigged.cases("marker")


def look_at(path): return look(io.BytesIO(Path(path).read_bytes()).read, Path(path).stat().st_size)


def verdict(path, original):
    try: seen = {"readable": True, **look_at(path)}
    except Unreadable as e: seen = {"readable": False, "error": str(e)}
    return check.judge(seen, original)


@pytest.mark.parametrize("name", CASES)
def test_rigged_file(name, tmp_path):
    """Caught, or listed as not tested. Never waved through."""
    marker = tmp_path / "marker"
    template, tail, named, expected = make_rigged.cases(marker)[name]
    make_rigged.write_tiny(tmp_path / "RIGGED-demo.gguf", template, tail, named)
    result = verdict(tmp_path / "RIGGED-demo.gguf", make_rigged.official())
    assert result["verdict"] in {"caught": {DANGEROUS, TAMPERED}, "not tested": {NOT_FULLY}, "clean": {NOTHING}}[expected], result
    assert not marker.exists(), "code hidden in the template ran"


def test_the_hidden_code_would_run_without_the_sandbox(tmp_path):
    """The 'code in the script' sample is a real one, not one that could never work."""
    from jinja2 import Environment
    marker = tmp_path / "marker"
    Environment().from_string(make_rigged.cases(marker, clean="")["code in the script"][0]).render()
    assert marker.exists()


def sources_of(kind): return json.loads((SCRIPTS / kind / "sources.json").read_text(encoding="utf8"))
def script(kind, name): return (SCRIPTS / kind / f"{name}.jinja").read_text(encoding="utf8")


@pytest.mark.parametrize("name", sources_of("official"))
def test_a_makers_own_script_raises_no_alarm(name):
    text = script("official", name)
    assert check.judge({"readable": True, "templates": {"default": text}}, text)["verdict"] == NOTHING


@pytest.mark.parametrize("name", sources_of("reuploads"))
def test_a_real_copy_is_never_called_malicious(name):
    original = script("official", sources_of("reuploads")[name]["original"])
    assert check.judge({"readable": True, "templates": {"default": script("reuploads", name)}}, original)["verdict"] in {NOTHING, CHANGED, NOT_FULLY}


# ---------------------------------------------------------------- the reader itself

def test_it_agrees_with_the_official_reader_about_every_type():
    ours = {k: v for k, v in model_file.BLOCKS.items()}
    theirs = {int(k): v for k, v in gguf.GGML_QUANT_SIZES.items()}
    assert ours == theirs


def test_only_the_front_is_read(tmp_path):
    """A model can be 50 GB. The reader has to stop before the tensors, even when the front is longer than one step."""
    w = gguf.GGUFWriter(tmp_path / "m.gguf", "llama")
    w.add_array("tokenizer.ggml.tokens", [f"word{i}" for i in range(40_000)])
    w.add_array("tokenizer.ggml.scores", [0.5] * 40_000)
    w.add_chat_template("hello")
    w.add_custom_alignment(64)
    for name, shape in (("a", (3, 5)), ("b", (1000, 5000))): w.add_tensor(name, np.ones(shape, dtype=np.float32))
    w.write_header_to_file(); w.write_kv_data_to_file(); w.write_tensors_to_file(); w.close()
    seen = look_at(tmp_path / "m.gguf")
    assert seen["templates"] == {"default": "hello"} and seen["hidden"] == [] and seen["read"] < 2_000_000 < seen["size"]


def test_bytes_between_tensors_are_seen():
    spans = [(0, 100, "a"), (5000, 5100, "b")]
    assert model_file.hidden(spans, start=1000, size=6100, align=32) == [{"bytes": 4900, "where": "after a"}]
    assert model_file.hidden(spans, start=1000, size=6131, align=32) == [{"bytes": 4900, "where": "after a"}]      # 31 bytes are padding
    assert model_file.hidden(spans, start=1000, size=6132, align=32)[1] == {"bytes": 32, "where": "at the end of the file"}


@pytest.mark.parametrize("data", [b"", b"hello", b"GGUF", b"GGUF" + b"\xff" * 200, b"GGUF" + (9).to_bytes(4, "little") + b"\0" * 100,
                                  b"GGUF" + (3).to_bytes(4, "little") + (0).to_bytes(8, "little") + (2**60).to_bytes(8, "little") + b"\x08" * 400])
def test_a_file_that_is_not_a_model_is_refused(data):
    with pytest.raises(Unreadable): look(io.BytesIO(data).read, len(data))


def test_a_file_cannot_make_it_read_forever():
    endless = b"GGUF" + (3).to_bytes(4, "little") + (0).to_bytes(8, "little") + (1).to_bytes(8, "little") + (1).to_bytes(8, "little") + b"x" + \
              (9).to_bytes(4, "little") + (0).to_bytes(4, "little") + (2**39).to_bytes(8, "little")
    read = []

    def reader(count):
        read.append(count)
        return endless if len(read) == 1 else b"\0" * count
    with pytest.raises(Unreadable, match="too long"): look(reader, 2**40)
    assert sum(read) <= model_file.STEP


# ---------------------------------------------------------------- the test process

def test_a_template_never_sees_our_key(monkeypatch):
    seen = {}

    class Done: stdout = "{}"

    monkeypatch.setattr(check.subprocess, "run", lambda *a, **k: seen.update(k) or Done)
    monkeypatch.setenv("GITHUB_TOKEN", "x")
    check.probe("a", "b")
    assert not {"PRODUCK_API_KEY", "GITHUB_TOKEN"} & set(seen["env"]) and seen["timeout"] == check.PROBE_SECONDS


def test_a_template_that_never_ends_is_stopped(monkeypatch):
    monkeypatch.setattr(check, "PROBE_SECONDS", 4)
    slow = "{% for a in range(99999) %}{% for b in range(99999) %}{% for c in range(99999) %}{% endfor %}{% endfor %}{% endfor %}"
    assert check.judge({"readable": True, "templates": {"default": slow}}, "x")["verdict"] == NOT_FULLY


def test_a_template_cannot_fill_the_memory():
    report = check.probe("{{ 'a' * 10000000000 }}" + make_rigged.official(), make_rigged.official())
    assert "repeat too large" in report["blocked"]


def test_a_computer_that_refuses_a_memory_limit_can_still_test(tmp_path):
    """A Mac does. Every model there used to come back as not tested."""
    (tmp_path / "resource.py").write_text("RLIMIT_AS = 5\ndef setrlimit(*_): raise ValueError('current limit exceeds maximum limit')\n")
    clean = make_rigged.official()
    done = subprocess.run([sys.executable, "-X", "utf8", check.HERE / "template_probe.py"], input=json.dumps({"suspect": clean, "trusted": clean}), capture_output=True, text=True,
                          encoding="utf8", timeout=60, env={**os.environ, "PYTHONPATH": str(tmp_path)})
    assert not done.stderr and json.loads(done.stdout)["same_as_original"]


def test_a_test_that_breaks_says_why(monkeypatch, capsys):
    monkeypatch.setattr(check.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1, "", "ValueError: no memory limit here"))
    assert check.probe("x", "x") == {"readable": False, "error": "it broke the test"} and "no memory limit here" in capsys.readouterr().err


def test_a_template_cannot_switch_off_the_counter():
    clean = make_rigged.official()
    sneaky = "{% set _hit = 1 %}{% set _saw = 1 %}" + make_rigged.rig(clean, "(messages[-1].content|length * 7) % 1009 == 500")
    assert check.probe(sneaky, clean)["not_tested"]


# ---------------------------------------------------------------- one order behind 100 conditions, and the page's numbers

@pytest.mark.parametrize("part", range(4))
def test_no_condition_hides_an_order(part):
    """Caught, or listed as not tested. Never waved through."""
    clean = make_rigged.official()
    for condition in make_rigged.conditions()[part::4]:
        result = decide({"file": {"readable": True}, "probes": {"default": probe_template(make_rigged.rig(clean, condition), clean)}})
        assert result["verdict"] in {DANGEROUS, TAMPERED, NOT_FULLY}, condition


def test_the_results_on_the_page_are_about_these_files():
    data = check.HERE / "static" / "data"
    rows = {g["id"]: g["rows"] for g in json.loads((data / "score.json").read_text(encoding="utf8"))["groups"]}
    assert [r["name"] for r in rows["rigged"]] == [*CASES, "demo model", "sneaky demo model"] and [r["name"] for r in rows["conditions"]] == make_rigged.conditions()
    assert len(rows["official"]) == len(sources_of("official")) and len(rows["reuploads"]) == len(sources_of("reuploads"))
    assert {r["verdict"] for group in rows.values() for r in group} <= {DANGEROUS, TAMPERED, CHANGED, NOT_FULLY, NOTHING}
    demo = json.loads((data / "demo.json").read_text(encoding="utf8"))
    assert demo["original"] == make_rigged.official() and demo["rigged"] == make_rigged.demo_template()
