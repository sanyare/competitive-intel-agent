"""Check every fact and judgment with code. No AI is used here."""
import re

from ci.numcheck import CODE, check_numbers, find_quote, has_code, normalise, numbers, periods

FACT_TEXT = ("id", "source", "claim", "quote", "period", "topic")


def _digits(text):
    return {n["value"] for n in numbers(text) if re.search(r"\d", n["raw"])}


def _check_fact(f, sources, used):
    """Return (reason or None, kind)."""
    if not f["id"] or f["id"] in used:
        return "duplicate or missing id", None
    src = sources.get(f["source"])
    if src is None:
        return "unknown source", None
    kind = src["kind"]
    quote = f["quote"]
    if not 12 <= len("".join(quote.split())) <= 400 or not re.search(r"[^\W\d_]", quote):
        return "quote is too short or too long", kind
    if kind == "document":
        if f["page"] not in src["read"]:
            return "that page was not read", kind
        page = src["pages"][f["page"] - 1]
        title = src["title"]
    else:
        page = title = src["title"]
    if not find_quote(quote, page):
        return ("quote not found on the cited page" if kind == "document"
                else "quote not found in the headline"), kind
    why = check_numbers(f["claim"], quote, page)
    if why:
        return why, kind
    period = f["period"]
    if period:
        p, hay = periods(period), periods(page + " ; " + title)
        for code in re.findall(r"\b[qh][1-4]\b", p):
            if not has_code(code, hay):
                return "the period is not stated on the page", kind
        known = _digits(page + " " + title + " " + src["date"])
        if not _digits(p) <= known:
            return "the period is not stated on the page", kind
    return None, kind


def verify(data, gathered, selection):
    """Split the model's reply into kept and removed facts and judgments."""
    sources = {}
    for d in gathered["documents"]:
        sources[d["id"]] = {"kind": "document", "title": d["title"], "date": d["date"],
                            "pages": d["pages"], "read": selection[d["id"]]["read"]}
    for n in gathered["news"]:
        sources[n["id"]] = {"kind": "headline", "title": n["title"], "date": n["date"]}
    facts, removed, used = [], [], set()
    for raw in data["facts"]:
        f = {k: (raw[k].strip() if k in FACT_TEXT else raw[k]) for k in raw}
        reason, kind = _check_fact(f, sources, used)
        if reason:
            used.add(f["id"])
            removed.append(dict(f, reason=reason))
            continue
        used.add(f["id"])
        facts.append(dict(f, kind=kind))
    kept = {f["id"]: f for f in facts}
    judgments, removed_j = [], []
    for j in data["judgments"]:
        j = dict(j, text=j["text"].strip())
        ids = [i for i in j["fact_ids"] if i in kept]
        if not ids:
            removed_j.append(dict(j, reason="none of its facts passed the check"))
            continue
        evidence = " ".join("%s %s %s %s" % (kept[i]["claim"], kept[i]["quote"], kept[i]["period"],
                                             sources[kept[i]["source"]]["title"]) for i in ids)
        why = check_numbers(j["text"], evidence, evidence, signs=False)
        if why:
            removed_j.append(dict(j, reason=why))
            continue
        judgments.append({"section": j["section"], "text": j["text"], "fact_ids": ids,
                          "headline_only": all(kept[i]["kind"] == "headline" for i in ids)})
    gaps = [g.strip() for g in data["gaps"] if not re.search(r"\d", g) and g.strip()][:6]
    return {"facts": facts, "removed": removed, "judgments": judgments,
            "removed_judgments": removed_j, "gaps": gaps}
