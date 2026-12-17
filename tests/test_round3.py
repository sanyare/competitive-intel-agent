"""Fix round 3: period field, new direction words, control characters in an old cache."""
import json
import unittest
from unittest import mock

from ci import sources
from ci.numcheck import check_numbers
from helpers import World, fact
from test_verify import gathered, run

PAGE = ("Group revenue for the 3rd quarter 2026 reached €4.1 billion, up 6% at constant exchange rates, "
        "in line with expectations for the period.")
QUOTE = "revenue for the 3rd quarter 2026 reached €4.1 billion, up 6%"


def period_run(period, page=PAGE):
    g = gathered([page])
    g["documents"][0]["title"] = "Revenue report"          # no quarter in the title
    g["documents"][0]["date"] = "2026-10-22"
    f = fact("f1", "Revenue reached €4.1 billion, up 6%", QUOTE, 1, period=period)
    res = run([f], g=g)
    return bool(res["facts"]), [r["reason"] for r in res["removed"]]


class PeriodField(unittest.TestCase):
    def test_wrong_periods_removed(self):
        for p in ("second quarter 2026", "second-quarter 2026", "first half 2026", "3Q25", "Q2 2026", "H1 2026",
                  "Second-half 2026", "fourth quarter 2026"):
            with self.subTest(p=p):
                kept, why = period_run(p)
                self.assertFalse(kept)
                self.assertEqual(why, ["the period is not stated on the page"])

    def test_right_periods_kept(self):
        for p in ("third quarter 2026", "3Q26", "Q3 2026", "third-quarter 2026", "3rd quarter 2026", "2026", ""):
            with self.subTest(p=p):
                self.assertTrue(period_run(p)[0], p)

    def test_title_with_other_quarter_does_not_help(self):
        g = gathered([PAGE])
        g["documents"][0]["title"] = "Q3 2026 revenue report"
        f = fact("f1", "Revenue reached €4.1 billion, up 6%", QUOTE, 1, period="Q2 2026")
        self.assertEqual(run([f], g=g)["facts"], [])
        f = dict(f, period="Q3 2026")
        self.assertEqual(len(run([f], g=g)["facts"]), 1)

    def test_known_limit_prior_year_on_page(self):
        """Documented limit: 3Q25 survives if 2025 appears anywhere (prior-year columns)."""
        kept, _ = period_run("3Q25", PAGE + " Prior year 2025 figures are shown for comparison.")
        self.assertTrue(kept)


def ok(c, q, ctx=None):
    return check_numbers(c, q, ctx if ctx is not None else q)


class NewDirectionWords(unittest.TestCase):
    def test_reviewer_example(self):
        self.assertIsNotNone(ok("Sales rose 5%", "Sales plunged 5%"))
        self.assertIsNone(ok("Sales fell 5%", "Sales plunged 5%"))

    def test_up_and_down_words(self):
        up = ["soared", "surged", "jumped", "rallied", "expanded", "advanced"]
        down = ["plunged", "slumped", "tumbled", "slid", "sank", "dipped", "retreated", "dwindled"]
        for w in up:
            with self.subTest(w=w):
                self.assertIsNone(ok("Sales rose 5%", "Sales %s 5%%" % w))
                self.assertIsNotNone(ok("Sales fell 5%", "Sales %s 5%%" % w))
        for w in down:
            with self.subTest(w=w):
                self.assertIsNone(ok("Sales fell 5%", "Sales %s 5%%" % w))
                self.assertIsNotNone(ok("Sales rose 5%", "Sales %s 5%%" % w))

    def test_ordinary_words_do_not_break_honest_facts(self):
        honest = [
            ("Advance payments were €5 million", "Advance payments of €5 million received"),
            ("Advance payments were 5% of sales", "Advance payments 5% of sales"),
            ("Advance payments rose 5%", "Advance payments rose 5%"),
            ("Advance payments fell 5%", "Advance payments fell 5%"),
            ("The expanded range had 5 products", "The expanded range includes 5 products"),
            ("Sales rose 5% in the expanded range", "Sales up 5% in the expanded range"),
            ("Sales in the expanded range fell 5%", "Sales in the expanded range fell 5%"),
            ("Sales fell 5%", "Advance payments, sales down 5%"),
            ("Sales were 5%", "Diploma and dip sales 5%"),
            ("Sales rose 5%", "Advance estimate: sales up 5%"),
            ("Sales rose 3%", "Sales fell 5%, advance of 3%"),
        ]
        for c, q in honest:
            with self.subTest(c=c, q=q):
                self.assertIsNone(ok(c, q))

    def test_dip_is_a_fall_not_a_noise_word(self):
        self.assertIsNone(ok("Sales fell 5%", "Sales dipped 5%"))
        self.assertIsNone(ok("Sales were down 5%", "Sales dip of 5%"))
        self.assertIsNotNone(ok("Sales rose 5%", "Sales dipped 5%"))


class ControlCharactersInOldCache(unittest.TestCase):
    DOC = {"title": "T", "url": "https://example.com/hermes_q3", "date": "2026-10-22", "scope": "group"}

    def test_cached_pages_are_cleaned_on_read(self):
        with World() as w:
            d = sources.get_document(self.DOC, "d1", w.root)
            pj = w.root / "data/cache" / (d["sha256"] + ".pages.json")
            dirty = ["Net\x00 sales\x07 rose\x1b 5%\x7f\nnext line\ttab", "ok"]
            pj.write_text(json.dumps(dirty), encoding="utf-8")        # an old cache written before the fix
            with mock.patch("ci.sources.http_get", lambda *a, **k: (304, b"", {})):
                d2 = sources.get_document(self.DOC, "d1", w.root)
            self.assertEqual(d2["pages"], ["Net sales rose 5%\nnext line\ttab", "ok"])
            self.assertEqual(json.loads(pj.read_text(encoding="utf-8")), dirty)

    def test_cache_used_after_download_failure_is_cleaned_too(self):
        from ci import CIError
        with World() as w:
            d = sources.get_document(self.DOC, "d1", w.root)
            pj = w.root / "data/cache" / (d["sha256"] + ".pages.json")
            pj.write_text(json.dumps(["Sales\x00 up\x08 5%"]), encoding="utf-8")
            with mock.patch("ci.sources.http_get", side_effect=CIError("down")):
                d2 = sources.get_document(self.DOC, "d1", w.root)
            self.assertEqual(d2["pages"], ["Sales up 5%"])
            self.assertTrue(d2["note"])

    def test_fresh_pdf_text_cleaned(self):
        page = mock.Mock()
        page.extract_text.return_value = "A\x00B\x01C\x1fD\x7fE line\nbreak\ttab"
        reader = mock.Mock(is_encrypted=False, pages=[page])
        with mock.patch("ci.sources.PdfReader", return_value=reader):
            self.assertEqual(sources.pdf_pages(b"%PDF"), ["ABCDE line\nbreak\ttab"])


if __name__ == "__main__":
    unittest.main()
