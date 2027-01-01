"""Who is asked, who is asked next, and that a changed copy never counts."""
import base64
import json
import shutil
import subprocess

import pytest

from preflight import sources, store
from preflight.produck import Answer, NoAnswer, Problem, Route
from preflight.sources import CantTest, NotThere, Sources, fingerprint

FILES = {"docker-compose.yml": "image: vllm/vllm-openai:v0.5.0\n", "a/start.sh": "ollama run hf.co/a/B-GGUF\n"}
SHA = {path: fingerprint(text.encode(), "0" * 40) for path, text in FILES.items()}


class World:
    """Stands in for Produck. `say` holds an answer, a function or an error for each job; GitHub has a login unless told otherwise."""

    def __init__(self, github="ready", off=(), **say):
        self.off, self.asked, self.github = frozenset(off), [], github
        self.say = {"repo": Answer(200, {"private": False, "branch": "main"}), "commit": Answer(200, "c" * 40),
                    "tree": Answer(200, {"cut": False, "files": [[p, s] for p, s in SHA.items()]}),
                    "blob": lambda c: Answer(200, base64.b64encode(next(FILES[p] for p in FILES if SHA[p] == c["path_params"]["file_sha"]).encode()).decode()),
                    "reader": self.page, **say}

    def page(self, call):
        url = call["body"]["url"]
        if "/git/trees/" in url: return self.say["tree"]
        if "raw.githubusercontent.com" in url: return Answer(200, FILES[url.split("/main/")[-1].split("c" * 40 + "/")[-1]])
        return Answer(200, json.dumps({"private": False, "default_branch": "main"}))

    def find(self, needs):
        open_ = {"repo", "issues", "latest"}
        return {n: Route(n, need.service, "public" if n in open_ or need.service == "osv" else "instant" if need.service == "firecrawl" else self.github) for n, need in needs.items()}

    def call(self, route, calls, pick="", job="", writes=False):
        if route.service in self.off: raise Problem(f"{route.service} is switched off for this check.")
        if not route.ready: raise Problem("GitHub isn't connected in Produck.")
        self.asked.append((route.id, calls, writes))
        say, out = self.say[route.id], []
        for c in calls:
            if isinstance(say, Exception): raise say
            out.append(say(c) if callable(say) else say)
        return out


def asked(world): return [name for name, _, _ in world.asked]


# ---------------------------------------------------------------- reading a repo

def test_with_github_connected_it_reads_through_github():
    world = World(); s = Sources(world); got = s.setup_files("me/app")
    assert got == {"commit": "c" * 40, "public": True, "files": FILES} and not s.gaps and "reader" not in asked(world)


def test_without_github_it_reads_the_same_files_through_firecrawl():
    world = World(github="connect_required"); s = Sources(world); got = s.setup_files("me/app")
    assert got == {"commit": None, "public": True, "files": FILES} and not s.gaps


def test_a_file_it_has_seen_is_not_fetched_again():
    Sources(World()).setup_files("me/app")
    again = World(); assert Sources(again).setup_files("me/app")["files"] == FILES and "blob" not in asked(again)
    private = World(repo=Answer(200, {"private": True, "branch": "main"}), tree=Answer(200, {"cut": False, "files": [["x.yml", fingerprint(b"new", "0" * 40)]]}), blob=Answer(200, base64.b64encode(b"new").decode()))
    for _ in range(2): assert Sources(private).setup_files("me/secret")["files"] == {"x.yml": "new"}
    assert asked(private).count("blob") == 2, "a private file was kept"


@pytest.mark.parametrize("broken", ["repo", "commit", "tree", "blob"])
def test_when_github_breaks_halfway_firecrawl_takes_over(broken):
    world = World(); listed = world.say["tree"]
    world.say[broken] = Problem("GitHub said 500.")
    if broken == "tree": world.say["reader"] = lambda c: listed if "/git/trees/" in c["body"]["url"] else world.page(c)
    s = Sources(world)
    assert s.setup_files("me/app")["files"] == FILES and not s.gaps


def test_a_changed_copy_is_thrown_away():
    """One service hands over something else than what the repo holds: the other one is asked."""
    world = World(blob=Answer(200, base64.b64encode(b"image: something/else").decode())); s = Sources(world)
    assert s.setup_files("me/app")["files"] == FILES and not s.gaps
    store.FILE.unlink()
    world = World(github="connect_required"); real = world.page
    world.say["reader"] = lambda c: Answer(200, "changed") if c["body"]["url"].endswith("start.sh") else real(c)
    s = Sources(world)
    assert list(s.setup_files("me/app")["files"]) == ["docker-compose.yml"]
    assert "couldn't read 1 of 2" in s.gaps[0] and "had been changed" in s.gaps[0]


