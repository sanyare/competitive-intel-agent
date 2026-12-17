"""Markdown and HTML versions of a brief. Every value is escaped."""
import html
import re

from ci.brief import SECTIONS, TOPICS
from ci.changes import describe

NOTHING = "Nothing that passed the check."
HOW = ("How this was checked: code confirmed that each quote is on the cited page and that the numbers "
       "in each claim match the quote. It cannot confirm that the wording around the numbers is right, "
       "so read the quote before relying on a fact. It does not prove that a period belongs to its number "
       "(the document title and date count as stating a period, and month names are not checked), and the "
       "direction words in judgments are not checked.")
CSS = """:root{color-scheme:light dark;--bg:#fff;--fg:#1d1d1f;--muted:#5f6368;--accent:#1a5fb4;--line:#d8d8dc}
@media (prefers-color-scheme:dark){:root{--bg:#161618;--fg:#ececf0;--muted:#a0a0a8;--accent:#78aeed;--line:#3a3a40}}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,-apple-system,sans-serif}
main{max-width:760px;margin:0 auto;padding:16px;overflow-wrap:anywhere}
a{color:var(--accent)}h1,h2,h3{line-height:1.25}h2{margin-top:2em;border-bottom:1px solid var(--line)}
.q{margin:.2em 0 .2em 1em;padding-left:.8em;border-left:3px solid var(--line);color:var(--muted)}
.scroll{overflow-x:auto}table{border-collapse:collapse}td,th{border:1px solid var(--line);padding:6px;vertical-align:top;min-width:200px;text-align:left}"""


def safe_url(url):
    """The URL if it is http(s), else None."""
    url = str(url or "").strip()
    return url if url.lower().startswith(("http://", "https://")) else None


def esc(value):
    """Escape for HTML."""
    return html.escape(str(value), quote=True)


def md(text):
    """Escape text for Markdown on one line."""
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", str(text))
    return re.sub(r"([\\`*_\[\]<>|#])", r"\\\1", re.sub(r"\s*[\r\n]+\s*", " ", text))


def safe_id(fid):
    """The id if it is plain (letters, digits, - and _), else None. Only plain ids become links."""
    return fid if re.fullmatch(r"[A-Za-z0-9_-]{1,40}", str(fid)) else None


def md_link(label, url):
    """A Markdown link, or plain text if the URL is not safe."""
    href = url if str(url).startswith("#") else safe_url(url)
    if not href:
        return md(label)
    href = re.sub(r"[\x00-\x20\x7f<>]", lambda m: "%%%02X" % ord(m[0]), href)
    return "[%s](<%s>)" % (md(label), href)


def html_link(label, url):
    """An HTML link, or plain text if the URL is not safe."""
    href = url if str(url).startswith("#") else safe_url(url)
    if not href:
        return esc(label)
    return '<a href="%s" rel="noopener noreferrer">%s</a>' % (esc(href), esc(label))


def page_link(doc, page):
    """(label, url) pointing at one page of a document."""
    return ("%s, page %d" % (doc["title"], page), "%s#page=%d" % (doc["url"], page))


def ranges(nums):
    """[1,2,3,4,7] -> '1-4, 7'."""
    out, i = [], 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        out.append(str(nums[i]) if i == j else "%d-%d" % (nums[i], nums[j]))
        i = j + 1
    return ", ".join(out) or "none"


def html_page(title, body):
    """The full HTML document, with no script and no outside files."""
    return ('<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">\n'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            '<title>%s</title>\n<style>%s</style></head>\n<body><main>\n%s\n</main></body></html>\n'
            % (esc(title), CSS, body))


