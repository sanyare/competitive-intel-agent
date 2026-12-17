"""Spot what is new since the last run."""
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path


def snapshot(gathered):
    """A small record of a run, with no page text."""
    return {"taken_at": gathered["taken_at"],
            "documents": [{"title": d["title"], "url": d["url"], "sha256": d["sha256"]} for d in gathered["documents"]],
            "news": [{k: n[k] for k in ("title", "outlet", "date", "link")} for n in gathered["news"]],
            "news_error": gathered["news_error"]}


def load(path):
    """The saved snapshot, or None."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _key(n):
    return (re.sub(r"\s+", " ", n["title"]).strip().casefold(), n["outlet"].strip().casefold())


def _parse(ts):
    try:
        dt = datetime.fromisoformat(ts)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def diff(old, new):
    """What changed between two snapshots."""
    out = {"since": None, "new_documents": [], "changed_documents": [], "removed_documents": [],
           "new_headlines": [], "new_headline_count": 0, "news_compared": False}
    if old is None:
        return out
    out["since"] = old.get("taken_at")
    before = {d["url"]: d for d in old.get("documents", [])}
    after = {d["url"]: d for d in new["documents"]}
    out["new_documents"] = [d["title"] for u, d in after.items() if u not in before]
    out["changed_documents"] = [d["title"] for u, d in after.items() if u in before and before[u].get("sha256") != d["sha256"]]
    out["removed_documents"] = [d["title"] for u, d in before.items() if u not in after]
    if old.get("news_error") or new.get("news_error"):
        return out
    out["news_compared"] = True
    seen = {_key(n) for n in old.get("news", [])}
    since = _parse(old.get("taken_at"))
    cutoff = (since - timedelta(days=2)).strftime("%Y-%m-%d") if since else ""
    fresh = [n for n in new["news"] if _key(n) not in seen and n["date"] >= cutoff]
    out["new_headline_count"] = len(fresh)
    out["new_headlines"] = fresh[:10]
    return out


def describe(d):
    """Plain lines for the terminal and both renders."""
    if d["since"] is None:
        return ["First check: nothing to compare with yet."]
    lines = []
    for key, label in (("new_documents", "New document"), ("changed_documents", "Document changed"),
                       ("removed_documents", "Document no longer listed")):
        lines += ["%s: %s" % (label, t) for t in d[key]]
    if d["new_headline_count"]:
        lines.append("%d new headline%s." % (d["new_headline_count"], "" if d["new_headline_count"] == 1 else "s"))
    if not lines:
        lines.append("No changes since %s." % str(d["since"])[:10])
    if not d["news_compared"]:
        lines.append("Headlines could not be compared.")
    return lines
