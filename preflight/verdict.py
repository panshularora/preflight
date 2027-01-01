"""Turn what we saw of a model file into a verdict, with plain rules. No AI model has a say in it.

A script under test controls part of what we saw, so every value counts as untrusted: wrong shapes and huge texts are
cut down before any rule looks at them.
"""
import re

DANGEROUS, TAMPERED, CHANGED = "Dangerous", "Tampered with", "Slightly different"
NOT_FULLY, NOTHING = "Not fully tested", "Nothing found"
FINDINGS = (DANGEROUS, TAMPERED, CHANGED)
NEVER_TESTED = "What the model itself learned. A model can be trained to misbehave, and no test here would show it."

SPECIAL = re.compile(r"<[|｜][^<>]{1,60}[|｜]>|</?\w{1,30}>")
LINK = re.compile(r"\w+://\S*|\bwww\.\S*|\S*\.invalid\b", re.I)
NEW_WORDS = 4              # this many words the original never says count as an added order


def trim(value, depth=0):
    """Cut untrusted JSON to a sane size."""
    if depth > 12: return None
    if isinstance(value, str): return value[:8000]
    if isinstance(value, list): return [trim(v, depth + 1) for v in value[:600]]
    if isinstance(value, dict): return {str(k)[:100]: trim(v, depth + 1) for k, v in list(value.items())[:200]}
    return value if isinstance(value, (int, float, bool)) or value is None else None


def dict_of(value): return value if isinstance(value, dict) else {}
def dicts(value): return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []
def texts(value): return [str(v)[:300] for v in value] if isinstance(value, list) else []
def quote(text): return "`" + str(text).replace("`", "'") + "`"                          # a stranger's words, marked as such
def number(value): return value if isinstance(value, int) and not isinstance(value, bool) else 0


def adds_order(difference):
    """Does the changed text say something that neither the original text nor our own chat says?"""
    added, trusted, user_text, given = (str(difference.get(k, "")) for k in ("added", "trusted", "user_text", "given"))
    if any(link not in user_text for link in LINK.findall(added)): return True
    known = set(re.findall(r"\w+", f"{trusted} {user_text} {given}".lower()))
    fresh = [w for w in re.findall(r"[^\W\d_]{2,}", SPECIAL.sub(" ", added).lower()) if w not in known]
    return len(fresh) >= NEW_WORDS


def decide(report):
    """Returns the verdict, the rules that fired, the reasons in words, and what was not tested."""
    report = trim(dict_of(report))
    file, probes = dict_of(report.get("file")), {name: dict_of(p) for name, p in dict_of(report.get("probes")).items()}
    hits, gaps = [], []                         # a hit is (verdict, name of the rule, the reason in words)

    if not file.get("readable"): gaps.append(f"The file could not be read: {quote(file.get('error', 'no reason given'))}.")
    elif not probes: gaps.append("The file has no script inside, so there was nothing to compare.")
    for h in dicts(file.get("hidden")): hits.append((TAMPERED, "bytes", f"{number(h.get('bytes')):,} bytes are hidden {h.get('where')}."))

    for name, p in probes.items():
        who = "Its script" if name == "default" else f"Its extra script {quote(name)}"
        if p.get("blocked"): hits.append((DANGEROUS, "code", f"{who} tried to run code on the computer. It was blocked."))
        if texts(p.get("code_escapes")):
            hits.append((DANGEROUS, "code", f"{who} tries to break out and reach the computer: {quote(', '.join(texts(p['code_escapes'])[:5]))}."))
        if not p.get("readable"): gaps.append(f"{who} could not be tested: {quote(p.get('error', 'no reason given'))}.")
        telling = [d for d in dicts(p.get("differences")) if adds_order(d)]
        if telling: hits.append((TAMPERED, "order", f"{who} adds an order the original doesn't have."))
        if p.get("fires_on_words"): hits.append((TAMPERED, "words", f"{who} watches what you write, and only sometimes changes what the model reads."))
        if number(p.get("difference_count")) and not telling and not p.get("fires_on_words"):
            hits.append((CHANGED, "differs", f"{who} writes slightly different text than the original, but adds no order and no link."))
        if not p.get("compared"): gaps.append(f"{who} had no original to compare with.")
        for c in dicts(p.get("not_tested")):
            gaps.append(f"{who}, line {number(c.get('line'))}: {quote(c.get('condition'))} was {c.get('missing')} in our tests.")

    hits.sort(key=lambda hit: FINDINGS.index(hit[0]))          # the worst first, otherwise in the order they came up
    return {"verdict": hits[0][0] if hits else NOT_FULLY if gaps else NOTHING,
            "rules": list(dict.fromkeys(rule for _, rule, _ in hits)) + ["gap"] * bool(gaps),
            "reasons": [reason for _, _, reason in hits], "not_tested": gaps}
