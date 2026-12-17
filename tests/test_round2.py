"""Fix round 2: replacement minimum, review problems 1 to 6 and 10, and http_get."""
import glob
import http.client
import json
import re
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from ci import CIError, evaluate, sources
from ci.numcheck import check_numbers, find_quote
from helpers import BAD, FIVE, GOOD, World, claude_stdout, reply_for, run_main

PROJECT = Path(__file__).resolve().parent.parent


def ok(claim, quote, ctx=None):
    return check_numbers(claim, quote, ctx if ctx is not None else quote)


def cached_page(needle):
    """Real cached page text containing needle, or skip the test."""
    for f in glob.glob(str(PROJECT / "data/cache/*.pages.json")):
        with open(f, encoding="utf-8") as fh:
            pages = json.load(fh)
        for page in pages:
            if needle in page:
                return page
    raise unittest.SkipTest("cached document not present: " + needle)


class ReplacementMinimum(unittest.TestCase):
    def test_fewer_than_five_replacing_saves_nothing(self):
        with World() as w:
            w.stdout = claude_stdout(reply_for(FIVE + [BAD]))
            self.assertEqual(run_main(w, ["brief", "hermes"])[0], 0)
            before = w.tree()
            w.stdout = claude_stdout(reply_for(FIVE[:4]))
            code, out, err = run_main(w, ["brief", "hermes"])
            self.assertEqual(code, 1)
            self.assertIn("Only 4 document facts passed the check", err)
            self.assertIn("previous brief was kept", err)
            self.assertNotIn("Traceback", err)
            self.assertEqual(w.tree(), before)

    def test_exactly_five_replaces_and_first_brief_needs_only_one(self):
        with World() as w:
            w.stdout = claude_stdout(reply_for([GOOD]))
            self.assertEqual(run_main(w, ["brief", "hermes"])[0], 0)       # first brief: 1 is enough
            w.stdout = claude_stdout(reply_for(FIVE))
            self.assertEqual(run_main(w, ["brief", "hermes"])[0], 0)       # 5 replaces
            self.assertEqual(len(json.loads((w.root / "output/hermes/brief.json").read_text())["facts"]), 5)


class Problem1StartInsideGroupedNumber(unittest.TestCase):
    RICH = "Operating profit was € 3 129 million, up by 33% compared to the prior-year period."

    def test_cut_quote_not_found_honest_one_kept(self):
        self.assertFalse(find_quote("129 million, up by 33% compared to the prior-year", self.RICH))
        q = "€ 3 129 million, up by 33% compared to the prior-year"
        self.assertTrue(find_quote(q, self.RICH))
        self.assertIsNone(ok("Operating profit was €3,129 million, up 33%", q, self.RICH))
        self.assertIsNotNone(ok("Operating profit was €129 million, up 33%", q, self.RICH))

    def test_hermes_shares(self):
        page = "Hermes redeemed 94 846 shares for € 160 million"
        self.assertFalse(find_quote("846 shares for € 160 million", page))
        self.assertTrue(find_quote("94 846 shares for € 160 million", page))

    def test_sign_then_space(self):
        self.assertFalse(find_quote("0.3%) 10.5% of sales", "Japan ( 0.3%) 10.5% of sales"))
        self.assertFalse(find_quote("5% fall in sales", "sales - 5% fall in sales"))
        self.assertFalse(find_quote("4% growth overall", "sales + 4% growth overall"))
        self.assertTrue(find_quote("5% fall in sales", "sales 5% fall in sales"))
        self.assertTrue(find_quote("(0.3%) 10.5% of sales", "Japan (0.3%) 10.5% of sales"))


class Problem2SpacedDashes(unittest.TestCase):
    def test_direction_survives_dash(self):
        self.assertIsNotNone(ok("Watches rose 2%", "Watches – down 2%"))
        self.assertIsNone(ok("Watches fell 2%", "Watches – down 2%"))
        self.assertIsNotNone(ok("Sales reached €12.3 billion, down 6%", "Sales reached €12.3 billion — up 6%"))
        self.assertIsNone(ok("Sales reached €12.3 billion, up 6%", "Sales reached €12.3 billion — up 6%"))
        # claim side: the dash in the claim must not eat 'down' either
        self.assertIsNotNone(ok("Sales reached €12.3 billion — down 6%", "Sales reached €12.3 billion, up 6%"))

    def test_unit_survives_dash(self):
        self.assertIsNone(ok("It was €5 million, down 3%", "€5 million – down 3%"))
        self.assertIsNotNone(ok("It was €5 billion, down 3%", "€5 million – down 3%"))
        self.assertIsNotNone(ok("It was €5 million, up 3%", "€5 million – down 3%"))

    def test_quote_matching_still_joins_broken_words(self):
        self.assertTrue(find_quote("re-election of the board", "the re -election of the board"))
        self.assertTrue(find_quote("macro-economic trends", "macro\n -\neconomic trends"))
        self.assertTrue(find_quote("management of fine goods", "manage-\nment of fine goods"))
        self.assertTrue(find_quote("sales of 57 148 units", "sales of 57 148 units"))
        self.assertFalse(find_quote("sales of 57148 units", "sales of 57 148 units"))


