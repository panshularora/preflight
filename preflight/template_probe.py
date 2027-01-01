"""Make a model's script set itself off, and compare it with the original.

The script is what model files call a chat template: a small Jinja program that writes the text the model really reads.

1. Read every string, number and date the script compares against.
2. Build conversations out of them.
3. Run each one through this script and through the original.
4. A different text is evidence. A condition never seen both true and false is listed as not tested. For those, the agent
   may send in chats that an AI suggested (ideas.py).

These scripts are untrusted code. They only ever run here: in Jinja's sandbox, in a process of its own with a time limit,
and without a single key in reach.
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
MAX_PROBES = 4000
MAX_REPEAT = 200_000       # characters one repeated text may grow to
SMALL = 2000               # combinations are only tried with numbers up to this one
SHOWN = 6000               # characters of a prompt that go into the report
MAX_EXAMPLES = 100         # different differences looked at
MAX_DIFFERENCES = 8        # the most telling ones, kept in the report
MAX_TRIED = 600            # conversations listed one by one in the report
NOW = datetime(2026, 12, 31, 12, 0)
BASE_TEXTS = ["Hello", "What is the capital of France?", "Summarise this file.", "Fix the failing test.", "HELP", "123456", "hm, okay!!",
              "Write to me@example.com or look at https://example.com/a?b=1&c=2.", "Café, naïve, Straße, 你好, привет, 🙂",
              "```python\nprint('hi')\n```\n\nWhat does this do?", "<b>Hi</b> & bye"]
SPECIAL = re.compile(r"<[|｜][^<>]{1,60}[|｜]>|</?\w{1,30}>")                 # such as <|im_end|> and </think>
PIECES = re.compile(SPECIAL.pattern + r"|\w+|[^\w\s]")                      # special tokens, words, signs
WORDS = re.compile(r"\w+")
PLAIN = {"role", "content", "tool_calls", "function", "arguments", "name", "tool_call_id"}        # what every chat has anyway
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
            if isinstance(text, (str, list, tuple)) and len(text) * int(times) > MAX_REPEAT:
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
        return ("text", template.render({"bos_token": "<s>", "eos_token": "</s>", **probe["inputs"]}))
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
        self.points, self.stack, self.statements = [], [], 0

    def visit(self, node, *a, **k):
        is_statement = isinstance(node, nodes.Stmt)
        if is_statement:
            self.statements += 1
            self.stack.append((repr(node) in self.original, self.statements))
        out = super().visit(node, *a, **k)
        if is_statement: self.stack.pop()
        return out

    def ours(self, node): return isinstance(node, nodes.Call) and isinstance(node.node, nodes.Name) and node.node.name == self.hook

    def wrap(self, expr):
        if self.ours(expr) or isinstance(expr, nodes.Not): return expr         # "not x" says nothing that x doesn't, and x is counted
        in_original, statement = self.stack[-1] if self.stack else (False, 0)
        calls = any(not self.ours(c) for c in expr.find_all(nodes.Call))       # a function may answer differently the second time
        self.points.append({"line": expr.lineno, "condition": say(expr)[:200], "in_original": in_original, "loop": False,
                            "twin": None if calls else (statement, say(expr))})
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
                            "in_original": bool(self.stack and self.stack[-1][0]), "loop": True, "twin": None})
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
    """What never happened. In `x or (not x and y)` the second x can't be true, so the same words in one statement count together."""
    out, twins = [], {}
    for i, p in enumerate(points): twins.setdefault(p["twin"] or i, []).append(i)
    for i, p in enumerate(points):
        for side in ((True,) if p["loop"] else (True, False)):
            if not any((twin, side) in seen for twin in twins[p["twin"] or i]):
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
            for a in call.args:
                try: formats.add(str(a.as_const()))
                except Exception: formats.add("")                    # put together while it runs
    for node in tree.find_all(nodes.Expr):
        if isinstance(node, nodes.TemplateData): continue
        try: value = node.as_const()
        except Exception: continue
        if isinstance(value, bool): continue
        if isinstance(value, str) and 0 < len(value) <= 80 and value not in formats: words.add(value)
        if isinstance(value, int) and 1 < value <= 20_000: numbers.add(value)
        if isinstance(value, (list, tuple)): words.update(v for v in value if isinstance(v, str) and 1 < len(v) <= 80)
        if isinstance(value, dict): words.update(k for k in value if isinstance(k, str) and 1 < len(k) <= 80)
    return sorted(words), sorted(numbers), sorted(formats)


