"""Бізнес-логіка застосунку (шар сервісів).

Сервіс приймає «сирі» дані з інтерфейсу, перевіряє їх через validators,
застосовує правила предметної області та звертається до репозиторіїв.
Інтерфейс користувача не працює з базою даних напряму.
"""

from __future__ import annotations

import calendar
from datetime import date
from typing import Optional

from .config import ACCOUNT_KINDS, BUDGET_WARNING_PERCENT
from .database import Database
from .models import (EXPENSE, INCOME, Account, Budget, BudgetStatus, Category,
                     MonthSummary, Transaction)
from .repositories import (AccountRepository, BudgetRepository, CategoryRepository,
                           RepositoryError, TransactionRepository)
from .validators import (ValidationError, format_money, parse_amount, parse_date,
                         parse_month, validate_color, validate_currency, validate_name, validate_note,
                         validate_type)


def month_bounds(month: str) -> tuple[date, date]:
    """Перший і останній день місяця РРРР-ММ."""
    year, mon = map(int, month.split("-"))
    last_day = calendar.monthrange(year, mon)[1]
    return date(year, mon, 1), date(year, mon, last_day)


def shift_month(month: str, delta: int) -> str:
    """Зсуває місяць РРРР-ММ на delta місяців."""
    year, mon = map(int, month.split("-"))
    index = year * 12 + (mon - 1) + delta
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def forecast_month_total(spent: int, month: str, today: Optional[date] = None) -> int:
    """Лінійний прогноз витрат на кінець місяця.

    Для поточного місяця: spent / днів_минуло * днів_у_місяці.
    Для минулих місяців прогноз дорівнює фактичним витратам,
    для майбутніх — нулю (або фактичним, якщо вони вже внесені).
    """
    today = today or date.today()
    first, last = month_bounds(month)
    if today > last:
        return spent
    if today < first:
        return spent
    days_passed = (today - first).days + 1
    days_total = (last - first).days + 1
    return round(spent * days_total / days_passed)