def test_what_was_not_read_is_admitted():
    many = [[f"{i}.yml", SHA["docker-compose.yml"]] for i in range(45)]                                    # the same text 45 times
    world = World(tree=Answer(200, {"cut": True, "files": many})); s = Sources(world)
    assert len(s.setup_files("me/app")["files"]) == sources.MAX_FILES
    assert "too big to list" in s.gaps[0] and "40 of 45" in s.gaps[1]
    store.FILE.unlink()
    world = World(github="connect_required", tree=Answer(200, {"cut": False, "files": many}))
    world.say["reader"] = lambda c: world.say["tree"] if "/git/trees/" in c["body"]["url"] else Answer(200, FILES["docker-compose.yml"])
    s = Sources(world)
    assert len(s.setup_files("me/app")["files"]) == sources.MAX_PAID and "Without GitHub connected" in s.gaps[1]


def test_a_repo_that_does_not_exist():
    with pytest.raises(NotThere, match="can't find me/app"): Sources(World(repo=Answer(404, error="Not Found"))).setup_files("me/app")
    for bad in ("me", "me/app/x", "me/app?x=1", "../..//", ""):
        with pytest.raises(Problem, match="Expected a name"): Sources(World()).setup_files(bad)


# ---------------------------------------------------------------- known problems

def test_osv_first_then_githubs_list_and_silence_is_not_a_pass():
    found = [{"names": ["CVE-1"]}]
    world = World(osv=Answer(200, {"more": False, "found": found}))
    assert Sources(world).problems_in_osv("PyPI", "vllm", "0.5.0") == ("OSV", found) and "advisories" not in asked(world)
    world = World(osv=Problem("OSV is switched off."), advisories=Answer(200, found))
    assert Sources(world).problems_in_osv("PyPI", "vllm", "0.5.0") == ("GitHub", found)                   # and it says whose list it was
    assert world.asked[-1][1][0]["query"]["affects"] == "vllm@0.5.0"
    for cut in (Answer(200, {"more": True, "found": found}), Answer(200, {"more": False, "found": found}, cut=True)):
        with pytest.raises(Problem, match="too long to read whole.*GitHub said 500"): Sources(World(osv=cut, advisories=Answer(500))).problems_in_osv("PyPI", "vllm", "0.5.0")


# ---------------------------------------------------------------- the issue

def issue(number=7, state="open", title="t"): return Answer(200, {"number": number, "url": f"https://github.com/me/app/issues/{number}", "state": state, "title": title})


def test_an_open_issue_is_updated_and_a_closed_one_is_not():
    world = World(issue=issue(), update=issue(), post=issue(8))
    assert Sources(world).post_issue("me/app", "t", "b", 7)[0] == 7 and asked(world) == ["issue", "update"]
    for gone in (issue(state="closed"), Answer(404)):
        world = World(issue=gone, post=issue(8))
        assert Sources(world).post_issue("me/app", "t", "b", 7)[0] == 8 and asked(world) == ["issue", "post"]


def test_after_a_lost_answer_it_looks_before_it_posts_again():
    world = World(post=NoAnswer("Produck isn't answering right now."), issues=Answer(200, [issue(3, title="other").value, issue(9).value]))
    assert Sources(world).post_issue("me/app", "t", "b")[0] == 9 and asked(world) == ["post", "issues"]
    world = World(post=NoAnswer("Produck isn't answering right now."), issues=Answer(200, []))
    with pytest.raises(Problem, match="wasn't posted.*must be allowed to open issues in me/app"): Sources(world).post_issue("me/app", "t", "b")


def test_everything_that_writes_says_so():
    world = World(issue=issue(), update=issue(), post=issue(8)); s = Sources(world)
    s.post_issue("me/app", "t", "b", 7); s.post_issue("me/app", "t", "b")
    assert {name: writes for name, _, writes in world.asked} == {"issue": False, "update": True, "post": True}


def test_posting_needs_a_login():
    assert Sources(World()).can_post and not Sources(World(github="connect_required")).can_post and not Sources(World(off=["github"])).can_post
    with pytest.raises(Problem, match="wasn't posted. GitHub isn't connected"): Sources(World(github="connect_required", issues=Answer(200, []))).post_issue("me/app", "t", "b")


# ---------------------------------------------------------------- Hugging Face

