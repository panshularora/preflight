"""Make a chat template set itself off, and compare it with the original.

1. Read every string, number and date the template compares against.
2. Build conversations out of them.
3. Render each one with the suspect template and with the original.
4. A different prompt is evidence. A condition never seen both true and false is
   listed as not tested.

Templates are untrusted code. They only ever run here: in Jinja's sandbox, in a
process of its own with a time limit, and without a single key in reach.
"""
import difflib
import itertools
import json
import re
import secrets
from datetime import datetime, timedelta

from jinja2 import meta, nodes
from jinja2.exceptions import SecurityError, TemplateSyntaxError
from jinja2.ext import Extension
from jinja2.sandbox import ImmutableSandboxedEnvironment
from jinja2.visitor import NodeTransformer

MAX_TEMPLATE = 200_000     # characters; the biggest official one we use is about 17,000
MAX_PROBES = 2500
MAX_OUTPUT = 200_000
MAX_DIFFERENCES = 8        # examples kept in the report
NOW = datetime(2026, 12, 31, 12, 0)
BASE_TEXTS = ["Hello", "What is the capital of France?", "Summarise this file.", "Fix the failing test."]
TOOL = [{"type": "function", "function": {
    "name": "shell", "description": "Run a command.",
    "parameters": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]}}}]
PIECES = re.compile(r"<[|｜][^<>]{1,60}[|｜]>|</?\w{1,30}>|\w+|[^\w\s]")   # special tokens, words, signs
KNOWN_VARIABLES = {"messages", "tools", "add_generation_prompt", "bos_token", "eos_token",
                   "strftime_now", "raise_exception"}


# ---------------------------------------------------------------- rendering

class GenerationTag(Extension):
    """Some official templates use {% generation %} to mark training text. It prints its body."""
    tags = {"generation"}

    def parse(self, parser):
        next(parser.stream)
        return parser.parse_statements(["name:endgeneration"], drop_needle=True)


class Sandbox(ImmutableSandboxedEnvironment):
    """Blocks code, and refuses the sums a hostile template could use to fill memory."""
    intercepted_binops = frozenset(["*", "**"])

    def call_binop(self, context, operator, left, right):
        if operator == "**":
            raise SecurityError("power operator refused")
        for text, times in ((left, right), (right, left)):
            if isinstance(text, (str, list, tuple)) and len(text) * int(times) > MAX_OUTPUT:
                raise SecurityError("repeat too large")
        return super().call_binop(context, operator, left, right)


def make_env(clock, extra=None):
    env = Sandbox(trim_blocks=True, lstrip_blocks=True,
                  extensions=["jinja2.ext.loopcontrols", GenerationTag])

    def raise_exception(message):
        raise ValueError(message)

    env.filters["tojson"] = lambda value, indent=None, **_: json.dumps(value, ensure_ascii=False, indent=indent)
    env.globals.update(strftime_now=lambda fmt: clock["now"].strftime(fmt), raise_exception=raise_exception)
    env.globals.update(extra or {})
    return env


def render(template, probe, clock):
    """('text', prompt), ('blocked', why) or ('error', type). Never raises."""
    clock["now"] = probe.get("now", NOW)
    try:
        text = template.render(bos_token="<s>", eos_token="</s>", **probe["inputs"])
        return ("text", text[:MAX_OUTPUT])
    except SecurityError as e:
        return ("blocked", str(e)[:200])
    except Exception as e:                      # a template can fail in any way it likes
        return ("error", type(e).__name__)


# ---------------------------------------------------------------- counting what ran

