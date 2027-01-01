"""What the agent reads, who it asks, and who it asks next when that fails.

GitHub, OSV, Firecrawl and Exa are all reached through Produck. Two things come straight from Hugging Face, without a key: a
model's details, because Produck has no route for them, and the first part of a model file, because Produck passes on text
and that part is not text.

GitHub and Hugging Face publish a fingerprint of every text file. Each file is checked against it, whoever delivered it.
That isn't a formality: in our tests web readers left out pieces such as <tool_call>, and a changed copy would have made
an innocent model look rigged, or a rigged one innocent.
"""
import base64
import hashlib
import http.client
import json
import os
import re
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

from . import store
from .ideas import chats_in, question
from .model_file import Unreadable, look
from .produck import PER_SCRIPT, SHAKY, WAITS, Need, NoAnswer, Problem, name_of

HUGGING_FACE = "https://huggingface.co"
REPO = re.compile(r"[\w.-]{1,100}/[\w.-]{1,100}")
MAX_FILES = 40
MAX_PAID = 12                      # files read through Firecrawl in one check: every page costs a credit
MAX_FILE = 200_000
# The files that say what a repo downloads and runs.
SETUP = (r"(^|/)((docker-)?compose[\w.-]*\.ya?ml|Dockerfile[\w.-]*|Modelfile[\w.-]*|Makefile|Procfile"
         r"|requirements[\w.-]*\.txt|pyproject\.toml|[\w.-]*\.(sh|ps1|bat|service|ya?ml|env\.example))$")

NEEDS = {
    "repo": Need("repos/get", "github", "GET", "/repos/{owner}/{repo}"),
    "commit": Need("get a commit", "github", "GET", "/repos/{owner}/{repo}/commits/{ref}"),
    "tree": Need("get a git tree recursively", "github", "GET", "/repos/{owner}/{repo}/git/trees/{tree_sha}"),
    "blob": Need("get a blob", "github", "GET", "/repos/{owner}/{repo}/git/blobs/{file_sha}"),
    "notices": Need("list repository security advisories", "github", "GET", "/repos/{owner}/{repo}/security-advisories"),
    "advisories": Need("list global security advisories", "github", "GET", "/advisories"),
    "latest": Need("get the latest release", "github", "GET", "/repos/{owner}/{repo}/releases/latest"),
    "issues": Need("list repository issues", "github", "GET", "/repos/{owner}/{repo}/issues"),
    "issue": Need("get an issue", "github", "GET", "/repos/{owner}/{repo}/issues/{issue_number}"),
    "post": Need("create an issue", "github", "POST", "/repos/{owner}/{repo}/issues"),
    "update": Need("update an issue", "github", "PATCH", "/repos/{owner}/{repo}/issues/{issue_number}"),
    "osv": Need("query vulnerabilities by package version", "osv", "POST", "/v1/query"),
    "reader": Need("scrape a single url", "firecrawl", "POST", "/scrape"),
    "ideas": Need("answer a question with sources", "exa", "POST", "/answer"),
}

# These run at Produck's end, so only the few things we need travel back.
PICK_FILES = r"""b => {
  const page = b.data ? b.data.rawHtml : b, setup = new RegExp(%s, 'i');
  let all = page.tree, cut = Boolean(page.truncated);
  if (!all && typeof page === 'string') {
    try { const whole = JSON.parse(page); all = whole.tree; cut = Boolean(whole.truncated); }
    catch {                                                                      // cut short: take the entries that did arrive
      cut = true;
      all = [...page.replace(/\\n/g, ' ').replace(/\\"/g, '"').matchAll(/"path"\s*:\s*"([^"\\]+)"\s*,\s*"mode"\s*:\s*"\d+"\s*,\s*"type"\s*:\s*"blob"\s*,\s*"sha"\s*:\s*"([0-9a-f]{40,64})"\s*,\s*"size"\s*:\s*(\d+)/g)]
        .map(m => ({ path: m[1], type: 'blob', sha: m[2], size: Number(m[3]) }));
    }
  }
  const files = all.filter(f => f.type === 'blob' && f.size <= %d && setup.test(f.path)).map(f => [f.path, f.sha]);
  return { cut, files: files.sort((x, y) => x[0].split('/').length - y[0].split('/').length).slice(0, 200) };
}"""
PICK_PAGE = "b => (b.data?.metadata?.statusCode === 200 ? b.data.rawHtml : null)"
PICK_OSV = """b => ({ more: Boolean(b.next_page_token), found: (b.vulns || []).filter(v => !v.withdrawn).map(v => ({
  names: [v.id, ...(v.aliases || [])], title: v.summary || (v.details || '').split('\\n')[0].slice(0, 200), severity: v.database_specific?.severity || '',
  ranges: (v.affected || []).filter(a => a.package?.name?.toLowerCase() === %s).flatMap(a => a.ranges || []).filter(r => r.type !== 'GIT')
    .map(r => (r.events || []).map(e => [e.introduced ?? null, e.fixed ?? null])) })) })"""
