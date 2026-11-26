"""Вкладки головного вікна."""

from __future__ import annotations

import tkinter as tk
from datetime import date
from tkinter import filedialog, messagebox, ttk
from typing import Callable

from ..config import ACCOUNT_KINDS, BUDGET_WARNING_PERCENT
from ..models import EXPENSE, INCOME, Note, TRANSACTION_TYPES, UserTab
from ..reports import ReportService
from ..repositories import RepositoryError
from ..services import BudgetService, month_bounds, shift_month
from ..validators import ValidationError, format_date, format_money, parse_date, validate_name
from .calculator import CalculatorModel
from .dialogs import (AccountBalanceDialog, AccountDialog, BudgetDialog, CategoryDialog,
                      TransactionDialog, ask)
from .widgets import (COLORS, FONT_FAMILY, MONTHS_SHORT, ChartFrame, MonthSelector, StatCard,
                      make_tree, month_title, progress_text)


class BaseTab(ttk.Frame):
    def __init__(self, master, app) -> None:
        super().__init__(master, padding=12)
        self.app = app
        self.service: BudgetService = app.service
        self.reports: ReportService = app.reports

    def refresh(self) -> None:  # pragma: no cover
        pass

    def _enable_multi_selection(
        self, tree: ttk.Treeview, edit_action: Callable[[], None],
        delete_action: Callable[[], None],
    ) -> None:
        tree.configure(selectmode="extended")
        drag = {"anchor": "", "base": set()}

        def select_all(_event):
            items = tree.get_children("")
            if items:
                tree.selection_set(*items)
            return "break"

        def edit_selected(_event):
            edit_action()
            return "break"

        def delete_selected(_event):
            delete_action()
            return "break"

        def begin_drag(event):
            drag["anchor"] = tree.identify_row(event.y)
            drag["base"] = set(tree.selection()) if event.state & 0x0004 else set()

        def drag_select(event):
            anchor = drag["anchor"]
            target = tree.identify_row(event.y)
            if not anchor or not target:
                return
            rows = tree.get_children("")
            if anchor not in rows or target not in rows:
                return
            start, end = sorted((rows.index(anchor), rows.index(target)))
            selected = set(rows[start:end + 1]) | drag["base"]
            tree.selection_set(*(row for row in rows if row in selected))
            tree.focus(target)

        def end_drag(_event):
            drag["anchor"] = ""
            drag["base"].clear()

        tree.bind("<Control-a>", select_all)
        tree.bind("<Control-e>", edit_selected)
        tree.bind("<Delete>", delete_selected)
        tree.bind("<ButtonPress-1>", begin_drag, add="+")
        tree.bind("<B1-Motion>", drag_select, add="+")
        tree.bind("<ButtonRelease-1>", end_drag, add="+")


# ================================================================ КАЛЬКУЛЯТОР
class CalculatorTab(BaseTab):
    def __init__(self, master, app) -> None:
        super().__init__(master, app)
        self.calculator = CalculatorModel()
        self.display = tk.StringVar(value=self.calculator.display)

        panel = ttk.Frame(self, padding=12)
        panel.pack(anchor="n", fill="x", expand=True)
        panel.columnconfigure(0, weight=1)
        ttk.Entry(
            panel, textvariable=self.display, state="readonly", justify="right",
            style="CalculatorDisplay.TEntry",
        ).grid(row=0, column=0, sticky="ew", pady=(0, 10))

        keypad = ttk.Frame(panel)
        keypad.grid(row=1, column=0, sticky="n")
        for column in range(4):
            keypad.columnconfigure(column, weight=1, uniform="calculator")
        for row in range(5):
            keypad.rowconfigure(row, weight=1, uniform="calculator")

        actions = {
            "C": self.calculator.clear,
            "⌫": self.calculator.backspace,
            "±": self.calculator.toggle_sign,
            "%": self.calculator.percent,
            "÷": lambda: self.calculator.set_operator("/"),
            "×": lambda: self.calculator.set_operator("*"),
            "−": lambda: self.calculator.set_operator("-"),
            "+": lambda: self.calculator.set_operator("+"),
            "=": self.calculator.equals,
            ".": self.calculator.input_decimal,
        }
        buttons = (
            ("C", 0, 0), ("⌫", 0, 1), ("%", 0, 2), ("÷", 0, 3),
            ("7", 1, 0), ("8", 1, 1), ("9", 1, 2), ("×", 1, 3),
            ("4", 2, 0), ("5", 2, 1), ("6", 2, 2), ("−", 2, 3),
            ("1", 3, 0), ("2", 3, 1), ("3", 3, 2), ("+", 3, 3),
            ("±", 4, 0), ("0", 4, 1), (".", 4, 2), ("=", 4, 3),
        )
        for label, row, column in buttons:
            command = actions.get(label)
            if command is None:
                command = lambda digit=label: self.calculator.input_digit(digit)
            ttk.Button(
                keypad, text=label, command=lambda action=command: self._run(action),
                style="Accent.TButton" if label == "=" else "TButton",
                width=5,
            ).grid(row=row, column=column, sticky="nsew", padx=3, pady=3, ipadx=6, ipady=7)

    def _run(self, action: Callable[[], None]) -> None:
        action()
        self.display.set(self.calculator.display)