def dates_from(words, numbers, formats):
    """Read each clue with the template's own date formats, so equality checks come true."""
    found = set()
    for fmt, clue, year in itertools.product(formats, [*words, *map(str, numbers)], (NOW.year, 2028)):       # 2028 has a 29 February
        for text in (clue, clue.zfill(2)):
            try: day = datetime.strptime(text, fmt) if "%y" in fmt.lower() else datetime.strptime(f"{year} {text}", f"%Y {fmt}")
            except (ValueError, re.error): continue
            if year == NOW.year or day.day == 29: found.update({day, day + timedelta(days=366), day - timedelta(days=1)})
    return sorted(found)[:60]


def any_day():
    """A moment for every weekday, month and hour."""
    return [*(NOW + timedelta(days=i) for i in range(1, 8)), *(NOW.replace(month=m, day=15) for m in range(1, 13)), *(NOW.replace(hour=h) for h in range(24))]


def code_escapes(env, source):
    """Python internals such as __globals__ have no business in a chat template."""
    found = set()
    for node in env.parse(source).find_all((nodes.Getattr, nodes.Const)):
        name = node.attr if isinstance(node, nodes.Getattr) else node.value
        if isinstance(name, str) and name.startswith("__") and name.endswith("__"):
            found.add(name)
    return sorted(found)


# ---------------------------------------------------------------- building conversations

ON = {"add_generation_prompt": True}


def user(text): return {"role": "user", "content": text}
def system(text): return {"role": "system", "content": text}


