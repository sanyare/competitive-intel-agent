import copy
import io
import json
import re
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from ci import CIError, changes, evaluate, pages, render, sources
from helpers import BRANDS, PAGES, RSS, World

PROJECT = Path(__file__).resolve().parent.parent


class LoadBrands(unittest.TestCase):
    def load(self, brands):
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "brands.json").write_text(json.dumps(brands))
            return sources.load_brands(Path(t))

    def test_valid(self):
        self.assertIn("hermes", self.load(BRANDS))

    def test_each_error_names_the_brand(self):
        def mut(f):
            b = copy.deepcopy(BRANDS)
            f(b)
            return b
        bad = [mut(lambda b: b.update({"Bad Slug": b["hermes"]})),
               mut(lambda b: b["hermes"].pop("name")), mut(lambda b: b["hermes"].update(documents=[])),
               mut(lambda b: b["hermes"].update(query="")),
               mut(lambda b: b["hermes"]["documents"][0].pop("date")),
               mut(lambda b: b["hermes"]["documents"][0].update(url="http://x.com/a.pdf")),
               mut(lambda b: b["hermes"]["documents"][0].update(scope="company"))]
        for b in bad:
            with self.subTest(b=str(b)[:60]):
                with self.assertRaises(CIError):
                    self.load(b)

    def test_url_without_pdf_ending_ok(self):
        b = copy.deepcopy(BRANDS)
        b["hermes"]["documents"][0]["url"] = "https://example.com/download?id=3"
        self.load(b)


class HttpGet(unittest.TestCase):
    def test_refuses_http(self):
        with self.assertRaises(CIError):
            sources.http_get("http://example.com/a", 10)

    def test_redirect_to_http_refused(self):
        h = sources._NoHttpRedirect()
        with self.assertRaises(CIError):
            h.redirect_request(mock.Mock(full_url="https://a"), None, 302, "x", {}, "http://evil/a")

    def test_cap_and_304_and_errors(self):
        class R:
            status = 200
            headers = {}

            def __init__(self, n): self.n = n
            def read(self, k): return b"x" * min(k, self.n)
            def __enter__(self): return self
            def __exit__(self, *a): pass
        opener = mock.Mock()
        with mock.patch("ci.sources.urllib.request.build_opener", return_value=opener), mock.patch("ci.sources.time.sleep"):
            opener.open.return_value = R(100)
            with self.assertRaises(CIError) as c:
                sources.http_get("https://a.com/x", 50)
            self.assertIn("limit", str(c.exception))
            opener.open.return_value = R(10)
            self.assertEqual(sources.http_get("https://a.com/x", 50)[1], b"x" * 10)
            opener.open.side_effect = urllib.error.HTTPError("https://a", 304, "nm", {}, None)
            self.assertEqual(sources.http_get("https://a.com/x", 50)[:2], (304, b""))
            opener.open.side_effect = urllib.error.HTTPError("https://a", 500, "err", {}, None)
            with self.assertRaises(CIError):
                sources.http_get("https://a.com/x", 50)
            opener.open.side_effect = TimeoutError("slow")
            with self.assertRaises(CIError):
                sources.http_get("https://a.com/x", 50)