# ===================================================================== ОГЛЯД
class DashboardTab(BaseTab):
    def __init__(self, master, app) -> None:
        super().__init__(master, app)
        top = ttk.Frame(self)
        top.pack(fill="x")
        self.selector = MonthSelector(top, on_change=lambda m: self.refresh())
        self.selector.pack(side="left")
        ttk.Button(top, text="+ Витрата", style="Expense.TButton",
                   command=lambda: self.app.add_transaction(EXPENSE)).pack(side="right")
        ttk.Button(top, text="+ Дохід", style="Income.TButton",
                   command=lambda: self.app.add_transaction(INCOME)).pack(side="right", padx=6)

        cards = ttk.Frame(self)
        cards.pack(fill="x", pady=12)
        self.card_income = StatCard(cards, "Доходи за місяць")
        self.card_expense = StatCard(cards, "Витрати за місяць")
        self.card_balance = StatCard(cards, "Різниця (заощадження)")
        self.card_forecast = StatCard(cards, "Прогноз витрат на кінець місяця")
        for i, card in enumerate((self.card_income, self.card_expense, self.card_balance,
                                  self.card_forecast)):
            card.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))
            cards.columnconfigure(i, weight=1)

        middle = ttk.Frame(self)
        middle.pack(fill="both", expand=True)
        left = ttk.Frame(middle)
        left.pack(side="left", fill="y")
        ttk.Label(left, text="Залишки на рахунках", style="Title.TLabel").pack(anchor="w")
        self.accounts_tree = make_tree(left, [("name", "Рахунок", 170, "w"),
                                              ("balance", "Залишок", 150, "e")], height=6)
        self.accounts_tree.bind("<Double-1>", self.edit_account_balance)
        self.accounts_tree.container.pack(fill="x", pady=(4, 10))
        ttk.Label(left, text="Сповіщення бюджету", style="Title.TLabel").pack(anchor="w")
        self.alerts = tk.Listbox(left, height=8, width=50, bd=1, relief="solid",
                                 highlightthickness=0, activestyle="none")
        self.alerts.pack(fill="both", expand=True, pady=(4, 0))
        self.chart = ChartFrame(middle, width=5.6, height=3.4)
        self.chart.pack(side="left", fill="both", expand=True, padx=(12, 0))

    def refresh(self) -> None:
        month = self.selector.month
        summary = self.service.month_summary(month)
        forecast = self.service.expense_forecast(month)
        self.card_income.set(format_money(summary.income), COLORS["income"])
        self.card_expense.set(format_money(summary.expense), COLORS["expense"])
        self.card_balance.set(format_money(summary.balance),
                              COLORS["income"] if summary.balance >= 0 else COLORS["expense"],
                              f"норма заощаджень {summary.savings_rate:.1f}%")
        self.card_forecast.set(format_money(forecast), hint="лінійна екстраполяція")

        self.accounts_tree.delete(*self.accounts_tree.get_children())
        for account, balance in self.service.account_balances():
            self.accounts_tree.insert("", "end", iid=str(account.id),
                                      values=(account.name, format_money(balance)))
        self.accounts_tree.insert("", "end", values=("Разом", format_money(
            self.service.total_balance())), iid="total", tags=("income",))

        self.alerts.delete(0, "end")
        alerts = self.service.budget_alerts(month)
        for text in alerts or ["Перевищень лімітів немає ✓"]:
            self.alerts.insert("end", " " + text)
            self.alerts.itemconfig("end", fg=COLORS["expense"] if alerts else COLORS["income"])

        shares = self.reports.category_breakdown(*month_bounds(month), EXPENSE)
        self.chart.pie([s.name for s in shares], [s.total / 100 for s in shares],
                       [s.color for s in shares], f"Структура витрат: {month_title(month)}")

    def edit_account_balance(self, event) -> None:
        item_id = self.accounts_tree.identify_row(event.y)
        if not item_id or item_id == "total":
            return
        account_id = int(item_id)
        account = self.service.accounts.get(account_id)
        if account is None:
            messagebox.showerror("Рахунки", "Рахунок не знайдено.", parent=self)
            return
        balance = self.service.accounts.balances().get(account_id)
        if balance is None:
            messagebox.showerror("Рахунки", "Не вдалося визначити залишок рахунку.",
                                 parent=self)
            return
        if ask(lambda: AccountBalanceDialog(self, self.service, account, balance)):
            self.app.refresh_all("Залишок рахунку змінено")


