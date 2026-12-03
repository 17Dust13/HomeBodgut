"""Логіка простого калькулятора."""

from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

DEFAULT_CURRENCIES = [
    {"code": "UAH", "name": "Українська гривня", "rate": "1"},
    {"code": "USD", "name": "Долар США", "rate": ""},
    {"code": "EUR", "name": "Євро", "rate": ""},
    {"code": "PLN", "name": "Польський злотий", "rate": ""},
    {"code": "GBP", "name": "Британський фунт", "rate": ""},
]
MAX_CALCULATOR_HISTORY = 500
_CURRENCY_CODE = re.compile(r"[A-Z0-9]{2,8}\Z")


def default_calculator_settings() -> dict:
    return {
        "currencies": [currency.copy() for currency in DEFAULT_CURRENCIES],
        "history": [],
        "currency": "UAH",
        "image_path": "",
    }


def _valid_rate(value: str) -> bool:
    try:
        rate = Decimal(value.replace(",", "."))
    except (InvalidOperation, ValueError):
        return False
    return rate.is_finite() and Decimal(0) < rate <= Decimal("1000000000")


def load_calculator_settings(settings_path) -> dict:
    settings = default_calculator_settings()
    try:
        data = json.loads(settings_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return settings
    if not isinstance(data, dict):
        return settings

    raw_currencies = data.get("currencies")
    if isinstance(raw_currencies, list):
        currencies = []
        seen_codes = set()
        for item in raw_currencies:
            if not isinstance(item, dict):
                continue
            code = item.get("code")
            name = item.get("name")
            rate = item.get("rate", "")
            if not isinstance(code, str) or not isinstance(name, str):
                continue
            code = code.strip().upper()
            name = name.strip()[:40]
            if (not _CURRENCY_CODE.fullmatch(code) or not name or code in seen_codes
                    or not isinstance(rate, str)):
                continue
            if code == "UAH":
                rate = "1"
            elif rate and not _valid_rate(rate):
                rate = ""
            currencies.append({"code": code, "name": name, "rate": rate})
            seen_codes.add(code)
        if "UAH" not in seen_codes:
            currencies.insert(0, DEFAULT_CURRENCIES[0].copy())
        settings["currencies"] = currencies

    currency_codes = {item["code"] for item in settings["currencies"]}
    selected_currency = data.get("currency")
    if isinstance(selected_currency, str) and selected_currency in currency_codes:
        settings["currency"] = selected_currency

    image_path = data.get("image_path")
    if isinstance(image_path, str) and len(image_path) <= 1024:
        settings["image_path"] = image_path

    raw_history = data.get("history")
    if isinstance(raw_history, list):
        history = []
        for item in raw_history[:MAX_CALCULATOR_HISTORY]:
            if not isinstance(item, dict):
                continue
            expression = item.get("expression")
            result = item.get("result")
            result_currency = item.get("currency")
            timestamp = item.get("timestamp", "")
            if not all(isinstance(value, str) for value in (
                    expression, result, result_currency, timestamp)):
                continue
            if (not expression or len(expression) > 240 or len(result) > 80
                    or result_currency not in currency_codes):
                continue
            try:
                if not Decimal(result).is_finite():
                    continue
            except InvalidOperation:
                continue
            history.append({
                "expression": expression,
                "result": result,
                "currency": result_currency,
                "timestamp": timestamp[:32],
            })
        settings["history"] = history
    return settings


def save_calculator_settings(settings_path, settings: dict) -> None:
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = settings_path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(settings_path)


def convert_currency(amount: Decimal, source: str, target: str,
                     currencies: list[dict[str, str]]) -> Decimal:
    if source == target:
        return amount
    rates = {currency["code"]: currency["rate"] for currency in currencies}
    source_rate = rates.get(source, "")
    target_rate = rates.get(target, "")
    if not source_rate or not target_rate:
        raise ValueError("Спершу задайте курси обох валют.")
    if not _valid_rate(source_rate) or not _valid_rate(target_rate):
        raise ValueError("Курси валют мають бути більшими за нуль.")
    result = (amount * Decimal(source_rate.replace(",", ".")) /
              Decimal(target_rate.replace(",", ".")))
    try:
        return result.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation as exc:
        raise ValueError("Результат конвертації завеликий для відображення.") from exc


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
        self.last_expression: str | None = None

    def set_value(self, value: Decimal) -> None:
        if not value.is_finite():
            raise ValueError("Очікується скінченне число.")
        self._display = self.format_decimal(value)
        self._stored = None
        self._operator = None
        self._replace_display = True
        self._error = False
        self.last_expression = None

    def input_digit(self, digit: str) -> None:
        if digit not in "0123456789" or len(digit) != 1:
            raise ValueError("Очікується одна цифра.")
        self.last_expression = None
        if self._error or self._replace_display:
            self._display = digit
            self._error = False
            self._replace_display = False
        elif self._display == "0":
            self._display = digit
        elif sum(character.isdigit() for character in self._display) < self._MAX_DIGITS:
            self._display += digit

    def input_decimal(self) -> None:
        self.last_expression = None
        if self._error or self._replace_display:
            self._display = "0."
            self._error = False
            self._replace_display = False
        elif "." not in self._display:
            self._display += "."

    def set_operator(self, operator: str) -> None:
        if operator not in self._OPERATORS:
            raise ValueError("Невідома арифметична операція.")
        self.last_expression = None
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
        self.last_expression = None
        if self._error or self._operator is None or self._stored is None:
            return
        current = self._stored if self._replace_display else Decimal(self._display)
        expression = (
            f"{self.format_decimal(self._stored)} {self._operator} "
            f"{self.format_decimal(current)}")
        if self._apply_pending(current):
            self.last_expression = expression
            self._stored = None
            self._operator = None
            self._replace_display = True

    def percent(self) -> None:
        self.last_expression = None
        if not self._error:
            self._display = self.format_decimal(Decimal(self._display) / Decimal(100))
            self._replace_display = False

    def toggle_sign(self) -> None:
        self.last_expression = None
        if self._error or Decimal(self._display) == 0:
            return
        self._display = self._display[1:] if self._display.startswith("-") else (
            "-" + self._display)

    def backspace(self) -> None:
        self.last_expression = None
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
        self._display = self.format_decimal(result)
        self._stored = result
        return True

    @staticmethod
    def format_decimal(value: Decimal) -> str:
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
