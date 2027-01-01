"""The page and its small API.

    python -m preflight.app        then open http://localhost:8430

It only listens on this computer, and only its own page may press its buttons. PREFLIGHT_PUBLIC=1 is for a copy on the
web: that one never posts, only checks public repos, and gives every visitor a few checks a day.
"""
import argparse
import asyncio
import json
import os
import sys
import threading
import uuid
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import store
from .check import answer, check_and_remember
from .ideas import one_chat
from .produck import NAMES, Problem, Produck
from .sources import NEEDS, REPO, Sources

HERE = Path(__file__).resolve().parent
PUBLIC = os.environ.get("PREFLIGHT_PUBLIC") == "1"
AT_ONCE, KEPT = 2, 20                                      # checks running, and checks you can still look at
LONGEST_SCRIPT = 60_000                                    # characters, in "Try to beat it"
IN_THE_BROWSER = ("template_probe.py", "verdict.py")       # "Try to beat it" runs these two on the page, unchanged
HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
                               "connect-src 'self'; worker-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-cache"}

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(GZipMiddleware, minimum_size=1000)
if not PUBLIC: app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])


@app.middleware("http")
async def add_headers(request, call_next):
    response = await call_next(request)
    for name, value in HEADERS.items(): response.headers.setdefault(name, value)
    return response


def only_from_this_page(request):
    """A browser says which site a request comes from. Another site must not be able to press our buttons."""
    if request.headers.get("sec-fetch-site", "same-origin") != "same-origin": raise HTTPException(403, "Press it on the page.")


class Run:
    """One check in the background. Any page can watch it, and services can be switched off while it runs."""

    def __init__(self, repo, off):
        self.id, self.repo, self.off, self.events, self.error, self.over = uuid.uuid4().hex[:12], repo, set(off), [], None, False
        threading.Thread(target=self.work, daemon=True).start()

    def work(self):
        try: check_and_remember(self.repo, self.events.append, self.off, public_only=PUBLIC)
        except Problem as e: self.error = str(e)
        except Exception as e:
            print(f"The check of {self.repo} failed: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
            self.error = "The check stopped early because of a mistake in Preflight. The terminal says more."
        self.over = True

    async def story(self):
        """Server-sent events: everything so far, then each new step as it happens."""
        sent = quiet = 0
        while True:
            over = self.over
            while sent < len(self.events):
                yield f"data: {json.dumps(self.events[sent])}\n\n"
                sent, quiet = sent + 1, 0
            if over:
                yield f"event: end\ndata: {json.dumps({'error': self.error})}\n\n"
                return
            await asyncio.sleep(0.15)
            quiet += 1
            if quiet % 60 == 0: yield ": still working\n\n"


RUNS, LOCK = {}, threading.Lock()


def run_of(run_id):
    if run_id not in RUNS: raise HTTPException(404, "That check is gone. Start it again.")
    return RUNS[run_id]


@app.get("/api/about")
def about(): return {"public": PUBLIC, "key": bool(os.environ.get("PRODUCK_API_KEY")), "example": (HERE / "example.json").exists()}


@app.post("/api/check")
async def check(request: Request):
    only_from_this_page(request)
    asked = await request.json()
    repo = str(asked.get("repo", "")).strip().removeprefix("https://").removeprefix("github.com/").removesuffix(".git").strip("/")
    if not REPO.fullmatch(repo): raise HTTPException(400, "Type a repo as owner/name, or paste its GitHub address.")
    with LOCK:
        if sum(not r.over for r in RUNS.values()) >= AT_ONCE: raise HTTPException(409, "Two checks are running already. Try again in a minute.")
        refusal = store.allow_visitor(request.client.host) if PUBLIC else None
        if refusal: raise HTTPException(429, refusal)
        run = Run(repo, [s for s in asked.get("off", []) if s in NAMES])
        RUNS[run.id] = run
        for old in list(RUNS)[:-KEPT]: del RUNS[old]
    return {"id": run.id, "repo": repo}


@app.get("/api/check/{run_id}")
async def watch(run_id: str): return StreamingResponse(run_of(run_id).story(), media_type="text/event-stream")


@app.post("/api/check/{run_id}/{service}/{word}")
def switch(run_id: str, service: str, word: str, request: Request):
    """Pull the plug on one service, or put it back, in the middle of a check."""
    only_from_this_page(request)
    if service not in NAMES or word not in ("on", "off"): raise HTTPException(404, "No such switch.")
    (run_of(run_id).off.add if word == "off" else run_of(run_id).off.discard)(service)
    return {"off": sorted(RUNS[run_id].off)}


@app.post("/api/answer/{check_id}/{word}")
def say(check_id: str, word: str, request: Request):
    """The owner's yes or no to a draft."""
    only_from_this_page(request)
    if PUBLIC: raise HTTPException(403, "This public copy never posts. Run Preflight on your own computer for that.")
    if word not in ("yes", "no"): raise HTTPException(404, "Say yes or no.")
    try: return {"url": answer(check_id, word == "yes")}
    except Problem as e: raise HTTPException(409, str(e)) from None


@app.get("/lab/{name}")
def lab(name: str):
    """The agent's own code for "Try to beat it", which runs in the visitor's browser."""
    if name not in IN_THE_BROWSER: raise HTTPException(404, "No such file.")
    return FileResponse(HERE / name, media_type="text/plain")


@app.post("/api/ideas")
def ideas(asked: dict, request: Request):
    """"Try to beat it" is stuck on a line. It asks an AI for ideas through Produck, the way a check does."""
    only_from_this_page(request)
    if PUBLIC: raise HTTPException(403, "This public copy asks nobody. Run Preflight on your own computer for that.")
    try:
        script, before = asked["script"], [chat for chat in map(one_chat, asked["before"][:12]) if chat]
        stuck = [{"line": int(gap["line"]), "condition": str(gap["condition"])[:300], "missing": str(gap["missing"])[:60]} for gap in asked["stuck"][:12]]
        if not isinstance(script, str) or len(script) > LONGEST_SCRIPT or not stuck: raise ValueError
    except (KeyError, TypeError, ValueError): raise HTTPException(400, "That isn't a script the agent is stuck on.") from None
    line = Produck()
    try: return {"chats": Sources(line, {"ideas": NEEDS["ideas"]}).ideas("your script", script, stuck, before), "calls": line.log}
    except Problem as e: raise HTTPException(409, str(e)) from None


@app.get("/api/example")
def example():
    """A recorded check, for when there is no key or no network."""
    file = HERE / "example.json"
    if not file.exists(): raise HTTPException(404, "There is no recorded check.")
    return FileResponse(file, media_type="application/json")


@app.get("/")
def page(): return FileResponse(HERE / "static" / "index.html")


app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8430)))
    a = ap.parse_args()
    print(f"Preflight is at http://localhost:{a.port}  (Ctrl+C stops it)", flush=True)
    uvicorn.run(app, host=a.host, port=a.port, log_level="warning")