# ================================================================== ОПЕРАЦІЇ
class TransactionsTab(BaseTab):
    def __init__(self, master, app) -> None:
        super().__init__(master, app)
        filters = ttk.LabelFrame(self, text="Фільтр", padding=8)
        filters.pack(fill="x")
        first, last = month_bounds(date.today().strftime("%Y-%m"))
        self.date_from = self._entry(filters, "З:", first.strftime("%d.%m.%Y"), 0)
        self.date_to = self._entry(filters, "По:", last.strftime("%d.%m.%Y"), 2)
        ttk.Label(filters, text="Тип:").grid(row=0, column=4, padx=(10, 4))
        self.type_box = ttk.Combobox(filters, state="readonly", width=10,
                                     values=["Усі", "Дохід", "Витрата"])
        self.type_box.current(0)
        self.type_box.grid(row=0, column=5)
        self.type_box.bind("<<ComboboxSelected>>", lambda e: self._reload_category_filter())
        ttk.Label(filters, text="Категорія:").grid(row=0, column=6, padx=(10, 4))
        self.category_box = ttk.Combobox(filters, state="readonly", width=20)
        self.category_box.grid(row=0, column=7)
        ttk.Label(filters, text="Пошук:").grid(row=0, column=8, padx=(10, 4))
        self.search = ttk.Entry(filters, width=16)
        self.search.grid(row=0, column=9)
        self.search.bind("<Return>", lambda e: self.refresh())
        ttk.Button(filters, text="Застосувати", style="Accent.TButton",
                   command=self.refresh).grid(row=0, column=10, padx=(10, 0))
        self._reload_category_filter()

        buttons = ttk.Frame(self)
        buttons.pack(fill="x", pady=8)
        ttk.Button(buttons, text="+ Дохід (Ctrl+I)", style="Income.TButton",
                   command=lambda: self.app.add_transaction(INCOME)).pack(side="left")
        ttk.Button(buttons, text="+ Витрата (Ctrl+N)", style="Expense.TButton",
                   command=lambda: self.app.add_transaction(EXPENSE)).pack(side="left", padx=6)
        ttk.Button(buttons, text="Редагувати (Ctrl+E)", command=self.edit).pack(side="left")
        ttk.Button(buttons, text="Видалити (Del)", command=self.delete).pack(side="left", padx=6)
        ttk.Label(buttons, text="Ctrl+A — всі · Ctrl+ЛКМ — кілька · перетягування — діапазон",
                  style="Status.TLabel").pack(side="left", padx=6)
        ttk.Button(buttons, text="Імпорт CSV…", command=self.import_csv).pack(side="right")
        ttk.Button(buttons, text="Експорт CSV…", command=self.export_csv).pack(side="right",
                                                                              padx=6)

        self.tree = make_tree(self, [
            ("date", "Дата", 95, "center"), ("type", "Тип", 80, "center"),
            ("category", "Категорія", 170, "w"), ("account", "Рахунок", 165, "w"),
            ("amount", "Сума", 120, "e"), ("note", "Коментар", 260, "w")], height=16)
        self.tree.configure(selectmode="extended")
        self.tree.container.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda e: self.edit())
        self.tree.bind("<Control-a>", self._select_all)
        self.tree.bind("<Control-e>", self._edit_shortcut)
        self.tree.bind("<Delete>", self._delete_shortcut)
        self.tree.bind("<ButtonPress-1>", self._begin_drag_selection, add="+")
        self.tree.bind("<B1-Motion>", self._drag_select, add="+")
        self.tree.bind("<ButtonRelease-1>", self._end_drag_selection, add="+")
        self.footer = ttk.Label(self, text="", style="Title.TLabel")
        self.footer.pack(anchor="e", pady=(8, 0))
        self.items = []
        self._drag_anchor = None
        self._drag_selection_base = set()

    @staticmethod
    def _entry(master, label, value, col):
        ttk.Label(master, text=label).grid(row=0, column=col, padx=(0 if col == 0 else 10, 4))
        entry = ttk.Entry(master, width=11)
        entry.insert(0, value)
        entry.grid(row=0, column=col + 1)
        return entry

    def _type_filter(self) -> str:
        return {"Дохід": INCOME, "Витрата": EXPENSE}.get(self.type_box.get(), "")

    def _reload_category_filter(self) -> None:
        self.filter_categories = self.service.categories.list(self._type_filter() or None,
                                                              include_archived=True)
        self.category_box["values"] = ["Усі"] + [c.name for c in self.filter_categories]
        self.category_box.current(0)

    def _begin_drag_selection(self, event) -> None:
        self._drag_anchor = self.tree.identify_row(event.y)
        self._drag_selection_base = (
            set(self.tree.selection()) if event.state & 0x0004 else set())

    def _drag_select(self, event) -> None:
        if not self._drag_anchor:
            return
        target = self.tree.identify_row(event.y)
        if not target:
            return
        rows = self.tree.get_children("")
        if self._drag_anchor not in rows:
            return
        start, end = sorted((rows.index(self._drag_anchor), rows.index(target)))
        selected = set(rows[start:end + 1]) | self._drag_selection_base
        self.tree.selection_set(*(row for row in rows if row in selected))
        self.tree.focus(target)

    def _end_drag_selection(self, _event) -> None:
        self._drag_anchor = None
        self._drag_selection_base.clear()

    def _select_all(self, _event):
        self.select_all()
        return "break"

    def select_all(self) -> None:
        items = self.tree.get_children("")
        if items:
            self.tree.selection_set(*items)

    def _edit_shortcut(self, _event):
        self.edit()
        return "break"

    def _delete_shortcut(self, _event):
        self.delete()
        return "break"

    def refresh(self) -> None:
        ci = self.category_box.current()
        category_id = self.filter_categories[ci - 1].id if ci > 0 else None
        try:
            self.items = self.service.find_transactions(
                self.date_from.get(), self.date_to.get(), self._type_filter(), category_id,
                search=self.search.get())
        except ValidationError as exc:
            messagebox.showwarning("Фільтр", str(exc), parent=self)
            return
        self.tree.delete(*self.tree.get_children())
        income = expense = 0
        for t in self.items:
            sign = "+" if t.type == INCOME else "−"
            self.tree.insert("", "end", iid=str(t.id), tags=(t.type,), values=(
                t.date.strftime("%d.%m.%Y"), TRANSACTION_TYPES[t.type], t.category_name,
                t.account_name, f"{sign}{format_money(t.amount)}", t.note))
            if t.type == INCOME:
                income += t.amount
            else:
                expense += t.amount
        self.footer.configure(text=f"Операцій: {len(self.items)}    Доходи: "
                                   f"{format_money(income)}    Витрати: {format_money(expense)}"
                                   f"    Різниця: {format_money(income - expense)}")

    def _selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Операції", "Спочатку оберіть операцію у таблиці.", parent=self)
            return []
        selected_ids = set(sel)
        return [t for t in self.items if str(t.id) in selected_ids]

    def edit(self) -> None:
        selected = self._selected()
        if selected and ask(lambda: TransactionDialog(
                self, self.service, transaction=selected[0], transactions=selected)):
            self.app.refresh_all("Операцію змінено")

    def delete(self) -> None:
        selected = self._selected()
        if not selected:
            return
        if len(selected) == 1:
            t = selected[0]
            prompt = (f"Видалити операцію «{t.category_name}» на суму "
                      f"{format_money(t.amount)} від {t.date:%d.%m.%Y}?")
        else:
            prompt = f"Видалити всі {len(selected)} обрані операції?"
        if messagebox.askyesno("Підтвердження", prompt, parent=self):
            self.service.delete_transactions([int(iid) for iid in self.tree.selection()])
            self.app.refresh_all("Операції видалено")

    def export_csv(self) -> None:
        path = filedialog.asksaveasfilename(parent=self, defaultextension=".csv",
                                            filetypes=[("CSV", "*.csv")],
                                            initialfile="operations.csv")
        if path:
            count = self.reports.export_csv(path, self.items)
            self.app.set_status(f"Експортовано операцій: {count} → {path}")

    def import_csv(self) -> None:
        path = filedialog.askopenfilename(parent=self, filetypes=[("CSV", "*.csv")])
        if not path:
            return
        try:
            result = self.reports.import_csv(path)
        except (ValidationError, OSError, UnicodeDecodeError) as exc:
            messagebox.showerror("Імпорт", f"Не вдалося прочитати файл:\n{exc}", parent=self)
            return
        text = f"Імпортовано операцій: {result.imported}."
        if result.errors:
            text += f"\nПропущено рядків: {len(result.errors)}\n\n" + "\n".join(result.errors[:10])
        messagebox.showinfo("Імпорт", text, parent=self)
        self.app.refresh_all(f"Імпортовано {result.imported} операцій")