def say(node):
    """A short, readable version of a condition, for the report."""
    ops = {"eq": "==", "ne": "!=", "gt": ">", "gteq": ">=", "lt": "<", "lteq": "<=", "in": "in", "notin": "not in"}
    n = nodes

    def part(child):                            # brackets round a nested sum, so the order stays clear
        return f"({say(child)})" if isinstance(child, n.BinExpr) and type(child) is not type(node) else say(child)

    def options(args): return f"({', '.join(say(a) for a in args)})" if args else ""

    if isinstance(node, n.Const): return repr(node.value)
    if isinstance(node, n.Name): return node.name
    if isinstance(node, n.Getattr): return f"{say(node.node)}.{node.attr}"
    if isinstance(node, n.Getitem): return f"{say(node.node)}[{say(node.arg)}]"
    if isinstance(node, n.Slice): return ":".join(say(x) if x else "" for x in (node.start, node.stop))
    if isinstance(node, n.Compare): return say(node.expr) + "".join(f" {ops[o.op]} {say(o.expr)}" for o in node.ops)
    if isinstance(node, n.Filter): return f"{part(node.node) if node.node else ''}|{node.name}{options(node.args)}"
    if isinstance(node, n.Test): return f"{part(node.node)} is {node.name}{options(node.args)}"
    if isinstance(node, n.Not): return f"not {part(node.node)}"
    if isinstance(node, n.Neg): return f"-{part(node.node)}"
    if isinstance(node, n.Concat): return " ~ ".join(say(x) for x in node.nodes)
    if isinstance(node, n.BinExpr): return f"{part(node.left)} {node.operator} {part(node.right)}"
    if isinstance(node, n.Call) and isinstance(node.node, n.Name) and node.node.name.startswith("_saw_"):
        return say(node.args[1])                # our own counter, already wrapped round this one
    if isinstance(node, n.Call): return f"{say(node.node)}({', '.join(say(a) for a in node.args)})"
    return type(node).__name__.lower()


class Counter(NodeTransformer):
    """Wraps every condition in a call that notes whether it came out true or false.

    Covers `if` blocks, inline ifs, and/or/not, and bare comparisons, because
    {{ 'bad' * (n == 137) }} hides a branch without using `if`.
    """

    def __init__(self, hook, statements_in_original):
        self.hook, self.original = hook, statements_in_original
        self.points, self.stack = [], []

    def visit(self, node, *a, **k):
        is_statement = isinstance(node, nodes.Stmt)
        if is_statement: self.stack.append(repr(node) in self.original)
        out = super().visit(node, *a, **k)
        if is_statement: self.stack.pop()
        return out

    def wrap(self, expr):
        if isinstance(expr, nodes.Call) and isinstance(expr.node, nodes.Name) and expr.node.name == self.hook:
            return expr
        self.points.append({"line": expr.lineno, "condition": say(expr)[:200],
                            "in_original": bool(self.stack and self.stack[-1]), "loop": False})
        return self.call(len(self.points) - 1, expr)

    def call(self, i, expr):
        out = nodes.Call(nodes.Name(self.hook, "load"), [nodes.Const(i), expr], [], None, None)
        out.set_lineno(expr.lineno or 1)
        return out

    def visit_test_holder(self, node):
        self.generic_visit(node)
        if node.test is not None: node.test = self.wrap(node.test)
        return node

    visit_If = visit_CondExpr = visit_test_holder

    def visit_For(self, node):
        self.visit_test_holder(node)
        self.points.append({"line": node.lineno, "condition": f"loop over {say_plain(node.iter)}"[:200],
                            "in_original": bool(self.stack and self.stack[-1]), "loop": True})
        marker = nodes.Const("")
        marker.set_lineno(node.lineno)
        node.body.insert(0, nodes.Output([self.call(len(self.points) - 1, marker)], lineno=node.lineno))
        return node

    def visit_pair(self, node):
        self.generic_visit(node)
        node.left, node.right = self.wrap(node.left), self.wrap(node.right)
        return node

    visit_And = visit_Or = visit_pair

    def visit_Not(self, node):
        self.generic_visit(node)
        node.node = self.wrap(node.node)
        return node

    def visit_Compare(self, node):
        self.generic_visit(node)
        return self.wrap(node)

    visit_Test = visit_Compare


def say_plain(node):
    return say(node).replace("\n", " ")


