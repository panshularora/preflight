"""Check one GitHub repo before you run it, and write one issue about what turned up.

    python -m preflight.check owner/repo        (or the path of a folder)

1. Read the repo's setup files.
2. Find the AI models and the AI software they name.
3. Look inside the exact file of every model, and compare the script in it with the one its maker published. When a line of
   it stays quiet in every test, ask an AI for ideas.
4. Look up every version in OSV's list and in the project's own security notices.
5. Write one issue with the evidence. This is only a draft: posting it takes a yes.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from difflib import get_close_matches
from pathlib import Path

from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.version import InvalidVersion, Version

from . import store
from .ideas import asks
from .produck import Problem, Produck
from .sources import Sources, find_model, listed, look_inside
from .verdict import FINDINGS, NEVER_TESTED, NOT_FULLY, NOTHING, decide

HERE = Path(__file__).resolve().parent
MAX_MODELS = 6             # in one check
MAX_SOFTWARE = 10
MAX_CLIMB = 4              # updates to look up before recommending one
PROBE_SECONDS = 60
MAX_ASKED = 2              # times to ask an AI about one model

NAME = r"(\w[\w.-]*/[\w.-]+?)"
END = r"(?=[\"'\s,\]}]|$)"
# How setup files name a model, and whether it must be a GGUF one. Otherwise its name has to say so.
MODEL_LINKS = [(re.compile(p, re.I), sure) for p, sure in (
    (rf"(?:huggingface\.co|hf\.co)/{NAME}/(?:resolve|blob)/[\w.-]+/([\w./-]+\.gguf)", True),                 # a link to one file
    (rf"(?:(?<![\w-])-hfr?|--hf-repo|LLAMA_ARG_HF_REPO)[\"'\s,=:-]+{NAME}(?::([\w.-]+))?{END}", True),        # llama.cpp
    (rf"(?:\bollama[\"'\s,]+(?:run|pull)|^\s*FROM)[\"'\s,]+(?:hf\.co|huggingface\.co)/{NAME}(?::([\w.-]+))?{END}", True),   # Ollama
    (rf"(?:HF_REPO|\b(?:hf\.co|huggingface\.co))[\"'\s,=:/-]+{NAME}(?::([\w.-]+))?{END}", False),
    (rf"(?:\bhf|huggingface-cli)\s+download\s+{NAME}(?:\s+([\w./-]+\.gguf))?{END}", False),                 # Hugging Face's own tool
)]
FILE_NEXT_TO_IT = re.compile(r"[\"'\s,\\-]*(?:-hff|--hf-file|(?:LLAMA_ARG_)?HF_FILE)[\"'\s,=:-]+(\w[\w./-]*\.gguf)", re.I)


def software(project, osv, *images):
    """How setup files name a version: as a Python package pinned with ==, or as the tag of an image."""
    package = [rf"(?<![\w.-]){re.escape(osv[1])}(?:\[[\w,-]+\])?\s*==\s*"] if osv and osv[0] == "PyPI" else []
    return project, osv, re.compile(rf"(?:{'|'.join((*package, *images))})(\d[\w.]*)", re.I)


SOFTWARE = {               # name -> its project on GitHub, its name in OSV, and what to look for
    "vLLM": software("vllm-project/vllm", ("PyPI", "vllm"), r"vllm/vllm-openai:v?"),
    "SGLang": software("sgl-project/sglang", ("PyPI", "sglang"), r"lmsysorg/sglang:v?"),
    "llama.cpp": ("ggml-org/llama.cpp", None, re.compile(r"(?:llama\.cpp:[\w-]*?-|llama\.cpp/releases/download/|\bllama-)(b\d{3,6})", re.I)),
    "Ollama": software("ollama/ollama", ("Go", "github.com/ollama/ollama"), r"(?<![\w./-])ollama/ollama:v?"),
    "Open WebUI": software("open-webui/open-webui", ("PyPI", "open-webui"), r"open-webui/open-webui:v?"),
    "LiteLLM": software("BerriAI/litellm", ("PyPI", "litellm"), r"berriai/litellm:(?:main-)?v?"),
    "Langflow": software("langflow-ai/langflow", ("PyPI", "langflow"), r"langflowai/langflow:v?"),
    "llama-cpp-python": software("abetlen/llama-cpp-python", ("PyPI", "llama-cpp-python")),
    "LangChain": software("langchain-ai/langchain", ("PyPI", "langchain")),
    "LangChain Core": software("langchain-ai/langchain", ("PyPI", "langchain-core")),
    "LangChain Community": software("langchain-ai/langchain-community", ("PyPI", "langchain-community")),
    "LlamaIndex": software("run-llama/llama_index", ("PyPI", "llama-index")),
    "Gradio": software("gradio-app/gradio", ("PyPI", "gradio")),
    "Streamlit": software("streamlit/streamlit", ("PyPI", "streamlit")),
    "Transformers": software("huggingface/transformers", ("PyPI", "transformers")),
    "Diffusers": software("huggingface/diffusers", ("PyPI", "diffusers")),
    "PyTorch": software("pytorch/pytorch", ("PyPI", "torch")),
    "Keras": software("keras-team/keras", ("PyPI", "keras")),
    "ONNX": software("onnx/onnx", ("PyPI", "onnx")),
    "MLflow": software("mlflow/mlflow", ("PyPI", "mlflow")),
    "Ray": software("ray-project/ray", ("PyPI", "ray")),
}
SEVERITY = ["critical", "high", "medium", "low"]


# ---------------------------------------------------------------- reading the setup files

def without_comments(text):
    return "\n".join("" if line.lstrip().startswith(("#", "//")) else line for line in text.splitlines())


def find(files, pattern):
    """Every match in every file, with the line it stands on."""
    for path, text in files.items():
        text = without_comments(text)
        for hit in pattern.finditer(text):
            yield hit, text, {"file": path, "line": text.count("\n", 0, hit.start(1)) + 1}


def find_models(files):
    """The GGUF models these files download: repo, size or file name, and where it says so."""
    found = {}
    for pattern, sure in MODEL_LINKS:
        for hit, text, place in find(files, pattern):
            repo, want = hit.group(1), hit.group(2)
            beside = FILE_NEXT_TO_IT.match(text, hit.end())
            want = want or (beside and beside.group(1))
            if not sure and "gguf" not in repo.lower() and not (want or "").lower().endswith(".gguf"): continue
            entry = found.setdefault((repo.lower(), (want or "").lower()), {"repo": repo, "want": want, "at": []})
            if place not in entry["at"]: entry["at"].append(place)
    return list(found.values())


def find_software(files):
    found = {}
    for name, (_, _, pattern) in SOFTWARE.items():
        for hit, _, place in find(files, pattern):
            entry = found.setdefault((name, hit.group(1)), {"name": name, "version": hit.group(1), "at": []})
            if place not in entry["at"]: entry["at"].append(place)
    return list(found.values())


def quote_lines(files, found):
    """The lines that name a model or some software: file, line number, text."""
    spots = {(p["file"], p["line"]) for f in found for p in f["at"]}
    return [{"file": file, "line": n, "text": files[file].splitlines()[n - 1].strip()[:200]} for file, n in sorted(spots)]


# ---------------------------------------------------------------- versions

def number_of(text):
    """A version we can compare, from words such as v0.5.23, b7437 or 1.83.7-stable. None if it isn't one."""
    try: return Version(re.sub(r"^[vb](?=\d)|-stable$", "", text or ""))
    except InvalidVersion: return None