# =================================================================== БЮДЖЕТИ
class BudgetsTab(BaseTab):
    def __init__(self, master, app) -> None:
        super().__init__(master, app)
        top = ttk.Frame(self)
        top.pack(fill="x")
        self.selector = MonthSelector(top, on_change=lambda m: self.refresh())
        self.selector.pack(side="left")
        ttk.Button(top, text="Копіювати з попереднього місяця",
                   command=self.copy_previous).pack(side="right")
        ttk.Button(top, text="Видалити (Del)", command=self.delete).pack(side="right", padx=6)
        ttk.Button(top, text="Змінити (Ctrl+E)", command=self.edit).pack(side="right", padx=6)
        ttk.Button(top, text="Встановити ліміт…", style="Accent.TButton",
                   command=self.add).pack(side="right")
        self.tree = make_tree(self, [
            ("category", "Категорія", 190, "w"), ("limit", "Ліміт", 120, "e"),
            ("spent", "Витрачено", 120, "e"), ("left", "Залишок", 120, "e"),
            ("bar", "Використання", 180, "w"), ("forecast", "Прогноз", 120, "e"),
            ("state", "Стан", 140, "center")], height=14)
        self.tree.container.pack(fill="both", expand=True, pady=10)
        self._enable_multi_selection(self.tree, self.edit, self.delete)
        self.tree.bind("<Double-1>", lambda e: self.edit())
        legend = ttk.Label(
            self, text=f"Жовтий — використано ≥ {BUDGET_WARNING_PERCENT}% або прогноз перевищує "
                       "ліміт; червоний — ліміт перевищено. Ctrl+ЛКМ — кілька; "
                       "перетягування — діапазон.",
                           foreground=COLORS["muted"])
        legend.pack(anchor="w")
        self.footer = ttk.Label(self, text="", style="Title.TLabel")
        self.footer.pack(anchor="e")
        self.statuses = {}

    def refresh(self) -> None:
        self.tree.delete(*self.tree.get_children())
        self.statuses = {}
        total_limit = total_spent = 0
        states = {"ok": "У межах", "warning": "Під загрозою", "exceeded": "Перевищено"}
        for s in self.service.budget_status(self.selector.month):
            state = s.state(BUDGET_WARNING_PERCENT)
            self.statuses[str(s.budget_id)] = s
            self.tree.insert("", "end", iid=str(s.budget_id),
                             tags=(state,) if state != "ok" else (), values=(
                    s.category_name, format_money(s.limit_amount), format_money(s.spent),
                    format_money(s.remaining), f"{progress_text(s.percent)} {s.percent:.0f}%",
                    format_money(s.forecast), states[state]))
            total_limit += s.limit_amount
            total_spent += s.spent
        self.footer.configure(text=f"Разом ліміт: {format_money(total_limit)}    "
                                   f"Витрачено: {format_money(total_spent)}")

    def add(self) -> None:
        if ask(lambda: BudgetDialog(self, self.service, self.selector.month)):
            self.app.refresh_all("Ліміт збережено")

    def select_all(self) -> None:
        items = self.tree.get_children("")
        if items:
            self.tree.selection_set(*items)

    def edit(self) -> None:
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Бюджети", "Спочатку оберіть ліміт у таблиці.", parent=self)
            return
        changed = False
        missing = []
        for budget_id in sel:
            status = self.statuses.get(budget_id)
            if status is None:
                missing.append(budget_id)
                continue
            if ask(lambda s=status: BudgetDialog(
                    self, self.service, self.selector.month, s.category_id, s.limit_amount)):
                changed = True
        if changed:
            self.app.refresh_all("Обрані ліміти змінено")
        if missing:
            messagebox.showwarning(
                "Бюджети", f"Не знайдено ліміти: {', '.join(missing)}.", parent=self)

    def delete(self) -> None:
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Бюджети", "Спочатку оберіть ліміт у таблиці.", parent=self)
            return
        prompt = ("Видалити обраний ліміт?" if len(sel) == 1 else
                  f"Видалити всі {len(sel)} обрані ліміти?")
        if messagebox.askyesno("Підтвердження", prompt, parent=self):
            for budget_id in sel:
                self.service.delete_budget(int(budget_id))
            self.app.refresh_all("Обрані ліміти видалено")

    def copy_previous(self) -> None:
        month = self.selector.month
        count = self.service.copy_budgets(shift_month(month, -1), month)
        self.app.refresh_all(f"Скопійовано лімітів: {count}")


