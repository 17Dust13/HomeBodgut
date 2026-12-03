"""Модальні діалогові вікна введення даних."""

from __future__ import annotations

import tkinter as tk
from datetime import date
from tkinter import colorchooser, ttk
from typing import Callable, Optional

from ..config import ACCOUNT_KINDS, CURRENCY_CODES
from ..models import EXPENSE, INCOME, Transaction
from ..repositories import RepositoryError
from ..services import BudgetService
from ..validators import ValidationError


class BaseDialog(tk.Toplevel):
    """Базовий модальний діалог з рядком помилки та кнопками «Зберегти/Скасувати».

    Помилки валідації показуються в самому вікні (червоним), а не окремим
    повідомленням, щоб користувач не втрачав введені дані.
    """

    def __init__(self, master, title: str) -> None:
        super().__init__(master)
        self.title(title)
        self.resizable(False, False)
        self.transient(master.winfo_toplevel())
        self.result = None
        self.body = ttk.Frame(self, padding=16)
        self.body.pack(fill="both", expand=True)
        self.body.columnconfigure(1, weight=1)
        self._row = 0
        self.build()
        self.error = ttk.Label(self.body, text="", style="Error.TLabel", wraplength=340)
        self.error.grid(row=100, column=0, columnspan=2, sticky="w", pady=(8, 0))
        buttons = ttk.Frame(self.body)
        buttons.grid(row=101, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(buttons, text="Скасувати", command=self.destroy).pack(side="right")
        ttk.Button(buttons, text="Зберегти", style="Accent.TButton",
                   command=self._on_save).pack(side="right", padx=(0, 8))
        self.bind("<Return>", lambda e: self._on_save())
        self.bind("<Escape>", lambda e: self.destroy())
        self.update_idletasks()
        self.grab_set()

    def add_field(self, label: str, widget: tk.Widget) -> tk.Widget:
        ttk.Label(self.body, text=label).grid(row=self._row, column=0, sticky="w", pady=4,
                                              padx=(0, 10))
        widget.grid(row=self._row, column=1, sticky="ew", pady=4)
        self._row += 1
        return widget

    def build(self) -> None:  # pragma: no cover - перевизначається
        raise NotImplementedError

    def save(self):  # pragma: no cover - перевизначається
        raise NotImplementedError

    def _on_save(self) -> None:
        try:
            self.result = self.save()
        except (ValidationError, RepositoryError) as exc:
            self.error.configure(text=str(exc))
            self.bell()
            return
        self.destroy()


class TransactionDialog(BaseDialog):
    def __init__(self, master, service: BudgetService, type_: str = EXPENSE,
                 transaction: Optional[Transaction] = None,
                 transactions: Optional[list[Transaction]] = None) -> None:
        self.service = service
        self.transaction = transaction
        self.transactions = transactions or ([transaction] if transaction else [])
        self.type_var = tk.StringVar(value=transaction.type if transaction else type_)
        if len(self.transactions) > 1:
            title = f"Редагування {len(self.transactions)} операцій"
        else:
            title = "Редагування операції" if transaction else (
                "Новий дохід" if type_ == INCOME else "Нова витрата")
        super().__init__(master, title)

    def build(self) -> None:
        t = self.transactions[0] if self.transactions else None
        if len(self.transactions) > 1:
            ttk.Label(self.body, text="Значення буде застосовано до всіх обраних операцій.",
                      wraplength=340).grid(row=self._row, column=0, columnspan=2, sticky="w",
                                           pady=(0, 8))
            self._row += 1
        type_frame = ttk.Frame(self.body)
        ttk.Radiobutton(type_frame, text="Витрата", value=EXPENSE, variable=self.type_var,
                        command=self._reload_categories).pack(side="left")
        ttk.Radiobutton(type_frame, text="Дохід", value=INCOME, variable=self.type_var,
                        command=self._reload_categories).pack(side="left", padx=(12, 0))
        self.add_field("Тип операції:", type_frame)

        self.amount_label = ttk.Label(self.body, text="Сума (UAH):")
        self.amount_label.grid(row=self._row, column=0, sticky="w", pady=4, padx=(0, 10))
        self.amount = ttk.Entry(self.body, width=32)
        self.amount.grid(row=self._row, column=1, sticky="ew", pady=4)
        self._row += 1
        self.date = self.add_field("Дата (ДД.ММ.РРРР):", ttk.Entry(self.body, width=32))
        self.category = self.add_field("Категорія:", ttk.Combobox(self.body, state="readonly",
                                                                   width=30))
        self.account = self.add_field("Рахунок:", ttk.Combobox(self.body, state="readonly",
                                                                width=30))
        self.note = self.add_field("Коментар:", ttk.Entry(self.body, width=32))

        self.accounts = self.service.accounts.list()
        self.account["values"] = [f"{a.name} ({a.currency})" for a in self.accounts]
        self.account.bind("<<ComboboxSelected>>", self._update_amount_currency)
        self._reload_categories()

        if t:
            self.amount.insert(0, f"{t.amount / 100:.2f}".replace(".", ","))
            self.date.insert(0, t.date.strftime("%d.%m.%Y"))
            self._select(self.category, self.categories, t.category_id)
            self._select(self.account, self.accounts, t.account_id)
            self.note.insert(0, t.note)
        else:
            self.date.insert(0, date.today().strftime("%d.%m.%Y"))
            if self.accounts:
                self.account.current(0)
        self._update_amount_currency()
        self.amount.focus_set()

    @staticmethod
    def _select(combo: ttk.Combobox, items, item_id: int) -> None:
        for i, item in enumerate(items):
            if item.id == item_id:
                combo.current(i)
                return

    def _reload_categories(self) -> None:
        self.categories = self.service.categories.list(self.type_var.get())
        self.category["values"] = [c.name for c in self.categories]
        self.category.set("")
        if self.categories:
            self.category.current(0)

    def _update_amount_currency(self, _event=None) -> None:
        index = self.account.current()
        currency = self.accounts[index].currency if index >= 0 else "UAH"
        self.amount_label.configure(text=f"Сума ({currency}):")

    def save(self):
        ci, ai = self.category.current(), self.account.current()
        category_id = self.categories[ci].id if ci >= 0 else None
        account_id = self.accounts[ai].id if ai >= 0 else None
        args = (self.type_var.get(), self.amount.get(), self.date.get(), category_id,
                account_id, self.note.get())
        if len(self.transactions) > 1:
            ids = [t.id for t in self.transactions]
            if any(transaction_id is None for transaction_id in ids):
                raise RepositoryError("Операцію не знайдено.")
            self.service.update_transactions(
                [transaction_id for transaction_id in ids if transaction_id is not None], *args)
            return ids
        if self.transaction:
            self.service.update_transaction(self.transaction.id, *args)
            return self.transaction.id
        return self.service.add_transaction(*args)


class AccountDialog(BaseDialog):
    def __init__(self, master, service: BudgetService, account=None) -> None:
        self.service = service
        self.account = account
        super().__init__(master, "Редагування рахунку" if account else "Новий рахунок")

    def build(self) -> None:
        self.name = self.add_field("Назва:", ttk.Entry(self.body, width=30))
        self.kinds = list(ACCOUNT_KINDS.items())
        self.kind = self.add_field("Тип:", ttk.Combobox(
            self.body, state="readonly", values=[v for _, v in self.kinds], width=28))
        self.currency = self.add_field("Валюта:", ttk.Combobox(
            self.body, state="readonly", values=CURRENCY_CODES, width=28))
        self.balance_label = ttk.Label(self.body, text="Початковий залишок (UAH):")
        self.balance_label.grid(row=self._row, column=0, sticky="w", pady=4, padx=(0, 10))
        self.balance = ttk.Entry(self.body, width=30)
        self.balance.grid(row=self._row, column=1, sticky="ew", pady=4)
        self._row += 1
        self.currency.bind("<<ComboboxSelected>>", self._update_balance_currency)
        if self.account:
            self.name.insert(0, self.account.name)
            self.kind.current([k for k, _ in self.kinds].index(self.account.kind))
            self.currency.current(CURRENCY_CODES.index(self.account.currency))
            self.balance.insert(0, f"{self.account.initial_balance / 100:.2f}".replace(".", ","))
        else:
            self.kind.current(0)
            self.currency.current(0)
            self.balance.insert(0, "0")
        self._update_balance_currency()
        self.name.focus_set()

    def _update_balance_currency(self, _event=None) -> None:
        index = self.currency.current()
        currency = CURRENCY_CODES[index] if index >= 0 else "UAH"
        self.balance_label.configure(text=f"Початковий залишок ({currency}):")

    def save(self):
        kind = self.kinds[self.kind.current()][0]
        currency = CURRENCY_CODES[self.currency.current()]
        if self.account:
            self.service.update_account(self.account.id, self.name.get(), kind,
                                        self.balance.get(), currency)
            return self.account.id
        return self.service.add_account(self.name.get(), kind, self.balance.get(), currency)


class AccountBalanceDialog(BaseDialog):
    def __init__(self, master, service: BudgetService, account, balance: int) -> None:
        self.service = service
        self.account = account
        self.current_balance = balance
        super().__init__(master, f"Залишок рахунку «{account.name}»")

    def build(self) -> None:
        ttk.Label(self.body, text="История операций останется без изменений.",
                  wraplength=340).grid(row=self._row, column=0, columnspan=2, sticky="w",
                                       pady=(0, 8))
        self._row += 1
        self.balance = self.add_field(
            f"Новий залишок ({self.account.currency}):", ttk.Entry(self.body, width=30))
        self.balance.insert(0, f"{self.current_balance / 100:.2f}".replace(".", ","))
        self.balance.focus_set()

    def save(self):
        if self.account.id is None:
            raise ValidationError("Рахунок не знайдено.")
        self.service.set_account_balance(self.account.id, self.balance.get())
        return self.account.id


class CategoryDialog(BaseDialog):
    PRESET_COLORS = (
        "#757575", "#2E7D32", "#C62828", "#6A1B9A", "#1565C0",
        "#9D755D", "#72B7B2", "#54A24B", "#4C78A8", "#FF9DA6",
        "#B279A2", "#F45756", "#EEC43B",
    )

    def __init__(self, master, service: BudgetService, category=None,
                 type_: str = EXPENSE) -> None:
        self.service = service
        self.category = category
        self.type_var = tk.StringVar(value=category.type if category else type_)
        self.color = category.color if category else "#4C72B0"
        super().__init__(master, "Редагування категорії" if category else "Нова категорія")

    def build(self) -> None:
        self.name = self.add_field("Назва:", ttk.Entry(self.body, width=30))
        type_frame = ttk.Frame(self.body)
        state = "disabled" if self.category else "normal"
        ttk.Radiobutton(type_frame, text="Витрати", value=EXPENSE, variable=self.type_var,
                        state=state).pack(side="left")
        ttk.Radiobutton(type_frame, text="Доходи", value=INCOME, variable=self.type_var,
                        state=state).pack(side="left", padx=(12, 0))
        self.add_field("Тип:", type_frame)
        color_frame = ttk.Frame(self.body)
        self.swatch = tk.Label(color_frame, width=4, bg=self.color, relief="solid", bd=1)
        self.swatch.pack(side="left")
        ttk.Button(color_frame, text="Обрати колір…", command=self._choose_color).pack(
            side="left", padx=(8, 0))
        self.add_field("Колір:", color_frame)

        palette_frame = ttk.Frame(self.body)
        for index, color in enumerate(self.PRESET_COLORS):
            button = tk.Button(
                palette_frame,
                width=3,
                height=1,
                bg=color,
                activebackground=color,
                relief="raised",
                bd=1,
                highlightthickness=0,
                command=lambda selected=color: self._set_color(selected),
            )
            button.grid(row=index // 7, column=index % 7, padx=3, pady=3)
        self.add_field("Палітра:", palette_frame)
        if self.category:
            self.name.insert(0, self.category.name)
        self.name.focus_set()

    def _choose_color(self) -> None:
        _, hex_color = colorchooser.askcolor(color=self.color, parent=self)
        if hex_color:
            self._set_color(hex_color)

    def _set_color(self, hex_color: str) -> None:
        self.color = hex_color.upper()
        self.swatch.configure(bg=self.color)

    def save(self):
        if self.category:
            self.service.update_category(self.category.id, self.name.get(), self.color)
            return self.category.id
        return self.service.add_category(self.name.get(), self.type_var.get(), self.color)


class BudgetDialog(BaseDialog):
    def __init__(self, master, service: BudgetService, month: str,
                 category_id: Optional[int] = None, limit: Optional[int] = None,
                 currency: str = "UAH", budget_id: Optional[int] = None) -> None:
        self.service = service
        self.month = month
        self.category_id = category_id
        self.limit = limit
        self.currency_code = currency
        self.budget_id = budget_id
        super().__init__(master, "Ліміт витрат")

    def build(self) -> None:
        self.month_entry = self.add_field("Місяць (РРРР-ММ):", ttk.Entry(self.body, width=30))
        self.month_entry.insert(0, self.month)
        self.categories = self.service.categories.list(EXPENSE)
        self.category = self.add_field("Категорія:", ttk.Combobox(
            self.body, state="readonly", values=[c.name for c in self.categories], width=28))
        self.currency = self.add_field("Валюта:", ttk.Combobox(
            self.body, state="readonly", values=CURRENCY_CODES, width=28))
        self.limit_label = ttk.Label(self.body, text=f"Ліміт ({self.currency_code}):")
        self.limit_label.grid(row=self._row, column=0, sticky="w", pady=4, padx=(0, 10))
        self.limit_entry = ttk.Entry(self.body, width=30)
        self.limit_entry.grid(row=self._row, column=1, sticky="ew", pady=4)
        self._row += 1
        self.currency.bind("<<ComboboxSelected>>", self._update_limit_currency)
        self.currency.current(CURRENCY_CODES.index(self.currency_code))
        if self.category_id:
            for i, c in enumerate(self.categories):
                if c.id == self.category_id:
                    self.category.current(i)
        elif self.categories:
            self.category.current(0)
        if self.limit:
            self.limit_entry.insert(0, f"{self.limit / 100:.2f}".replace(".", ","))
        self.limit_entry.focus_set()

    def _update_limit_currency(self, _event=None) -> None:
        index = self.currency.current()
        self.currency_code = CURRENCY_CODES[index] if index >= 0 else "UAH"
        self.limit_label.configure(text=f"Ліміт ({self.currency_code}):")

    def save(self):
        index = self.category.current()
        if index < 0:
            raise ValidationError("Оберіть категорію.")
        if self.budget_id is not None:
            self.service.update_budget(
                self.budget_id, self.categories[index].id, self.month_entry.get(),
                self.limit_entry.get(), self.currency_code)
            return self.budget_id
        return self.service.set_budget(self.categories[index].id, self.month_entry.get(),
                                       self.limit_entry.get(), self.currency_code)


def ask(dialog_factory: Callable[[], BaseDialog]):
    """Відкриває діалог і чекає на його закриття. Повертає результат або None."""
    dialog = dialog_factory()
    dialog.wait_window()
    return dialog.result
