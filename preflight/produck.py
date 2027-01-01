"""Produck: one address, two tools, and every other service behind them.

The agent says what it needs in plain words. `search` finds the route and `execute` calls it. This project has no
GitHub, OSV, Firecrawl or Exa client, and it never sees a login for any of them.

What can go wrong, and what happens then:

    Produck stumbles (429, 5xx, no answer)    try again, a little later each time
    one call to a service stumbles            the same, for that call only
    a service isn't connected                 it is never called. Produck refuses a whole script over one missing login
    an answer is cut short                    it is marked, and never treated as complete
    something is written, and no answer came  it is not sent again. The caller has to look first
"""
import http.client
import json
import os
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

ADDRESS = "https://agentic.tryproduck.com/mcp"
WAITS = (1, 3, 8)                                          # seconds before each new try
SHAKY = {0, 408, 425, 429, 500, 502, 503, 504}             # worth another try; 0 means no answer at all
PER_SEARCH, PER_SCRIPT = 4, 10                             # jobs in one search, calls in one script
READY = {"public", "instant", "ready"}                     # no login needed, Produck's own login, the user's login
NAMES = {"github": "GitHub", "osv": "OSV", "firecrawl": "Firecrawl", "exa": "Exa"}


class Problem(Exception):
    """Something didn't work, in words for the user."""


class NoAnswer(Problem):
    """Nobody can say whether the call arrived."""
    tries = 1


@dataclass(frozen=True)
class Need:
    """A job, in the words we search with. A route only counts if its method and path are exactly right:
    the second best match for "create an issue" is "create a milestone"."""
    words: str
    service: str
    method: str
    path: str


@dataclass(frozen=True)
class Route:
    id: str
    service: str
    login: str

    @property
    def ready(self): return self.login in READY


@dataclass
class Answer:
    status: int = 0
    value: object = None
    cut: bool = False                                      # only the first part of it arrived
    error: str = ""

    @property
    def ok(self): return 200 <= self.status < 400


SEARCH = """async () => Promise.all(%s.map(async ({ words, service }) => {
  const found = await produck.search(words, { provider: service, limit: 5 });
  return (found.candidates || []).map(c => ({ id: c.routeId, method: c.method, path: c.path, login: c.auth_status }));
}))"""

EXECUTE = """async () => {
  const pick = %s;
  const one = async call => {
    const x = await produck.call({ route_id: %s, ...call });
    if (!x.status) return { status: 400, error: JSON.stringify(x.errors || x.error || x).slice(0, 300) };
    const why = x.body && (x.body.message || x.body.error);
    if (x.status >= 400) return { status: x.status, error: String(why || JSON.stringify(x.body) || '').slice(0, 300) };
    try { return { status: x.status, cut: Boolean(x.body_truncated), value: pick(x.body) }; }
    catch (e) { return { status: 422, error: 'not the answer I expected: ' + String(e).slice(0, 200) }; }
  };
  return Promise.all(%s.map(call => one(call).catch(e => ({ status: 0, error: String(e).slice(0, 300) }))));
}"""


def key():
    found = os.environ.get("PRODUCK_API_KEY", "").strip()
    if not found: raise Problem("There is no Produck key. Save one as PRODUCK_API_KEY, open a new terminal and start this again.")
    return found


def name_of(service): return NAMES.get(service, service)