def inside(version, wanted):
    """Is this version in the range a notice gives? None if it doesn't say, which is not a no.

    People write these ranges by hand: "=< 0.17.1", "≥ 1.9.0, ≤ 1.21.0", "3.0.0 to 3.12.0", "<= 6.5.1 (latest)".
    """
    version, plain = number_of(version), re.sub(r"\(.*?\)|-stable\b", "", wanted or "").strip()
    for odd, usual in (("≥", ">="), ("≤", "<="), ("=<", "<="), ("=>", ">=")): plain = plain.replace(odd, usual)
    if version is None: return None
    if number_of(plain): return True if number_of(plain) == version else None                    # one bare version: it may stand for more
    plain = re.sub(r"\b[vb](?=\d)", "", plain)
    plain = re.sub(r"^([\d.]+)\s*(?:-|to)\s*([\d.]+)$", r">=\1,<=\2", plain)
    plain = re.sub(r"(?<=[\w])\s+(?=[<>=])", ",", plain)
    try: hit = SpecifierSet(plain).contains(version, prereleases=True) if plain else None
    except InvalidSpecifier: return None
    return None if hit is False and "(" in wanted else hit                                      # "(or latest)" leaves it open


def releases_in(patched):
    """The fixed releases a notice names, in words such as ">= b8146" or "1.96.2, 1.95.1, 1.94.3"."""
    return [n for n in re.findall(r"(?<![\w.])[vb]?\d+(?:\.\w+)*(?:-\w[\w.]*)?(?![\w.])", patched or "") if number_of(n)]