def model(*files, **more): return {"sha": "s" * 40, "siblings": [{"rfilename": f, "size": 5, "blobId": "0" * 40, "lfs": {"sha256": "f" * 64}} for f in files], **more}


@pytest.mark.parametrize("want, file", [(None, "m-Q4_K_M.gguf"), ("q8_0", "m-Q8_0.gguf"), ("m-Q8_0.gguf", "m-Q8_0.gguf"), ("BF16", "big/m-BF16-00001-of-00003.gguf")])
def test_which_file_a_link_means(monkeypatch, want, file):
    files = ["mmproj-Q4_K_M.gguf", "m-Q8_0.gguf", "m-Q4_K_M.gguf", "big/m-BF16-00001-of-00003.gguf", "big/m-BF16-00002-of-00003.gguf", "README.md"]
    monkeypatch.setattr(sources, "details", lambda repo: model(*files, cardData={"base_model": ["maker/M", "x/y"]}))
    found = sources.find_model("a/M-GGUF", want)
    assert found["file"] == file and found["original"] == "maker/M" and found["sha256"] == "f" * 64
    with pytest.raises(CantTest, match="no GGUF file called Q2_K"): sources.find_model("a/M-GGUF", "Q2_K")


def test_the_original_is_checked_too(monkeypatch):
    """A reader that drops a tag from the maker's script would make every honest copy look changed."""
    page = json.dumps({"chat_template": "real <tool_call>"})
    info = model("tokenizer_config.json", config={"tokenizer_config": {"chat_template": "from the details page"}})
    info["siblings"][0]["blobId"] = fingerprint(page.encode(), "0" * 40)
    monkeypatch.setattr(sources, "details", lambda repo: info)
    assert Sources(World(reader=Answer(200, page))).original_script("maker/M") == ("real <tool_call>", "s" * 40)
    for bad in (Answer(200, page.replace("<tool_call>", "")), Answer(200, page, cut=True), Answer(500), Problem("Firecrawl is switched off.")):
        assert Sources(World(reader=bad)).original_script("maker/M")[0] == "from the details page"
    for none in (model("README.md"), model("tokenizer_config.json")):
        monkeypatch.setattr(sources, "details", lambda repo: none)
        with pytest.raises(CantTest): Sources(World(reader=Answer(500))).original_script("maker/M")


# ---------------------------------------------------------------- the pieces of JavaScript that run at Produck

node = pytest.mark.skipif(not shutil.which("node"), reason="needs node")


def pick(code, body):
    done = subprocess.run(["node", "-e", f"let s = ''; process.stdin.on('data', d => s += d).on('end', () => console.log(JSON.stringify(({code})(JSON.parse(s)))))"],
                          input=json.dumps(body), capture_output=True, text=True, encoding="utf8", timeout=30)
    assert not done.stderr, done.stderr
    return json.loads(done.stdout)