class BudgetService:
    """Фасад бізнес-логіки, яким користується інтерфейс."""

    def __init__(self, db: Database) -> None:
        self.db = db
        self.accounts = AccountRepository(db)
        self.categories = CategoryRepository(db)
        self.transactions = TransactionRepository(db)
        self.budgets = BudgetRepository(db)

    # ------------------------------------------------------------------ рахунки
    def add_account(self, name: str, kind: str = "cash", initial_balance: str = "0",
                    currency: str = "UAH") -> int:
        name = validate_name(name, "Назва рахунку")
        if kind not in ACCOUNT_KINDS:
            raise ValidationError("Невідомий тип рахунку.")
        currency = validate_currency(currency)
        balance = parse_amount(initial_balance or "0", allow_zero=True)
        return self.accounts.add(Account(name, kind, balance, currency=currency))

    def update_account(self, account_id: int, name: str, kind: str, initial_balance: str,
                       currency: str = "UAH") -> None:
        name = validate_name(name, "Назва рахунку")
        if kind not in ACCOUNT_KINDS:
            raise ValidationError("Невідомий тип рахунку.")
        currency = validate_currency(currency)
        balance = parse_amount(initial_balance or "0", allow_zero=True, allow_negative=True)
        account = self.accounts.get(account_id)
        if account is None:
            raise ValidationError("Рахунок не знайдено.")
        if currency != account.currency and self.db.query_one(
                "SELECT 1 FROM transactions WHERE account_id = ? LIMIT 1", (account_id,)):
            raise ValidationError("Валюту рахунку з історією операцій змінити не можна.")
        self.accounts.update(Account(name, kind, balance, account_id, currency))

    def set_account_balance(self, account_id: int, balance: str) -> None:
        target_balance = parse_amount(balance, allow_zero=True, allow_negative=True)
        account = self.accounts.get(account_id)
        if account is None:
            raise ValidationError("Рахунок не знайдено.")
        current_balance = self.accounts.balances().get(account_id)
        if current_balance is None:
            raise ValidationError("Не вдалося визначити залишок рахунку.")
        account.initial_balance += target_balance - current_balance
        self.accounts.update(account)

    def delete_account(self, account_id: int) -> None:
        if len(self.accounts.list()) <= 1:
            raise ValidationError("Має залишитися принаймні один рахунок.")
        self.accounts.delete(account_id)

    def account_balances(self) -> list[tuple[Account, int]]:
        balances = self.accounts.balances()
        return [(a, balances.get(a.id, a.initial_balance)) for a in self.accounts.list()]

    def total_balance(self, currency: str = "UAH") -> int:
        """Поточний залишок у вибраній валюті без конвертації."""
        currency = validate_currency(currency)
        return self.accounts.balance_totals().get(currency, 0)

    def total_balances(self, kind: Optional[str] = None) -> dict[str, int]:
        return self.accounts.balance_totals(kind)

    # ---------------------------------------------------------------- категорії
    def add_category(self, name: str, type_: str, color: str = "#4C72B0") -> int:
        name = validate_name(name, "Назва категорії")
        validate_type(type_)
        validate_color(color)
        return self.categories.add(Category(name, type_, color))

    def update_category(self, category_id: int, name: str, color: str) -> None:
        category = self._require_category(category_id)
        category.name = validate_name(name, "Назва категорії")
        category.color = validate_color(color)
        self.categories.update(category)

    def delete_category(self, category_id: int) -> str:
        """Видаляє категорію; якщо за нею є операції — переносить в архів.

        Повертає 'deleted' або 'archived'.
        """
        category = self._require_category(category_id)
        if self.categories.is_used(category_id):
            category.is_archived = True
            self.categories.update(category)
            return "archived"
        self.categories.delete(category_id)
        return "deleted"

    def restore_category(self, category_id: int) -> None:
        category = self._require_category(category_id)
        category.is_archived = False
        self.categories.update(category)

    def _require_category(self, category_id: int) -> Category:
        category = self.categories.get(category_id)
        if category is None:
            raise ValidationError("Категорію не знайдено.")
        return category

    # ----------------------------------------------------------------- операції
    def _build_transaction(self, type_, amount, date_text, category_id, account_id, note,
                           transaction_id=None) -> Transaction:
        type_ = validate_type(type_)
        amount_k = parse_amount(amount)
        op_date = parse_date(date_text)
        if not category_id:
            raise ValidationError("Оберіть категорію.")
        category = self._require_category(int(category_id))
        if category.type != type_:
            raise ValidationError("Тип категорії не відповідає типу операції.")
        if category.is_archived:
            raise ValidationError("Категорію перенесено в архів, оберіть іншу.")
        account = self.accounts.get(int(account_id)) if account_id else None
        if account is None:
            raise ValidationError("Оберіть рахунок.")
        if transaction_id is not None:
            previous = self.transactions.get(transaction_id)
            if previous is not None and previous.currency != account.currency:
                raise ValidationError(
                    "Не можна переносити операцію на рахунок з іншою валютою.")
        return Transaction(type_, amount_k, op_date, int(category_id), int(account_id),
                           validate_note(note), transaction_id)

    def add_transaction(self, type_: str, amount: str, date_text: str, category_id: int,
                        account_id: int, note: str = "") -> int:
        t = self._build_transaction(type_, amount, date_text, category_id, account_id, note)
        return self.transactions.add(t)

    def update_transaction(self, transaction_id: int, type_: str, amount: str, date_text: str,
                           category_id: int, account_id: int, note: str = "") -> None:
        t = self._build_transaction(type_, amount, date_text, category_id, account_id, note,
                                    transaction_id)
        self.transactions.update(t)

    def update_transactions(self, transaction_ids: list[int], type_: str, amount: str,
                            date_text: str, category_id: int, account_id: int,
                            note: str = "") -> None:
        ids = list(dict.fromkeys(transaction_ids))
        if not ids:
            raise ValidationError("Оберіть принаймні одну операцію.")
        items = [self._build_transaction(type_, amount, date_text, category_id, account_id, note,
                                         transaction_id)
                 for transaction_id in ids]
        self.transactions.update_many(items)

    def delete_transaction(self, transaction_id: int) -> None:
        self.transactions.delete(transaction_id)

    def delete_transactions(self, transaction_ids: list[int]) -> None:
        ids = list(dict.fromkeys(transaction_ids))
        if not ids:
            raise ValidationError("Оберіть принаймні одну операцію.")
        self.transactions.delete_many(ids)

    def find_transactions(self, date_from: str = "", date_to: str = "", type_: str = "",
                          category_id: Optional[int] = None, account_id: Optional[int] = None,
                          search: str = "") -> list[Transaction]:
        d_from = parse_date(date_from, allow_future=True) if date_from else None
        d_to = parse_date(date_to, allow_future=True) if date_to else None
        if d_from and d_to and d_from > d_to:
            raise ValidationError("Початкова дата періоду більша за кінцеву.")
        return self.transactions.list(d_from, d_to, type_ or None, category_id, account_id,
                                      search.strip())

    # ----------------------------------------------------------------- бюджети
    def set_budget(self, category_id: int, month: str, limit: str,
                   currency: str = "UAH") -> int:
        month = parse_month(month)
        currency = validate_currency(currency)
        category = self._require_category(int(category_id))
        if category.type != EXPENSE:
            raise ValidationError("Ліміт можна встановити лише для категорії витрат.")
        return self.budgets.upsert(
            Budget(category.id, month, parse_amount(limit), currency=currency))

    def update_budget(self, budget_id: int, category_id: int, month: str, limit: str,
                      currency: str = "UAH") -> None:
        month = parse_month(month)
        currency = validate_currency(currency)
        category = self._require_category(int(category_id))
        if category.type != EXPENSE:
            raise ValidationError("Ліміт можна встановити лише для категорії витрат.")
        self.budgets.update(
            budget_id, Budget(category.id, month, parse_amount(limit), currency=currency))

    def delete_budget(self, budget_id: int) -> None:
        self.budgets.delete(budget_id)

    def copy_budgets(self, source_month: str, target_month: str) -> int:
        return self.budgets.copy_month(parse_month(source_month), parse_month(target_month))

    def budget_status(self, month: str, today: Optional[date] = None) -> list[BudgetStatus]:
        month = parse_month(month)
        result = []
        for row in self.budgets.list_for_month(month):
            result.append(BudgetStatus(
                budget_id=row["id"],
                category_id=row["category_id"],
                category_name=row["category_name"],
                limit_amount=row["limit_amount"],
                spent=row["spent"],
                forecast=forecast_month_total(row["spent"], month, today),
                currency=row["currency"],
            ))
        return result

    def budget_alerts(self, month: str, today: Optional[date] = None) -> list[str]:
        """Текстові попередження про перевищення або ризик перевищення лімітів."""
        alerts = []
        for s in self.budget_status(month, today):
            state = s.state(BUDGET_WARNING_PERCENT)
            if state == "exceeded":
                alerts.append(f"«{s.category_name}»: ліміт перевищено на "
                              f"{format_money(s.spent - s.limit_amount, currency=s.currency)}")
            elif state == "warning":
                alerts.append(f"«{s.category_name}»: {s.percent:.0f}% ліміту, "
                              f"прогноз {format_money(s.forecast, currency=s.currency)}")
        return alerts

    # ---------------------------------------------------------------- аналітика
    def month_summary(self, month: str) -> MonthSummary:
        month = parse_month(month)
        totals = self.transactions.totals_by_currency(*month_bounds(month))
        income_by_currency = {currency: values[0] for currency, values in totals.items()
                              if values[0]}
        expense_by_currency = {currency: values[1] for currency, values in totals.items()
                               if values[1]}
        return MonthSummary(
            month, income_by_currency.get("UAH", 0), expense_by_currency.get("UAH", 0),
            income_by_currency, expense_by_currency)

    def expense_forecast(self, month: str, today: Optional[date] = None) -> int:
        return forecast_month_total(self.month_summary(month).expense, month, today)

    def expense_forecasts(self, month: str, today: Optional[date] = None) -> dict[str, int]:
        summary = self.month_summary(month)
        return {currency: forecast_month_total(amount, month, today)
                for currency, amount in summary.expense_by_currency.items()}


__all__ = ["BudgetService", "ValidationError", "RepositoryError", "month_bounds",
           "shift_month", "forecast_month_total", "INCOME", "EXPENSE"]
