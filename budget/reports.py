"""Звіти, експорт та імпорт даних у форматі CSV."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Union

from .models import EXPENSE, INCOME, TRANSACTION_TYPES, Category, Transaction
from .services import BudgetService
from .validators import ValidationError, parse_amount, parse_date, validate_note

CSV_HEADER = ["Дата", "Тип", "Категорія", "Рахунок", "Сума", "Коментар"]
_TYPE_BY_TITLE = {title.lower(): key for key, title in TRANSACTION_TYPES.items()}


@dataclass
class CategoryShare:
    name: str
    color: str
    total: int
    count: int
    percent: float


@dataclass
class ImportResult:
    imported: int
    errors: list[str]


class ReportService:
    def __init__(self, service: BudgetService) -> None:
        self.service = service

    def category_breakdown(self, date_from: date, date_to: date,
                           type_: str = EXPENSE) -> list[CategoryShare]:
        """Структура доходів або витрат за категоріями (з відсотками)."""
        rows = self.service.transactions.sum_by_category(date_from, date_to, type_)
        grand_total = sum(r["total"] for r in rows) or 1
        return [CategoryShare(r["name"], r["color"], r["total"], r["cnt"],
                              round(r["total"] * 100 / grand_total, 1)) for r in rows]

    def monthly_dynamics(self, year: int) -> list[tuple[str, int, int]]:
        """Доходи та витрати по кожному з 12 місяців року (порожні місяці — нулі)."""
        data = {r["month"]: (r["income"], r["expense"])
                for r in self.service.transactions.monthly_totals(year)}
        result = []
        for m in range(1, 13):
            key = f"{year:04d}-{m:02d}"
            income, expense = data.get(key, (0, 0))
            result.append((key, income, expense))
        return result

    def average_monthly_expense(self, year: int) -> int:
        months = [e for _, _, e in self.monthly_dynamics(year) if e > 0]
        return round(sum(months) / len(months)) if months else 0

    # ------------------------------------------------------------------ CSV
    @staticmethod
    def export_csv(path: Union[str, Path], transactions: list[Transaction]) -> int:
        """Експортує операції у CSV (розділювач «;», кодування UTF-8 з BOM для Excel)."""
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f, delimiter=";")
            writer.writerow(CSV_HEADER)
            for t in transactions:
                writer.writerow([
                    t.date.strftime("%d.%m.%Y"),
                    TRANSACTION_TYPES[t.type],
                    t.category_name,
                    t.account_name,
                    f"{t.amount / 100:.2f}".replace(".", ","),
                    t.note,
                ])
        return len(transactions)

    def import_csv(self, path: Union[str, Path], create_missing: bool = True) -> ImportResult:
        """Імпортує операції з CSV.

        Рядки з помилками пропускаються, а їх номери та причини повертаються
        у списку errors. Коректні рядки записуються однією транзакцією БД.
        """
        svc = self.service
        accounts = {a.name.casefold(): a for a in svc.accounts.list()}
        # Підготовка без жодного запису: некоректні рядки не створюють категорій.
        known = {(c.name.casefold(), c.type): c for c in
                 svc.categories.list(include_archived=True)}
        valid = []
        errors: list[str] = []
        with open(path, newline="", encoding="utf-8-sig") as f:
            sample = f.read(2048)
            f.seek(0)
            delimiter = ";" if sample.count(";") >= sample.count(",") else ","
            reader = csv.reader(f, delimiter=delimiter)
            header = next(reader, None)
            if not header or [h.strip() for h in header[:5]] != CSV_HEADER[:5]:
                raise ValidationError("Файл не відповідає формату: очікується заголовок "
                                      + "; ".join(CSV_HEADER))
            for line_no, row in enumerate(reader, start=2):
                if not any(cell.strip() for cell in row):
                    continue
                try:
                    if len(row) < 5:
                        raise ValidationError("недостатньо стовпців")
                    type_ = _TYPE_BY_TITLE.get(row[1].strip().lower())
                    if type_ is None:
                        raise ValidationError(f"невідомий тип «{row[1]}»")
                    # Валідація всіх полів ДО створення категорії.
                    amount = parse_amount(row[4])
                    operation_date = parse_date(row[0])
                    note = validate_note(row[5] if len(row) > 5 else "")
                    account = accounts.get(row[3].strip().casefold())
                    if account is None:
                        raise ValidationError(f"рахунок «{row[3]}» не знайдено")
                    name = row[2].strip()
                    from .validators import validate_name
                    name = validate_name(name, "Назва категорії")
                    category = known.get((name.casefold(), type_))
                    if category is None and not create_missing:
                        raise ValidationError(f"категорію «{name}» не знайдено")
                    if category is not None and category.is_archived:
                        raise ValidationError(f"категорію «{name}» перенесено в архів")
                    valid.append((type_, amount, operation_date, name, account.id, note))
                except ValidationError as exc:
                    errors.append(f"Рядок {line_no}: {exc}")
        if valid:
            # Категорії та всі операції проходять ОДНУ транзакцію.
            # У разі помилки БД відкотить усі зміни імпорту.
            with svc.db.transaction() as cur:
                for type_, amount, op_date, name, account_id, note in valid:
                    key = (name.casefold(), type_)
                    category = known.get(key)
                    if category is None:
                        cur.execute("INSERT INTO categories(name, type, color) VALUES (?, ?, ?)",
                                    (name, type_, "#4C72B0"))
                        category = Category(name, type_, id=cur.lastrowid)
                        known[key] = category
                    cur.execute(
                        "INSERT INTO transactions(type, amount, date, category_id, account_id, note) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (type_, amount, op_date.isoformat(), category.id, account_id, note))
        return ImportResult(len(valid), errors)


__all__ = ["ReportService", "CategoryShare", "ImportResult", "CSV_HEADER", "INCOME", "EXPENSE"]
