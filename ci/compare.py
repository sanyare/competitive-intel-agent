"""Put the checked facts of several brands side by side. No Claude call."""
import json

from ci import CIError
from ci.brief import TOPICS
from ci.render import esc, html_link, html_page, md, md_link, page_link

NOTE = "Periods and currencies can differ between companies. Check the period in brackets before comparing."
EMPTY = "No checked fact"


def _load(slug, root):
    try:
        return json.loads((root / "output" / slug / "brief.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise CIError("No brief for %s yet. Run: python -m ci brief %s" % (slug, slug))


def compare(slugs, root):
    """Return (markdown, html) for the given brands, in the order given."""
    briefs = [_load(s, root) for s in slugs]
    rows = []
    for topic in TOPICS:
        cells = []
        for b in briefs:
            docs = {d["id"]: d for d in b["documents"]}
            facts = [f for f in b["facts"] if f["kind"] == "document" and f["topic"] == topic][:4]
            cells.append([(f["claim"], "[%s]" % f["period"] if f["period"] else "",
                           page_link(docs[f["source"]], f["page"]) if f["source"] in docs else None) for f in facts])
        if any(cells):
            rows.append((topic.capitalize(), cells))
    dates = ["%s: brief made %s." % (b["name"], str(b["generated_at"])[:10]) for b in briefs]
    names = [b["name"] for b in briefs]
    mdo = ["# Comparison: %s" % md(" and ".join(names)), ""] + [md(d) + "  " for d in dates] + ["", md(NOTE), ""]
    mdo += ["| Topic | " + " | ".join(md(n) for n in names) + " |", "|" + " --- |" * (len(names) + 1)]
    ho = []
    for topic, cells in rows:
        mc, hc = [], []
        for facts in cells:
            mc.append("<br>".join(md(c) + (" " + md(p) if p else "") + (" (%s)" % md_link(*l) if l else "")
                                  for c, p, l in facts) or EMPTY)
            hc.append("".join("<p>%s%s%s</p>" % (esc(c), " " + esc(p) if p else "", " (%s)" % html_link(*l) if l else "")
                              for c, p, l in facts) or EMPTY)
        mdo.append("| %s | %s |" % (md(topic), " | ".join(mc)))
        ho.append("<tr><th>%s</th>%s</tr>" % (esc(topic), "".join("<td>%s</td>" % c for c in hc)))
    body = ["<h1>Comparison: %s</h1>" % esc(" and ".join(names))] + ["<p>%s</p>" % esc(d) for d in dates]
    body.append("<p>%s</p>" % esc(NOTE))
    body.append('<div class="scroll"><table><tr><th>Topic</th>%s</tr>%s</table></div>' % (
        "".join("<th>%s</th>" % esc(n) for n in names), "".join(ho)))
    return "\n".join(mdo) + "\n", html_page("Comparison: " + " and ".join(names), "\n".join(body))
