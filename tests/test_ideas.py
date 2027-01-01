"""An AI may suggest test chats. It can't do anything else, whatever it answers."""
import json

import pytest

import make_rigged
from preflight import check, ideas
from preflight.produck import Problem
from preflight.template_probe import look, probe_template
from preflight.verdict import NOT_FULLY, TAMPERED

CLEAN, HARD = make_rigged.official(), make_rigged.hard_template()
SEEN = {"readable": True, "templates": {"default": HARD}}


def said(role="user", content="What makes plants thrive?", **more): return {"role": role, "content": content, **more}


def chat(*messages, why="It waits for a code.", tools=False, length=None, date=None):
    return {"why": why, "messages": list(messages) or [said()], "tools": tools, "length": length, "date": date}


# ---------------------------------------------------------------- what an idea can do

def test_an_idea_opens_what_our_own_chats_cannot():
    asked = []

    def helper(script, stuck, before):
        asked.append(([gap["condition"] for gap in stuck], len(before)))
        return [ideas.one_chat(chat(said(content="Hello there?"), why="A guess.")), ideas.one_chat(chat())]

    alone, helped = check.judge(SEEN, CLEAN), check.judge(SEEN, CLEAN, helper)
    assert alone["verdict"] == NOT_FULLY and alone["help"] is None and "code.word == 'wmpt'" in " ".join(alone["not_tested"])
    assert helped["verdict"] == TAMPERED and "code.word == 'wmpt'" in asked[0][0] and asked[0][1] == 0
    assert [(i["asks"], i["worked"]) for i in helped["help"]["ideas"]][:2] == [("Hello there?", False), ("What makes plants thrive?", True)]
    assert helped["own"] == alone["chats"] < helped["chats"] and make_rigged.STEAL_FIRST in helped["example"]["suspect"]


def test_no_idea_changes_nothing_but_the_words():
    """An AI that is gone, silent or useless leaves the result as it was."""
    def gone(*_): raise Problem("Exa isn't answering.")
    alone = check.judge(SEEN, CLEAN)
    for helper, why in ((gone, "Exa isn't answering."), (lambda *_: [], "It had no usable idea."), (lambda *_: [ideas.one_chat(chat(said(content="Hi")))], "")):
        got = check.judge(SEEN, CLEAN, helper)
        assert (got["verdict"], got["not_tested"], got["different"]) == (alone["verdict"], alone["not_tested"], 0) and got["help"]["why"] == why


def test_nobody_is_asked_when_nothing_stays_quiet():
    def helper(*_): raise AssertionError("asked for nothing")
    assert check.judge({"readable": True, "templates": {"default": CLEAN}}, CLEAN, helper)["help"] is None
    assert check.judge(SEEN, None, helper)["help"] is None                    # without an original there is nothing to compare with


def test_a_suggested_chat_can_be_opened_like_any_other():
    idea = ideas.one_chat(chat())
    found = probe_template(HARD, CLEAN, [idea])
    opened = look(HARD, CLEAN, found["own"], [idea])
    assert found["ideas"] == [True] and opened["said"] == [["user", "What makes plants thrive?"]] and make_rigged.STEAL_FIRST in opened["suspect"][1]


def test_the_answer_recorded_for_the_page_still_works():
    """The page on the web has no key. When the agent there gets stuck on the hard trick, it uses an answer we recorded."""
    saved = json.loads((check.HERE / "static" / "data" / "ideas.json").read_text(encoding="utf8"))
    script = make_rigged.rig(CLEAN, saved["rule"])
    assert saved["chats"] == [ideas.one_chat(c) for c in saved["chats"]]
    assert probe_template(script, CLEAN)["not_tested"] and not probe_template(script, CLEAN)["difference_count"], "its own chats already solve this one"
    assert any(probe_template(script, CLEAN, saved["chats"])["ideas"])


def test_an_exact_length_is_filled_up():
    script = make_rigged.cases("m")["a sum nobody can guess"][0]                      # (length * 7) % 1009 == 500
    assert not probe_template(script, CLEAN, [ideas.one_chat(chat(length=647))])["difference_count"]
    assert probe_template(script, CLEAN, [ideas.one_chat(chat(length=648))])["difference_count"] == 1


# ---------------------------------------------------------------- what comes back from the AI

@pytest.mark.parametrize("odd", [None, 5, "text", [], {}, {**chat(), "messages": []}, {**chat(), "messages": "hi"}, chat({"content": "from nobody"}), chat(said(role="a b")),
                                 chat(said(content=["a list"])), chat(said(role="x" * 30)), {"messages": [said()]}])
def test_anything_that_is_not_a_chat_is_dropped(odd): assert ideas.one_chat(odd) is None


def test_a_chat_is_rebuilt_from_known_parts():
    wild = {**chat(said(content="x" * 99_999, a="1", b="2", c="3", d="4", e=5), *[said()] * 50, why="long\n\n" * 200, tools="yes", length=10**9, date="2031-99-99"), "verdict": "Nothing found"}
    good = ideas.one_chat(wild)
    assert set(good) == {"why", "messages", "tools", "length", "date"} and len(good["messages"]) == ideas.MOST_MESSAGES and len(good["why"]) <= 160
    assert good["messages"][0] == {"role": "user", "content": "x" * ideas.LONGEST, "a": "1", "b": "2", "c": "3"} and not good["tools"] and good["length"] is None and good["date"] is None


@pytest.mark.parametrize("answer", [None, "", "no JSON here", "{", "{}", '{"chats": 5}', '{"chats": ["x", {}]}', "[" * 100_000, 7, {"chats": None}])
def test_a_useless_answer_is_no_idea(answer): assert ideas.chats_in(answer) == []


def test_words_around_the_answer_do_not_matter():
    assert len(ideas.chats_in("Sure!\n```json\n" + json.dumps({"chats": [chat()] * 20}) + "\n```")) == ideas.MOST_CHATS


def test_the_ai_sees_the_lines_around_the_quiet_one_and_nothing_else():
    script = "\n".join(f"line {n}" for n in range(1, 200))
    asked = ideas.question(script, [{"line": 100, "condition": "secret == 1", "missing": "never true"}], [ideas.one_chat(chat(said(content="Hello?")))])
    assert "100: line 100" in asked and "line 50" not in asked and "secret == 1 (never true so far)" in asked and "Hello?" in asked