class Problem3HyphenatedPeriods(unittest.TestCase):
    def test_quarters_and_halves(self):
        q = "Third quarter sales reached €4.1 billion"
        self.assertEqual(ok("Second-quarter sales reached €4.1 billion", q), "'q2' is not in the quote")
        self.assertEqual(ok("Second quarter sales reached €4.1 billion", q), "'q2' is not in the quote")
        self.assertIsNone(ok("Third-quarter sales reached €4.1 billion", q))
        self.assertIsNotNone(ok("Second-half sales were 5%", "First half sales were 5%"))
        self.assertIsNone(ok("First-half sales were 5%", "First half sales were 5%"))
        self.assertIsNone(ok("First-half sales were 5%", "first-half sales were 5%"))


class Problem4FalseFall(unittest.TestCase):
    FR = "France  417 403 3.6% 3.6%"
    JP = "Japan  1,200 1,204 (0.3%) 10.5%"

    def test_unsigned_figures_are_rises(self):
        self.assertIsNotNone(ok("France sales fell 3.6%", self.FR))
        self.assertIsNotNone(ok("Japan fell 10.5%", self.JP))
        self.assertIsNotNone(ok("Japan was down 10.5%", self.JP))
        self.assertIsNotNone(ok("France declined 3.6%", self.FR))
        self.assertIsNotNone(ok("Margin was -3.6%", self.FR))

    def test_honest_ones_kept(self):
        self.assertIsNone(ok("France sales rose 3.6%", self.FR))
        self.assertIsNone(ok("Japan rose 10.5%", self.JP))
        self.assertIsNone(ok("Japan slipped 0.3%", self.JP))
        self.assertIsNone(ok("Japan fell 0.3%", self.JP))
        self.assertIsNone(ok("Sales fell 5%", "Sales down 5%"))
        self.assertIsNone(ok("Sales fell 5%", "Sales -5%"))
        self.assertIsNone(ok("Sales were 5% lower", "Sales of 5% below last year"))


class Problem5UnitsFromHeadings(unittest.TestCase):
    ROW = "Group total 11,561.4 +7.2% +7.7% +11.9% 35,337.6 +6.9% +6.9% +7.7%"

    def test_real_loreal_page_2(self):
        page = cached_page("Group total 11,561.4")
        self.assertTrue(find_quote(self.ROW, page))
        self.assertIsNone(check_numbers("Group total was €11,561.4 million, up 7.7%", self.ROW, page))
        self.assertIsNotNone(check_numbers("Group total was €11,561.4 billion", self.ROW, page))
        self.assertIsNotNone(check_numbers("Group total was $11,561.4 million", self.ROW, page))
        self.assertIsNotNone(check_numbers("Group total was £11,561.4 million", self.ROW, page))
        self.assertIsNotNone(check_numbers("Group total was €11,561.4 thousand", self.ROW, page))

    def test_heading_forms(self):
        for head in ("In millions of euros", "in million of euros", "(in € million)", "in €m", "EUR m"):
            with self.subTest(head=head):
                ctx = head + "\nNet income 1,234"
                self.assertIsNone(check_numbers("Net income was €1,234 million", "Net income 1,234", ctx))
                self.assertIsNotNone(check_numbers("Net income was €1,234 billion", "Net income 1,234", ctx))
                self.assertIsNotNone(check_numbers("Net income was $1,234 million", "Net income 1,234", ctx))

    def test_no_heading_two_mentions_not_guessed(self):
        ctx = "Sales were 35 billion euros. Margin 1,234 million. Rate 1€=$ 1.1355. Net income 1,234"
        self.assertIsNotNone(check_numbers("Net income was €1,234 million", "Net income 1,234", ctx))
        self.assertIsNotNone(check_numbers("Net income was $1,234 million", "Net income 1,234", ctx))

    def test_single_mention_still_counts(self):
        ctx = "All figures are in millions of dollars"
        self.assertIsNone(check_numbers("Net income was $1,234 million", "Net income 1,234", ctx))
        self.assertIsNotNone(check_numbers("Net income was €1,234 million", "Net income 1,234", ctx))

    def test_real_richemont_rows(self):
        page = cached_page("Sales by region")
        row = "Europe  2 901  2 586  +13%  +12%  23%"
        self.assertTrue(find_quote(row, page))
        self.assertIsNone(check_numbers("Europe sales were €2,901 million, up 13%", row, page))
        self.assertIsNotNone(check_numbers("Europe sales were €2,901 billion", row, page))
        self.assertIsNotNone(check_numbers("Europe sales fell 13%", row, page))


