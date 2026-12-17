"""Targeted tests for fix round 1 in ci/numcheck.py."""
import unittest

from ci.numcheck import check_numbers, find_quote

MILL = "In millions of Euros\n"


def ok(claim, quote, ctx=None):
    return check_numbers(claim, quote, ctx if ctx is not None else quote)


class DirectionTiedToOwnNumber(unittest.TestCase):
    def test_swapped_two_regions(self):
        q = "Asia up 5%, Americas down 3%"
        self.assertIsNone(ok("Asia rose 5%, Americas fell 3%", q))
        self.assertIsNotNone(ok("Asia fell 5%, Americas rose 3%", q))
        self.assertIsNotNone(ok("Asia fell 5%; Americas rose 3%", "Asia up 5%; Americas down 3%"))
        self.assertIsNotNone(ok("Asia fell 5% and Americas rose 3%", "Asia up 5% and Americas down 3%"))
        self.assertIsNotNone(ok("Asia fell 5%", "Asia up 5% while Americas down 3%"))
        self.assertIsNotNone(ok("Americas rose 3%", "Asia up 5% while Americas down 3%"))

    def test_claim_uses_one_of_two_numbers(self):
        q = "Asia up 5%, Americas down 3%"
        self.assertIsNone(ok("Asia rose 5%", q))
        self.assertIsNone(ok("Americas fell 3%", q))
        self.assertIsNotNone(ok("Americas rose 3%", q))
        self.assertIsNotNone(ok("Asia fell 5%", q))

    def test_from_x_to_y(self):
        self.assertIsNone(ok("Sales rose from 5% to 6%", "Sales rose from 5% to 6%"))
        self.assertIsNotNone(ok("Sales fell from 5% to 6%", "Sales rose from 5% to 6%"))
        self.assertIsNotNone(ok("Sales rose from 5% to 6%", "Sales fell from 5% to 6%"))
        self.assertIsNone(ok("Sales rose 6% to €5 billion", "Sales up 6% to €5 billion"))

    def test_mixed_with_amount(self):
        self.assertIsNotNone(ok("Sales fell 6%, while costs rose 3%", "Sales up 6%, costs down 3%"))
        self.assertIsNotNone(ok("Sales are up 2%, down 5%", "Sales up 5%, down 2%"))
        self.assertIsNone(ok("Sales rose 6%, but profit fell 2%", "Sales rose 6%, profit fell 2%"))


class BracketPercent(unittest.TestCase):
    def test_4_5(self):
        self.assertIsNone(ok("Sales declined 4.5%", "Sales (4.5)%"))
        self.assertIsNotNone(ok("Sales grew 4.5%", "Sales (4.5)%"))
        self.assertIsNotNone(ok("Sales declined 4.5 points", "Sales (4.5)%"))


class QuarterForms(unittest.TestCase):
    def test_equivalents(self):
        for c, q in [("Q3 sales 5%", "3Q26 sales 5%"), ("third quarter sales 5%", "Q3 sales 5%"),
                     ("3rd quarter sales 5%", "Q3 sales 5%"), ("H1 sales 5%", "first half sales 5%"),
                     ("Q3 sales 5%", "Q3 2026 sales 5%")]:
            with self.subTest(c=c, q=q):
                self.assertIsNone(ok(c, q))

    def test_different_periods_removed(self):
        for c, q in [("Q2 sales 5%", "3Q26 sales 5%"), ("Q3 sales 5%", "second quarter sales 5%"),
                     ("3Q25 sales 5%", "Q3 2026 sales 5%"), ("H2 sales 5%", "first half sales 5%"),
                     ("H1 sales 5%", "second half sales 5%")]:
            with self.subTest(c=c, q=q):
                self.assertIsNotNone(ok(c, q))


class NoJoiningNoSplitting(unittest.TestCase):
    def test_find_quote(self):
        for q, p in [("sales rose to 12.3 percent", "sales rose to 12. 3 percent"),
                     ("sales 1,200 million", "sales 1, 200 million"),
                     ("sales increased 12", "sales increased 12 345"),
                     ("sales rose 12.3 percent", "sales rose 12 .3 percent"),
                     ("margin was 5", "margin was 5 .5"), ("sales of 12 million", "sales of 1 2 million")]:
            with self.subTest(q=q, p=p):
                self.assertFalse(find_quote(q, p))
        for q, p in [("sales 1,200 million", "sales 1,200 million"), ("sales of 12 345 units", "sales of 12 345 units"),
                     ("sales up 6 %", "sales up 6%"), ("sa les reached € 12.3 bil lion", "sales reached €12.3 billion")]:
            with self.subTest(q=q, p=p):
                self.assertTrue(find_quote(q, p))

    def test_grouped_number_at_end_not_split(self):
        self.assertIsNotNone(ok("Staff 846", "Headcount of 94 846"))
        self.assertIsNone(ok("Staff 94,846", "Headcount of 94 846"))


class RealHermesAndKeringRows(unittest.TestCase):
    """Rows copied from the real cached Hermes and Kering text."""

    def test_complete_rows_still_work(self):
        row = "France  417 403 3.6% 3.6%"
        self.assertIsNone(check_numbers("France sales were €417 million, up 3.6%", row, MILL + row))
        self.assertIsNone(check_numbers("France sales were €403 million", row, MILL + row))
        self.assertIsNotNone(check_numbers("France sales were €41 million", row, MILL + row))
        self.assertIsNotNone(check_numbers("France sales were €417 billion", row, MILL + row))
        self.assertIsNotNone(check_numbers("France sales were $417 million", row, MILL + row))
        self.assertIsNone(check_numbers("Perfume and Beauty fell 1.5%", "Perfume and Beauty  361 367 (1.5%) (0.7%)", MILL))
        self.assertIsNone(check_numbers("Perfume and Beauty sales were €361 million",
                                        "Perfume and Beauty  361 367 (1.5%) (0.7%)", MILL))
        self.assertIsNotNone(check_numbers("Perfume and Beauty rose 1.5%", "Perfume and Beauty  361 367 (1.5%) (0.7%)", MILL))
        k = "Corporate & Other  27 28 -5% -5%"
        self.assertIsNone(check_numbers("Corporate and Other revenue was €27 million, down 5%", k, "€m " + k + " million"))
        self.assertIsNotNone(check_numbers("Corporate and Other revenue was €27 million, up 5%", k, "million " + k))

    def test_known_limit_cut_off_row(self):
        """KNOWN LIMIT, not a failure: a quote that stops after the two spaced numbers reads them as one
        number, so the honest claim '417' is removed (a fact is lost, no wrong fact gets in)."""
        row = "France  417 403"
        self.assertIsNotNone(check_numbers("France sales were €417 million", row, MILL + row))


if __name__ == "__main__":
    unittest.main()