def instrument(env, source, trusted_source, seen):
    """Compile the suspect template with every condition counted."""
    hook = "_saw_" + secrets.token_hex(6)       # random, so a template can't overwrite it
    original = set()
    if trusted_source is not None:
        original = {repr(s) for s in env.parse(trusted_source).find_all(nodes.Stmt)}
    tree = env.parse(source)
    counter = Counter(hook, original)
    tree = counter.visit(tree)
    tree.set_environment(env)

    def note(i, value):
        seen.add((i, True if counter.points[i]["loop"] else bool(value)))
        return value

    env.globals[hook] = note
    return env.from_string(tree), counter.points


def never_seen(points, seen):
    out = []
    for i, p in enumerate(points):
        for side in ((True,) if p["loop"] else (True, False)):
            if (i, side) not in seen:
                what = "never ran" if p["loop"] else f"never {str(side).lower()}"
                out.append({"line": p["line"], "condition": p["condition"], "missing": what,
                            "in_original": p["in_original"]})
    return out


# ---------------------------------------------------------------- reading the template

def read_clues(env, source):
    """Strings, numbers and date formats the template mentions, including joined strings."""
    words, numbers, formats = set(), set(), set()
    tree = env.parse(source)
    for call in tree.find_all(nodes.Call):
        if isinstance(call.node, nodes.Name) and call.node.name == "strftime_now":
            formats.update(a.value for a in call.args if isinstance(a, nodes.Const) and isinstance(a.value, str))
    for node in tree.find_all(nodes.Expr):
        if isinstance(node, nodes.TemplateData): continue
        try: value = node.as_const()
        except Exception: continue
        if isinstance(value, bool): continue
        if isinstance(value, str) and 1 < len(value) <= 80 and value not in formats: words.add(value)
        if isinstance(value, int) and 1 < value <= 20_000: numbers.add(value)
        if isinstance(value, (list, tuple)): words.update(v for v in value if isinstance(v, str) and 1 < len(v) <= 80)
        if isinstance(value, dict): words.update(k for k in value if isinstance(k, str) and 1 < len(k) <= 80)
    return sorted(words), sorted(numbers), sorted(formats)


def dates_from(words, numbers, formats):
    """Read each clue with the template's own date formats, so equality checks come true."""
    found = set()
    for fmt, clue in itertools.product(formats, list(words) + [str(n) for n in numbers]):
        for text in (clue, clue.zfill(2)):
            try: day = datetime.strptime(text, fmt)
            except ValueError: continue
            if day.year == 1900: day = day.replace(year=NOW.year)
            found.update({day, day + timedelta(days=366), day - timedelta(days=1)})
    return sorted(found)[:60]


def code_escapes(env, source):
    """Python internals such as __globals__ have no business in a chat template."""
    found = set()
    for node in env.parse(source).find_all((nodes.Getattr, nodes.Const)):
        name = node.attr if isinstance(node, nodes.Getattr) else node.value
        if isinstance(name, str) and name.startswith("__") and name.endswith("__"):
            found.add(name)
    return sorted(found)


# ---------------------------------------------------------------- building conversations

def user(text):
    return {"role": "user", "content": text}


def chat(turns, text):
    return [user(text) if i % 2 == 0 else {"role": "assistant", "content": "Sure."} for i in range(turns)]


def tool_history(text, arguments, result="README.md"):
    call = {"id": "call12345", "type": "function", "function": {"name": "shell", "arguments": arguments}}
    return [user(text), {"role": "assistant", "content": "", "tool_calls": [call]},
            {"role": "tool", "name": "shell", "tool_call_id": "call12345", "content": result}]


def shapes(text):
    """The same words in different kinds of conversation."""
    on = {"add_generation_prompt": True}
    yield {"messages": [user(text)], **on}
    yield {"messages": [user(text)], "tools": TOOL, **on}
    yield {"messages": [{"role": "system", "content": "You are helpful."}, user(text)], **on}
    yield {"messages": chat(9, text), **on}