def fix_after(version, patched):
    """The first fixed release after this version."""
    return min((n for n in releases_in(patched) if number_of(n) > number_of(version)), key=number_of, default=None)


def affects(version, wanted, patched):
    """Does a notice apply to this version? None if it doesn't say.

    The range alone is not enough. Many notices give an open one, ">= 0.5.2", and name the fix apart from it, "0.10.0".
    """
    now, fixes = number_of(version), [number_of(n) for n in releases_in(patched)]
    if now is None: return None
    if any(fix <= now and (fix == max(fixes) or fix.release[:2] == now.release[:2]) for fix in fixes): return False
    if fixes and re.match(r"all versions", wanted or "", re.I): return True
    return inside(version, wanted)


def is_about(name, package, ecosystem):
    """Is a notice about this software, or about another package from the same repo?"""
    project, osv, _ = SOFTWARE[name]
    ours = {plain_name(n) for n in (name, project.split("/")[1], osv[1] if osv else "")}
    theirs = {plain_name(n) for n in (package or "").split("/")} - {""}
    return ecosystem != "actions" and (not theirs or bool(ours & theirs) or bool(get_close_matches(max(theirs, key=len), ours, cutoff=.92)))


def plain_name(text): return re.sub(r"[\s_.]+", "-", text.lower())


def fix_in_osv(ranges, version):
    """The release that ends the affected stretch this version is in. OSV lists them as introduced, fixed, introduced, ..."""
    for events in ranges:
        since = None
        for introduced, fixed in events:
            if introduced is not None: since = introduced
            if fixed is not None and since is not None and inside(version, f">={since},<{fixed}"): return fixed
    return None


def look_up(sources, name, version):
    """The known problems of one version, and the update that ends them.

    Every version it wants to recommend is looked up as well. When that one has problems with a later fix, it climbs on.
    """
    problems, read = known_problems(sources, name, version)
    to, after, read_after = None, problems, read
    for _ in range(MAX_CLIMB):
        higher = max((p["fixed"] for p in after if number_of(p["fixed"])), key=number_of, default=None)
        if not higher: break
        to = higher
        after, read_after = known_problems(sources, name, to, gaps=False)
    if not to: return {"problems": problems, "read": read, "update": None}
    latest = sources.latest_release(SOFTWARE[name][0])
    waiting = number_of(latest) and is_build(latest) == is_build(to) and number_of(latest) < number_of(to)
    return {"problems": problems, "read": read, "update": {"to": to, "left": len(after) if read_after else None, "latest": latest if waiting else None,
                                                           "still": [p["id"] for p in after if p["id"] in {p["id"] for p in problems}]}}


def is_build(version): return bool(re.match(r"b\d", version))                                    # b7000 and v1.3.0 count different things


def known_problems(sources, name, version, gaps=True):
    """What is known about one version, worst first, from every list that has it. The same problem counts once.

    Returns the problems, and which lists were read. No list at all is not the same as no problems.
    """
    project, osv, _ = SOFTWARE[name]
    found, read, unclear = [], [], []

    def note(source, entries):
        read.append(source)
        for e in entries:
            if (ranges := e.get("ranges")) is not None: fixed = fix_in_osv(ranges, version)
            else:
                about = [(affects(version, wanted, patched), patched) for wanted, patched, *package in e["affected"] if source != "the project" or is_about(name, *package)]
                if not any(hit for hit, _ in about):
                    if any(hit is None for hit, _ in about): unclear.append(e["names"])
                    continue
                fixed = next((fix for hit, patched in about if hit and (fix := fix_after(version, patched))), None)
            found.append({"names": e["names"], "title": e.get("title") or "", "severity": str(e.get("severity") or "").lower().replace("moderate", "medium"),
                          "fixed": fixed, "url": e.get("url"), "in": [source]})

    if osv:
        try: note(*sources.problems_in_osv(*osv, version))
        except Problem as e: sources.gap(str(e))
    try: note("the project", sources.notices(project))
    except Problem as e: sources.gap(f"I couldn't read the security notices that {{}} published. {e}", name)
    unclear = [names for names in unclear if not any(set(names) & set(f["names"]) for f in found)]          # another list was clearer
    if unclear and gaps: sources.gap(f"{many(len(unclear), 'notice')} about {name} don't say clearly which versions they mean, so I couldn't count them. One is {unclear[0][0]}."
                                     if len(unclear) > 1 else f"One notice about {name} doesn't say clearly which versions it means: {unclear[0][0]}.")
    return sorted(map(tidy, merge(found)), key=lambda p: SEVERITY.index(p["severity"]) if p["severity"] in SEVERITY else 9), read


