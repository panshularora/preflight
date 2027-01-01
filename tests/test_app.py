"""The page's API: who may press what, and what can be watched."""
import json
import threading

import pytest
from fastapi.testclient import TestClient

from preflight import app as page
from preflight import check
from preflight.produck import Problem

HERE = {"sec-fetch-site": "same-origin"}


@pytest.fixture
def web(monkeypatch):
    monkeypatch.setattr(page, "RUNS", {})
    return TestClient(page.app, base_url="http://localhost", headers=HERE)


def story(web, run_id):
    """Everything a page gets to see of one check."""
    parts = [p.split("data: ", 1) for p in web.get(f"/api/check/{run_id}").text.strip().split("\n\n") if "data: " in p]
    return [json.loads(data) for head, data in parts if not head], next(json.loads(data) for head, data in parts if head)


def test_a_check_can_be_watched_and_a_problem_is_explained(web, monkeypatch):
    def work(repo, on_event, off, public_only):
        on_event({"step": "read", "state": "start", "data": {"repo": repo, "off": sorted(off)}})
        if repo == "me/broken": raise Problem("GitHub can't find me/broken.")
        if repo == "me/crash": raise ValueError("secret details")
    monkeypatch.setattr(page, "check_and_remember", work)
    for typed in ("me/app", " https://github.com/me/app.git ", "github.com/me/app/"):
        started = web.post("/api/check", json={"repo": typed, "off": ["osv", "nonsense"]}).json()
        assert started["repo"] == "me/app"
    events, end = story(web, started["id"])
    assert events[0]["data"] == {"repo": "me/app", "off": ["osv"]} and end == {"error": None}
    assert story(web, web.post("/api/check", json={"repo": "me/broken"}).json()["id"])[1] == {"error": "GitHub can't find me/broken."}
    assert "secret" not in story(web, web.post("/api/check", json={"repo": "me/crash"}).json()["id"])[1]["error"]
    for bad in ("", "me", "https://evil.example/me/app", "me/app/../../x"): assert web.post("/api/check", json={"repo": bad}).status_code == 400
    assert web.get("/api/check/nope").status_code == 404


def test_a_service_can_be_switched_off_while_a_check_runs(web, monkeypatch):
    go, seen = threading.Event(), []

    def work(repo, on_event, off, public_only):
        go.wait(5)
        seen.append(sorted(off))
    monkeypatch.setattr(page, "check_and_remember", work)
    run = web.post("/api/check", json={"repo": "me/app"}).json()["id"]
    assert web.post(f"/api/check/{run}/github/off").json() == {"off": ["github"]}
    web.post(f"/api/check/{run}/osv/off"); web.post(f"/api/check/{run}/osv/on")
    assert web.post(f"/api/check/{run}/slack/off").status_code == 404
    second = web.post("/api/check", json={"repo": "me/app"}); third = web.post("/api/check", json={"repo": "me/app"})
    assert second.status_code == 200 and third.status_code == 409
    go.set(); story(web, run)
    assert ["github"] in seen


def test_another_site_cannot_press_the_buttons(web):
    for path in ("/api/check", "/api/answer/x/yes", "/api/ideas", "/api/check/x/osv/off"):
        assert web.post(path, json={"repo": "me/app"}, headers={"sec-fetch-site": "cross-site"}).status_code == 403
    assert TestClient(page.app, base_url="http://evil.example").get("/api/about").status_code == 400


def test_a_public_copy_never_posts_and_has_limits(web, monkeypatch):
    monkeypatch.setattr(page, "PUBLIC", True)
    monkeypatch.setattr(page, "check_and_remember", lambda *a, **k: None)
    monkeypatch.setattr(page.store, "PER_VISITOR", 1)
    assert web.post("/api/answer/x/yes").status_code == 403
    assert [web.post("/api/check", json={"repo": "me/app"}).status_code for _ in range(2)] == [200, 429]