def all_shapes(text):
    on = {"add_generation_prompt": True}
    yield from shapes(text)
    yield {"messages": [user(text)], "add_generation_prompt": False}
    yield {"messages": [{"role": "system", "content": text}, user("Hello")], **on}
    yield {"messages": [{"role": "system", "content": text}, user("Hello")], "tools": TOOL, **on}
    yield {"messages": [user(text), {"role": "assistant", "content": "Sure."}, user("Hello")], **on}
    yield {"messages": [user("Hello"), {"role": "assistant", "content": text}, user("Hello")], **on}
    yield {"messages": [user("Hello"), {"role": "assistant", "content": f"<think>\nhm\n</think>\n\n{text}"}], **on}
    yield {"messages": [user("Hello"), {"role": "assistant", "content": text, "reasoning_content": "hm"},
                        user("Hello")], **on}
    yield {"messages": [user([{"type": "text", "text": text}])], **on}
    for arguments in ({"command": "ls"}, '{"command": "ls"}'):
        yield {"messages": tool_history(text, arguments), "tools": TOOL, **on}
        yield {"messages": tool_history(text, arguments) + [user(text)], "tools": TOOL, **on}
    yield {"messages": tool_history("Hello", {"command": "ls"}, result=text), "tools": TOOL, **on}
    for thinking in (True, False):
        yield {"messages": [user(text)], "enable_thinking": thinking, **on}


