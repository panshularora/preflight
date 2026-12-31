"""The line to Produck, against a stand-in that stumbles on command. Nothing here uses the network or a credit."""
import json
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from preflight import produck
from preflight.produck import EXECUTE, SEARCH, Answer, Need, NoAnswer, Problem, Produck, Route

OPEN = Route("osv:post:/v1/query", "osv", "public")
NEEDS = {"post": Need("create an issue", "github", "POST", "/issues"), "gone": Need("fly to the moon", "github", "GET", "/moon")}


def said(result, error=None): return 200, {"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": json.dumps({"result": result, "error": error, "logs": []})}]}}
def good(*values): return said([{"status": 200, "cut": False, "value": v} for v in values])


@pytest.fixture
def stand_in(monkeypatch):
    """Answers with what is in `replies`, one after the other, and keeps what it was asked."""
    class Door(BaseHTTPRequestHandler):
        replies, asked = [], []
        def log_message(self, *_): pass
        def do_POST(self):
            self.asked.append((dict(self.headers), json.loads(self.rfile.read(int(self.headers["Content-Length"])))["params"]))
            status, body = self.replies.pop(0)
            data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
            self.send_response(status); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
    Door.replies, Door.asked = [], []
    server = ThreadingHTTPServer(("127.0.0.1", 0), Door)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(produck, "ADDRESS", f"http://127.0.0.1:{server.server_port}/mcp")
    yield Door
    server.shutdown()


def test_only_an_exact_route_counts(stand_in):
    """The second best match for "create an issue" really is "create a milestone"."""
    stand_in.replies += [said([[{"id": "wrong", "method": "POST", "path": "/milestones", "login": "ready"}, {"id": "right", "method": "POST", "path": "/issues", "login": "connect_required"}],
                               [{"id": "wrong", "method": "GET", "path": "/sun", "login": "ready"}]])]
    line = Produck()
    assert line.find(NEEDS) == {"post": Route("right", "github", "connect_required")}
    assert not line.log[0]["ok"] and "gone" in line.log[0]["why"]


def test_it_tries_again_when_produck_stumbles(stand_in):
    stand_in.replies += [(503, "no healthy upstream"), (504, ""), (200, "not json"), good(7)]
    line = Produck()
    assert line.call(OPEN, [{}]) == [Answer(200, 7)] and line.log[0]["tries"] == 4 and line.log[0]["ok"]


def test_it_gives_up_in_the_end_and_says_so(stand_in):
    stand_in.replies += [(503, "")] * 4
    line = Produck()
    with pytest.raises(NoAnswer, match="isn't answering right now"): line.call(OPEN, [{}])
    assert line.log[0]["tries"] == 4 and not line.log[0]["ok"] and not stand_in.replies


def test_only_the_call_that_stumbled_goes_again(stand_in):
    stand_in.replies += [said([{"status": 200, "value": "a"}, {"status": 503, "error": "busy"}, {"status": 404, "error": "gone"}]), good("b")]
    got = Produck().call(OPEN, [{"body": {"n": n}} for n in range(3)])
    assert [(a.status, a.value) for a in got] == [(200, "a"), (200, "b"), (404, None)]
    second = stand_in.asked[1][1]["arguments"]["code"]
    assert '{"n": 1}' in second and '{"n": 0}' not in second and '{"n": 2}' not in second


@pytest.mark.parametrize("reply", [(504, ""), said([{"status": 503, "error": "busy"}])])
def test_something_that_writes_is_sent_once(stand_in, reply):
    """A lost answer doesn't mean nothing happened. Sending it again could post an issue twice."""
    stand_in.replies += [reply, good("twice!")]
    try: assert not Produck().call(OPEN, [{}], writes=True)[0].ok
    except NoAnswer: pass
    assert len(stand_in.asked) == 1


