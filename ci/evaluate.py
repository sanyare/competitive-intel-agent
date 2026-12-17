"""Score a brief against an answer key (eval/keys/<brand>.json).

The keys were written by Claude (the coordinator in this build) from the companies' documents, before any
brief was run. No person has checked them yet.
"""
import json
import re
from decimal import Decimal

from ci import CIError
from ci.numcheck import CURRENCY, normalise, numbers


def _is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def matches(entry, text):
    """True if the entry (number, string or list of alternatives) matches the text."""
    if isinstance(entry, list):
        return any(matches(e, text) for e in entry)
    found = numbers(text)
    if _is_num(entry):
        return any(f["value"] == Decimal(str(entry)) for f in found)
    own = [n for n in numbers(entry) if re.search(r"\d", n["raw"])]
    norm = normalise(entry)
    if len(own) == 1:
        rest = norm.replace(own[0]["raw"], "", 1)
        for pattern in CURRENCY.values():
            rest = re.sub(pattern, "", rest)
        if not re.search(r"\w", rest):
            n = own[0]
            return any(f["value"] == n["value"] and (n["unit"] is None or f["unit"] == n["unit"])
                       and (n["cur"] is None or f["cur"] == n["cur"]) for f in found)
    spaced = lambda t: normalise(re.sub(r"[-\u2010-\u2015\u2212]", " ", t))
    for a in {norm, spaced(entry)}:
        for b in {normalise(text), spaced(text)}:
            if a and re.search(r"(?<!\w)" + re.escape(a) + r"(?!\w)", b):
                return True
    return False


def load_key(path):
    """Read and check an answer key file."""
    try:
        key = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise CIError("%s: could not read the key: %s" % (path.name, e))
    if not isinstance(key, list) or not key:
        raise CIError("%s: the key must be a non-empty list" % path.name)
    seen = set()
    for item in key:
        kid = item.get("id") if isinstance(item, dict) else None
        if not isinstance(kid, str) or not kid or kid in seen:
            raise CIError("%s: missing or repeated id (%s)" % (path.name, kid))
        seen.add(kid)
        mm = item.get("must_match")
        ok = lambda e: _is_num(e) or (isinstance(e, str) and e.strip())
        if not isinstance(mm, list) or not mm or not all(
                ok(e) or (isinstance(e, list) and e and all(ok(x) for x in e)) for e in mm):
            raise CIError("%s, %s: must_match is missing, empty or malformed" % (path.name, kid))
        bad = item.get("must_not_match", [])
        if not isinstance(bad, list) or not all(isinstance(x, str) and x.strip() for x in bad):
            raise CIError("%s, %s: must_not_match must be a list of non-empty strings" % (path.name, kid))
        if not isinstance(item.get("fact"), str):
            raise CIError("%s, %s: fact is missing" % (path.name, kid))
    return key


def _hit(facts, key):
    def hit(f):
        text = f["claim"] + " " + f["period"]
        return (all(matches(e, text) for e in key["must_match"])
                and not any(matches(x, text) for x in key.get("must_not_match", [])))
    return any(hit(f) for f in facts)


def score(brief, key):
    """Found, removed or missing for each key fact."""
    docs = [f for f in brief["facts"] if f["kind"] == "document"]
    results = []
    for k in key:
        status = "found" if _hit(docs, k) else "removed" if _hit(brief["removed"], k) else "missing"
        results.append({"id": k["id"], "fact": k["fact"], "status": status})
    kept, removed = len(brief["facts"]), len(brief["removed"])
    return {"results": results, "total": len(key), "found": sum(r["status"] == "found" for r in results),
            "kept": kept, "returned": kept + removed, "cost_usd": brief.get("cost_usd"),
            "seconds": brief.get("seconds")}


def run_eval(slug, root, out=print):
    """Print the score. Saves nothing."""
    try:
        brief = json.loads((root / "output" / slug / "brief.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise CIError("No brief for %s yet. Run: python -m ci brief %s" % (slug, slug))
    s = score(brief, load_key(root / "eval" / "keys" / (slug + ".json")))
    for r in s["results"]:
        out("%-8s %s  %s" % (r["status"], r["id"], r["fact"]))
    out("Key facts in the brief: %d of %d (%d%%)" % (s["found"], s["total"], round(100 * s["found"] / s["total"])))
    out("Facts that passed the check: %d of %d" % (s["kept"], s["returned"]))
    cost = s["cost_usd"]
    out("Cost: %s" % ("$%.2f" % cost if _is_num(cost) else "not reported"))
    out("Time: %s seconds" % s["seconds"])
    return s