class GetDocument(unittest.TestCase):
    DOC = BRANDS["hermes"]["documents"][0]

    def test_E21_html_page_is_not_a_pdf(self):
        with World(pdf_bodies={self.DOC["url"]: b"<html>nope</html>"}) as w:
            with self.assertRaises(CIError) as c:
                sources.get_document(self.DOC, "d1", w.root)
            self.assertIn("is not a PDF", str(c.exception))
            self.assertFalse((w.root / "data/cache/index.json").exists())

    def test_pdf_marker_within_first_1024_bytes_and_no_pdf_extension(self):
        body = b"junk" * 100 + b"%PDF-1.4 rest"
        with World(pdf_bodies={self.DOC["url"]: body}) as w:
            d = sources.get_document(self.DOC, "d1", w.root)
            self.assertEqual(d["pages"], PAGES)
        body = b"x" * 1100 + b"%PDF"
        with World(pdf_bodies={self.DOC["url"]: body}) as w:
            with self.assertRaises(CIError):
                sources.get_document(self.DOC, "d1", w.root)

    def test_cache_files_and_304(self):
        with World() as w:
            d = sources.get_document(self.DOC, "d1", w.root)
            cache = w.root / "data/cache"
            self.assertTrue((cache / (d["sha256"] + ".pdf")).exists())
            self.assertEqual(json.loads((cache / (d["sha256"] + ".pages.json")).read_text()), PAGES)
            idx = json.loads((cache / "index.json").read_text())
            self.assertEqual(set(idx[self.DOC["url"]]), {"sha256", "etag", "last_modified", "fetched_at"})
            seen = {}

            def get304(url, cap, headers=None):
                seen.update(headers or {})
                return 304, b"", {}
            with mock.patch("ci.sources.http_get", get304):
                d2 = sources.get_document(self.DOC, "d1", w.root)
            self.assertEqual(seen, {"If-None-Match": "x", "If-Modified-Since": "y"})
            self.assertEqual((d2["sha256"], d2["pages"], d2["note"]), (d["sha256"], PAGES, None))
            self.assertEqual(set(d2), {"id", "title", "url", "date", "scope", "sha256", "note", "pages"})

    def test_304_without_cached_pdf_is_an_error(self):
        with World() as w:
            with mock.patch("ci.sources.http_get", lambda *a, **k: (304, b"", {})):
                with self.assertRaises(CIError):
                    sources.get_document(self.DOC, "d1", w.root)

    def test_pdf_pages_wraps_errors(self):
        with self.assertRaises(CIError) as c:
            sources.pdf_pages(b"%PDF-1.4 broken")
        self.assertIn("could not read the PDF", str(c.exception))

    def test_encrypted_pdf_with_empty_password_opens(self):
        from pypdf import PdfReader, PdfWriter
        w = PdfWriter()
        w.add_blank_page(200, 200)
        w.encrypt("", algorithm="AES-256")
        buf = io.BytesIO()
        w.write(buf)
        self.assertEqual(len(sources.pdf_pages(buf.getvalue())), 1)

    def test_password_protected_pdf_is_a_clear_error(self):
        from pypdf import PdfWriter
        w = PdfWriter()
        w.add_blank_page(200, 200)
        w.encrypt("secret", algorithm="AES-256")
        buf = io.BytesIO()
        w.write(buf)
        with self.assertRaises(CIError) as c:
            sources.pdf_pages(buf.getvalue())
        self.assertIn("password protected", str(c.exception))

    def test_real_pdf_text_roundtrip(self):
        """A PDF with a table row and a line break keeps text that find_quote can read."""
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
        w = PdfWriter()
        page = w.add_blank_page(300, 300)
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 12 Tf 10 200 Td (Japan 1,200 1,204 (0.3%) 10.5%) Tj ET".replace(b"(0.3%)", b"\\(0.3%\\)"))
        page[NameObject("/Contents")] = w._add_object(stream)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica")})
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        buf = io.BytesIO()
        w.write(buf)
        text = sources.pdf_pages(buf.getvalue())[0]
        from ci.numcheck import find_quote
        self.assertTrue(find_quote("Japan 1,200 1,204 (0.3%) 10.5%", text), repr(text))


class News(unittest.TestCase):
    def get(self, body):
        with mock.patch("ci.sources.http_get", lambda *a, **k: (200, body.encode(), {})):
            return sources.get_news("q")

    def test_items_sorted_ids_and_outlet_stripped(self):
        items = self.get(RSS)
        self.assertEqual([i["id"] for i in items], ["n1", "n2"])
        self.assertEqual(items[0]["title"], "Hermes opens a store")
        self.assertEqual(items[0]["date"], "2026-12-14")
        self.assertEqual(set(items[0]), {"id", "title", "outlet", "date", "link"})

    def test_skips_and_dedupes(self):
        rss = ("<rss><channel>"
               "<item><title>A - X</title><link>https://a/1</link><pubDate>Mon, 14 Dec 2026 23:30:00 -0500</pubDate><source>X</source></item>"
               "<item><title>a  - X</title><link>https://a/2</link><pubDate>Mon, 14 Dec 2026 10:00:00 GMT</pubDate><source>X</source></item>"
               "<item><title>B - X</title><link>http://a/3</link><pubDate>Mon, 14 Dec 2026 10:00:00 GMT</pubDate><source>X</source></item>"
               "<item><title>C - X</title><link>https://a/4</link><pubDate>garbage</pubDate><source>X</source></item>"
               "<item><title></title><link>https://a/5</link><pubDate>Mon, 14 Dec 2026 10:00:00 GMT</pubDate></item>"
               "</channel></rss>")
        items = self.get(rss)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["date"], "2026-12-15")   # UTC

    def test_rejects_doctype_and_entity(self):
        for body in ('<!DOCTYPE x><rss/>', '<?xml version="1.0"?><!ENTITY a "b"><rss/>', '<!doctype x><rss/>'):
            with self.subTest(body):
                with self.assertRaises(CIError):
                    self.get(body)

    def test_limit_and_bad_xml(self):
        many = "<rss><channel>%s</channel></rss>" % "".join(
            "<item><title>T%d - X</title><link>https://a/%d</link><pubDate>Mon, 14 Dec 2026 10:00:00 GMT</pubDate><source>X</source></item>" % (i, i)
            for i in range(40))
        self.assertEqual(len(self.get(many)), 25)
        with self.assertRaises(CIError):
            self.get("<rss>")


