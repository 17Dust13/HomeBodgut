"""Логіка простого калькулятора."""

from __future__ import annotations

from decimal import Decimal


class CalculatorModel:
    """Стан калькулятора з послідовним виконанням арифметичних операцій."""

    _MAX_DIGITS = 16
    _OPERATORS = {"+", "-", "*", "/"}

    def __init__(self) -> None:
        self.clear()

    @property
    def display(self) -> str:
        return self._display

    def clear(self) -> None:
        self._display = "0"
        self._stored: Decimal | None = None
        self._operator: str | None = None
        self._replace_display = True
        self._error = False

    def input_digit(self, digit: str) -> None:
        if digit not in "0123456789" or len(digit) != 1:
            raise ValueError("Очікується одна цифра.")
        if self._error or self._replace_display:
            self._display = digit
            self._error = False
            self._replace_display = False
        elif self._display == "0":
            self._display = digit
        elif sum(character.isdigit() for character in self._display) < self._MAX_DIGITS:
            self._display += digit

    def input_decimal(self) -> None:
        if self._error or self._replace_display:
            self._display = "0."
            self._error = False
            self._replace_display = False
        elif "." not in self._display:
            self._display += "."

    def set_operator(self, operator: str) -> None:
        if operator not in self._OPERATORS:
            raise ValueError("Невідома арифметична операція.")
        if self._error:
            return
        current = Decimal(self._display)
        if self._operator is not None and not self._replace_display:
            if not self._apply_pending(current):
                return
        elif self._stored is None:
            self._stored = current
        self._operator = operator
        self._replace_display = True

    def equals(self) -> None:
        if self._error or self._operator is None or self._stored is None:
            return
        current = self._stored if self._replace_display else Decimal(self._display)
        if self._apply_pending(current):
            self._stored = None
            self._operator = None
            self._replace_display = True

    def percent(self) -> None:
        if not self._error:
            self._display = self._format(Decimal(self._display) / Decimal(100))
            self._replace_display = False

    def toggle_sign(self) -> None:
        if self._error or Decimal(self._display) == 0:
            return
        self._display = self._display[1:] if self._display.startswith("-") else (
            "-" + self._display)

    def backspace(self) -> None:
        if self._error:
            self.clear()
        elif not self._replace_display:
            value = self._display[:-1]
            self._display = "0" if value in ("", "-") else value

    def _apply_pending(self, right: Decimal) -> bool:
        left = self._stored
        if left is None or self._operator is None:
            return False
        if self._operator == "+":
            result = left + right
        elif self._operator == "-":
            result = left - right
        elif self._operator == "*":
            result = left * right
        elif right == 0:
            self._set_error()
            return False
        else:
            result = left / right
        self._display = self._format(result)
        self._stored = result
        return True

    @staticmethod
    def _format(value: Decimal) -> str:
        text = format(value, "f")
        if "." in text:
            text = text.rstrip("0").rstrip(".")
        return text or "0"

    def _set_error(self) -> None:
        self._display = "Помилка"
        self._stored = None
        self._operator = None
        self._replace_display = True
        self._error = True