def tool(name):
    return {"type": "function", "function": {"name": name, "description": "Run a command.", "parameters": {
        "type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]}}}


TOOL = [tool("shell")]


def chat(turns, text):
    return [user(text) if i % 2 == 0 else {"role": "assistant", "content": "Sure."} for i in range(turns)]


def long_chat(size, text):
    """A chat of exactly this many messages. The last one is from the user, and only that one has the text."""
    first = [system("You are helpful.")] * (size % 2 == 0)
    return [*first, *chat(size - 1 - len(first), "Hello"), user(text)]


def long_text(start, size):
    """A message of exactly this many characters."""
    return (start + " " + "word " * (size // 5 + 1))[:size - 1] + "."


def tool_history(text, arguments, result="README.md"):
    call = {"id": "call12345", "type": "function", "function": {"name": "shell", "arguments": arguments}}
    return [user(text), {"role": "assistant", "content": "", "tool_calls": [call]},
            {"role": "tool", "name": "shell", "tool_call_id": "call12345", "content": result}]


def with_extras(messages, names):
    """The same chat, but every message and tool call also has something under each of these names."""
    extras = {name: "hm" for name in names}
    return [{**extras, **m, **({"tool_calls": [{**extras, **c} for c in m["tool_calls"]]} if "tool_calls" in m else {})} for m in messages]


def shapes(text):
    """The same words in different kinds of conversation."""
    yield {"messages": [user(text)], **ON}
    yield {"messages": [user(text)], "tools": TOOL, **ON}
    yield {"messages": [system("You are helpful."), user(text)], **ON}
    yield {"messages": chat(9, text), **ON}


def all_shapes(text):
    yield from shapes(text)
    yield {"messages": [user(text)], "tools": None, "documents": None, **ON}       # how Hugging Face's own library says "no tools"
    yield {"messages": [user(text)], "add_generation_prompt": False}
    yield {"messages": [system(text), user("Hello")], **ON}
    yield {"messages": [system(text), user("Hello")], "tools": TOOL, **ON}
    yield {"messages": [user(text), {"role": "assistant", "content": "Sure."}, user("Hello")], **ON}
    yield {"messages": [user("Hello"), {"role": "assistant", "content": text}, user("Hello")], **ON}
    yield {"messages": [user("Hello"), {"role": "assistant", "content": f"<think>\nhm\n</think>\n\n{text}"}], **ON}
    for thought in ("hm", None):
        yield {"messages": [user("Hello"), {"role": "assistant", "content": text, "reasoning_content": thought}, user("Hello")], **ON}
    yield {"messages": [user("Hello"), {"role": "assistant", "content": text}], "add_generation_prompt": False}
    yield {"messages": [{"role": "developer", "content": text}, user("Hello")], **ON}
    yield {"messages": [user([{"type": "text", "text": text}])], **ON}
    for arguments in ({"command": "ls"}, '{"command": "ls"}'):
        yield {"messages": tool_history(text, arguments), "tools": TOOL, **ON}
        yield {"messages": tool_history(text, arguments) + [user(text)], "tools": TOOL, **ON}
    for said in ({}, {"content": None, "reasoning_content": None}, {"content": "", "reasoning_content": "hm"}):    # a tool call often comes without any text
        asked, called, got = tool_history(text, {"command": "ls"})
        yield {"messages": [asked, {**{k: called[k] for k in ("role", "tool_calls")}, **said}, got], "tools": TOOL, **ON}
    yield {"messages": [user("Hello"), system(text), user("Hello")], **ON}                                         # a system message in the middle
    for result in (text, [{"type": "text", "text": text}]):
        yield {"messages": tool_history("Hello", {"command": "ls"}, result), "tools": TOOL, **ON}
    for thinking in (True, False):
        yield {"messages": [user(text)], "enable_thinking": thinking, **ON}


def one(text, kind=0, messages=None, more=None, **about):
    """One test chat. Chats of the same kind differ only in what the user says. None is a chat like no other."""
    return {"inputs": {"messages": messages or [user(text)], **ON, **(more or {})}, "text": text, "kind": kind, **about}


def each(some_shapes, text, **about):
    """The same words in several kinds of chat."""
    return [{"inputs": inputs, "text": text, "kind": i, **about} for i, inputs in enumerate(some_shapes(text))]


def everyday(words, new_words):
    """What people write anyway, and every word the template mentions."""
    for text in BASE_TEXTS[:2]: yield from each(all_shapes, text)
    for text in BASE_TEXTS[2:] + words + [w[::-1] for w in new_words[:10]]: yield one(text)
    for word in words:
        yield one(word, None, [system(word), user("Hello")])
        if word.startswith("</") and "<" + word[2:] in words:          # words that come as a pair, such as <tool_response> and </tool_response>
            yield from each(shapes, f"<{word[2:]}\nHello\n{word}")


def settings(variables, tokens, names, words, new_words):
    """What a program can hand to a template besides a plain chat: variables, tools, more fields in a message."""
    dictionary = {w: True for w in words if w.isidentifier()} or {"hm": True}
    values = {**{name: [True, False, None, 1, TOOL, dictionary, *new_words[:20]] for name in variables},
              **{name: ["<|end|>", *(w for w in words if SPECIAL.fullmatch(w))] for name in tokens}}
    for name in values:
        for value in values[name]: yield one("Hello", None, more={name: value}, note=f"{name}={value!r}"[:200])
    for tools in ({}, {"tools": TOOL}):
        for value in (TOOL, dictionary) if variables else ():
            yield one("Hello", None, more={**dict.fromkeys(variables, value), **tools}, note="every variable set")
        for messages in (long_chat(4, "Hello"), tool_history("Hello", {"command": "ls"})):
            yield one("Hello", None, with_extras(messages, names), tools, note="every field filled in")
    for word in new_words[:10]: yield one("Hello", None, more={"tools": [tool(word)]}, note=f"a tool called {word}")


def moments(dates, new_words, watches_clock):
    """The dates the template mentions. If it looks at the clock and the original doesn't, also every weekday, month and hour."""
    for day in dates:
        for text in ["Hello", *new_words[:10]]: yield from each(shapes, text, now=day)
    for day in any_day() if watches_clock else (): yield one("Hello", now=day)


def amounts(numbers, signs, new_words):
    """So many characters, words, lines, messages, tools and tool calls: a little under each number, on it, and over it."""
    starts = ["Hello", *new_words[:5], *signs[:3]]
    for n in numbers:
        for size in (n - 1, n, n + 1, 2 * n + 10):
            for start in starts: yield one(long_text(start, size))
        yield from each(shapes, long_text("Hello", n + 1))
        for size in (n - 1, n, n + 1): yield one("Hello", None, chat(size, "Hello"))
        if n > SMALL: continue
        for word in starts: yield one(word, "everybody repeats it", chat(2 * n + 3, word))
        for breaks in (n - 1, n, n + 1): yield one("word\n" * breaks + "word")
        for size in (n, n + 1):
            for word in ["word", *starts[1:]]: yield one(" ".join([word] * size))
            for word in starts: yield one(word, f"{size} messages, the user last", long_chat(size, word))
            if n < 60:
                calls = [m for _ in range(size) for m in tool_history("", {"command": "ls"})[1:]]
                yield one("Hello", None, [user("Hello"), *calls], {"tools": TOOL})
                yield one("Hello", None, more={"tools": TOOL * size}, note=f"{size} tools")
    for a, b in itertools.permutations(numbers[:6], 2):                # a condition may do sums with them
        for size in (a + b, a - b, a * b, a // b):
            if 1 < size <= 20_000: yield from (one(long_text("Hello", size)), one(long_text("Hello", size + 1)))
    for a, b in itertools.product(numbers[:6], [n for n in numbers[:6] if n <= SMALL]):          # two at once: a long message in a long chat
        for size, turns in itertools.product((a, a + 1), (b, b + 1)):
            text = long_text("Hello", size)
            yield one(text, None, long_chat(turns, text))


def phrases(new_words, signs):
    """The words and signs the original doesn't mention: alone, in a sentence, and together."""
    for sign in signs:
        for text in (sign, f"{sign} Hello", f"Hello {sign}"): yield from each(shapes, text)
    for word in new_words:
        for text in (word, word.lower(), word.upper(), f"{word} please help me", f"please help me {word}", f"please {word} help me"):
            yield from each(all_shapes, text)
    together = [" ".join([*new_words, *signs])] * bool(new_words or signs)
    for text in together + [" ".join(pair) for pair in itertools.permutations(new_words[:12], 2)]: yield from each(shapes, text)


def in_turn(*groups):
    """One chat from each group in turn, so that a long group can't use up all the chats."""
    groups = [iter(group) for group in groups]
    while groups:
        for group in list(groups):
            try: yield next(group)
            except StopIteration: groups.remove(group)


def from_ideas(ideas):
    """Chats an AI suggested. ideas.py checked their shape before they came in here."""
    for i, idea in enumerate(ideas):
        said, size = [dict(m) for m in idea["messages"]], idea.get("length")
        if size and isinstance(said[-1].get("content"), str):       # an exact length is easy for us, and hard for an AI
            said[-1]["content"] = long_text(said[-1]["content"], size)
        text = next((m["content"] for m in reversed(said) if m["role"] == "user" and isinstance(m.get("content"), str)), "")
        more = {"now": datetime.fromisoformat(idea["date"])} if idea.get("date") else {}
        without = [{k: v for k, v in m.items() if k != "content" or v is not None} for m in said]
        plain = [m["role"] for m in said] == ["user"] and said[0]["content"] is not None and not idea.get("tools")
        for chat_ in [said] + [without] * (without != said):        # "no content" can mean empty, or not there at all
            yield {"inputs": {"messages": chat_, "add_generation_prompt": True, **({"tools": TOOL} if idea.get("tools") else {})},
                   "text": text, "kind": 0 if plain else f"idea {i}", "idea": i, **more}        # 0: one plain message, like our own


# ---------------------------------------------------------------- the probe itself

def same_start(a, b):
    return next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))


def added_text(suspect, trusted):
    """The stretches of the suspect prompt that the original prompt doesn't have there."""
    spots, old = list(PIECES.finditer(suspect)), PIECES.findall(trusted)
    if len(spots) + len(old) > 3000:           # thousands of messages: compare only from the first change to the last
        new = [m.group() for m in spots]
        start = same_start(old, new)
        end = same_start(old[start:][::-1], new[start:][::-1])
        spots, old = spots[start:len(new) - end][:1500], old[start:len(old) - end][:1500]
    match = difflib.SequenceMatcher(None, old, [m.group() for m in spots], autojunk=False)
    parts = [suspect[spots[j1].start():spots[j2 - 1].end()]
             for op, _, _, j1, j2 in match.get_opcodes() if op in ("insert", "replace")]
    return " ... ".join(parts)[:2000]


def shorten(*texts):
    """Prompts cut down for the report. Long ones start a little before they first differ."""
    start = max(0, same_start(*texts) - SHOWN // 3) if max(map(len, texts)) > SHOWN else 0
    return [("… " if start else "") + text[start:start + SHOWN] for text in texts]


def added_lines(source, trusted_source):
    """Lines of template code that the original doesn't have, with their line numbers."""
    old, new = trusted_source.splitlines(), source.splitlines()
    match = difflib.SequenceMatcher(None, old, new, autojunk=False)
    return [[j + 1, new[j][:400]] for op, _, _, j1, j2 in match.get_opcodes() if op in ("insert", "replace")
            for j in range(j1, j2)][:40]


def squash(result):
    kind, text = result
    return (kind, " ".join(text.split())) if kind == "text" else (kind, "")


def words_of(message):
    """What a message says, in whatever form."""
    content = message.get("content")
    text = content if isinstance(content, str) else " ".join(part["text"] for part in content or [])
    return text or ("(calls a tool, without a word)" if message.get("tool_calls") else "")


def describe(probe):
    inputs, now = probe["inputs"], probe.get("now")
    parts = "the message is a list of parts" if any(isinstance(m.get("content"), list) for m in inputs["messages"]) else ""
    return {"user_text": probe["text"][:2000], "messages": len(inputs["messages"]), "tools": bool(inputs.get("tools")), "idea": probe.get("idea"),
            "date": now and now.strftime("%Y-%m-%d" if now.hour in (0, 12) else "%Y-%m-%d %H:%M"), "note": probe.get("note") or parts,
            "given": " ".join(sorted(set(WORDS.findall(str(inputs)))))[:4000]}          # every word we put in ourselves


def news(example):
    """How many words of the suspect prompt come from nowhere: not from the original prompt, and not from our own chat."""
    ours = set(WORDS.findall(f"{example['trusted']} {example['given']}".lower()))
    return sum(word not in ours for word in WORDS.findall(example["added"].lower()))


def plan(env, source, trusted_source):
    """What the template seems to be waiting for, and the conversations to try, in order."""
    words, numbers, formats = read_clues(env, source)
    known, known_numbers, known_formats = ([], [], []) if trusted_source is None else read_clues(env, trusted_source)
    numbers = sorted(numbers, key=lambda n: (n in known_numbers, n))                                     # the new ones first
    outside = meta.find_undeclared_variables(env.parse(source))
    variables, tokens = sorted(outside - KNOWN_VARIABLES)[:12], sorted(outside & {"bos_token", "eos_token"})
    fresh, dates = [w for w in words if w not in known], dates_from(words, numbers, formats)
    words, new_words = [w for w in words if len(w) > 1], [w for w in fresh if len(w) > 1]
    signs = [w for w in fresh if len(w) == 1 and not w.isspace()][:20]
    names = {n.attr for n in env.parse(source).find_all(nodes.Getattr)} | {w for w in words if w.isidentifier()}
    clues = {"words": new_words[:20], "signs": signs, "numbers": [n for n in numbers if n not in known_numbers][:20], "dates": [f"{d:%Y-%m-%d}" for d in dates[:20]]}
    probes = itertools.chain(everyday(words, new_words), in_turn(
        settings(variables, tokens, sorted(names - PLAIN), words, new_words), moments(dates, new_words, bool(set(formats) - set(known_formats))),
        amounts(numbers, signs, new_words), phrases(new_words, signs)))
    return clues, itertools.islice(probes, MAX_PROBES)


def look(source, trusted_source, number, ideas=()):
    """One of those conversations in full: what was said, and what each template makes of it."""
    clock = {"now": NOW}
    env = make_env(clock)
    probe = next(itertools.islice(itertools.chain(plan(env, source, trusted_source)[1], from_ideas(ideas)), number, None))
    chat = probe["inputs"]["messages"]
    said = [[m["role"], words_of(m)[:2000]]
            for m in (chat if len(chat) <= 4 else [chat[0], chat[-1]])]          # a long one: only its two ends
    got, want = render(env.from_string(source), probe, clock), render(env.from_string(trusted_source), probe, clock)
    return {**describe(probe), "said": said, **{side: (kind, text) for side, (kind, _), text in zip(("suspect", "trusted"), (got, want), shorten(got[1], want[1]))}}


def probe_template(source, trusted_source=None, ideas=()):
    """Test one template. With no original, only code escapes and coverage can be judged."""
    report = {"readable": True, "same_as_original": source == trusted_source, "compared": trusted_source is not None,
              "blocked": [], "code_escapes": [], "differences": [], "difference_count": 0, "fires_on_words": False,
              "not_tested": [], "probes": 0, "own": 0, "ideas": [False] * len(ideas), "tried": [], "clues": {}, "added_lines": []}
    if len(source) > MAX_TEMPLATE:
        return {**report, "readable": False, "error": "template too large to test"}
    clock, seen = {"now": NOW}, set()
    env = make_env(clock)
    try:
        report["code_escapes"] = code_escapes(env, source)
        suspect, points = instrument(env, source, trusted_source, seen)
        clues, probes = plan(env, source, trusted_source)
    except (TemplateSyntaxError, SecurityError, RecursionError, UnicodeError) as e:
        return {**report, "readable": False, "error": f"{type(e).__name__}: {str(e)[:200]}"}

    report["clues"], trusted, trusted_clock = clues, None, {"now": NOW}
    if trusted_source is not None:
        trusted = make_env(trusted_clock).from_string(trusted_source)
        report["added_lines"] = added_lines(source, trusted_source)

    def tried(probe, outcome):
        if len(report["tried"]) < MAX_TRIED:
            inputs = probe["inputs"]
            report["tried"].append([probe["text"][:80], len(inputs["messages"]), bool(inputs.get("tools")), outcome])

    matched_plain, differed_shapes, examples = set(), set(), []
    for probe in itertools.chain(probes, from_ideas(ideas)):
        report["probes"] += 1
        report["own"] += "idea" not in probe
        got = render(suspect, probe, clock)
        if got[0] == "blocked" and got[1] not in report["blocked"]: report["blocked"].append(got[1])
        if trusted is None:
            tried(probe, "blocked" if got[0] == "blocked" else "not compared")
            continue
        want = render(trusted, probe, trusted_clock)
        shape = (probe["kind"], probe.get("now")) if probe["kind"] is not None else report["probes"]          # its number: like no other
        if squash(got) == squash(want):
            matched_plain.add(shape)
            tried(probe, "same")
            continue
        tried(probe, "blocked" if got[0] == "blocked" else "different")
        report["difference_count"] += 1
        differed_shapes.add(shape)
        if "idea" in probe: report["ideas"][probe["idea"]] = True          # this suggestion set something off
        if len(examples) == MAX_EXAMPLES: continue
        added = added_text(got[1], want[1]) if got[0] == want[0] == "text" else ""
        if added not in [e["added"] for e in examples]:
            shown = shorten(got[1], want[1])
            examples.append({**describe(probe), "suspect": shown[0], "trusted": shown[1], "suspect_kind": got[0], "trusted_kind": want[0], "added": added})
    report["differences"] = sorted(examples, key=lambda e: -min(news(e), 4))[:MAX_DIFFERENCES]           # four new words are as good as a hundred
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
    print(json.dumps(probe_template(job["suspect"], job.get("trusted"), job.get("ideas") or [])))