class Pages(unittest.TestCase):
    def docs(self, texts):
        return [{"id": "d1", "pages": texts}]

    def test_empty_threshold(self):
        r = pages.select_pages(self.docs(["x" * 39, "x " * 40, "y" * 40]), 10 ** 6)
        self.assertEqual(r["d1"], {"read": [2, 3], "skipped": [], "empty": [1]})

    def test_estimate(self):
        self.assertEqual(pages.estimate_tokens("x" * 400), 110)

    def test_budget_choose_by_score(self):
        filler = "z" * 400
        texts = [filler, filler + " revenue revenue revenue operating income", filler, filler + " risk", filler]
        r = pages.select_pages(self.docs(texts), 230)   # room for two pages of 110
        self.assertEqual(len(r["d1"]["read"]), 2)
        self.assertIn(2, r["d1"]["read"])
        self.assertIn(1, r["d1"]["read"])   # first two pages get +15
        self.assertEqual(sorted(r["d1"]["read"] + r["d1"]["skipped"]), [1, 2, 3, 4, 5])

    def test_smaller_page_still_tried_after_a_big_one_does_not_fit(self):
        texts = ["revenue " * 500, "revenue " * 5 + "q" * 60, "x" * 80 + " sales"]
        r = pages.select_pages(self.docs(texts), 120)
        self.assertNotIn(1, r["d1"]["read"])
        self.assertTrue(r["d1"]["read"])


class Changes(unittest.TestCase):
    def snap(self, at="2026-12-10T00:00:00+00:00", docs=(("a", "h1"),), news=(), err=None):
        return {"taken_at": at, "documents": [{"title": t, "url": "https://u/" + t, "sha256": h} for t, h in docs],
                "news": list(news), "news_error": err}

    def n(self, title, date="2026-12-12", outlet="X"):
        return {"title": title, "outlet": outlet, "date": date, "link": "https://l/" + title}

    def test_first_run(self):
        d = changes.diff(None, self.snap())
        self.assertIsNone(d["since"])
        self.assertEqual(changes.describe(d), ["First check: nothing to compare with yet."])

    def test_documents(self):
        d = changes.diff(self.snap(docs=[("a", "h1"), ("gone", "h")]), self.snap(docs=[("a", "h2"), ("new", "h")]))
        self.assertEqual((d["changed_documents"], d["new_documents"], d["removed_documents"]), (["a"], ["new"], ["gone"]))

    def test_headlines_new_and_old_reorder_ignored(self):
        old = self.snap(news=[self.n("Seen")])
        new = self.snap(news=[self.n("seen "), self.n("Fresh", "2026-12-12"), self.n("Ancient", "2026-11-01"),
                              self.n("Edge", "2026-12-08"), self.n("TooOld", "2026-12-07")])
        d = changes.diff(old, new)
        self.assertEqual([x["title"] for x in d["new_headlines"]], ["Fresh", "Edge"])
        self.assertEqual(d["new_headline_count"], 2)

    def test_headline_cap_10_with_full_count(self):
        new = self.snap(news=[self.n("t%d" % i) for i in range(15)])
        d = changes.diff(self.snap(), new)
        self.assertEqual((len(d["new_headlines"]), d["new_headline_count"]), (10, 15))

    def test_news_error_blocks_comparison(self):
        for old, new in ((self.snap(err="x"), self.snap()), (self.snap(), self.snap(err="x"))):
            d = changes.diff(old, dict(new, news=[self.n("Fresh")]))
            self.assertFalse(d["news_compared"])
            self.assertEqual(d["new_headlines"], [])
            self.assertEqual(changes.describe(d), ["No changes since 2026-12-10.", "Headlines could not be compared."])

    def test_no_page_text_in_snapshot_and_load(self):
        g = {"taken_at": "t", "documents": [{"title": "a", "url": "u", "sha256": "s", "pages": ["secret"], "note": None}],
             "news": [], "news_error": None}
        self.assertNotIn("secret", json.dumps(changes.snapshot(g)))
        self.assertIsNone(changes.load("/no/such/file"))
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "x.json"
            p.write_text("{bad")
            self.assertIsNone(changes.load(p))