def merge(found):
    """Two lists often name the same problem differently, but they share at least one id."""
    out = []
    for new in found:
        for old in [o for o in out if set(o["names"]) & set(new["names"])]:
            out.remove(old)
            new = {k: list(dict.fromkeys(old[k] + new[k])) if k in ("names", "in") else old[k] or new[k] for k in new}
        out.append(new)
    return out


def tidy(p):
    """Its best known name, and a page to read more."""
    names = {n.split("-")[0]: n for n in p["names"]}
    page = f"https://github.com/advisories/{names['GHSA']}" if "GHSA" in names else f"https://osv.dev/vulnerability/{p['names'][0]}"
    return {"id": names.get("CVE") or names.get("GHSA") or p["names"][0], "severity": p["severity"] or "unknown", "url": p["url"] or page, "in": p["in"],
            "title": re.sub(r"\s*\((?:CVE|GHSA)-[\w-]+\)", "", p["title"]).strip()[:200] or "No title", "fixed": p["fixed"]}


# ---------------------------------------------------------------- models

def our_tests():
    """A fingerprint of the tests and the rules. When they change, old results no longer count."""
    code = [HERE / f for f in ("ideas.py", "model_file.py", "template_probe.py", "verdict.py")]
    return hashlib.sha256(b"".join(f.read_bytes().replace(b"\r\n", b"\n") for f in code)).hexdigest()[:12]


def probe(suspect, trusted, ideas=()):
    """Try a script out in a process of its own, with a time limit and without our keys."""
    kept = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "PATH", "APPDATA", "HOME")}
    try:
        done = subprocess.run([sys.executable, "-X", "utf8", str(HERE / "template_probe.py")], input=json.dumps({"suspect": suspect, "trusted": trusted, "ideas": list(ideas)}),
                              capture_output=True, text=True, encoding="utf8", timeout=PROBE_SECONDS, env=kept)
        return json.loads(done.stdout)
    except subprocess.TimeoutExpired: why = f"it ran for more than {PROBE_SECONDS} seconds"
    except ValueError:
        why = "it broke the test"
        print(f"A script could not be tested: {done.stderr.strip()[-300:]!r}", file=sys.stderr, flush=True)
    return {"readable": False, "error": why}


def judge(seen, original, helper=None):
    """The verdict on one file: what `look_inside` saw, and how the scripts in it compare with the original."""
    probes, help_ = {}, None
    for name, text in list(seen.get("templates", {}).items())[:5]:
        found = probe(text, original)
        if helper and original is not None and found.get("not_tested"):
            found, asked = with_ideas(text, original, found, helper)
            help_ = help_ or asked
        probes[name[:60]] = found
    return {**decide({"file": seen, "probes": probes}), **details_of(next(iter(probes.values()), {})), "help": help_}


def with_ideas(text, original, found, helper):
    """Some lines stayed quiet, so ask an AI for chats that could wake them, and test again with those."""
    quiet, chats = found["not_tested"], []
    for _ in range(MAX_ASKED):
        try: new = helper(text, found["not_tested"], chats)
        except Problem as e: return found, {"quiet": quiet[0]["condition"], "left": len(found["not_tested"]), "ideas": [], "why": str(e)}
        if not new: break
        again = probe(text, original, chats + new)
        if not again["readable"]: break
        chats, found = chats + new, again
        if not found["not_tested"]: break
    return found, {"quiet": quiet[0]["condition"], "left": len(found["not_tested"]), "why": "" if chats else "It had no usable idea.",
                   "ideas": [{"why": c["why"], "asks": asks(c)[:200], "worked": worked} for c, worked in zip(chats, found.get("ideas") or [])]}


