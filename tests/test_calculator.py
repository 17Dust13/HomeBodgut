import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from budget.ui.calculator import (
    CalculatorModel, convert_currency, default_calculator_settings,
    load_calculator_settings, save_calculator_settings,
)


class CalculatorModelTests(unittest.TestCase):
    def setUp(self):
        self.calculator = CalculatorModel()

    def enter(self, value):
        for character in value:
            if character == ".":
                self.calculator.input_decimal()
            else:
                self.calculator.input_digit(character)

    def test_decimal_arithmetic_and_chained_operations(self):
        self.enter("1.2")
        self.calculator.set_operator("+")
        self.enter("3.4")
        self.calculator.set_operator("*")
        self.enter("2")
        self.calculator.equals()

        self.assertEqual(self.calculator.display, "9.2")

    def test_division_by_zero_shows_error_and_next_digit_recovers(self):
        self.enter("8")
        self.calculator.set_operator("/")
        self.enter("0")
        self.calculator.equals()

        self.assertEqual(self.calculator.display, "Помилка")
        self.calculator.input_digit("7")
        self.assertEqual(self.calculator.display, "7")

    def test_percent_sign_and_backspace(self):
        self.enter("25")
        self.calculator.percent()
        self.assertEqual(self.calculator.display, "0.25")
        self.calculator.toggle_sign()
        self.assertEqual(self.calculator.display, "-0.25")
        self.calculator.backspace()
        self.assertEqual(self.calculator.display, "-0.2")

    def test_percent_can_be_used_as_an_operator_operand(self):
        self.enter("200")
        self.calculator.set_operator("+")
        self.enter("10")
        self.calculator.percent()
        self.calculator.equals()

        self.assertEqual(self.calculator.display, "200.1")

    def test_completed_operation_can_be_recalled_and_reused(self):
        self.enter("12")
        self.calculator.set_operator("+")
        self.enter("3")
        self.calculator.equals()

        self.assertEqual(self.calculator.last_expression, "12 + 3")
        self.calculator.set_value(Decimal("15"))
        self.assertEqual(self.calculator.display, "15")
        self.assertIsNone(self.calculator.last_expression)


class CalculatorCurrencyTests(unittest.TestCase):
    def test_converts_between_currencies_using_user_rates(self):
        currencies = [
            {"code": "UAH", "name": "Hryvnia", "rate": "1"},
            {"code": "USD", "name": "Dollar", "rate": "40,5"},
            {"code": "EUR", "name": "Euro", "rate": "44"},
        ]

        self.assertEqual(
            convert_currency(Decimal("10"), "USD", "EUR", currencies),
            Decimal("9.20"),
        )

    def test_requires_rates_for_conversion(self):
        with self.assertRaisesRegex(ValueError, "задайте курси"):
            convert_currency(
                Decimal("10"), "USD", "EUR",
                [{"code": "USD", "name": "Dollar", "rate": ""}],
            )

    def test_settings_preserve_custom_currencies_and_history(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "calculator.json"
            settings = default_calculator_settings()
            settings["currencies"].append({
                "code": "CAD", "name": "Canadian dollar", "rate": "30.5",
            })
            settings["currency"] = "CAD"
            settings["history"] = [{
                "expression": "2 + 3 = 5 CAD",
                "result": "5",
                "currency": "CAD",
                "timestamp": "2026-12-02T10:00:00",
            }]

            save_calculator_settings(path, settings)

            self.assertEqual(load_calculator_settings(path), settings)


if __name__ == "__main__":
    unittest.main()