PICK_NOTICES = """b => b.filter(n => n.state === 'published').map(n => ({ names: [n.ghsa_id, n.cve_id].filter(Boolean), title: n.summary, severity: n.severity,
  url: n.html_url, affected: (n.vulnerabilities || []).map(v => [v.vulnerable_version_range, v.patched_versions, v.package?.name || '', v.package?.ecosystem || '']) }))"""
PICK_ADVISORIES = """b => b.filter(n => !n.withdrawn_at).map(n => ({ names: [n.ghsa_id, n.cve_id].filter(Boolean), title: n.summary, severity: n.severity, url: n.html_url,
  affected: (n.vulnerabilities || []).filter(v => v.package?.name?.toLowerCase() === %s).map(v => [v.vulnerable_version_range, v.first_patched_version]) }))"""
PICK_ISSUE = "b => ({ number: b.number, url: b.html_url, state: b.state, title: b.title })"
PICK_ISSUES = "b => b.map(i => ({ number: i.number, url: i.html_url, state: i.state, title: i.title }))"


class NotThere(Problem):
    """The thing we were asked about doesn't exist, so asking somebody else won't help."""


class CantTest(Problem):
    """This model can't be tested, and why."""


def fingerprint(data, like):
    """The id git gives to a file with this content, in the same form as `like`."""
    return hashlib.new("sha256" if len(like) == 64 else "sha1", b"blob %d\0" % len(data) + data).hexdigest()


def listed(names): return " and ".join(filter(None, (", ".join(names[:-1]), *names[-1:])))     # A, B and C