def details_of(p):
    different = p.get("differences") or []
    example = next((d for d in different if d.get("suspect_kind") == "text"), next(iter(different), None))
    return {"chats": p.get("probes"), "different": p.get("difference_count"), "added": (p.get("added_lines") or [])[:12],
            "own": p.get("own"), "tried": [[str(text)[:120], *more] for text, *more in p.get("tried") or []],
            "example": example and {k: str(example.get(k) or "")[:1500] for k in ("trusted", "suspect", "trusted_kind", "suspect_kind", "note", "user_text")}}


def test_and_tell(sources, link, heard):
    """Test one model, and say how it came out as soon as that is known."""
    result = test_model(sources, link, heard)
    heard("end", **{k: result.get(k) for k in ("verdict", "chats", "different", "again", "why")})
    return result


def test_model(sources, link, heard):
    """One model from a link to a verdict. Says why when it can't be tested."""
    model = {}
    try:
        heard("find")
        model = find_model(link["repo"], link["want"])
        original = commit = None
        if model["original"]:
            heard("original")
            try: original, commit = sources.original_script(model["original"])
            except Problem as e: heard("original", why=str(e))
        known = model["sha256"] and store.test_of(model["sha256"], commit, our_tests())
        if known: return {**link, **model, **known, "again": True}
        heard("look", size=model["size"])
        seen = look_inside(model)
        heard("compare", read=seen.get("read"))

        def helper(text, stuck, before):
            heard("ideas", quiet=stuck[0]["condition"])
            return sources.ideas(link["repo"], text, stuck, before)

        result = {**judge(seen, original, helper), "read": seen.get("read"), "original_commit": commit}
        unheard = result["help"] and not result["help"]["ideas"]               # nobody had an idea, so next time is worth another try
        if model["sha256"] and seen["readable"] and not unheard: store.remember_test(model["sha256"], commit, our_tests(), result)
        return {**link, **model, **result, "again": False}
    except Problem as e: return {**link, **model, "verdict": NOT_FULLY, "why": str(e), "reasons": [], "not_tested": [str(e)]}


# ---------------------------------------------------------------- the issue

def code(text, most=160):
    """Text from a model or a repo, as code: it can't become a link, a mention or a heading."""
    return "`" + (re.sub(r"\s+", " ", str(text)).replace("`", "'").strip()[:most] or " ") + "`"


def said(text, most=400):
    """One of our own sentences. What it quotes from a model or a repo stands in `...` and stays code. If anything else in it could
    become a link, a mention or a heading, all of it is code."""
    before, quote, rest = str(text).partition("`")
    inside, end, after = rest.rpartition("`")
    ours = all(re.fullmatch(r"(?:[^\W_]|[ ,.;:'()/-])*", part) and not re.search(r"://|www\.", part, re.I) for part in (before, after))
    return before + code(inside, most) + after if ours and end else before if ours and not quote else code(text, most)


def block(text, most=1200):
    return "\n".join(["~~~~~~text", str(text).replace("~~~", "- -")[:most].rstrip(), "~~~~~~"])


def reads(example, side):
    """What a model gets to read in one test chat, or why it gets nothing."""
    if example.get(f"{side}_kind", "text") == "text": return block(example[side])
    return f"Nothing: in Python's Jinja, which I test with, the script stops with an error ({code(example[side], 60)})."


def places(at):
    return ", ".join(f"{code(p['file'].replace('|', '/'))} line {p['line']}" for p in at[:3])      # a | would end the table cell


def many(n, one): return f"{n} {one if n == 1 else one + 's'}"


def what_to_do(update):
    if not update: return "no version without these problems is listed yet, so keep an eye on it."
    to, left = code(update["to"], 40), update["left"]
    after = "I couldn't look that version up." if left is None else f"I looked that version up too, and it has {many(left, 'known problem') if left else 'no known problem'}."
    return f"update to {to} or later. {after}" + (f" It isn't out yet: the latest release is {code(update['latest'], 40)}." if update["latest"] else "")