def _blocks(b):
    """The brief as a list of (kind, parts, anchor). A part is text or a (label, url) link."""
    out = []
    add = lambda kind, *parts, anchor=None: out.append((kind, list(parts), anchor))
    facts, removed = b["facts"], b["removed"]
    docs = {d["id"]: d for d in b["documents"]}
    news = {n["id"]: n for n in b["news"]}
    add("h1", "%s competitor brief" % b["name"])
    add("p", "%s. Made %s." % (b["group"], str(b["generated_at"])[:10]))
    cost = "Cost $%.2f as reported by Claude Code." % b["cost_usd"] if isinstance(b["cost_usd"], (int, float)) else "Cost not reported."
    add("p", "%d facts read, %d kept, %d removed. Model %s. %s %s seconds." % (
        len(facts) + len(removed), len(facts), len(removed), b["model"], cost, b["seconds"]))
    if any(d["scope"] == "group" for d in b["documents"]) and not b["group"].startswith(b["name"]):
        add("p", "Figures from these documents cover the whole group, not only the %s brand." % b["name"])

    def judgment(j):
        parts = ["Judgment: ", j["text"]]
        if j.get("headline_only"):
            parts.append(" (rests on headlines only)")
        parts.append(" Facts: ")
        for i, fid in enumerate(j["fact_ids"]):
            parts += [", " if i else "", (fid, "#fact-" + fid) if safe_id(fid) else fid]
        add("p", *parts)

    def section(key):
        add("h2", SECTIONS[key])
        js = [j for j in b["judgments"] if j["section"] == key]
        for j in js:
            judgment(j)
        if not js:
            add("p", NOTHING)

    section("so_what")
    add("h2", "What changed")
    for line in describe(b["changes"]):
        add("p", line)
    for n in b["changes"]["new_headlines"]:
        add("p", "%s, %s: " % (n["date"], n["outlet"]), (n["title"], n["link"]))
    for key in SECTIONS:
        if key != "so_what":
            section(key)
    add("h2", "Checked facts")
    doc_facts = [f for f in facts if f["kind"] == "document"]
    for topic in TOPICS:
        group = [f for f in doc_facts if f["topic"] == topic]
        if not group:
            continue
        add("h3", topic.capitalize())
        for f in group:
            add("p", "%s: %s" % (f["id"], f["claim"]) + (" (%s)" % f["period"] if f["period"] else ""), anchor="fact-" + f["id"] if safe_id(f["id"]) else None)
            add("q", "Quote: " + f["quote"])
            d = docs.get(f["source"])
            add("q", page_link(d, f["page"]) if d else "%s, page %s" % (f["source"], f["page"]))
    if not doc_facts:
        add("p", NOTHING)
    add("h2", "Headlines, not confirmed")
    heads = [f for f in facts if f["kind"] == "headline"]
    for f in heads:
        n = news.get(f["source"], {})
        add("p", "%s: %s (%s, %s) " % (f["id"], f["claim"], n.get("outlet", ""), n.get("date", "")),
            (n.get("title", "link"), n.get("link", "")),
            anchor="fact-" + f["id"] if safe_id(f["id"]) else None)
    if not heads:
        add("p", "None.")
    add("h2", "Unverified, removed")
    for f in removed:
        add("p", "%s (source %s, page %s). Removed: %s" % (f["claim"], f["source"], f["page"], f["reason"]))
    for j in b["removed_judgments"]:
        add("p", "Judgment: %s Removed: %s" % (j["text"], j["reason"]))
    if not removed and not b["removed_judgments"]:
        add("p", "None.")
    add("h2", "Not covered by the sources (the model's view)")
    for g in b["gaps"]:
        add("p", g)
    if not b["gaps"]:
        add("p", "None listed.")
    add("h2", "Sources read")
    for d in b["documents"]:
        add("p", (d["title"], d["url"]), " (%s). Pages read: %s. Skipped: %s. Empty: %s." % (
            d["date"], ranges(d["read"]), ranges(d["skipped"]), ranges(d["empty"])) + (" " + d["note"] if d["note"] else ""))
    add("p", "Headlines read: %d." % b["news_read"] if not b["news_error"] else "Headlines could not be read: %s" % b["news_error"])
    add("p", HOW)
    return out


def _inline(parts, link, text):
    return "".join(link(*p) if isinstance(p, tuple) else text(p) for p in parts)


def to_markdown(brief):
    """The brief as Markdown."""
    lines = []
    for kind, parts, anchor in _blocks(brief):
        s = _inline(parts, md_link, md)
        if anchor:
            lines.append('<a id="%s"></a>' % html.escape(anchor, quote=True))
        lines.append({"h1": "# ", "h2": "## ", "h3": "### ", "q": "> "}.get(kind, "") + s)
        lines.append("")
    return "\n".join(lines)


def to_html(brief):
    """The brief as one HTML file."""
    out = []
    for kind, parts, anchor in _blocks(brief):
        s = _inline(parts, html_link, esc)
        tag = kind if kind in ("h1", "h2", "h3") else "p"
        attrs = (' id="%s"' % esc(anchor) if anchor else "") + (' class="q"' if kind == "q" else "")
        out.append("<%s%s>%s</%s>" % (tag, attrs, s, tag))
    return html_page("%s competitor brief" % brief["name"], "\n".join(out))
