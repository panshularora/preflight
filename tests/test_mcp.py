"""The tool for coding agents: it speaks MCP, reports, and never posts."""
import json
import subprocess
import sys
from pathlib import Path

from preflight import mcp
from preflight.produck import Problem

DONE = {"files": ["a", "b"], "models": [1], "software": [1, 2], "gaps": [], "issue": None}


def call(target): return mcp.reply({"id": 1, "method": "tools/call", "params": {"name": "check_before_running", "arguments": {"target": target}}})["result"]


def test_it_speaks_the_protocol_over_a_pipe():
    lines = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}}, {"jsonrpc": "2.0", "method": "notifications/initialized"},
             {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, {"jsonrpc": "2.0", "id": 3, "method": "resources/list"}]
    done = subprocess.run([sys.executable, "-m", "preflight.mcp"], input="\n".join([*map(json.dumps, lines), "not json", ""]), capture_output=True, text=True, encoding="utf8",
                          timeout=30, cwd=Path(__file__).parent.parent)
    got = [json.loads(line) for line in done.stdout.splitlines()]
    assert [g["id"] for g in got] == [1, 2, 3, None] and not done.stderr
    assert got[0]["result"]["protocolVersion"] == "2025-03-26" and got[1]["result"]["tools"][0]["name"] == "check_before_running" and got[2]["error"]["code"] == -32601


def test_what_it_reports(monkeypatch):
    asked = []
    monkeypatch.setattr(mcp, "check_repo", lambda target: asked.append(target) or DONE)
    text = call("https://github.com/me/app.git")["content"][0]["text"]
    assert "2 setup files" in text and "Nothing found." in text and "What the model itself learned" in text
    call(" C:/code/app "); assert asked == ["me/app", "C:/code/app"]
    monkeypatch.setattr(mcp, "check_repo", lambda target: {**DONE, "gaps": ["OSV said 500."]})
    text = call("me/app")["content"][0]["text"]; assert "couldn't check everything" in text and "OSV said 500." in text and "Nothing found." not in text
    monkeypatch.setattr(mcp, "check_repo", lambda target: {**DONE, "issue": {"title": "Preflight: x", "body": "findings\n\nWritten by Preflight. The owner said yes."}})
    text = call("me/app")["content"][0]["text"]; assert text.endswith("findings") and "said yes" not in text and text.index(mcp.EVIDENCE) < text.index("findings")


def test_a_check_that_fails_never_looks_like_a_pass(monkeypatch):
    def fails(error):
        def work(target): raise error
        return work
    for error, words in ((Problem("GitHub can't find me/app."), "can't find"), (ValueError("secret"), "nothing was checked")):
        monkeypatch.setattr(mcp, "check_repo", fails(error))
        got = call("me/app"); assert got["isError"] and words in got["content"][0]["text"] and "secret" not in got["content"][0]["text"]


def test_it_has_no_way_to_post(): assert "answer" not in vars(mcp) and [mcp.TOOL["name"]] == ["check_before_running"] and mcp.TOOL["annotations"]["readOnlyHint"]