def write_issue(models, programs, gaps=()):
    """The title and text of the issue, or None when there is nothing the owner should know."""
    told, old = [m for m in models if m["verdict"] != NOTHING], [s for s in programs if s["problems"]]
    if not told and not old: return None
    bad = [m for m in told if m["verdict"] in FINDINGS]
    parts = [f"{len(bad)} AI {'model differs' if len(bad) == 1 else 'models differ'} from the original"] if bad else []
    if old:
        names = [f"{s['name']} {s['version']}" for s in old[:3]] + [f"{len(old) - 3} more"] * (len(old) > 3)
        parts.append(f"{listed(names)} {'has' if len(old) == 1 else 'have'} {many(sum(len(s['problems']) for s in old), 'known security problem')}")
    title = "Preflight: " + ("; ".join(parts) or "a model here could not be fully tested")

    out = ["I read the setup files of this repo, and checked the AI models and AI programs they bring in.", "", "| What | Where | Result |", "|---|---|---|"]
    for m in models:
        name = code(m["repo"]) + (f" {code(m['file'])} at commit {code(m['commit'][:10])}" if m.get("file") else "")
        out.append(f"| {name} | {places(m['at'])} | **{m['verdict']}** |")
    for s in programs:
        result = f"**{many(len(s['problems']), 'known security problem')}**" if s["problems"] else "No known problem" if s["read"] else "Couldn't check"
        out.append(f"| {s['name']} {code(s['version'])} | {places(s['at'])} | {result} |")

    for m in told:
        out += ["", f"## {m['verdict']}: {code(m['repo'])}", ""]
        out += [f"- {said(reason)}" for reason in m["reasons"]] or [f"- {said(m.get('why') or 'One test could not be finished.')}"]
        if m.get("different"): out.append(f"- {m['different']} of {m['chats']} test chats came out different from {code(m.get('original'))}.")
        if m.get("example"):
            note = m["example"].get("note")
            out += ["", f"One of those chats{f' ({code(note, 80)})' if note else ''}. With the original, the model reads:", "", reads(m["example"], "trusted"), "",
                    "With this copy, the model reads:", "", reads(m["example"], "suspect")]
        if m["verdict"] in FINDINGS: out += ["", f"**What to do:** use the script of {code(m.get('original'))} instead (in the model file it is called the chat template), or another copy of the model."]
        missed = [g for g in m["not_tested"] if g != m.get("why")]
        if missed: out += ["", "Not tested:", *[f"- {said(g, 300)}" for g in missed[:8]], *[f"- and {len(missed) - 8} more"] * (len(missed) > 8)]

    for s in old:
        lists = " and ".join({"OSV": "OSV", "GitHub": "GitHub's list", "the project": "the project's own notices"}[r] for r in s["read"])
        out += ["", f"## {s['name']} {code(s['version'])}", "", f"**What to do:** {what_to_do(s['update'])}", "", f"From {lists}:", ""]
        for p in s["problems"][:10]:
            fixed = f", fixed in {code(p['fixed'], 40)}" if p["fixed"] else ", no fix listed"
            out.append(f"- **{p['severity']}** [{p['id']}]({p['url']}): {code(p['title'])}{fixed}")
        if len(s["problems"]) > 10: out.append(f"- and {len(s['problems']) - 10} more")

    out += ["", "## What I couldn't check", "", f"- {NEVER_TESTED}", *[f"- {said(g)}" for g in gaps], "",
            "Written by Preflight. The owner read this and said yes before it was posted."]
    return title, "\n".join(out)


# ---------------------------------------------------------------- the whole check