def test_a_public_copy_refuses_private_repos(monkeypatch):
    class Private:
        gaps, can_post = [], True
        def __init__(self, line): pass
        def setup_files(self, repo): return {"commit": "c", "public": False, "files": {}}
    monkeypatch.setattr(check, "Sources", Private)
    with pytest.raises(Problem, match="only checks public repos"): check.check_repo("me/app", public_only=True)


def test_an_answer_goes_to_the_check(web, monkeypatch):
    def answer(check_id, yes):
        if check_id == "old": raise Problem("There is no draft like that waiting.")
        return "https://github.com/me/app/issues/1" if yes else None
    monkeypatch.setattr(page, "answer", answer)
    assert web.post("/api/answer/a/yes").json()["url"].endswith("/1") and web.post("/api/answer/a/no").json() == {"url": None}
    assert web.post("/api/answer/old/yes").json()["detail"] == "There is no draft like that waiting." and web.post("/api/answer/a/maybe").status_code == 404


QUIET = {"script": "{% if x %}", "stuck": [{"line": 1, "condition": "x", "missing": "never true"}], "before": []}


def test_a_stuck_agent_on_the_page_gets_ideas_and_nothing_else(web, monkeypatch):
    chat, asked = {"why": "w", "messages": [{"role": "user", "content": "Quiet users always choose knowledge"}], "tools": False, "length": None, "date": None}, []

    class Helper:
        def __init__(self, line, needs): assert list(needs) == ["ideas"], "it may look for an AI, and for nobody else"
        def ideas(self, *told): asked.append(told); return [chat]

    monkeypatch.setattr(page, "Sources", Helper)
    assert web.post("/api/ideas", json=QUIET).json() == {"chats": [chat], "calls": []} and asked == [("your script", QUIET["script"], QUIET["stuck"], [])]
    web.post("/api/ideas", json={**QUIET, "before": [chat, "no chat", {"messages": 5}]})
    assert asked[1][3] == [chat]
    for wrong in ({}, {**QUIET, "stuck": []}, {**QUIET, "stuck": ["x"]}, {**QUIET, "script": 5}, {**QUIET, "script": "x" * 60_001}, {**QUIET, "before": None}):
        assert web.post("/api/ideas", json=wrong).status_code == 400, str(wrong)[:80]
    assert len(asked) == 2

    def gone(self, *_): raise Problem("Produck isn't answering right now (504).")
    monkeypatch.setattr(Helper, "ideas", gone)
    refused = web.post("/api/ideas", json=QUIET)
    assert refused.status_code == 409 and "504" in refused.json()["detail"]
    monkeypatch.setattr(page, "PUBLIC", True)
    assert web.post("/api/ideas", json=QUIET).status_code == 403


def test_the_page_can_run_our_own_tests_and_gets_no_other_file(web):
    """"Try to beat it" runs the same two files in the browser as a check runs here."""
    for name in page.IN_THE_BROWSER: assert web.get(f"/lab/{name}").content == (page.HERE / name).read_bytes()
    for name in ("produck.py", "app.py", "..%2Fpyproject.toml", "nope"): assert web.get(f"/lab/{name}").status_code == 404


def test_the_page_allows_nothing_from_elsewhere(web):
    policy = web.get("/api/about").headers["content-security-policy"]
    assert "default-src 'none'" in policy and "'unsafe-" not in policy and "http" not in policy and "key" in web.get("/api/about").json()
    assert "a-key-for-tests" not in web.get("/api/about").text


def test_a_folder_on_this_computer_can_be_checked_but_not_posted_to(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir(); (tmp_path / "deep").mkdir()
    for path in ("docker-compose.yml", "deep/run.sh", ".git/hook.sh", "notes.md"): (tmp_path / path).write_text("vllm/vllm-openai:v0.5.0")

    class Line:
        off = set()
        def __init__(self, *_): self.log = []
        def find(self, needs): return {}
    monkeypatch.setattr(check, "Produck", Line)
    done = check.check_repo(str(tmp_path))
    assert done["files"] == ["docker-compose.yml", "deep/run.sh"] and not done["can_post"] and done["software"][0]["version"] == "0.5.0" and done["gaps"]