# ===================================================================== ЗВІТИ
class ReportsTab(BaseTab):
    def __init__(self, master, app) -> None:
        super().__init__(master, app)
        top = ttk.Frame(self)
        top.pack(fill="x")
        ttk.Label(top, text="Рік:", style="Title.TLabel").pack(side="left")
        self.year = tk.Spinbox(top, from_=2000, to=2100, width=6, command=self.refresh,
                               font=(FONT_FAMILY, 11))
        self.year.delete(0, "end")
        self.year.insert(0, str(date.today().year))
        self.year.pack(side="left", padx=6)
        self.year.bind("<Return>", lambda e: self.refresh())
        self.type_box = ttk.Combobox(top, state="readonly", width=12,
                                     values=["Витрати", "Доходи"])
        self.type_box.current(0)
        self.type_box.pack(side="left", padx=10)
        self.type_box.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        self.summary = ttk.Label(top, text="", foreground=COLORS["muted"])
        self.summary.pack(side="right")

        charts = ttk.Frame(self)
        charts.pack(fill="both", expand=True, pady=10)
        self.bar_chart = ChartFrame(charts, width=6, height=3.3)
        self.bar_chart.pack(side="left", fill="both", expand=True)
        self.tree = make_tree(charts, [("category", "Категорія", 170, "w"),
                                       ("total", "Сума", 115, "e"),
                                       ("count", "К-сть", 55, "center"),
                                       ("share", "Частка", 80, "e")], height=12)
        self.tree.container.pack(side="left", fill="y", padx=(10, 0))

    def refresh(self) -> None:
        try:
            year = int(self.year.get())
        except ValueError:
            return
        data = self.reports.monthly_dynamics(year)
        self.bar_chart.bars(MONTHS_SHORT, [i / 100 for _, i, _ in data],
                            [e / 100 for _, _, e in data], f"Доходи та витрати за {year} рік, грн")
        type_ = EXPENSE if self.type_box.current() == 0 else INCOME
        shares = self.reports.category_breakdown(date(year, 1, 1), date(year, 12, 31), type_)
        self.tree.delete(*self.tree.get_children())
        for s in shares:
            self.tree.insert("", "end", values=(s.name, format_money(s.total), s.count,
                                                f"{s.percent:.1f}%"))
        income = sum(i for _, i, _ in data)
        expense = sum(e for _, _, e in data)
        avg = self.reports.average_monthly_expense(year)
        self.summary.configure(text=f"За рік: доходи {format_money(income)}, витрати "
                                    f"{format_money(expense)}, середні витрати/міс. "
                                    f"{format_money(avg)}")


