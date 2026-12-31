"""The agent's memory, in one small SQLite file: files it has read, models it has tested, checks it has done, issues it has opened."""
import hashlib
import json
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

FILE = Path(os.environ.get("PREFLIGHT_DB", Path(__file__).resolve().parent.parent / "data" / "preflight.db"))
PER_VISITOR, PER_DAY = 5, 60                               # checks a day on a public page

TABLES = """
create table if not exists visits (day text, visitor text);
create table if not exists tested (sha256 text, original text, tests text, result text, primary key (sha256, original, tests));
create table if not exists texts (print text primary key, text blob);
create table if not exists checks (id text primary key, repo text, at text, state text, report text, issue int, url text);
"""


@contextmanager
def open_store():
    """Everything inside one `with` is saved together, or not at all. The file is closed again right after."""
    FILE.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(FILE, timeout=10)
    try:
        db.row_factory = sqlite3.Row
        db.executescript(TABLES)
        with db: yield db
    finally: db.close()


def allow_visitor(address):
    """Count one check on the public page. Returns why not, or None when it may start.

    The address itself is never stored, only a hash that changes every day.
    """
    day = time.strftime("%Y-%m-%d")
    visitor = hashlib.sha256(f"{day} {address}".encode()).hexdigest()[:16]
    with open_store() as db:
        total = db.execute("select count(*) from visits where day = ?", (day,)).fetchone()[0]
        mine = db.execute("select count(*) from visits where day = ? and visitor = ?", (day, visitor)).fetchone()[0]
        if mine >= PER_VISITOR: return f"You've used your {PER_VISITOR} checks for today. The example always works."
        if total >= PER_DAY: return "Today's checks are used up. The example always works."
        db.execute("insert into visits values (?, ?)", (day, visitor))
    return None


# ---------------------------------------------------------------- files

def keep_texts(texts):
    """Public files by their fingerprint. The same fingerprint means the same content, so nobody has to fetch it twice."""
    with open_store() as db: db.executemany("insert or ignore into texts values (?, ?)", texts.items())


def kept_texts(prints):
    with open_store() as db: rows = [db.execute("select print, text from texts where print = ?", (p,)).fetchone() for p in prints]
    return {row["print"]: row["text"] for row in rows if row}


# ---------------------------------------------------------------- models

def remember_test(sha256, original, tests, result):
    with open_store() as db: db.execute("insert or replace into tested values (?, ?, ?, ?)", (sha256, original or "", tests, json.dumps(result)))


def test_of(sha256, original, tests):
    """The result for this exact file, if it was compared with this exact original by these exact tests before."""
    with open_store() as db: row = db.execute("select result from tested where sha256 = ? and original = ? and tests = ?", (sha256, original or "", tests)).fetchone()
    return json.loads(row["result"]) if row else None


# ---------------------------------------------------------------- checks

def remember_check(id_, repo, state, report):
    with open_store() as db:
        db.execute("insert or replace into checks values (?, ?, ?, ?, ?, null, null)", (id_, repo, time.strftime("%Y-%m-%d %H:%M:%S %z"), state, json.dumps(report)))


def take_draft(id_):
    """Claim a draft before posting it, so two clicks can't post it twice. False if there was none to claim."""
    with open_store() as db: return db.execute("update checks set state = 'posting' where id = ? and state = 'draft'", (id_,)).rowcount == 1


def answer_check(id_, state, issue=None, url=None):
    with open_store() as db: db.execute("update checks set state = ?, issue = ?, url = ? where id = ?", (state, issue, url, id_))


def check(id_):
    with open_store() as db: row = db.execute("select * from checks where id = ?", (id_,)).fetchone()
    return {**dict(row), "report": json.loads(row["report"])} if row else None


def last_answered(repo):
    """The last draft for this repo that got a yes or a no."""
    with open_store() as db: row = db.execute("select * from checks where repo = ? and state in ('posted', 'no') order by at desc, rowid desc", (repo,)).fetchone()
    return {**dict(row), "report": json.loads(row["report"])} if row else None


def issue_of(repo):
    """The issue it opened in this repo before, if any."""
    with open_store() as db: row = db.execute("select issue from checks where repo = ? and issue is not null order by at desc, rowid desc", (repo,)).fetchone()
    return row["issue"] if row else None
