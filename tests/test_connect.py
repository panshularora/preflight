"""The command that says whether everything is connected."""
import pytest

from preflight import connect
from preflight.produck import Answer, Problem, Route


class Line:
    """Produck, with some services ready and the others waiting for a login."""
    def __init__(self, ready, who=Answer(200, "a-friend")): self.ready, self.who, self.called = ready, who, []
    def find(self, needs): return {n: Route(n, need.service, "ready" if need.service in self.ready else "connect_required") for n, need in needs.items()}
    def call(self, route, calls, pick="", job="", writes=False):
        self.called.append((route.id, writes))
        return [self.who]


def run(monkeypatch, line):
    monkeypatch.setattr(connect, "Produck", lambda: line)
    connect.main()


def test_it_names_the_account_that_would_post(monkeypatch, capsys):
    line = Line(set(connect.FOR))
    run(monkeypatch, line)
    said = capsys.readouterr().out
    assert "connected as a-friend" in said and "only after you say yes" in said and "not connected" not in said
    assert line.called == [("me", False)], "it may only ask who it is"


def test_it_says_what_is_missing_and_what_to_do(monkeypatch, capsys):
    line = Line(set(connect.FOR) - {"github"})
    with pytest.raises(SystemExit) as end: run(monkeypatch, line)
    assert "Only GitHub is missing" in str(end.value) and connect.DASHBOARD in str(end.value) and not line.called
    assert "not connected" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="every service"): run(monkeypatch, Line({"osv"}))


def test_a_problem_is_one_plain_sentence(monkeypatch):
    with pytest.raises(SystemExit, match="Disconnect it there"): run(monkeypatch, Line(set(connect.FOR), Answer(401, None, error="Bad credentials")))


def test_a_missing_or_wrong_key_is_named_first(monkeypatch):
    monkeypatch.setenv("PRODUCK_API_KEY", "")
    with pytest.raises(SystemExit, match="There is no Produck key"): connect.main()

    def refuses(self, needs): raise Problem("Produck doesn't accept this key.")
    monkeypatch.setattr(connect.Produck, "find", refuses)
    with pytest.raises(SystemExit, match="doesn't accept"): connect.main()