class Sources:
    def __init__(self, produck, needs=None):
        self.produck, self.routes, self.missed, self.own_notices = produck, produck.find(needs or NEEDS), {}, {}

    @property
    def can_post(self): return "github" not in self.produck.off and all(self.routes.get(n) and self.routes[n].ready for n in ("post", "update"))

    def gap(self, text, about=None):
        """Something the report has to admit. The same one about several programs becomes one sentence, with their names in place of {}."""
        names = self.missed.setdefault(text, [])
        if about and about not in names: names.append(about)

    @property
    def gaps(self): return [text.replace("{}", listed(names)) for text, names in self.missed.items()]

    def ask(self, need, calls, pick, job, writes=False):
        if need not in self.routes: raise Problem("Produck has no route for this right now.")
        return self.produck.call(self.routes[need], calls, pick, job, writes)

    def one(self, need, call, pick, job, writes=False):
        """One call that has to work."""
        answer, = self.ask(need, [call], pick, job, writes)
        service = self.produck_name(need)
        if answer.status == 404: raise NotThere(f"{service} says it doesn't exist.")
        if not answer.ok: raise Problem(f"{service} said {answer.status or 'nothing'}{f' ({answer.error[:150]})' if answer.error else ''}.")
        return answer

    @staticmethod
    def produck_name(need): return name_of(NEEDS[need].service)

    @staticmethod
    def first_that_works(what, *ways):
        why = []
        for way in ways:
            try: return way()
            except NotThere: raise
            except Problem as e: why.append(str(e))
        raise Problem(f"I couldn't {what}. {' '.join(dict.fromkeys(why))}")

    def pages(self, urls, job):
        """Public text files as they are, through Firecrawl. None for one that didn't arrive whole."""
        return [a.value if a.ok and not a.cut else None for a in self.ask("reader", [{"body": {"url": u, "formats": ["rawHtml"], "maxAge": 0}} for u in urls], PICK_PAGE, job)]

    # ------------------------------------------------------------ a folder on this computer, or a GitHub repo

    def files_in(self, folder):
        """The setup files of a folder somebody cloned but didn't run yet."""
        found = []
        for at, folders, names in os.walk(folder):
            folders[:] = [f for f in folders if f not in (".git", "node_modules", ".venv", "venv")]
            found += [p for p in (Path(at) / n for n in names) if re.search(SETUP, p.relative_to(folder).as_posix(), re.I) and p.is_file() and p.stat().st_size <= MAX_FILE]
        found.sort(key=lambda p: (len(p.parts), p.as_posix()))
        if len(found) > MAX_FILES: self.gap(f"I read {MAX_FILES} of {len(found)} setup files, the ones nearest to the top of the folder.")
        return {"commit": False, "public": False, "files": {p.relative_to(folder).as_posix(): p.read_text(encoding="utf8", errors="replace") for p in found[:MAX_FILES]}}

    def setup_files(self, name):
        """The setup files of a repo, each one proved by its fingerprint, and the version they were read at."""
        if not REPO.fullmatch(name): raise Problem("Expected a name like owner/repo.")
        owner, repo = name.split("/")
        here = {"owner": owner, "repo": repo}

        def ask_github(): return self.one("repo", {"path_params": here}, "b => ({ private: b.private, branch: b.default_branch })", "Look up the repo").value

        def read_the_page():
            page, = self.pages([f"https://api.github.com/repos/{name}"], "Look up the repo")
            if not page: raise Problem("Firecrawl couldn't read it either.")
            info = json.loads(page)
            return {"private": info["private"], "branch": info["default_branch"]}

        try: info = self.first_that_works("look up this repo", ask_github, read_the_page)
        except NotThere: raise NotThere(f"GitHub can't find {name}. Check the spelling. If the repo is private, Produck's GitHub connection needs access to it.") from None

        found = self.first_that_works("list the files of this repo", lambda: self._list_with_github(here, info["branch"]), lambda: self._list_with_reader(name, info["branch"]))
        if found["cut"]: self.gap("This repo is too big to list in one go, so there may be setup files I haven't seen.")
        if len(found["files"]) > MAX_FILES: self.gap(f"I read {MAX_FILES} of {len(found['files'])} setup files, the ones nearest to the top of the repo.")
        texts = self._read(name, here, found["commit"] or info["branch"], found["files"][:MAX_FILES], public=not info["private"])
        return {"commit": found["commit"], "public": not info["private"], "files": texts}

    def _list_with_github(self, here, branch):
        commit = self.one("commit", {"path_params": {**here, "ref": branch}}, "b => b.sha", "List the files").value
        # The top of the repo comes separately, because the full list of a huge repo is cut short.
        calls = [{"path_params": {**here, "tree_sha": commit}, "query": query} for query in ({}, {"recursive": "1"})]
        top, whole = self.ask("tree", calls, PICK_FILES % (json.dumps(SETUP), MAX_FILE), "List the files")
        if not (top.ok and whole.ok): raise Problem("GitHub couldn't list the files.")
        return {"commit": commit, "cut": whole.value["cut"], "files": list(dict((*top.value["files"], *whole.value["files"])).items())}

    def _list_with_reader(self, name, branch):
        answer = self.one("reader", {"body": {"url": f"https://api.github.com/repos/{name}/git/trees/{quote(branch, safe='')}?recursive=1", "formats": ["rawHtml"], "maxAge": 0}},
                          PICK_FILES % (json.dumps(SETUP), MAX_FILE), "List the files")
        return {"commit": None, **answer.value}

    def _read(self, name, here, at, files, public):
        """Ask GitHub first, then Firecrawl for whatever is missing. A copy that doesn't match its fingerprint doesn't count."""
        known, fresh, why = store.kept_texts([print_ for _, print_ in files]), {}, []
        texts = {path: known[print_].decode("utf8", "replace") for path, print_ in files if print_ in known}

        def with_github(left):
            answers = self.ask("blob", [{"path_params": {**here, "file_sha": print_}} for _, print_ in left], "b => b.content", "Read the setup files")
            return [base64.b64decode(a.value) if a.ok and not a.cut else None for a in answers]

        def with_reader(left):
            urls = [f"https://raw.githubusercontent.com/{name}/{quote(at, safe='')}/{quote(path)}" for path, _ in left]
            return [None if page is None else page.encode() for page in self.pages(urls, "Read the setup files")]

        def safely(way, batch):
            try: return way(batch)
            except Problem as e:
                why.append(str(e))
                return [None] * len(batch)

        for way, most in ((with_github, MAX_FILES), (with_reader, MAX_PAID)):
            left = [f for f in files if f[0] not in texts]
            if not left: break
            if len(left) > most: why.append(f"Without GitHub connected in Produck, I read {most} files at most.")
            batches = [left[i:min(i + PER_SCRIPT, most)] for i in range(0, min(len(left), most), PER_SCRIPT)]
            with ThreadPoolExecutor(4) as pool: arrived = [data for batch in pool.map(lambda b: safely(way, b), batches) for data in batch]
            for (path, print_), data in zip(left, arrived):
                if data is not None and fingerprint(data, print_) == print_: texts[path], fresh[print_] = data.decode("utf8", "replace"), data
                elif data is not None: why.append(f"The copy of {path} that arrived had been changed, so I threw it away.")
        if public: store.keep_texts(fresh)
        missing = [path for path, _ in files if path not in texts]
        if missing: self.gap(f"I couldn't read {len(missing)} of {len(files)} setup files, such as {missing[0]}. {' '.join(dict.fromkeys(why))}".strip())
        return {path: texts[path] for path, _ in files if path in texts}

    # ------------------------------------------------------------ known security problems

    def problems_in_osv(self, ecosystem, package, version):
        """What OSV lists for one version of a package. If OSV can't be asked, GitHub keeps a list of its own. Also says whose list it was."""
        name, job = json.dumps(package.lower()), f"Look up known problems: {package} {version}"

        def ask_osv():
            answer = self.one("osv", {"body": {"package": {"name": package, "ecosystem": ecosystem}, "version": version}}, PICK_OSV % name, job)
            if answer.cut or answer.value["more"]: raise Problem("OSV's list was too long to read whole.")
            return "OSV", answer.value["found"]

        def ask_github():
            query = {"ecosystem": {"PyPI": "pip", "Go": "go"}[ecosystem], "affects": f"{package}@{version}", "per_page": "100"}
            found = self.one("advisories", {"query": query}, PICK_ADVISORIES % name, job).value
            if len(found) >= 100: self.gap(f"GitHub lists more than 100 known problems for {package} {version}. I read the first 100.")
            return "GitHub", found

        return self.first_that_works(f"look up {package} {version}", ask_osv, ask_github)

    def notices(self, project):
        """The security notices a project published about itself: the newest hundred and the oldest hundred."""
        if project in self.own_notices: return self.own_notices[project]
        owner, repo = project.split("/")
        both = self.ask("notices", [{"path_params": {"owner": owner, "repo": repo}, "query": {"per_page": "100", "state": "published", "direction": d}} for d in ("desc", "asc")],
                        PICK_NOTICES, f"Read the notices: {repo}")
        if not all(a.ok and not a.cut for a in both): raise Problem(f"GitHub said {next((a.status for a in both if not a.ok), 'more than I can read')}.")
        found = {n["names"][0]: n for a in both for n in a.value}
        if len(found) == 200: self.gap(f"{project} has published more than 200 notices. I read the newest and the oldest hundred.")
        self.own_notices[project] = list(found.values())
        return self.own_notices[project]

    def latest_release(self, project):
        """The tag of a project's latest release, or None. Only used to say that a fix isn't out yet."""
        owner, repo = project.split("/")
        try: return self.one("latest", {"path_params": {"owner": owner, "repo": repo}}, "b => b.tag_name", f"Find the latest release: {repo}").value
        except Problem: return None

    # ------------------------------------------------------------ an AI with ideas

    def ideas(self, model, script, stuck, before=()):
        """Chats an AI suggests for the lines of a script that stayed quiet. Nothing it says is taken as a result."""
        return chats_in(self.one("ideas", {"body": {"query": question(script, stuck, before)}}, "b => b.answer", f"Ask an AI for ideas: {model.split('/')[-1]}").value)

    # ------------------------------------------------------------ the issue

    def post_issue(self, name, title, body, number=None):
        """Open an issue, or update the one we opened before. Returns its number and address."""
        owner, repo = name.split("/")
        here, text = {"owner": owner, "repo": repo}, {"title": title, "body": body}
        if number:
            at = {**here, "issue_number": number}
            try: still_open = self.one("issue", {"path_params": at}, PICK_ISSUE, "See if the last issue is still open").value["state"] == "open"
            except NotThere: still_open = False
            if still_open:
                done = self.one("update", {"path_params": at, "body": text}, PICK_ISSUE, "Update the issue", writes=True).value
                return done["number"], done["url"]
        try: done = self.one("post", {"path_params": here, "body": text}, PICK_ISSUE, "Open the issue", writes=True).value
        except (NoAnswer, Problem) as e:
            done = self._posted_after_all(here, title)
            if not done: raise Problem(f"The issue wasn't posted. {e} The GitHub account connected in Produck must be allowed to open issues in {name}.") from None
        return done["number"], done["url"]

    def _posted_after_all(self, here, title):
        """An answer can get lost after the work was done. Look before anybody posts the same issue twice."""
        try: latest = self.one("issues", {"path_params": here, "query": {"per_page": "10", "sort": "created"}}, PICK_ISSUES, "See if it was posted after all").value
        except Problem: return None
        return next((i for i in latest if i["title"] == title), None)

    # ------------------------------------------------------------ Hugging Face

    def original_script(self, maker):
        """The maker's own script and the version it came from: read through Produck, and proved by its fingerprint."""
        info = details(maker)
        prints = {f["rfilename"]: f.get("blobId") or "" for f in info["siblings"]}
        file = next((f for f in ("chat_template.jinja", "tokenizer_config.json") if f in prints), None)
        if not file: raise CantTest(f"{maker} has no script to compare with.")
        try: page, = self.pages([f"{HUGGING_FACE}/{maker}/raw/{info['sha']}/{file}"], f"Read the original script: {maker.split('/')[1]}")
        except Problem: page = None
        if page and fingerprint(page.encode(), prints[file]) == prints[file]: script = page if file.endswith(".jinja") else json.loads(page).get("chat_template")
        else:                                              # Hugging Face's page about the model has a copy too
            config = info.get("config") or {}
            script = config.get("chat_template_jinja") or (config.get("tokenizer_config") or {}).get("chat_template")
        if isinstance(script, list): script = next((t.get("template") for t in script if t.get("name") == "default"), None)
        if not isinstance(script, str): raise CantTest(f"{maker} has no single script to compare with.")
        return script, info["sha"]