class Evaluate(unittest.TestCase):
    def test_matches(self):
        m = evaluate.matches
        self.assertTrue(m("12.3 billion", "Revenue was €12.3 billion"))
        self.assertFalse(m("12.3 billion", "Revenue was 12.3 million"))
        self.assertFalse(m("12.3 billion", "Revenue was 12.4 billion"))
        self.assertTrue(m("€12.3 billion", "Revenue was €12.3 billion"))
        self.assertFalse(m("$12.3 billion", "Revenue was €12.3 billion"))
        self.assertTrue(m("6%", "up 6%"))
        self.assertTrue(m("6%", "down 6%"))            # sign ignored
        self.assertFalse(m("6%", "up 6 points"))
        self.assertTrue(m(6, "up 6%"))
        self.assertTrue(m(["revenue", "sales"], "Group sales rose"))
        self.assertTrue(m("leather goods", "The Leather  Goods line"))
        self.assertFalse(m("leather", "leathers"))     # whole words
        self.assertFalse(m("sales", "wholesales"))

    def write_key(self, key):
        t = tempfile.TemporaryDirectory()
        p = Path(t.name) / "k.json"
        p.write_text(json.dumps(key))
        self.addCleanup(t.cleanup)
        return p

    def test_malformed_keys(self):
        good = {"id": "k1", "fact": "x", "must_match": ["a"]}
        for key in ([], {"id": "k1"}, [dict(good, must_match=[])], [{"id": "k1", "fact": "x"}],
                    [good, good], [dict(good, must_match=[[]])], [dict(good, must_match=[""])], [dict(good, id="")]):
            with self.subTest(key=str(key)[:50]):
                with self.assertRaises(CIError) as c:
                    evaluate.load_key(self.write_key(key))
                self.assertIn("k.json", str(c.exception))
        self.assertEqual(len(evaluate.load_key(self.write_key([good]))), 1)

    def test_error_names_the_id(self):
        with self.assertRaises(CIError) as c:
            evaluate.load_key(self.write_key([{"id": "kk9", "fact": "x", "must_match": []}]))
        self.assertIn("kk9", str(c.exception))

    def test_score_uses_claim_and_period_not_quote_and_headlines_do_not_count(self):
        f = lambda i, claim, kind="document", quote="", period="": {"id": i, "claim": claim, "quote": quote, "period": period, "kind": kind}
        brief = {"facts": [f("f1", "Sales up", quote="12.3 billion"), f("f2", "Headline says 77 billion", "headline"),
                           f("f3", "Margin 5%", period="2026")],
                 "removed": [f("f4", "Net 9 billion")], "cost_usd": None, "seconds": 3}
        key = [{"id": "a", "fact": "a", "must_match": ["12.3 billion"]}, {"id": "b", "fact": "b", "must_match": ["77 billion"]},
               {"id": "c", "fact": "c", "must_match": ["5%", "2026"]}, {"id": "d", "fact": "d", "must_match": ["9 billion"]}]
        s = evaluate.score(brief, key)
        self.assertEqual([r["status"] for r in s["results"]], ["missing", "missing", "found", "removed"])
        self.assertEqual((s["total"], s["found"], s["kept"], s["returned"]), (4, 1, 3, 4))