@node
@pytest.mark.parametrize("indent", [None, 2])
def test_picking_the_setup_files(indent):
    code = sources.PICK_FILES % (json.dumps(sources.SETUP), sources.MAX_FILE)
    names = ["src/app.py", "deploy/k8s/chat.yaml", "docker-compose.yml", "Dockerfile.gpu", "requirements-dev.txt", "scripts/run.sh", "README.md", "docs/image.png", ".env.example"]
    tree = {"tree": [{"path": p, "mode": "100644", "type": "blob", "sha": f"{i:040x}", "size": 9, "url": "https://x"} for i, p in enumerate(names)] +
                    [{"path": "deploy.yml", "mode": "040000", "type": "tree", "sha": "0" * 40}, {"path": "huge.yml", "mode": "100644", "type": "blob", "sha": "0" * 40, "size": 10**7}], "truncated": False}
    want = ["docker-compose.yml", "Dockerfile.gpu", "requirements-dev.txt", ".env.example", "scripts/run.sh", "deploy/k8s/chat.yaml"]
    whole = pick(code, tree)
    assert [p for p, _ in whole["files"]] == want and not whole["cut"]
    text = json.dumps(tree, indent=indent)
    assert pick(code, {"data": {"rawHtml": text}}) == whole
    short = pick(code, {"data": {"rawHtml": text[:len(text) // 2]}})                                   # what did arrive still counts
    assert short["cut"] and 1 <= len(short["files"]) < len(want) and all(f in whole["files"] for f in short["files"])
    sliced = json.dumps({"data": {"rawHtml": text}}); again = pick(code, sliced[:len(sliced) // 2])      # Produck cut its answer in the middle
    assert again["cut"] and again["files"] and all(f in whole["files"] for f in again["files"])


@node
def test_picking_known_problems():
    osv = {"vulns": [{"id": "GHSA-1", "aliases": ["CVE-1"], "summary": "bad", "database_specific": {"severity": "HIGH"}, "affected": [
        {"package": {"name": "vLLM"}, "ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "0"}, {"fixed": "0.6"}]}, {"type": "GIT", "events": [{"introduced": "0"}]}]},
        {"package": {"name": "other"}, "ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "0"}]}]}]}, {"id": "PYSEC-2", "details": "line one\nline two"}, {"id": "GONE", "withdrawn": "2026"}]}
    assert pick(sources.PICK_OSV % '"vllm"', osv) == {"more": False, "found": [
        {"names": ["GHSA-1", "CVE-1"], "title": "bad", "severity": "HIGH", "ranges": [[["0", None], [None, "0.6"]]]}, {"names": ["PYSEC-2"], "title": "line one", "severity": "", "ranges": []}]}
    assert pick(sources.PICK_OSV % '"vllm"', {}) == {"more": False, "found": []}
    note = {"state": "published", "ghsa_id": "GHSA-1", "cve_id": None, "summary": "bad", "severity": "high", "html_url": "u", "vulnerabilities": [{"vulnerable_version_range": "< 1", "patched_versions": "1", "first_patched_version": "1", "package": {"name": "vLLM"}}]}
    want = {"names": ["GHSA-1"], "title": "bad", "severity": "high", "url": "u"}
    assert pick(sources.PICK_NOTICES, [note, {**note, "state": "draft"}]) == [{**want, "affected": [["< 1", "1", "vLLM", ""]]}]
    assert pick(sources.PICK_ADVISORIES % '"vllm"', [note, {**note, "withdrawn_at": "2026"}]) == [{**want, "affected": [["< 1", "1"]]}]


def test_the_newest_and_the_oldest_notices():
    def page(call): return Answer(200, [{"names": [f"GHSA-{i}"]} for i in (range(100) if call["query"]["direction"] == "asc" else range(50, 150))])
    s = Sources(World(notices=page)); assert len(s.notices("a/b")) == 150 and not s.gaps
    assert s.notices("a/b") and asked(s.produck) == ["notices"]                                             # asked once in a check
    s = Sources(World(notices=lambda c: Answer(200, [{"names": [f"{c['query']['direction']}-{i}"]} for i in range(100)]))); assert len(s.notices("a/b")) == 200 and "more than 200" in s.gaps[0]
    for bad in (Answer(500), Answer(200, [], cut=True)):
        with pytest.raises(Problem): Sources(World(notices=bad)).notices("a/b")


@node
def test_picking_a_page():
    assert pick(sources.PICK_PAGE, {"data": {"rawHtml": "x", "metadata": {"statusCode": 200}}}) == "x"
    assert pick(sources.PICK_PAGE, {"data": {"rawHtml": "404: Not Found", "metadata": {"statusCode": 404}}}) is None


# ---------------------------------------------------------------- what it admits, and the AI with ideas

def test_the_same_gap_about_several_programs_is_one_sentence():
    s = Sources(World())
    for name in ("vLLM", "Gradio", "vLLM", "LangChain"): s.gap("I couldn't read what {} published.", name)
    s.gap("Something else."); s.gap("Something else."); s.gap("Only {} here.", "Ray")
    assert s.gaps == ["I couldn't read what vLLM, Gradio and LangChain published.", "Something else.", "Only Ray here."]


def test_ideas_come_through_produck_and_only_usable_ones_count():
    good = {"why": "It waits for w, m, p, t.", "messages": [{"role": "user", "content": "What makes plants thrive?"}], "tools": False, "length": None, "date": None}
    world = World(ideas=Answer(200, "Here you go: " + json.dumps({"chats": [good, "not a chat", {"why": "x"}]})))
    found = Sources(world).ideas("a/B-GGUF", "{% if x %}", [{"line": 1, "condition": "x", "missing": "never true"}])
    assert [c["messages"] for c in found] == [good["messages"]] and asked(world) == ["ideas"]
    asked_for = world.asked[0][1][0]["body"]["query"]; assert "{% if x %}" in asked_for and "never true" in asked_for
    with pytest.raises(Problem): Sources(World(off=["exa"], ideas=Answer(200, ""))).ideas("a/B", "x", [{"line": 1, "condition": "x", "missing": "never true"}])