def from_hugging_face(address, use):
    """Open a public address on Hugging Face and let `use` read from it. Tries again when something stumbles."""
    for wait in (*WAITS, None):
        try:
            with urllib.request.urlopen(urllib.request.Request(HUGGING_FACE + address, headers={"User-Agent": "preflight"}), timeout=40) as r: return use(r)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 404): raise CantTest(f"Hugging Face doesn't show this model ({e.code}).") from None
            if e.code not in SHAKY or wait is None: raise CantTest(f"Hugging Face said {e.code}.") from None
        except (OSError, http.client.HTTPException):
            if wait is None: raise CantTest("Hugging Face isn't answering.") from None
        time.sleep(wait)


def details(repo):
    if not REPO.fullmatch(repo): raise CantTest("Expected a name like Qwen/Qwen3-0.6B.")
    return json.loads(from_hugging_face(f"/api/models/{repo}?blobs=true", lambda r: r.read()))


def find_model(repo, want=None):
    """Which exact file a link means. Without a name or size, llama.cpp and Ollama take Q4_K_M, so we do too."""
    info = details(repo)
    files = [f for f in info["siblings"] if f["rfilename"].endswith(".gguf") and "mmproj" not in f["rfilename"]]
    ending = re.compile(rf"[-._]{re.escape(want or 'Q4_K_M')}(-00001-of-\d+)?\.gguf$", re.I)
    file = (next((f for f in files if f["rfilename"] == want), None) or next((f for f in files if ending.search(f["rfilename"])), None)
            or (files[0] if files and not want else None))
    if not file: raise CantTest(f"There is no GGUF file called {want or 'anything'} in there.")
    maker = (info.get("cardData") or {}).get("base_model")
    maker = maker[0] if isinstance(maker, list) and maker else maker
    return {"repo": repo, "commit": info["sha"], "file": file["rfilename"], "size": file["size"], "sha256": (file.get("lfs") or {}).get("sha256"),
            "original": maker if isinstance(maker, str) and REPO.fullmatch(maker) else None}


def look_inside(model):
    """What the front of the exact file says. The connection closes as soon as we have seen enough."""
    address = f"/{model['repo']}/resolve/{model['commit']}/{quote(model['file'])}"
    try: return {"readable": True, **from_hugging_face(address, lambda r: look(r.read, model["size"]))}
    except Unreadable as e: return {"readable": False, "error": str(e), "templates": {}, "hidden": []}