class NotesTab(BaseTab):
    def __init__(self, master, app, tab: UserTab) -> None:
        super().__init__(master, app)
        if tab.id is None:
            raise ValueError("Для вкладки «Нотатки» не визначено ідентифікатор.")
        self.tab_id = tab.id
        self.repository = app.notes_repository
        self._current_id: int | None = None
        self._dirty = False
        self._loading = False
        self._initialized = False

        toolbar = ttk.Frame(self)
        toolbar.pack(fill="x", pady=(0, 8))
        ttk.Button(toolbar, text="+ Нотатка", style="Accent.TButton",
                   command=self.new_note).pack(side="left")
        ttk.Button(toolbar, text="Зберегти", command=self.save).pack(side="left", padx=6)
        ttk.Button(toolbar, text="Видалити", command=self.delete).pack(side="left")
        ttk.Button(toolbar, text="Приховати вкладку",
                   command=self.app.archive_current_tab).pack(
                       side="left", padx=6)
        ttk.Label(toolbar, text="★ — важлива фінансова подія",
                  style="Status.TLabel").pack(side="right")

        panes = ttk.Panedwindow(self, orient="horizontal")
        panes.pack(fill="both", expand=True)
        list_frame = ttk.Frame(panes)
        panes.add(list_frame, weight=1)
        self.tree = make_tree(list_frame, [("note", "Нотатки та події", 260, "w")],
                              height=18)
        self.tree.container.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self._select_note)

        editor = ttk.Frame(panes, padding=(12, 0, 0, 0))
        panes.add(editor, weight=3)
        ttk.Label(editor, text="Назва").pack(anchor="w")
        self.title_entry = ttk.Entry(editor)
        self.title_entry.pack(fill="x", pady=(2, 8))
        self.title_entry.bind("<KeyRelease>", self._mark_dirty)

        self.is_event = tk.BooleanVar(value=False)
        self.event_check = ttk.Checkbutton(
            editor, text="Важлива фінансова подія", variable=self.is_event,
            command=self._toggle_event)
        self.event_check.pack(anchor="w")
        date_row = ttk.Frame(editor)
        date_row.pack(fill="x", pady=(4, 8))
        ttk.Label(date_row, text="Дата події (необов'язково):").pack(side="left")
        self.event_date = ttk.Entry(date_row, width=16)
        self.event_date.pack(side="left", padx=6)
        self.event_date.configure(state="disabled")
        ttk.Label(date_row, text="ДД.ММ.РРРР", style="Status.TLabel").pack(side="left")
        self.event_date.bind("<KeyRelease>", self._mark_dirty)

        ttk.Label(editor, text="Текст нотатки").pack(anchor="w")
        body_frame = ttk.Frame(editor)
        body_frame.pack(fill="both", expand=True, pady=(2, 0))
        self.body = tk.Text(body_frame, wrap="word", undo=True, height=16,
                            relief="solid", borderwidth=1)
        scrollbar = ttk.Scrollbar(body_frame, orient="vertical", command=self.body.yview)
        self.body.configure(yscrollcommand=scrollbar.set)
        self.body.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.body.bind("<<Modified>>", self._body_modified)
        self.refresh()

    def refresh(self) -> None:
        notes = self.repository.list(self.tab_id)
        selected = str(self._current_id) if self._current_id is not None else ""
        self._loading = True
        try:
            self.tree.delete(*self.tree.get_children())
            for note in notes:
                marker = "★ " if note.is_financial_event else ""
                when = f" — {format_date(date.fromisoformat(note.event_date))}" \
                    if note.event_date else ""
                self.tree.insert("", "end", iid=str(note.id),
                                 values=(f"{marker}{note.title}{when}",))
            if selected and self.tree.exists(selected):
                self.tree.selection_set(selected)
            elif not self._initialized and notes:
                self._load_note(notes[0])
            self._initialized = True
        finally:
            self._loading = False

    def new_note(self) -> None:
        if self._dirty and not self._save_current(refresh=False):
            return
        self._current_id = None
        self._dirty = False
        self._loading = True
        try:
            self.tree.selection_remove(*self.tree.selection())
            self.title_entry.delete(0, "end")
            self.event_date.delete(0, "end")
            self.is_event.set(False)
            self.event_date.configure(state="disabled")
            self.body.delete("1.0", "end")
            self.body.edit_modified(False)
        finally:
            self._loading = False
        self.title_entry.focus_set()

    def save(self) -> None:
        if self._save_current(refresh=True):
            self.app.set_status("Нотатку збережено")

    def _save_current(self, refresh: bool) -> bool:
        try:
            title = validate_name(self.title_entry.get(), "Назва нотатки", max_len=120)
            raw_date = self.event_date.get().strip()
            event_date = None
            if self.is_event.get() and raw_date:
                event_date = parse_date(raw_date, allow_future=True).isoformat()
            body = self.body.get("1.0", "end-1c")
            note = Note(
                tab_id=self.tab_id,
                title=title,
                body=body,
                is_financial_event=self.is_event.get(),
                event_date=event_date,
                id=self._current_id,
            )
            if note.id is None:
                self._current_id = self.repository.add(note)
            else:
                self.repository.update(note)
            self._render_note(note, self._current_id)
            self._dirty = False
            if refresh:
                self.refresh()
            return True
        except (ValidationError, RepositoryError) as exc:
            messagebox.showerror("Нотатки", str(exc), parent=self)
            return False

    def delete(self) -> None:
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo("Нотатки", "Оберіть нотатку для видалення.", parent=self)
            return
        if self._dirty and not self._save_current(refresh=False):
            return
        if not messagebox.askyesno("Видалення", "Видалити обрану нотатку?", parent=self):
            return
        try:
            self.repository.delete(int(selection[0]), self.tab_id)
        except RepositoryError as exc:
            messagebox.showerror("Нотатки", str(exc), parent=self)
            return
        self._current_id = None
        self._dirty = False
        self.new_note()
        self.refresh()
        self.app.set_status("Нотатку видалено")

    def confirm_close(self) -> bool:
        if not self._dirty:
            return True
        answer = messagebox.askyesnocancel(
            "Нотатки", "Зберегти зміни до нотатки перед закриттям вкладки?", parent=self)
        if answer is None:
            return False
        return self._save_current(refresh=False) if answer else True

    def _select_note(self, _event) -> None:
        if self._loading:
            return
        selection = self.tree.selection()
        if not selection:
            return
        note_id = int(selection[0])
        if note_id == self._current_id:
            return
        if self._dirty and not self._save_current(refresh=False):
            self._restore_selection()
            return
        note = next((item for item in self.repository.list(self.tab_id)
                     if item.id == note_id), None)
        if note is None:
            self.refresh()
            return
        self._load_note(note)

    def _load_note(self, note: Note) -> None:
        self._loading = True
        try:
            self._current_id = note.id
            self.title_entry.delete(0, "end")
            self.title_entry.insert(0, note.title)
            self.is_event.set(note.is_financial_event)
            self.event_date.configure(
                state="normal" if note.is_financial_event else "disabled")
            self.event_date.delete(0, "end")
            if note.event_date:
                self.event_date.insert(0, format_date(date.fromisoformat(note.event_date)))
            self.body.delete("1.0", "end")
            self.body.insert("1.0", note.body)
            self.body.edit_modified(False)
            self._dirty = False
        finally:
            self._loading = False

    def _render_note(self, note: Note, note_id: int) -> None:
        marker = "★ " if note.is_financial_event else ""
        when = f" — {format_date(date.fromisoformat(note.event_date))}" \
            if note.event_date else ""
        item_id = str(note_id)
        if self.tree.exists(item_id):
            self.tree.item(item_id, values=(f"{marker}{note.title}{when}",))
        elif self._current_id == note_id:
            self.tree.insert("", "end", iid=item_id,
                             values=(f"{marker}{note.title}{when}",))

    def _restore_selection(self) -> None:
        if self._current_id is not None and self.tree.exists(str(self._current_id)):
            self.tree.selection_set(str(self._current_id))
        else:
            self.tree.selection_remove(*self.tree.selection())

    def _mark_dirty(self, _event=None) -> None:
        if not self._loading:
            self._dirty = True

    def _body_modified(self, _event=None) -> None:
        if self.body.edit_modified():
            self.body.edit_modified(False)
            self._mark_dirty()

    def _toggle_event(self) -> None:
        self.event_date.configure(state="normal" if self.is_event.get() else "disabled")
        self._mark_dirty()