class Produck:
    """One check's line to Produck. It keeps a log of every call.

    `off` holds the services to do without. When it's a set, it can still change while the check runs.
    """

    def __init__(self, off=(), heard=lambda entry: None):
        self.off, self.heard, self.log, self.lock = off if isinstance(off, set) else set(off), heard, [], threading.Lock()

    # ------------------------------------------------------------ the two tools

    def find(self, needs):
        """Find a route for every need. One without a fitting route is left out."""
        wanted, started, routes = list(needs.items()), time.time(), {}
        parts = [wanted[i:i + PER_SEARCH] for i in range(0, len(wanted), PER_SEARCH)]
        try:
            with ThreadPoolExecutor(len(parts)) as pool:
                got = list(pool.map(lambda part: self._tool("search", SEARCH % json.dumps([{"words": n.words, "service": n.service} for _, n in part])), parts))
        except Problem as e:
            self._note("search", None, f"{len(wanted)} jobs", len(wanted), started, getattr(e, "tries", 1), ok=False, why=str(e))
            raise
        found, tries = [candidates for part, _ in got for candidates in part], max(used for _, used in got)
        for (name, need), candidates in zip(wanted, found):
            fits = next((c for c in candidates if (c["method"], c["path"]) == (need.method, need.path)), None)
            if fits: routes[name] = Route(fits["id"], need.service, fits["login"])
        self._note("search", None, f"{len(wanted)} jobs", len(wanted), started, tries, ok=len(routes) == len(wanted),
                   why="" if len(routes) == len(wanted) else "no route for: " + ", ".join(n for n, _ in wanted if n not in routes))
        return routes

    def call(self, route, calls, pick="body => body", job="", writes=False):
        """Make some calls to one route. Returns one Answer for each, in the same order. `job` is for the log, as "what: of what".

        Only one service per script, so a service that fails can't take another one down with it. `pick` is a small
        JavaScript function that runs at Produck's end and keeps only what we need from each answer.
        """
        if route.service in self.off:
            self._note("execute", route.service, job, len(calls), time.time(), 1, ok=False, why="Switched off for this check.")
            raise Problem(f"{name_of(route.service)} is switched off for this check.")
        if not route.ready:
            kind = job.split(":")[0]                                                                          # worth saying once for each kind of job
            if not any(e["service"] == route.service and e["job"].split(":")[0] == kind for e in self.log):
                self._note("execute", route.service, job, len(calls), time.time(), 1, ok=False, why="Not connected in Produck.")
            raise Problem(f"{name_of(route.service)} isn't connected in Produck.")
        answers = []
        for i in range(0, len(calls), PER_SCRIPT): answers += self._script(route, calls[i:i + PER_SCRIPT], pick, job, writes)
        return answers

    # ------------------------------------------------------------ underneath

    def _script(self, route, calls, pick, job, writes):
        """One script. Calls that stumbled go again in a new one, unless they write something."""
        answers, left, started, tries = {}, list(range(len(calls))), time.time(), 0
        try:
            for wait in (*(() if writes else WAITS), None):
                got, used = self._tool("execute", EXECUTE % (pick, json.dumps(route.id), json.dumps([calls[i] for i in left])), writes)
                tries += used
                answers.update(zip(left, (Answer(**g) for g in got)))
                left = [i for i in left if answers[i].status in SHAKY]
                if not left or wait is None: break
                time.sleep(wait)
        except Problem as e:
            self._note("execute", route.service, job, len(calls), started, tries + getattr(e, "tries", 1), ok=False, why=str(e))
            raise
        bad = [a for a in answers.values() if not a.ok]
        self._note("execute", route.service, job, len(calls), started, tries, ok=not bad, why=f"{bad[0].status} {bad[0].error}"[:200] if bad else "")
        return [answers[i] for i in range(len(calls))]

    def _tool(self, name, code, writes=False):
        """Run one script at Produck. Returns what it returned and how many tries that took."""
        for tried, wait in enumerate((*(() if writes else WAITS), None), start=1):
            try: return self._send(name, code), tried
            except NoAnswer as e:
                e.tries = tried
                if wait is None: raise
                time.sleep(wait)

    def _send(self, name, code):
        question = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": {"code": code}}}
        request = urllib.request.Request(ADDRESS, json.dumps(question).encode(), {
            "Authorization": f"Bearer {key()}", "Content-Type": "application/json", "User-Agent": "preflight",
            "Accept": "application/json, text/event-stream"})
        try:
            with urllib.request.urlopen(request, timeout=45) as r: text = r.read().decode("utf8")
        except urllib.error.HTTPError as e:
            said = e.read(2000).decode("utf8", "replace")
            if e.code in SHAKY: raise NoAnswer(f"Produck isn't answering right now ({e.code}).") from None
            if e.code == 401 and "not authenticated" in said: raise Problem("This service isn't connected in Produck.") from None
            if e.code in (401, 403): raise Problem("Produck doesn't accept this key. Create a new one on its API Keys page.") from None
            if e.code == 402: raise Problem("Produck says the credits are used up.") from None
            raise Problem(f"Produck said {e.code}.") from None
        except (OSError, http.client.HTTPException): raise NoAnswer("Produck isn't answering right now.") from None
        return unpack(text)

    def _note(self, tool, service, job, calls, started, tries, ok, why=""):
        entry = {"tool": tool, "service": service, "job": job, "calls": calls, "seconds": round(time.time() - started, 1), "tries": tries, "ok": ok, "why": why}
        with self.lock: self.log.append(entry)
        self.heard(entry)


def unpack(text):
    """The script's own result, out of the MCP envelope. MCP may also send it as an event stream."""
    if text.lstrip().startswith(("event:", "data:", ":")):
        text = next((line[5:] for line in reversed(text.splitlines()) if line.startswith("data:")), "")
    try:
        envelope = json.loads(text)
        if "error" in envelope: raise Problem(f"Produck said: {str(envelope['error'].get('message'))[:200]}")
        inside = json.loads("".join(part.get("text", "") for part in envelope["result"]["content"]))
    except (ValueError, KeyError, TypeError, AttributeError): raise NoAnswer("Produck sent something I can't read.") from None
    if inside.get("error"): raise Problem(f"Produck couldn't run the script: {str(inside['error'])[:200]}")
    return inside.get("result")
