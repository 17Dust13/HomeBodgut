"""Перевірка та перетворення даних, що вводить користувач."""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from .config import CURRENCY, CURRENCY_CODES, CURRENCY_SYMBOLS, MAX_AMOUNT, MIN_YEAR
from .models import TRANSACTION_TYPES

_AMOUNT_RE = re.compile(r"^\d+(\.\d{1,2})?$")
_MONTH_RE = re.compile(r"^(\d{4})-(\d{2})$")
_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


class ValidationError(ValueError):
    """Помилка перевірки введених даних. Текст призначений для користувача."""


def parse_amount(text: object, allow_zero: bool = False, allow_negative: bool = False) -> int:
    """Перетворює рядок на суму в копійках.

    Приймає роздільник «,» або «.», пробіли між розрядами.
    Від'ємні значення дозволені лише за allow_negative=True.
    >>> parse_amount("1 250,5")
    125050
    """
    s = str(text if text is not None else "").strip()
    s = s.replace(" ", "").replace(" ", "").replace(CURRENCY, "").replace(",", ".")
    if not s:
        raise ValidationError("Вкажіть суму.")
    sign = 1
    if allow_negative and s.startswith("-"):
        sign = -1
        s = s[1:]
    if not _AMOUNT_RE.match(s):
        requirement = "числом" if allow_negative else "додатним числом"
        raise ValidationError(
            f"Сума має бути {requirement}, не більше двох знаків після коми "
            "(наприклад, 1250,50)."
        )
    try:
        kopecks = int((Decimal(s) * 100).to_integral_value())
    except InvalidOperation as exc:  # pragma: no cover - захист від нетипових рядків
        raise ValidationError("Некоректний формат суми.") from exc
    if kopecks == 0 and not allow_zero:
        raise ValidationError("Сума має бути більшою за нуль.")
    if kopecks > MAX_AMOUNT:
        raise ValidationError("Сума перевищує допустимий максимум (10 000 000 грн).")
    return sign * kopecks


def parse_date(text: object, allow_future: bool = False) -> date:
    """Перетворює рядок ДД.ММ.РРРР або РРРР-ММ-ДД на об'єкт date."""
    if isinstance(text, date):
        value = text
    else:
        s = str(text or "").strip()
        if not s:
            raise ValidationError("Вкажіть дату.")
        value = None
        for fmt in ("%d.%m.%Y", "%Y-%m-%d"):
            try:
                value = datetime.strptime(s, fmt).date()
                break
            except ValueError:
                continue
        if value is None:
            raise ValidationError("Дата має бути у форматі ДД.ММ.РРРР (наприклад, 05.11.2026).")
    if value.year < MIN_YEAR:
        raise ValidationError(f"Дата не може бути раніше {MIN_YEAR} року.")
    if not allow_future and value > date.today():
        raise ValidationError("Дата операції не може бути в майбутньому.")
    return value


def parse_month(text: object) -> str:
    """Перевіряє рядок місяця у форматі РРРР-ММ."""
    s = str(text or "").strip()
    m = _MONTH_RE.match(s)
    if not m or not 1 <= int(m.group(2)) <= 12:
        raise ValidationError("Місяць має бути у форматі РРРР-ММ (наприклад, 2026-11).")
    if int(m.group(1)) < MIN_YEAR:
        raise ValidationError(f"Рік не може бути раніше {MIN_YEAR}.")
    return s


def validate_name(text: object, field: str = "Назва", max_len: int = 50) -> str:
    """Перевіряє текстову назву (рахунку, категорії)."""
    s = " ".join(str(text or "").split())
    if not s:
        raise ValidationError(f"Поле «{field}» не може бути порожнім.")
    if len(s) > max_len:
        raise ValidationError(f"Поле «{field}» має містити не більше {max_len} символів.")
    return s


def validate_note(text: object, max_len: int = 200) -> str:
    s = str(text or "").strip()
    if len(s) > max_len:
        raise ValidationError(f"Коментар має містити не більше {max_len} символів.")
    return s


def validate_type(value: str) -> str:
    if value not in TRANSACTION_TYPES:
        raise ValidationError("Тип операції має бути «Дохід» або «Витрата».")
    return value


def validate_color(value: str) -> str:
    if not _COLOR_RE.match(value or ""):
        raise ValidationError("Колір має бути у форматі #RRGGBB.")
    return value


def validate_currency(value: str) -> str:
    if value not in CURRENCY_CODES:
        raise ValidationError("Виберіть UAH, USD або EUR.")
    return value


def format_money(kopecks: int, with_currency: bool = True, currency: str = "UAH") -> str:
    """Форматує копійки як «1 234,56 ₴»."""
    sign = "-" if kopecks < 0 else ""
    kopecks = abs(int(kopecks))
    hryvnias, kop = divmod(kopecks, 100)
    whole = f"{hryvnias:,}".replace(",", " ")
    result = f"{sign}{whole},{kop:02d}"
    symbol = CURRENCY_SYMBOLS.get(currency, currency)
    return f"{result} {symbol}" if with_currency else result


def format_currency_totals(totals: dict[str, int]) -> str:
    """Форматує окремі підсумки без додавання сум у різних валютах."""
    if not totals:
        return format_money(0)
    ordered = [currency for currency in CURRENCY_CODES if currency in totals]
    ordered.extend(sorted(set(totals) - set(ordered)))
    return " · ".join(format_money(totals[currency], currency=currency)
                      for currency in ordered)


def format_date(value: date) -> str:
    return value.strftime("%d.%m.%Y")
