import unittest

from ci.numcheck import check_numbers, find_quote, normalise

Q = "amounted to €12.3 billion, up\n6% at constant exchange rates"
JAPAN = "Japan  1,200 1,204 (0.3%) 10.5% "
MILLIONS = "In millions of Euros\n" + JAPAN


def ok(claim, quote, ctx=None):
    return check_numbers(claim, quote, ctx if ctx is not None else quote)


class SpecEdgeCases(unittest.TestCase):
    def test_E1_line_break_kept(self):
        self.assertTrue(find_quote("amounted to €12.3 billion, up 6%", "Revenue " + Q))
        self.assertIsNone(ok("Revenue reached €12.3 billion, up 6%", "amounted to €12.3 billion, up 6%"))

    def test_E2_unit(self):
        self.assertEqual(ok("Revenue reached €12.3 million, up 6%", Q),
                         "the unit of 12.3 million differs from the quote")

    def test_E3_currency(self):
        self.assertEqual(ok("Revenue reached $12.3 billion, up 6%", Q),
                         "the currency of 12.3 billion differs from the quote")

    def test_E4_direction(self):
        self.assertEqual(ok("Revenue fell 6% to €12.3 billion", Q),
                         "the direction (up or down) of 6% differs from the quote")

    def test_E5_number(self):
        self.assertEqual(ok("Revenue reached €12.4 billion", Q), "number 12.4 billion is not in the quote")

    def test_E6_table_unit_and_direction(self):
        self.assertIsNone(check_numbers("Japan slipped 0.3% to €1,200 million", JAPAN, MILLIONS))
        self.assertEqual(check_numbers("Japan rose 0.3% to €1,200 million", JAPAN, MILLIONS),
                         "the direction (up or down) of 0.3% differs from the quote")

    def test_E7_split_thousands(self):
        quote = "redeemed 94 846 shares for €160 million"
        self.assertIsNone(ok("The group bought back 94,846 shares for €160 million", quote))
        self.assertIsNotNone(ok("The group bought back 846 shares for €160 million", quote))

    def test_E8_table_row(self):
        self.assertIsNone(check_numbers("France sales were €417 million, up 3.6%", "France 417 403 3.6% 3.6%",
                                        "In millions of Euros France 417 403 3.6% 3.6%"))

    def test_E9_prefix_digit(self):
        self.assertFalse(find_quote("5.5% margin", "an operating 15.5% margin"))
        self.assertTrue(find_quote("5.5% margin", "an operating 5.5% margin"))

    def test_E10_hyphen_and_ligature_and_quotes(self):
        page = "the manage-\nment of ﬁne “goods”"
        self.assertTrue(find_quote('management of fine "goods"', page))

    def test_E11_quarter(self):
        q = "Third quarter sales reached €4.1 billion"
        self.assertIsNone(ok("Q3 sales reached €4.1 billion", q))
        self.assertEqual(ok("Q2 sales reached €4.1 billion", q), "'q2' is not in the quote")

    def test_E12_number_words(self):
        q = "Three new leather goods workshops"
        self.assertIsNone(ok("3 new workshops", q))
        self.assertIsNotNone(ok("Four new workshops", q))


class AlteredClaimsAlwaysRemoved(unittest.TestCase):
    """One change to digit, unit, currency or direction must never pass."""
    CASES = [
        ("Sales were 5 billion", "Sales 5 billion", "Sales were 50 billion"),
        ("Sales were 5 billion", "Sales 5 billion", "Sales were 6 billion"),
        ("Sales were 5 billion", "Sales 5 billion", "Sales were 5 million"),
        ("Sales were 5 billion", "Sales 5 billion", "Sales were 5 trillion"),
        ("Sales rose 5%", "Sales up 5%", "Sales rose 5 points"),
        ("Sales rose 5%", "Sales up 5%", "Sales rose 5.1%"),
        ("Sales rose 5%", "Sales up 5%", "Sales fell 5%"),
        ("Sales rose 5%", "Sales up 5%", "Sales were lower by 5%"),
        ("Sales fell 5%", "Sales down 5%", "Sales rose 5%"),
        ("Sales fell 5%", "Sales -5%", "Sales grew 5%"),
        ("Sales were €5 billion", "Sales €5 billion", "Sales were $5 billion"),
        ("Sales were €5 billion", "Sales €5 billion", "Sales were £5 billion"),
        ("Sales were €5 billion", "Sales €5 billion", "Sales were CHF 5 billion"),
        ("Sales were CHF 5 billion", "Sales CHF 5 billion", "Sales were EUR 5 billion"),
        ("Employees 20 000", "Employees 20 000", "Employees 2,000"),
        ("Margin 40.2%, down 2.1 points", "Margin 40.2%, down 2.1 points", "Margin 40.2%, up 2.1 points"),
        ("Margin 40.2%, down 2.1 points", "Margin 40.2%, down 2.1 points", "Margin 40.3%, down 2.1 points"),
        ("Margin 40.2%, down 2.1 points", "Margin 40.2%, down 2.1 points", "Margin 40.2%, down 2.1 bps"),
        ("Sales Q3 5%", "Q3 sales 5%", "Sales Q2 5%"),
        ("Sales Q3 5%", "Q3 sales 5%", "Sales H1 5%"),
        ("Sales were 3%", "Sales (3%)", "Sales rose 3%"),
        ("Sales were 3%", "Sales -3%", "Sales were up 3%"),
        ("Sales were 12.3 million", "Sales 1,234 in millions", "Sales were 1.234 million"),
    ]

    def test_each(self):
        for _, quote, bad in self.CASES:
            with self.subTest(quote=quote, bad=bad):
                self.assertIsNotNone(ok(bad, quote), "altered claim passed: %r vs %r" % (bad, quote))