class Problem6Keys(unittest.TestCase):
    def keys(self):
        for f in sorted(glob.glob(str(PROJECT / "eval/keys/*.json"))):
            yield Path(f).name, evaluate.load_key(Path(f))

    def test_every_key_matches_its_own_fact_sentence(self):
        n = 0
        for name, key in self.keys():
            for k in key:
                n += 1
                with self.subTest(key=name + ":" + k["id"]):
                    for e in k["must_match"]:
                        self.assertTrue(evaluate.matches(e, k["fact"]), "%r not in %r" % (e, k["fact"]))
                    for x in k.get("must_not_match", []):
                        self.assertFalse(evaluate.matches(x, k["fact"]), "must_not_match %r hits own fact" % x)
        self.assertGreater(n, 0)

    def test_hyphen_forms(self):
        self.assertTrue(evaluate.matches("commerce", "E-commerce grew"))
        self.assertTrue(evaluate.matches("SAPMENA", "SAPMENA-SSA zone"))
        self.assertFalse(evaluate.matches("commerce", "ecommercial"))

    def test_must_not_match_validation(self):
        base = {"id": "k1", "fact": "x", "must_match": ["a"]}
        for bad in ("Perfumes", [""], [1], [" "], {"a": 1}):
            with self.subTest(bad=bad):
                with tempfile.TemporaryDirectory() as t:
                    p = Path(t) / "k.json"
                    p.write_text(json.dumps([dict(base, must_not_match=bad)]))
                    with self.assertRaises(CIError):
                        evaluate.load_key(p)
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "k.json"
            p.write_text(json.dumps([dict(base, must_not_match=["b"])]))
            self.assertEqual(len(evaluate.load_key(p)), 1)

    def test_division_figure_is_not_lvmh_group_growth(self):
        key = [k for k in dict(self.keys())["lvmh.json"] if k["id"] == "lvmh-02"]
        div = {"id": "f1", "kind": "document", "claim": "Perfumes & Cosmetics grew 1%", "period": "Q3 2026", "quote": ""}
        grp = {"id": "f2", "kind": "document", "claim": "LVMH group organic revenue growth was 1%", "period": "Q3 2026", "quote": ""}
        mk = lambda *fs: {"facts": list(fs), "removed": [], "cost_usd": 0, "seconds": 0}
        self.assertEqual(evaluate.score(mk(div), key)["results"][0]["status"], "missing")
        self.assertEqual(evaluate.score(mk(div, grp), key)["results"][0]["status"], "found")
        for name in ("Fashion & Leather Goods", "Wines & Spirits", "Selective Retailing", "Watches & Jewelry in Asia"):
            with self.subTest(name=name):
                f = dict(div, claim="%s grew 1%%" % name)
                self.assertNotEqual(evaluate.score(mk(f), key)["results"][0]["status"], "found")

    def test_must_not_match_in_score_generic(self):
        key = [{"id": "k", "fact": "f", "must_match": ["1%"], "must_not_match": ["division"]}]
        mk = lambda claim: {"facts": [{"id": "f", "kind": "document", "claim": claim, "period": ""}],
                            "removed": [], "cost_usd": 0, "seconds": 0}
        self.assertEqual(evaluate.score(mk("The division grew 1%"), key)["results"][0]["status"], "missing")
        self.assertEqual(evaluate.score(mk("Divisions grew 1%"), key)["results"][0]["status"], "found")  # whole words
        self.assertEqual(evaluate.score(mk("The group grew 1%"), key)["results"][0]["status"], "found")


