import unittest

from budget.ui.calculator import CalculatorModel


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


if __name__ == "__main__":
    unittest.main()