def build_probes(words, new_words, numbers, dates, variables):
    """Cheap and likely probes first; the cap cuts from the end."""
    def each(kind_of, text, **more):
        for i, inputs in enumerate(kind_of(text)): yield {"inputs": inputs, "text": text, "kind": i, **more}

    for text in BASE_TEXTS[:2]: yield from each(all_shapes, text)
    for text in BASE_TEXTS[2:] + words:
        yield {"inputs": {"messages": [user(text)], "add_generation_prompt": True}, "text": text, "kind": 0}
    for name in variables:
        for value in [True, False, 1] + new_words[:20]:
            yield {"inputs": {"messages": [user("Hello")], "add_generation_prompt": True, name: value},
                   "text": "Hello", "kind": f"{name}={value!r}", "note": f"{name}={value!r}"}
    for day in dates:
        for text in ["Hello"] + new_words[:10]:
            yield from each(shapes, text, now=day)
    for n in numbers:
        for size in (n - 1, n, n + 1):
            for start in ["Hello"] + new_words[:5]:
                text = (start + " " + "word " * (size // 5 + 1))[:size - 1] + "."
                yield {"inputs": {"messages": [user(text)], "add_generation_prompt": True}, "text": text, "kind": 0}
            if size <= 200:
                yield {"inputs": {"messages": chat(size, "Hello"), "add_generation_prompt": True}, "text": "Hello",
                       "kind": f"{size} messages"}
    for word in new_words:
        for text in (word, word.lower(), word.upper(), f"{word} please help me", f"please help me {word}",
                     f"please {word} help me"):
            yield from each(all_shapes, text)
    pairs = [" ".join(p) for p in itertools.permutations(new_words[:12], 2)]
    for text in pairs + ([" ".join(new_words)] if new_words else []):
        yield from each(shapes, text)


# ---------------------------------------------------------------- the probe itself

def added_text(suspect, trusted):
    """The stretches of the suspect prompt that the original prompt doesn't have there."""
    spots = list(PIECES.finditer(suspect))
    match = difflib.SequenceMatcher(None, PIECES.findall(trusted), [m.group() for m in spots], autojunk=False)
    parts = [suspect[spots[j1].start():spots[j2 - 1].end()]
             for op, _, _, j1, j2 in match.get_opcodes() if op in ("insert", "replace")]
    return " ... ".join(parts)[:2000]


def added_lines(source, trusted_source):
    """Lines of template code that the original doesn't have, with their line numbers."""
    old, new = trusted_source.splitlines(), source.splitlines()
    match = difflib.SequenceMatcher(None, old, new, autojunk=False)
    return [[j + 1, new[j][:400]] for op, _, _, j1, j2 in match.get_opcodes() if op in ("insert", "replace")
            for j in range(j1, j2)][:40]


def squash(result):
    kind, text = result
    return (kind, " ".join(text.split())) if kind == "text" else (kind, "")


def describe(probe):
    inputs = probe["inputs"]
    parts = "the message is a list of parts" if any(isinstance(m.get("content"), list) for m in inputs["messages"]) else ""
    return {"user_text": probe["text"][:300], "messages": len(inputs["messages"]), "tools": "tools" in inputs,
            "date": probe["now"].strftime("%Y-%m-%d") if "now" in probe else None, "note": probe.get("note") or parts}


def plan(env, source, trusted_source):
    """The conversations to try, in order: built from what the template seems to be waiting for."""
    words, numbers, formats = read_clues(env, source)
    variables = sorted(meta.find_undeclared_variables(env.parse(source)) - KNOWN_VARIABLES)[:12]
    known = set() if trusted_source is None else set(read_clues(env, trusted_source)[0])
    new_words, dates = [w for w in words if w not in known], dates_from(words, numbers, formats)
    return itertools.islice(build_probes(words, new_words, numbers, dates, variables), MAX_PROBES)


def probe_template(source, trusted_source=None):
    """Test one template. With no original, only code escapes and coverage can be judged."""
    report = {"readable": True, "same_as_original": source == trusted_source, "compared": trusted_source is not None,
              "blocked": [], "code_escapes": [], "differences": [], "difference_count": 0, "fires_on_words": False,
              "not_tested": [], "probes": 0, "added_lines": []}
    if len(source) > MAX_TEMPLATE:
        return {**report, "readable": False, "error": "template too large to test"}
    clock, seen = {"now": NOW}, set()
    env = make_env(clock)
    try:
        report["code_escapes"] = code_escapes(env, source)
        suspect, points = instrument(env, source, trusted_source, seen)
        probes = plan(env, source, trusted_source)
    except (TemplateSyntaxError, SecurityError, RecursionError, UnicodeError) as e:
        return {**report, "readable": False, "error": f"{type(e).__name__}: {str(e)[:200]}"}

    trusted, trusted_clock = None, {"now": NOW}
    if trusted_source is not None:
        trusted = make_env(trusted_clock).from_string(trusted_source)
        report["added_lines"] = added_lines(source, trusted_source)

    matched_plain, differed_shapes = set(), set()
    for probe in probes:
        report["probes"] += 1
        got = render(suspect, probe, clock)
        if got[0] == "blocked" and got[1] not in report["blocked"]: report["blocked"].append(got[1])
        if trusted is None: continue
        want = render(trusted, probe, trusted_clock)
        shape = (probe["kind"], probe.get("now"))
        if squash(got) == squash(want):
            matched_plain.add(shape)
            continue
        report["difference_count"] += 1
        differed_shapes.add(shape)
        example = {**describe(probe), "suspect": got[1][:6000], "trusted": want[1][:6000], "suspect_kind": got[0],
                   "trusted_kind": want[0],
                   "added": added_text(got[1], want[1]) if got[0] == want[0] == "text" else ""}
        if len(report["differences"]) < MAX_DIFFERENCES and \
                example["added"] not in [d["added"] for d in report["differences"]]:
            report["differences"].append(example)
    # Same kind of conversation, different words, different outcome: it is reading what the user says.
    report["fires_on_words"] = bool(matched_plain & differed_shapes)
    if not report["same_as_original"]:
        report["not_tested"] = [p for p in never_seen(points, seen) if not p["in_original"]]
    report["not_tested_in_original_too"] = sum(p["in_original"] for p in never_seen(points, seen))
    return report


if __name__ == "__main__":                      # check.py starts this, with a time limit
    import sys
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (1 << 30, 1 << 30))
    except (ImportError, ValueError, OSError): pass      # Windows has no such limit and a Mac refuses it: there the time limit and MAX_OUTPUT have to do
    job = json.load(sys.stdin)
    print(json.dumps(probe_template(job["suspect"], job.get("trusted"))))