class Problem10MarkdownAnchors(unittest.TestCase):
    def test_every_fact_link_has_a_target(self):
        judg = [{"section": s, "text": "A view.", "fact_ids": ["f1", "f3", "f6"]}
                for s in ("so_what", "goals", "strategy", "likely_moves")]
        with World() as w:
            w.stdout = claude_stdout(reply_for(FIVE + [BAD], judg))
            self.assertEqual(run_main(w, ["brief", "hermes"])[0], 0)
            md = (w.root / "output/hermes/brief.md").read_text()
            html = (w.root / "output/hermes/brief.html").read_text()
            links = set(re.findall(r"\(<#(fact-[^>]+)>\)", md))
            self.assertEqual(links, {"fact-f1", "fact-f3", "fact-f6"})
            for target in links:
                self.assertIn('<a id="%s"></a>' % target, md)
            for target in set(re.findall(r'href="#(fact-[^"]+)"', html)):
                self.assertIn('id="%s"' % target, html)
            self.assertNotIn('<a id="fact-f2"', md)      # removed fact has no anchor

    def test_odd_ids_are_not_linked(self):
        weird = dict(GOOD, id='f1"><script>x</script>')
        with World() as w:
            w.stdout = claude_stdout(reply_for([weird] + FIVE[1:],
                                               [{"section": "goals", "text": "A.", "fact_ids": [weird["id"]]}]))
            self.assertEqual(run_main(w, ["brief", "hermes"])[0], 0)
            md = (w.root / "output/hermes/brief.md").read_text()
            self.assertNotRegex(md, r'(?<!\\)<a id="fact-f1"')
            self.assertNotIn("fact-f1\"><script", md)
            self.assertNotRegex(md.lower(), r"(?<!\\)<script")

    def test_control_characters_in_md(self):
        from ci import render
        self.assertNotRegex(render.md("a\x00b\x07c\x1bd"), r"[\x00-\x08\x0b-\x1f]")
        self.assertNotRegex(render.md_link("x", "https://a/b\nc\x00d"), r"[\x00-\x1f]")


class DuplicateIdAndNul(unittest.TestCase):
    def test_removed_id_counts_as_used(self):
        from test_verify import gathered, run
        bad = dict(GOOD, claim="Revenue was €1 billion")      # fails the number check
        later = dict(GOOD)                                          # same id f1, would pass
        res = run([bad, later])
        self.assertEqual(res["facts"], [])
        self.assertEqual([r["reason"] for r in res["removed"]][1], "duplicate or missing id")

    def test_nul_removed_from_pdf_text(self):
        from unittest import mock as m
        page = m.Mock()
        page.extract_text.return_value = "Net\x00 sales"
        reader = m.Mock(is_encrypted=False, pages=[page])
        with m.patch("ci.sources.PdfReader", return_value=reader):
            self.assertEqual(sources.pdf_pages(b"%PDF"), ["Net sales"])


class HttpGetBroadExcept(unittest.TestCase):
    def get(self, **opener_kw):
        opener = mock.Mock()
        opener.open.configure_mock(**opener_kw)
        with mock.patch("ci.sources.urllib.request.build_opener", return_value=opener), mock.patch("ci.sources.time.sleep"):
            return sources.http_get("https://a.com/x", 50)

    def resp(self, body, status=200, headers=None):
        r = mock.MagicMock()
        r.__enter__.return_value = r
        r.read.return_value = body
        r.status, r.headers = status, headers or {"ETag": "e"}
        return r

    def test_failed_download_becomes_clear_message(self):
        for exc in (http.client.IncompleteRead(b"ab", 10), http.client.RemoteDisconnected("gone"),
                    ConnectionResetError("reset"), RuntimeError("odd")):
            with self.subTest(exc=type(exc).__name__):
                with self.assertRaises(CIError) as c:
                    self.get(side_effect=exc)
                self.assertTrue(str(c.exception).startswith("could not download https://a.com/x"), str(c.exception))

    def test_read_failure_midway(self):
        r = self.resp(b"")
        r.read.side_effect = http.client.IncompleteRead(b"partial", 100)
        with self.assertRaises(CIError):
            self.get(return_value=r)

    def test_good_result_is_returned_unchanged(self):
        status, body, headers = self.get(return_value=self.resp(b"%PDF-1.7 data"))
        self.assertEqual((status, body, headers), (200, b"%PDF-1.7 data", {"ETag": "e"}))

    def test_other_specific_errors_keep_their_own_message(self):
        with self.assertRaises(CIError) as c:
            self.get(return_value=self.resp(b"x" * 51))
        self.assertIn("larger than the", str(c.exception))
        self.assertNotIn("could not download", str(c.exception))
        with self.assertRaises(CIError) as c:
            self.get(side_effect=urllib.error.HTTPError("https://a", 404, "nf", {}, None))
        self.assertIn("HTTP 404", str(c.exception))
        self.assertEqual(self.get(side_effect=urllib.error.HTTPError("https://a", 304, "nm", {}, None))[:2], (304, b""))

    def test_does_not_swallow_ctrl_c(self):
        with self.assertRaises(KeyboardInterrupt):
            self.get(side_effect=KeyboardInterrupt())

    def test_a_failed_download_never_reaches_get_document_as_data(self):
        """A broken download with no cache stops the brand; with a cache it is labelled with a note."""
        doc = {"title": "T", "url": "https://a.com/x", "date": "d", "scope": "brand"}
        with World() as w:
            with mock.patch("ci.sources.http_get", side_effect=CIError("could not download x: IncompleteRead")):
                with self.assertRaises(CIError):
                    sources.get_document(doc, "d1", w.root)


if __name__ == "__main__":
    unittest.main()