# ================================================================ ДОВІДНИКИ
class DirectoriesTab(BaseTab):
    def __init__(self, master, app) -> None:
        super().__init__(master, app)
        acc = ttk.LabelFrame(self, text="Рахунки", padding=8)
        acc.pack(side="left", fill="both", expand=True)
        bar = ttk.Frame(acc)
        bar.pack(fill="x", pady=(0, 6))
        ttk.Button(bar, text="Додати", style="Accent.TButton",
                   command=self.add_account).pack(side="left")
        ttk.Button(bar, text="Змінити (Ctrl+E)", command=self.edit_account).pack(
            side="left", padx=6)
        ttk.Button(bar, text="Видалити (Del)", command=self.delete_account).pack(side="left")
        self.acc_tree = make_tree(acc, [("name", "Назва", 160, "w"), ("kind", "Тип", 165, "w"),
                                        ("balance", "Залишок", 110, "e")], height=14)
        self.acc_tree.container.pack(fill="both", expand=True)
        ttk.Label(acc, text="Ctrl+ЛКМ — кілька · перетягування — діапазон",
                  style="Status.TLabel").pack(anchor="w")

        cat = ttk.LabelFrame(self, text="Категорії", padding=8)
        cat.pack(side="left", fill="both", expand=True, padx=(12, 0))
        bar = ttk.Frame(cat)
        bar.pack(fill="x", pady=(0, 6))
        ttk.Button(bar, text="Додати", style="Accent.TButton",
                   command=self.add_category).pack(side="left")
        ttk.Button(bar, text="Змінити (Ctrl+E)", command=self.edit_category).pack(
            side="left", padx=6)
        ttk.Button(bar, text="Видалити (Del)", command=self.delete_category).pack(side="left")
        ttk.Button(bar, text="Відновити", command=self.restore_category).pack(side="left",
                                                                             padx=6)
        self.show_archived = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="Показати архів", variable=self.show_archived,
                        command=self.refresh).pack(side="right")
        self.cat_tree = make_tree(cat, [("name", "Назва", 190, "w"), ("type", "Тип", 90, "w"),
                                        ("color", "Колір", 80, "center")], height=14)
        self.cat_tree.container.pack(fill="both", expand=True)
        ttk.Label(cat, text="Ctrl+ЛКМ — кілька · перетягування — діапазон",
                  style="Status.TLabel").pack(anchor="w")
        self.cat_tree.bind("<Double-1>", lambda e: self.edit_category())
        self.acc_tree.bind("<Double-1>", lambda e: self.edit_account())
        self._active_tree = self.acc_tree
        self.acc_tree.bind("<FocusIn>", lambda e: self._set_active_tree(self.acc_tree), add="+")
        self.cat_tree.bind("<FocusIn>", lambda e: self._set_active_tree(self.cat_tree), add="+")
        self._enable_multi_selection(self.acc_tree, self.edit_account, self.delete_account)
        self._enable_multi_selection(self.cat_tree, self.edit_category, self.delete_category)

    def refresh(self) -> None:
        self.acc_tree.delete(*self.acc_tree.get_children())
        for a, balance in self.service.account_balances():
            self.acc_tree.insert("", "end", iid=str(a.id), values=(
                a.name, ACCOUNT_KINDS[a.kind], format_money(balance)))
        self.cat_tree.delete(*self.cat_tree.get_children())
        for c in self.service.categories.list(include_archived=self.show_archived.get()):
            color_tag = f"category_color_{c.id}"
            self.cat_tree.tag_configure(color_tag, foreground=c.color)
            tags = [color_tag]
            if c.is_archived:
                tags.append("archived")
            else:
                tags.append(c.type)
            self.cat_tree.insert("", "end", iid=str(c.id), tags=tuple(tags), values=(
                c.name + (" (архів)" if c.is_archived else ""), TRANSACTION_TYPES[c.type],
                "■"))

    def _set_active_tree(self, tree) -> None:
        other_tree = self.cat_tree if tree is self.acc_tree else self.acc_tree
        selection = other_tree.selection()
        if selection:
            other_tree.selection_remove(*selection)
        self._active_tree = tree

    def select_all(self) -> None:
        items = self._active_tree.get_children("")
        if items:
            self._active_tree.selection_set(*items)

    def edit_selected(self) -> None:
        self._edit_tree_selection(self._active_tree)

    def delete_selected(self) -> None:
        if self._active_tree is self.acc_tree:
            self.delete_account()
        else:
            self.delete_category()

    def _edit_tree_selection(self, tree) -> None:
        ids = tree.selection()
        if not ids:
            messagebox.showinfo("Довідники", "Спочатку оберіть запис.", parent=self)
            return
        changed = False
        failures = []
        for item_id in ids:
            entity_id = int(item_id)
            if tree is self.acc_tree:
                entity = self.service.accounts.get(entity_id)
                if entity is None:
                    failures.append(f"Рахунок #{entity_id}: не знайдено.")
                    continue
                saved = ask(lambda item=entity: AccountDialog(self, self.service, item))
            else:
                entity = self.service.categories.get(entity_id)
                if entity is None:
                    failures.append(f"Категорію #{entity_id}: не знайдено.")
                    continue
                saved = ask(lambda item=entity: CategoryDialog(self, self.service, item))
            changed = changed or saved is not None
        if changed:
            self.app.refresh_all("Обрані записи довідника змінено")
        if failures:
            messagebox.showwarning("Довідники", "\n".join(failures), parent=self)

    def add_account(self):
        if ask(lambda: AccountDialog(self, self.service)):
            self.app.refresh_all("Рахунок додано")

    def edit_account(self):
        self._edit_tree_selection(self.acc_tree)

    def delete_account(self):
        ids = self.acc_tree.selection()
        if not ids:
            messagebox.showinfo("Довідники", "Спочатку оберіть рахунок.", parent=self)
            return
        prompt = ("Видалити обраний рахунок?" if len(ids) == 1 else
                  f"Видалити всі {len(ids)} обрані рахунки?")
        if messagebox.askyesno("Підтвердження", prompt, parent=self):
            deleted = 0
            failures = []
            for item_id in ids:
                account_id = int(item_id)
                account = self.service.accounts.get(account_id)
                label = account.name if account else f"#{account_id}"
                try:
                    self.service.delete_account(account_id)
                    deleted += 1
                except (ValidationError, RepositoryError) as exc:
                    failures.append(f"{label}: {exc}")
            self.app.refresh_all(f"Рахунків видалено: {deleted}")
            if failures:
                messagebox.showwarning("Видалення рахунків", "\n".join(failures), parent=self)

    def add_category(self):
        if ask(lambda: CategoryDialog(self, self.service)):
            self.app.refresh_all("Категорію додано")

    def edit_category(self):
        self._edit_tree_selection(self.cat_tree)

    def delete_category(self):
        ids = self.cat_tree.selection()
        if not ids:
            messagebox.showinfo("Довідники", "Спочатку оберіть категорію.", parent=self)
            return
        prompt = ("Видалити обрану категорію?" if len(ids) == 1 else
                  f"Видалити всі {len(ids)} обрані категорії?")
        if messagebox.askyesno("Підтвердження", prompt, parent=self):
            deleted = archived = 0
            failures = []
            for item_id in ids:
                category_id = int(item_id)
                category = self.service.categories.get(category_id)
                label = category.name if category else f"#{category_id}"
                try:
                    result = self.service.delete_category(category_id)
                    if result == "archived":
                        archived += 1
                    else:
                        deleted += 1
                except (ValidationError, RepositoryError) as exc:
                    failures.append(f"{label}: {exc}")
            self.app.refresh_all(
                f"Категорій видалено: {deleted}, в архіві: {archived}")
            if failures:
                messagebox.showwarning("Видалення категорій", "\n".join(failures), parent=self)

    def restore_category(self):
        ids = self.cat_tree.selection()
        if not ids:
            messagebox.showinfo("Довідники", "Спочатку оберіть категорію.", parent=self)
            return
        restored = 0
        for item_id in ids:
            self.service.restore_category(int(item_id))
            restored += 1
        self.app.refresh_all(f"Категорій відновлено: {restored}")