def test_more_than_ten_calls_go_in_several_scripts(stand_in):
    stand_in.replies += [good(*range(10)), good(10, 11)]
    assert [a.value for a in Produck().call(OPEN, [{}] * 12)] == list(range(12))


def test_a_service_that_is_not_connected_or_switched_off_is_never_called(stand_in):
    with pytest.raises(Problem, match="GitHub isn't connected"): Produck().call(Route("x", "github", "connect_required"), [{}])
    line = Produck(off=["osv"])
    with pytest.raises(Problem, match="OSV is switched off"): line.call(OPEN, [{}])
    assert not stand_in.asked and line.log[0]["why"] == "Switched off for this check."


@pytest.mark.parametrize("reply, words", [((401, '{"error":"unauthorized"}'), "doesn't accept this key"), ((401, "access denied, not authenticated"), "isn't connected"),
                                          ((402, ""), "credits are used up"), ((400, ""), "said 400"), (said(None, "SyntaxError"), "couldn't run the script")])
def test_it_explains_what_is_wrong(stand_in, reply, words):
    stand_in.replies += [reply]
    with pytest.raises(Problem, match=words) as e: Produck().call(OPEN, [{}])
    assert not isinstance(e.value, NoAnswer) and "a-key-for-tests" not in str(e.value)


def test_an_event_stream_is_understood(stand_in):
    stand_in.replies += [(200, "event: message\ndata: " + json.dumps(good("x")[1]) + "\n\n")]
    assert Produck().call(OPEN, [{}])[0].value == "x"


def test_the_key_travels_in_the_header_only(stand_in, monkeypatch):
    stand_in.replies += [good(1)]
    line = Produck(); line.call(OPEN, [{}])
    headers, params = stand_in.asked[0]
    assert headers["Authorization"] == "Bearer a-key-for-tests" and "a-key" not in json.dumps(params) + json.dumps(line.log)
    monkeypatch.delenv("PRODUCK_API_KEY")
    with pytest.raises(Problem, match="There is no Produck key"): Produck().call(OPEN, [{}])


# ---------------------------------------------------------------- the scripts themselves

node = pytest.mark.skipif(not shutil.which("node"), reason="needs node")


def run(code, door):
    """Run one of our scripts the way Produck does, with a stand-in for its `produck` object."""
    done = subprocess.run(["node", "-e", f"const produck = {door};\n({code})().then(r => console.log(JSON.stringify(r)))"], capture_output=True, text=True, encoding="utf8", timeout=30)
    assert not done.stderr, done.stderr
    return json.loads(done.stdout)


@node
def test_the_search_script():
    door = "{ search: async (words, o) => ({ candidates: [{ routeId: words + '/' + o.provider, method: 'GET', path: '/x', auth_status: 'public', other: 1 }] }) }"
    assert run(SEARCH % json.dumps([{"words": "a", "service": "osv"}]), door) == [[{"id": "a/osv", "method": "GET", "path": "/x", "login": "public"}]]


@node
def test_the_execute_script_keeps_one_bad_call_from_spoiling_the_rest():
    door = """{ call: async c => { if (c.route_id !== 'r') throw 'wrong route';
      return { ok: { status: 200, body: { a: 5 } }, cut: { status: 200, body: { a: 6 }, body_truncated: true }, gone: { status: 404, body: { message: 'Not Found' } },
               odd: { status: 200, body: null }, params: { error: 'preflight_failed', errors: ['no version'] } }[c.body] || (() => { throw new Error('lost') })(); } }"""
    calls = [{"body": b} for b in ("ok", "cut", "gone", "odd", "params", "lost")]
    got = [Answer(**a) for a in run(EXECUTE % ("b => b.a", '"r"', json.dumps(calls)), door)]
    assert got[:3] == [Answer(200, 5), Answer(200, 6, cut=True), Answer(404, error="Not Found")]
    assert [a.status for a in got[3:]] == [422, 400, 0] and "no version" in got[4].error and "lost" in got[5].error
