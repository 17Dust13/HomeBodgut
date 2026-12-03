"""Dialogs used by the calculator tab."""

from __future__ import annotations

import re
import tkinter as tk
from decimal import Decimal, InvalidOperation
from tkinter import ttk


_CURRENCY_CODE = re.compile(r"[A-Z0-9]{2,8}\Z")


class CurrencyRatesDialog(tk.Toplevel):
    def __init__(self, master, currencies: list[dict[str, str]]) -> None:
        super().__init__(master)
        self.title("Валюти та курси")
        self.transient(master.winfo_toplevel())
        self.resizable(False, False)
        self.result: list[dict[str, str]] | None = None
        self._currencies = [currency.copy() for currency in currencies]
        self._rate_vars: dict[str, tk.StringVar] = {}

        body = ttk.Frame(self, padding=16)
        body.pack(fill="both", expand=True)
        ttk.Label(
            body,
            text="Вкажіть, скільки гривень коштує одна одиниця валюти. "
                 "Курс UAH завжди дорівнює 1.",
            wraplength=500,
        ).pack(anchor="w", pady=(0, 10))

        rows = ttk.Frame(body)
        rows.pack(fill="x")
        rows.columnconfigure(1, weight=1)
        self._rows_frame = rows
        self._render_rows()

        add_frame = ttk.LabelFrame(body, text="Додати власну валюту", padding=10)
        add_frame.pack(fill="x", pady=(14, 0))
        ttk.Label(add_frame, text="Код").grid(row=0, column=0, sticky="w")
        ttk.Label(add_frame, text="Назва").grid(row=0, column=1, sticky="w", padx=8)
        ttk.Label(add_frame, text="Курс до UAH").grid(row=0, column=2, sticky="w")
        self._new_code = tk.StringVar()
        self._new_name = tk.StringVar()
        self._new_rate = tk.StringVar()
        ttk.Entry(add_frame, textvariable=self._new_code, width=9).grid(
            row=1, column=0, sticky="ew", pady=(4, 0))
        ttk.Entry(add_frame, textvariable=self._new_name, width=22).grid(
            row=1, column=1, sticky="ew", padx=8, pady=(4, 0))
        ttk.Entry(add_frame, textvariable=self._new_rate, width=12).grid(
            row=1, column=2, sticky="ew", pady=(4, 0))
        ttk.Button(add_frame, text="Додати", command=self._add_currency).grid(
            row=1, column=3, padx=(8, 0), pady=(4, 0))

        self._error = ttk.Label(body, text="", style="Error.TLabel")
        self._error.pack(anchor="w", pady=(8, 0))
        buttons = ttk.Frame(body)
        buttons.pack(fill="x", pady=(12, 0))
        ttk.Button(buttons, text="Скасувати", command=self.destroy).pack(side="right")
        ttk.Button(buttons, text="Зберегти", style="Accent.TButton",
                   command=self._save).pack(side="right", padx=(0, 8))
        self.bind("<Escape>", lambda _event: self.destroy())
        self.bind("<Return>", lambda _event: self._save())
        self.grab_set()
        self.focus_set()

    def _render_rows(self) -> None:
        for currency in self._currencies:
            rate_var = self._rate_vars.get(currency["code"])
            if rate_var is not None:
                currency["rate"] = rate_var.get().strip()
        for child in self._rows_frame.winfo_children():
            child.destroy()
        self._rate_vars.clear()
        for column, title in enumerate(("Код", "Валюта", "UAH за 1 одиницю", "")):
            ttk.Label(self._rows_frame, text=title, style="Title.TLabel").grid(
                row=0, column=column, sticky="w", padx=(0, 10), pady=(0, 6))
        for row, currency in enumerate(self._currencies, start=1):
            code = currency["code"]
            ttk.Label(self._rows_frame, text=code).grid(
                row=row, column=0, sticky="w", padx=(0, 10), pady=3)
            ttk.Label(self._rows_frame, text=currency["name"]).grid(
                row=row, column=1, sticky="w", padx=(0, 10), pady=3)
            if code == "UAH":
                ttk.Label(self._rows_frame, text="1").grid(
                    row=row, column=2, sticky="w", padx=(0, 10), pady=3)
            else:
                rate = tk.StringVar(value=currency["rate"])
                self._rate_vars[code] = rate
                ttk.Entry(self._rows_frame, textvariable=rate, width=14).grid(
                    row=row, column=2, sticky="w", padx=(0, 10), pady=3)
            if code not in {"UAH", "USD", "EUR", "PLN", "GBP"}:
                ttk.Button(
                    self._rows_frame, text="Видалити", width=10,
                    command=lambda item=code: self._remove_currency(item),
                ).grid(row=row, column=3, sticky="w", pady=3)

    def _add_currency(self) -> None:
        code = self._new_code.get().strip().upper()
        name = self._new_name.get().strip()
        rate = self._new_rate.get().strip()
        if not _CURRENCY_CODE.fullmatch(code):
            self._error.configure(text="Код має містити 2–8 латинських літер або цифр.")
            return
        if not name or len(name) > 40:
            self._error.configure(text="Введіть назву валюти довжиною до 40 символів.")
            return
        if any(currency["code"] == code for currency in self._currencies):
            self._error.configure(text="Така валюта вже є у списку.")
            return
        if not self._is_positive_rate(rate):
            self._error.configure(text="Вкажіть додатний курс до гривні.")
            return
        self._currencies.append({"code": code, "name": name, "rate": rate})
        self._new_code.set("")
        self._new_name.set("")
        self._new_rate.set("")
        self._error.configure(text="")
        self._render_rows()

    def _remove_currency(self, code: str) -> None:
        self._currencies = [
            currency for currency in self._currencies if currency["code"] != code]
        self._render_rows()

    @staticmethod
    def _is_positive_rate(value: str) -> bool:
        try:
            rate = Decimal(value.replace(",", "."))
        except (InvalidOperation, ValueError):
            return False
        return rate.is_finite() and Decimal(0) < rate <= Decimal("1000000000")

    def _save(self) -> None:
        currencies = []
        for currency in self._currencies:
            code = currency["code"]
            rate = "1" if code == "UAH" else self._rate_vars[code].get().strip()
            if rate and not self._is_positive_rate(rate):
                self._error.configure(
                    text=f"Курс {code} має бути числом, більшим за нуль.")
                return
            rate = rate.replace(",", ".")
            currencies.append({
                "code": code,
                "name": currency["name"],
                "rate": rate,
            })
        self.result = currencies
        self.destroy()