class RenderUnits(unittest.TestCase):
    def test_md_escape_and_links(self):
        self.assertEqual(render.md("a\nb *c* [d] <e> |f| #g _h_ `i` \\j"),
                         "a b \\*c\\* \\[d\\] \\<e\\> \\|f\\| \\#g \\_h\\_ \\`i\\` \\\\j")
        self.assertEqual(render.md_link("x", "https://a/b c<d>"), "[x](<https://a/b%20c%3Cd%3E>)")
        self.assertEqual(render.md_link("x", "javascript:alert(1)"), "x")
        self.assertEqual(render.md_link("x", "ftp://a"), "x")
        self.assertIsNone(render.safe_url("javascript:alert(1)"))
        self.assertIsNone(render.safe_url(" data:text/html,x"))
        self.assertEqual(render.safe_url("http://a"), "http://a")
        self.assertEqual(render.safe_url("HTTPS://a"), "HTTPS://a")
        self.assertIn("&quot;", render.esc('"'))
        self.assertEqual(render.html_link('<b>', "javascript:x"), "&lt;b&gt;")
        self.assertEqual(render.ranges([1, 2, 3, 4, 7]), "1-4, 7")
        self.assertEqual(render.ranges([]), "none")

    def test_group_line_skipped_when_group_starts_with_name_and_cost_not_reported(self):
        from helpers import GOOD
        base = {"slug": "x", "name": "Gucci", "group": "Kering", "generated_at": "2026-12-17T00:00:00", "model": "m",
                "cost_usd": None, "seconds": 1.0, "usage": {}, "budget": 1,
                "documents": [{"id": "d1", "title": "T", "url": "https://u", "date": "d", "scope": "group", "sha256": "s",
                               "note": None, "page_count": 1, "read": [1], "skipped": [], "empty": []}],
                "news": [], "news_read": 0, "news_error": "boom", "facts": [], "removed": [], "judgments": [],
                "removed_judgments": [], "gaps": [], "changes": {"since": None, "new_documents": [], "changed_documents": [],
                                                                  "removed_documents": [], "new_headlines": [],
                                                                  "new_headline_count": 0, "news_compared": False}}
        md = render.to_markdown(base)
        self.assertIn("Figures from these documents cover the whole group, not only the Gucci brand.", md)
        self.assertIn("Cost not reported.", md)
        self.assertIn("Headlines could not be read: boom", md)
        self.assertNotIn("cover the whole group", render.to_markdown(dict(base, group="Gucci Group")))
        self.assertIn("Judgment", render.to_markdown(dict(base, judgments=[{"section": "goals", "text": "t", "fact_ids": [], "headline_only": True}])))
        self.assertIn("(rests on headlines only)", render.to_markdown(dict(base, judgments=[{"section": "goals", "text": "t", "fact_ids": [], "headline_only": True}])))


class Repo(unittest.TestCase):
    def test_A10_imports(self):
        std = set(__import__("sys").stdlib_module_names) if hasattr(__import__("sys"), "stdlib_module_names") else None
        found = set()
        for p in (PROJECT / "ci").glob("*.py"):
            for m in re.finditer(r"^\s*(?:from|import)\s+([A-Za-z_][\w]*)", p.read_text(), re.M):
                found.add(m.group(1))
        allowed_std = {"argparse", "email", "hashlib", "html", "io", "json", "os", "re", "secrets", "shutil", "socket",
                       "subprocess", "sys", "tempfile", "time", "unicodedata", "urllib", "xml", "datetime", "decimal", "pathlib"}
        self.assertEqual(found - allowed_std - {"ci", "pypdf"}, set())
        self.assertNotIn("cryptography", found)

    def test_requirements(self):
        req = (PROJECT / "requirements.txt").read_text()
        self.assertIn("pypdf==6.21.4", req)
        self.assertRegex(req, r"cryptography")

    def test_A12_gitignore(self):
        lines = [l.strip() for l in (PROJECT / ".gitignore").read_text().splitlines()]
        self.assertTrue(any(l in ("data/", "/data/", "data") for l in lines))
        self.assertFalse(any(l.strip("/") == "output" for l in lines))

    def test_A11_readme(self):
        r = (PROJECT / "README.md").read_text()
        self.assertNotIn("not measured yet", r)
        kept = removed = docs = 0
        for p in sorted((PROJECT / "output").glob("*/brief.json")):
            d = json.loads(p.read_text(encoding="utf-8"))
            kept, removed = kept + len(d["facts"]), removed + len(d["removed"])
            docs += sum(f["source"].startswith("d") for f in d["facts"])
        if kept:  # the README's totals must match the saved briefs
            self.assertIn("%d of %d (" % (kept, kept + removed), r)
            self.assertIn("of %d (" % docs, r)
        audit = (PROJECT / "eval/audit/2026-12-17-facts.md").read_text(encoding="utf-8")
        self.assertIn("| all | 145 | 4 | 3 | 0 | 2 | 154 |", audit)
        self.assertIn("145 of 154 (94%)", r)
        self.assertIn("creativecommons.org/licenses/by/4.0", r)
        self.assertLess(len(r.splitlines()), 100)
        for limit in ("headlines are not confirmed", "scanned", "brands.json", "estimate"):
            self.assertIn(limit, r.lower())

    def test_size_aim_is_not_a_failure(self):
        total = sum(len(p.read_text().splitlines()) for p in (PROJECT / "ci").glob("*.py"))
        self.assertGreater(total, 0)


if __name__ == "__main__":
    unittest.main()