class HonestFactsKept(unittest.TestCase):
    def test_equivalent_forms(self):
        cases = [
            ("Sales were €5 bn", "Sales €5 billion"),
            ("Sales were €5 billion", "Sales €5bn"),
            ("Sales were 5 percent", "Sales 5%"),
            ("Sales were 5 billion euros", "Sales €5 billion"),
            ("Sales were EUR 5 billion", "Sales €5 billion"),
            ("Sales were $5 billion", "Sales USD 5 billion"),
            ("Sales rose 1.5 percentage points", "Sales up 1.5 pts"),
            ("Leather goods grew 10%", "Leather Goods and Saddlery (+10%) demonstrated remarkable performance"),
            ("Sales fell 5%", "Sales -5%"),
            ("Sales fell 5%", "Sales (5%)"),
            ("Sales were 5% lower", "Sales of 5% below last year"),
            ("Margin 40.2%, down 2.1 points", "Margin 40.2% (-2.1 pts)"),
            ("Sales rose 10,5%", "Sales +10,5%"),
            ("Sales rose 6% in the first half", "H1 sales up 6%"),
            ("Sales 12 months", "Sales 12 months"),
            ("Sales rose 5% in 2025", "Sales rose 5% in 2025"),
        ]
        for claim, quote in cases:
            with self.subTest(claim=claim, quote=quote):
                self.assertIsNone(ok(claim, quote))

    def test_unit_and_currency_from_page_heading(self):
        ctx = "In millions of euros. Net income 1,234"
        self.assertIsNone(check_numbers("Net income was €1,234 million", "Net income 1,234", ctx))
        self.assertIsNotNone(check_numbers("Net income was €1,234 billion", "Net income 1,234", ctx))
        self.assertIsNotNone(check_numbers("Net income was $1,234 million", "Net income 1,234", ctx))
        self.assertIsNotNone(check_numbers("Net income was €1,234 million", "Net income 1,234",
                                           "In millions of dollars. Net income 1,234"))

    def test_claim_without_year_when_quote_has_year_ok(self):
        self.assertIsNone(ok("Sales rose 5%", "Sales rose 5% in 2025"))

    def test_year_not_in_quote_removed(self):
        self.assertIsNotNone(ok("In 2025 sales rose 5%", "Sales rose 5%"))


class StraySpaces(unittest.TestCase):
    def test_spaces_inside_words_and_symbols(self):
        page = "Taiko Li, sa les reached € 12.3 bil lion, up 6 %"
        self.assertTrue(find_quote("sales reached €12.3 billion, up 6%", page))
        self.assertTrue(find_quote("Taiko Li", "Ta iko Li"))

    def test_spaces_are_not_added_between_digits(self):
        self.assertFalse(find_quote("sales of 12 million now", "sales of 1 2 million now"))
        self.assertFalse(find_quote("sales rose 105 percent", "sales rose 10 5 percent"))
        self.assertFalse(find_quote("sales rose 10 5 percent", "sales rose 105 percent"))
        self.assertFalse(find_quote("sales rose 10 percent", "sales rose 1 0 percent"))

    def test_separate_numbers_not_joined_in_claims(self):
        self.assertIsNotNone(ok("Sales of 57148", "Sales of 57 14"))
        self.assertIsNotNone(ok("Sales of 5714", "Sales of 57 14"))

    def test_quote_cannot_be_a_prefix_or_suffix_of_a_longer_number(self):
        self.assertFalse(find_quote("sold 345 units", "sold 12 345 units"))
        self.assertFalse(find_quote("margin was 5", "margin was 5.5"))
        self.assertFalse(find_quote("margin was 5", "margin was 55"))
        self.assertFalse(find_quote("sales up 6", "sales up 6%"))

    def test_space_after_point_does_not_join_two_numbers(self):
        """'12. 3 new stores' holds the numbers 12 and 3, never 12.3."""
        self.assertFalse(find_quote("sales rose to 12.3 percent", "sales rose to 12. 3 percent"))
        self.assertFalse(find_quote("sales were 1,200 million", "sales were 1, 200 million"))

    def test_quote_ending_in_number_is_not_a_prefix_of_a_grouped_number(self):
        """'increased 12' must not be found inside 'increased 12 345' (twelve thousand)."""
        self.assertFalse(find_quote("sales increased 12", "sales increased 12 345"))


class GroupedNumberAtEndOfQuote(unittest.TestCase):
    def test_trailing_grouped_number_is_not_split(self):
        """'94 846' at the end of a quote is one number; 846 alone must not pass (see E7)."""
        self.assertIsNotNone(ok("The group employs 846 people", "Headcount of 94 846"))
        self.assertIsNotNone(ok("The group employs 20 people", "Employees 20 000"))
        self.assertIsNone(ok("The group employs 94,846 people", "Headcount of 94 846"))


class DirectionMix(unittest.TestCase):
    def test_swapped_directions_in_one_sentence(self):
        """Claim and quote both hold 'up' and 'down'; swapping which number goes which way must fail."""
        self.assertIsNotNone(ok("Sales fell 6%, while costs rose 3%", "Sales up 6%, costs down 3%"))
        self.assertIsNotNone(ok("Sales are up 2%, down 5%", "Sales up 5%, down 2%"))


class Normalise(unittest.TestCase):
    def test_dashes_and_spacing(self):
        self.assertEqual(normalise("macro\n -\neconomic"), "macroeconomic")
        self.assertEqual(normalise("Re -elected"), "reelected")
        self.assertEqual(normalise("A–B"), "ab")

    def test_digit_hyphen_kept(self):
        self.assertEqual(normalise("2025-2026"), "2025-2026")


if __name__ == "__main__":
    unittest.main()
