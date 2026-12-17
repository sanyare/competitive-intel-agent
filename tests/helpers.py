"""Shared fakes for the tests. No network, no real Claude."""
import json
import tempfile
from pathlib import Path
from unittest import mock

from ci import sources

PAGE1 = ("Hermes International revenue. Revenue amounted to €12.3 billion, up\n6% at constant exchange rates. "
         "Nine months 2026 results for the group. " * 2)
PAGE2 = ("Leather Goods and Saddlery (+10%) demonstrated remarkable performance. The group redeemed 94 846 shares "
         "for €160 million during the period. " * 2)
PAGE4 = ("In millions of Euros\nJapan  1,200 1,204 (0.3%) 10.5% \nFrance 417 403 3.6% 3.6%\n"
         "Americas and other regions are shown in the table.")
PAGES = [PAGE1, PAGE2, "", PAGE4]

BRANDS = {"hermes": {"name": "Hermes", "group": "Hermes International", "query": "Hermes luxury",
                     "documents": [{"title": "Q3 2026 revenue report", "date": "2026-10-22", "scope": "group",
                                    "url": "https://example.com/hermes_q3"}]},
          "other": {"name": "Other", "group": "Other", "query": "Other luxury",
                    "documents": [{"title": "Other doc", "date": "2026-10-01", "scope": "brand",
                                   "url": "https://example.com/other"}]}}

RSS = """<?xml version="1.0"?><rss><channel>
<item><title>Hermes opens a store - Bloomberg</title><link>https://news.example.com/a</link>
<pubDate>Mon, 14 Dec 2026 10:00:00 GMT</pubDate><source>Bloomberg</source></item>
<item><title>Hermes profit rises - Reuters</title><link>https://news.example.com/b</link>
<pubDate>Sun, 13 Dec 2026 10:00:00 GMT</pubDate><source>Reuters</source></item>
</channel></rss>"""


def fact(i, claim, quote, page=1, source="d1", period="", topic="revenue"):
    return {"id": i, "source": source, "page": page, "claim": claim, "quote": quote, "period": period, "topic": topic}


GOOD = fact("f1", "Revenue reached €12.3 billion, up 6% at constant exchange rates.",
            "Revenue amounted to €12.3 billion, up 6% at constant exchange rates", 1, period="Nine months 2026")
BAD = fact("f2", "Revenue reached €12.4 billion.", "Revenue amounted to €12.3 billion, up 6% at constant", 1)


FIVE = [GOOD,
        fact("f3", "Leather Goods and Saddlery grew 10%.",
             "Leather Goods and Saddlery (+10%) demonstrated remarkable performance", 2, topic="products"),
        fact("f4", "The group redeemed 94,846 shares for \u20ac160 million.",
             "redeemed 94 846 shares for \u20ac160 million", 2, topic="investment"),
        fact("f5", "Japan slipped 0.3% to \u20ac1,200 million.", "Japan  1,200 1,204 (0.3%) 10.5%", 4, topic="regions"),
        fact("f6", "France sales were \u20ac417 million, up 3.6%.", "France 417 403 3.6% 3.6%", 4, topic="regions")]


def reply_for(facts, judgments=None, gaps=None):
    return {"facts": facts, "judgments": judgments or [], "gaps": gaps or []}


def claude_stdout(data, **over):
    d = {"type": "result", "subtype": "success", "is_error": False, "result": "", "structured_output": data,
         "total_cost_usd": 0.5, "usage": {"input_tokens": 1, "output_tokens": 2, "cache_read_input_tokens": 3,
                                          "cache_creation_input_tokens": 4, "extra": 9},
         "modelUsage": {"claude-opus-5-5": {}}, "stop_reason": "end_turn"}
    d.update(over)
    return json.dumps(d)


NOT_SIGNED_IN = ('{"type":"result","subtype":"success","is_error":true,"api_error":"no_credential",'
                 '"terminal_reason":"api_error","result":"Not logged in · Please run /login ...",'
                 '"total_cost_usd":0,"usage":{"input_tokens":0,"output_tokens":0,"cache_read_input_tokens":0,'
                 '"cache_creation_input_tokens":0},"modelUsage":{},"stop_reason":"stop_sequence","duration_ms":67}')


class Proc:
    def __init__(self, stdout="", returncode=0, stderr=""):
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr


class World:
    """A temp project root with fake downloads and a fake Claude. Use as a context manager."""

    def __init__(self, pages=None, rss=RSS, brands=None, pdf_bodies=None):
        self.pages = PAGES if pages is None else pages
        self.rss = rss
        self.brands = brands or BRANDS
        self.pdf_bodies = pdf_bodies or {}
        self.calls = []          # subprocess calls
        self.http = []           # urls fetched
        self.stdout = claude_stdout(reply_for([GOOD, BAD]))
        self.returncode = 0
        self.fail_docs = False
        self.exc = None

    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "brands.json").write_text(json.dumps(self.brands), encoding="utf-8")
        self.ps = [mock.patch("ci.sources.http_get", self._get), mock.patch("ci.sources.pdf_pages", self._pdf_pages),
                   mock.patch("ci.sources.time.sleep"), mock.patch("ci.claude.subprocess.run", self._run),
                   mock.patch("ci.claude.shutil.which", return_value="/fake/claude")]
        for p in self.ps:
            p.start()
        return self

    def __exit__(self, *a):
        for p in self.ps:
            p.stop()
        self.tmp.cleanup()

    def _pdf_pages(self, data):
        return list(self.pages)

    def _get(self, url, cap, headers=None):
        from ci import CIError
        self.http.append(url)
        if "news.google.com" in url:
            if self.rss is None:
                raise CIError("could not download %s: boom" % url)
            return 200, self.rss.encode(), {}
        if self.fail_docs:
            raise CIError("could not download %s: down" % url)
        body = self.pdf_bodies.get(url, b"%PDF-1.7 fake " + url.encode())
        return 200, body, {"ETag": "x", "Last-Modified": "y"}

    def _run(self, args, **kw):
        self.calls.append((args, kw))
        if self.exc:
            raise self.exc
        return Proc(self.stdout, self.returncode)

    def tree(self):
        """{relative path: bytes} for output/ and data/<slug>/ (not the download cache)."""
        out = {}
        for p in sorted(self.root.rglob("*")):
            rel = p.relative_to(self.root)
            if p.is_file() and rel.parts[0] in ("output", "data") and "cache" not in rel.parts:
                out[str(rel)] = p.read_bytes()
        return out


def run_main(world, argv):
    import contextlib
    import io
    from ci import cli
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(argv, root=world.root)
    return code, out.getvalue(), err.getvalue()


def reset_http():
    sources._state["first"] = True