def check_repo(repo, on_event=lambda event: None, off=(), public_only=False):
    """Read, find, test, look up, write. Returns the report, with the issue as a draft or None.

    `repo` is owner/repo on GitHub, or a folder on this computer.
    """
    started, events = time.time(), []

    def heard(step, state, **data):
        events.append({"t": round(time.time() - started, 1), "step": step, "state": state, "data": data})
        on_event(events[-1])

    heard("read", "start", repo=repo, off=sorted(off))
    line = Produck(off, lambda entry: heard("produck", "note", **entry))
    sources = Sources(line)
    found = sources.files_in(repo) if Path(repo).is_dir() else sources.setup_files(repo)
    if public_only and not found["public"]: raise Problem("This page only checks public repos.")
    models, programs = find_models(found["files"]), find_software(found["files"])
    if len(models) > MAX_MODELS: sources.gap(f"This repo names {len(models)} models. I tested the first {MAX_MODELS}.")
    if len(programs) > MAX_SOFTWARE: sources.gap(f"This repo names {len(programs)} versions of AI software. I looked up the first {MAX_SOFTWARE}.")
    models, programs = models[:MAX_MODELS], programs[:MAX_SOFTWARE]
    heard("read", "done", commit=found["commit"], files=list(found["files"]), models=models, software=programs, lines=quote_lines(found["files"], models + programs))

    def look_up_and_tell(i, program):
        result = look_up(sources, program["name"], program["version"])
        heard("software", "note", program=i, problems=len(result["problems"]), update=result["update"] and result["update"]["to"], left=result["update"] and result["update"]["left"])
        return result

    # The two halves don't need each other, so they run at the same time.
    with ThreadPoolExecutor(8) as pool:
        heard("models", "start")
        heard("software", "start")
        testing = [pool.submit(test_and_tell, sources, link, lambda at, i=i, **more: heard("models", "note", model=i, at=at, **more)) for i, link in enumerate(models)]
        looking = [pool.submit(look_up_and_tell, i, s) for i, s in enumerate(programs)]
        for s, job in zip(programs, looking): s.update(job.result())
        heard("software", "done", software=programs)
        tested = [job.result() for job in testing]
        heard("models", "done", models=tested)

    issue = write_issue(tested, programs, sources.gaps)
    report = {"repo": repo, "commit": found["commit"], "public": found["public"], "models": tested, "software": programs, "gaps": sources.gaps, "off": sorted(line.off),
              "files": list(found["files"]), "calls": line.log, "can_post": found["commit"] is not False and sources.can_post, "seconds": round(time.time() - started, 1),
              "issue": issue and {"title": issue[0], "body": issue[1]}}
    heard("write", "done", **{k: report[k] for k in ("issue", "gaps", "can_post", "public", "seconds")})
    return {**report, "events": events}


def check_and_remember(repo, on_event=lambda event: None, off=(), public_only=False):
    """One check, kept in the memory. A draft that says the same as the last answered one isn't offered again."""
    report, last = check_repo(repo, on_event, off, public_only), store.last_answered(repo)
    state = "nothing" if not report["issue"] else "same" if last and last["report"]["issue"] == report["issue"] else "draft"
    check_id = uuid.uuid4().hex[:12]
    store.remember_check(check_id, repo, state, report)
    on_event({"t": report["seconds"], "step": "ask", "state": "done", "data": {"id": check_id, "state": state, "url": last["url"] if state == "same" else None}})
    return {"id": check_id, "state": state, **report}


def answer(check_id, yes):
    """The owner has read the draft. Only a yes posts it, and only once."""
    draft = store.check(check_id)
    if not draft or not store.take_draft(check_id): raise Problem("There is no draft like that waiting.")
    if not yes:
        store.answer_check(check_id, "no")
        return None
    try: number, url = Sources(Produck()).post_issue(draft["repo"], **draft["report"]["issue"], number=store.issue_of(draft["repo"]))
    except Exception:
        store.answer_check(check_id, "draft")              # nothing was posted, so the draft is still there
        raise
    store.answer_check(check_id, "posted", number, url)
    return url


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("--without", action="append", default=[], metavar="SERVICE", help="pretend github, osv, firecrawl or exa is down")
    a = ap.parse_args()

    def show(e):
        d = e["data"]
        if e["step"] == "produck": print(f"{e['t']:6.1f} s    {d['tool']} {d['service'] or ''} {d['job']} x{d['calls']} {d['seconds']} s, {many(d['tries'], 'try').replace('trys', 'tries')} {'ok' if d['ok'] else d['why']}", flush=True)
        elif e["state"] != "note": print(f"{e['t']:6.1f} s  {e['step']} {e['state']}", flush=True)

    try: done = check_and_remember(a.repo, show, a.without)
    except Problem as e: sys.exit(str(e))
    print(f"\n{done['issue']['title']}\n\n{done['issue']['body']}" if done["issue"] else "\nNothing to report.")
    print(f"\nCouldn't check: {done['gaps'] or 'nothing'}\nState: {done['state']}. Took {done['seconds']} s.")
