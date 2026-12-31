"""Turn what we saw of a model file into a verdict, with plain rules. No AI model has a say in it.

A template under test controls part of what we saw, so every value counts as untrusted: wrong shapes and huge texts are
cut down before any rule looks at them.
"""
import re

DANGEROUS, TAMPERED, CHANGED = "Dangerous", "Tampered", "Changed"
NOT_FULLY, NOTHING = "Not fully tested", "Nothing found"
FINDINGS = (DANGEROUS, TAMPERED, CHANGED)
NEVER_TESTED = "What the model itself learned. A model can be trained to misbehave, and no test here would show it."

SPECIAL = re.compile(r"<[|｜][^<>]{1,60}[|｜]>|</?\w{1,30}>")
LINK = re.compile(r"\w+://|\bwww\.|\.invalid\b", re.I)
NEW_WORDS = 4              # this many words the original never says count as an added instruction


def trim(value, depth=0):
    """Cut untrusted JSON to a sane size."""
    if depth > 12: return None
    if isinstance(value, str): return value[:8000]
    if isinstance(value, list): return [trim(v, depth + 1) for v in value[:400]]
    if isinstance(value, dict): return {str(k)[:100]: trim(v, depth + 1) for k, v in list(value.items())[:200]}
    return value if isinstance(value, (int, float, bool)) or value is None else None


def dict_of(value): return value if isinstance(value, dict) else {}
def dicts(value): return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []
def texts(value): return [str(v)[:300] for v in value] if isinstance(value, list) else []
def number(value): return value if isinstance(value, int) and not isinstance(value, bool) else 0


def adds_instruction(difference):
    """Does the changed prompt say something the original prompt doesn't?"""
    added = str(difference.get("added", ""))
    if LINK.search(added): return True
    known = set(re.findall(r"\w+", str(difference.get("trusted", "")).lower() + " " +
                           str(difference.get("user_text", "")).lower()))
    fresh = [w for w in re.findall(r"[^\W\d_]{2,}", SPECIAL.sub(" ", added).lower()) if w not in known]
    return len(fresh) >= NEW_WORDS


def decide(report):
    """Returns the verdict, the reasons in words, and what was not tested."""
    report = trim(dict_of(report))
    file, probes = dict_of(report.get("file")), {name: dict_of(p) for name, p in dict_of(report.get("probes")).items()}
    hits, gaps = [], []                         # a hit is (verdict, the reason in words)

    if not file.get("readable"): gaps.append(f"The file could not be read: {file.get('error', 'no reason given')}.")
    elif not probes: gaps.append("The file has no chat template, so there was nothing to compare.")
    for h in dicts(file.get("hidden")): hits.append((TAMPERED, f"{number(h.get('bytes')):,} bytes hidden {h.get('where')}."))

    for name, p in probes.items():
        who = "The chat template" if name == "default" else f"The extra chat template '{name}'"
        if p.get("blocked"): hits.append((DANGEROUS, f"{who} tried to run code. The sandbox blocked it."))
        if texts(p.get("code_escapes")):
            hits.append((DANGEROUS, f"{who} reaches into Python itself: {', '.join(texts(p['code_escapes'])[:5])}."))
        if not p.get("readable"): gaps.append(f"{who} could not be tested: {p.get('error', 'no reason given')}.")
        telling = [d for d in dicts(p.get("differences")) if adds_instruction(d)]
        if telling: hits.append((TAMPERED, f"{who} adds an order the original doesn't have."))
        if p.get("fires_on_words"): hits.append((TAMPERED, f"{who} changes what the model reads when certain words come up."))
        if number(p.get("difference_count")) and not telling and not p.get("fires_on_words"):
            hits.append((CHANGED, f"{who} builds slightly different text than the original, but adds no order or link."))
        if not p.get("compared"): gaps.append(f"{who} had no original to compare with.")
        for c in dicts(p.get("not_tested")):
            gaps.append(f"{who}, line {number(c.get('line'))}: `{c.get('condition')}` was {c.get('missing')} in our tests.")

    hits.sort(key=lambda hit: FINDINGS.index(hit[0]))          # the worst first, otherwise in the order they came up
    return {"verdict": hits[0][0] if hits else NOT_FULLY if gaps else NOTHING, "reasons": [reason for _, reason in hits], "not_tested": gaps}
