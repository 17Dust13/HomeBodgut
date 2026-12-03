import unittest
from datetime import date, timedelta

from budget.validators import (ValidationError, format_money, parse_amount, parse_date,
                               parse_month, validate_color, validate_name, validate_note)


class ParseAmountTests(unittest.TestCase):
    def test_integer(self):
        self.assertEqual(parse_amount("150"), 15000)

    def test_comma_and_dot_separators(self):
        self.assertEqual(parse_amount("12,5"), 1250)
        self.assertEqual(parse_amount("12.05"), 1205)

    def test_spaces_and_currency_sign(self):
        self.assertEqual(parse_amount("1 250,50 ₴"), 125050)
        self.assertEqual(parse_amount("1 000"), 100000)

    def test_no_float_rounding_error(self):
        # 0.1 + 0.2 у float дає 0.30000000000000004; у копійках похибки немає
        self.assertEqual(parse_amount("0,1") + parse_amount("0,2"), parse_amount("0,3"))

    def test_invalid_values(self):
        for value in ["", "   ", "abc", "-5", "1,234", "1.2.3", "12,", None]:
            with self.subTest(value=value):
                with self.assertRaises(ValidationError):
                    parse_amount(value)

    def test_zero(self):
        with self.assertRaises(ValidationError):
            parse_amount("0")
        self.assertEqual(parse_amount("0", allow_zero=True), 0)

    def test_negative_amount_requires_explicit_opt_in(self):
        with self.assertRaises(ValidationError):
            parse_amount("-5")
        self.assertEqual(parse_amount("-5,25", allow_zero=True, allow_negative=True), -525)

    def test_maximum(self):
        self.assertEqual(parse_amount("10000000"), 1_000_000_000)
        with self.assertRaises(ValidationError):
            parse_amount("10000000,01")


class ParseDateTests(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(parse_date("05.11.2025"), date(2025, 11, 5))
        self.assertEqual(parse_date("2025-11-05"), date(2025, 11, 5))

    def test_invalid(self):
        for value in ["", "31.02.2025", "2025/11/05", "сьогодні", "1.1.25x"]:
            with self.subTest(value=value):
                with self.assertRaises(ValidationError):
                    parse_date(value)

    def test_future_is_rejected_by_default(self):
        tomorrow = date.today() + timedelta(days=1)
        with self.assertRaises(ValidationError):
            parse_date(tomorrow.strftime("%d.%m.%Y"))
        self.assertEqual(parse_date(tomorrow.strftime("%d.%m.%Y"), allow_future=True), tomorrow)

    def test_too_old(self):
        with self.assertRaises(ValidationError):
            parse_date("31.12.1999")


class OtherValidatorsTests(unittest.TestCase):
    def test_month(self):
        self.assertEqual(parse_month("2026-02"), "2026-02")
        for value in ["2026-13", "2026-1", "26-01", "", "1999-05"]:
            with self.subTest(value=value):
                with self.assertRaises(ValidationError):
                    parse_month(value)

    def test_name_normalizes_spaces(self):
        self.assertEqual(validate_name("  Кава   з собою "), "Кава з собою")
        with self.assertRaises(ValidationError):
            validate_name("   ")
        with self.assertRaises(ValidationError):
            validate_name("x" * 51)

    def test_note_length(self):
        self.assertEqual(validate_note(" ок "), "ок")
        with self.assertRaises(ValidationError):
            validate_note("x" * 201)

    def test_color(self):
        self.assertEqual(validate_color("#A1B2C3"), "#A1B2C3")
        with self.assertRaises(ValidationError):
            validate_color("red")

    def test_format_money(self):
        self.assertEqual(format_money(123456789), "1 234 567,89 ₴")
        self.assertEqual(format_money(-505, with_currency=False), "-5,05")
        self.assertEqual(format_money(0), "0,00 ₴")
        self.assertEqual(format_money(12345, currency="USD"), "123,45 $")
        self.assertEqual(format_money(12345, currency="EUR"), "123,45 €")


if __name__ == "__main__":
    unittest.main()
