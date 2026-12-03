"""Сутності предметної області «Домашній бюджет».

Усі грошові суми зберігаються як цілі числа в копійках, щоб уникнути
похибок округлення, властивих типу float.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Optional

INCOME = "income"
EXPENSE = "expense"
TRANSACTION_TYPES = {INCOME: "Дохід", EXPENSE: "Витрата"}


@dataclass
class Account:
    """Рахунок (гаманець), на якому зберігаються кошти."""

    name: str
    kind: str = "cash"
    initial_balance: int = 0
    id: Optional[int] = None
    currency: str = "UAH"


@dataclass
class Category:
    """Категорія доходів або витрат."""

    name: str
    type: str
    color: str = "#4C72B0"
    is_archived: bool = False
    id: Optional[int] = None


@dataclass
class Transaction:
    """Фінансова операція: дохід або витрата."""

    type: str
    amount: int
    date: date
    category_id: int
    account_id: int
    note: str = ""
    id: Optional[int] = None
    # Поля, що заповнюються під час вибірки з об'єднанням таблиць
    category_name: str = field(default="", compare=False)
    account_name: str = field(default="", compare=False)
    currency: str = field(default="UAH", compare=False)

    @property
    def signed_amount(self) -> int:
        """Сума зі знаком: дохід додатний, витрата від'ємна."""
        return self.amount if self.type == INCOME else -self.amount


@dataclass
class Budget:
    """Ліміт витрат за категорією на календарний місяць."""

    category_id: int
    month: str  # формат РРРР-ММ
    limit_amount: int
    id: Optional[int] = None
    currency: str = "UAH"


@dataclass
class UserTab:
    """Додаткова вкладка, створена користувачем."""

    type: str
    title: str
    id: Optional[int] = None
    is_archived: bool = False


@dataclass
class Note:
    """Текстова нотатка або важлива фінансова подія."""

    tab_id: int
    title: str
    body: str = ""
    is_financial_event: bool = False
    event_date: Optional[str] = None
    id: Optional[int] = None


@dataclass
class BudgetStatus:
    """Стан виконання бюджету категорії за місяць."""

    budget_id: int
    category_id: int
    category_name: str
    limit_amount: int
    spent: int
    forecast: int
    currency: str = "UAH"

    @property
    def percent(self) -> float:
        if self.limit_amount <= 0:
            return 0.0
        return round(self.spent * 100 / self.limit_amount, 1)

    @property
    def remaining(self) -> int:
        return self.limit_amount - self.spent

    def state(self, warning_percent: int = 80) -> str:
        """Повертає 'ok', 'warning' або 'exceeded'."""
        if self.spent > self.limit_amount:
            return "exceeded"
        if self.percent >= warning_percent or self.forecast > self.limit_amount:
            return "warning"
        return "ok"


@dataclass
class MonthSummary:
    """Підсумки місяця."""

    month: str
    income: int
    expense: int
    income_by_currency: dict[str, int] = field(default_factory=dict)
    expense_by_currency: dict[str, int] = field(default_factory=dict)

    @property
    def balance(self) -> int:
        return self.income - self.expense

    @property
    def savings_rate(self) -> float:
        """Частка заощаджень від доходу, %."""
        if self.income <= 0:
            return 0.0
        return round(self.balance * 100 / self.income, 1)

    @property
    def balance_by_currency(self) -> dict[str, int]:
        currencies = self.income_by_currency.keys() | self.expense_by_currency.keys()
        return {currency: self.income_by_currency.get(currency, 0)
                - self.expense_by_currency.get(currency, 0) for currency in currencies}

    @property
    def savings_rates(self) -> dict[str, float]:
        return {
            currency: round(
                (income - self.expense_by_currency.get(currency, 0)) * 100 / income, 1)
            for currency, income in self.income_by_currency.items() if income > 0
        }
