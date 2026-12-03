"""Шар доступу до даних (шаблон «Репозиторій»).

Репозиторії інкапсулюють SQL-запити та перетворюють рядки таблиць
на об'єкти моделей. Усі запити параметризовані, що унеможливлює SQL-ін'єкції.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Optional

from .database import Database
from .models import Account, Budget, Category, Note, Transaction, UserTab


class RepositoryError(Exception):
    """Помилка на рівні збереження даних."""


class AccountRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def _to_model(row: sqlite3.Row) -> Account:
        return Account(row["name"], row["kind"], row["initial_balance"], row["id"],
                       row["currency"])

    def add(self, account: Account) -> int:
        try:
            with self.db.transaction() as cur:
                cur.execute(
                    "INSERT INTO accounts(name, kind, initial_balance, currency) "
                    "VALUES (?, ?, ?, ?)",
                    (account.name, account.kind, account.initial_balance, account.currency),
                )
                return cur.lastrowid
        except sqlite3.IntegrityError as exc:
            raise RepositoryError(f"Рахунок «{account.name}» уже існує.") from exc

    def update(self, account: Account) -> None:
        try:
            with self.db.transaction() as cur:
                cur.execute(
                    "UPDATE accounts SET name = ?, kind = ?, initial_balance = ?, currency = ? "
                    "WHERE id = ?",
                    (account.name, account.kind, account.initial_balance, account.currency,
                     account.id),
                )
        except sqlite3.IntegrityError as exc:
            raise RepositoryError(f"Рахунок «{account.name}» уже існує.") from exc

    def delete(self, account_id: int) -> None:
        try:
            with self.db.transaction() as cur:
                cur.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
        except sqlite3.IntegrityError as exc:
            raise RepositoryError("Неможливо видалити рахунок, за яким є операції.") from exc

    def get(self, account_id: int) -> Optional[Account]:
        row = self.db.query_one("SELECT * FROM accounts WHERE id = ?", (account_id,))
        return self._to_model(row) if row else None

    def list(self) -> list[Account]:
        return [self._to_model(r) for r in self.db.query("SELECT * FROM accounts ORDER BY name")]

    def balances(self) -> dict[int, int]:
        """Поточний залишок кожного рахунку з урахуванням усіх операцій."""
        rows = self.db.query(
            """
            SELECT a.id,
                   a.initial_balance
                   + COALESCE(SUM(CASE WHEN t.type = 'income' THEN t.amount
                                       ELSE -t.amount END), 0) AS balance
            FROM accounts a
            LEFT JOIN transactions t ON t.account_id = a.id
            GROUP BY a.id
            """
        )
        return {r["id"]: r["balance"] for r in rows}

    def balance_totals(self, kind: Optional[str] = None) -> dict[str, int]:
        """Поточні залишки, згруповані за валютою."""
        where = "WHERE a.kind = ?" if kind else ""
        params = (kind,) if kind else ()
        rows = self.db.query(
            f"""
            SELECT currency, SUM(balance) AS total
            FROM (
                SELECT a.currency,
                       a.initial_balance
                       + COALESCE(SUM(CASE WHEN t.type = 'income' THEN t.amount
                                           ELSE -t.amount END), 0) AS balance
                FROM accounts a
                LEFT JOIN transactions t ON t.account_id = a.id
                {where}
                GROUP BY a.id
            )
            GROUP BY currency
            """,
            params,
        )
        return {row["currency"]: row["total"] for row in rows}


class CategoryRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def _to_model(row: sqlite3.Row) -> Category:
        return Category(row["name"], row["type"], row["color"], bool(row["is_archived"]), row["id"])

    def add(self, category: Category) -> int:
        try:
            with self.db.transaction() as cur:
                cur.execute(
                    "INSERT INTO categories(name, type, color) VALUES (?, ?, ?)",
                    (category.name, category.type, category.color),
                )
                return cur.lastrowid
        except sqlite3.IntegrityError as exc:
            raise RepositoryError(f"Категорія «{category.name}» уже існує.") from exc

    def update(self, category: Category) -> None:
        try:
            with self.db.transaction() as cur:
                cur.execute(
                    "UPDATE categories SET name = ?, color = ?, is_archived = ? WHERE id = ?",
                    (category.name, category.color, int(category.is_archived), category.id),
                )
        except sqlite3.IntegrityError as exc:
            raise RepositoryError(f"Категорія «{category.name}» уже існує.") from exc

    def delete(self, category_id: int) -> None:
        with self.db.transaction() as cur:
            cur.execute("DELETE FROM categories WHERE id = ?", (category_id,))

    def is_used(self, category_id: int) -> bool:
        row = self.db.query_one(
            "SELECT 1 FROM transactions WHERE category_id = ? LIMIT 1", (category_id,)
        )
        return row is not None

    def get(self, category_id: int) -> Optional[Category]:
        row = self.db.query_one("SELECT * FROM categories WHERE id = ?", (category_id,))
        return self._to_model(row) if row else None

    def find_by_name(self, name: str, type_: str) -> Optional[Category]:
        row = self.db.query_one(
            "SELECT * FROM categories WHERE name = ? AND type = ?", (name, type_)
        )
        return self._to_model(row) if row else None

    def list(self, type_: Optional[str] = None, include_archived: bool = False) -> list[Category]:
        sql = "SELECT * FROM categories WHERE 1 = 1"
        params: list = []
        if type_:
            sql += " AND type = ?"
            params.append(type_)
        if not include_archived:
            sql += " AND is_archived = 0"
        sql += " ORDER BY type DESC, name"
        return [self._to_model(r) for r in self.db.query(sql, tuple(params))]


class TransactionRepository:
    _SELECT = """
        SELECT t.*, c.name AS category_name, a.name AS account_name,
               a.currency AS account_currency
        FROM transactions t
        JOIN categories c ON c.id = t.category_id
        JOIN accounts   a ON a.id = t.account_id
    """

    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def _to_model(row: sqlite3.Row) -> Transaction:
        return Transaction(
            type=row["type"],
            amount=row["amount"],
            date=date.fromisoformat(row["date"]),
            category_id=row["category_id"],
            account_id=row["account_id"],
            note=row["note"],
            id=row["id"],
            category_name=row["category_name"],
            account_name=row["account_name"],
            currency=row["account_currency"],
        )

    def add(self, t: Transaction) -> int:
        with self.db.transaction() as cur:
            cur.execute(
                "INSERT INTO transactions(type, amount, date, category_id, account_id, note) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (t.type, t.amount, t.date.isoformat(), t.category_id, t.account_id, t.note),
            )
            return cur.lastrowid

    def add_many(self, items: list[Transaction]) -> int:
        with self.db.transaction() as cur:
            cur.executemany(
                "INSERT INTO transactions(type, amount, date, category_id, account_id, note) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                [(t.type, t.amount, t.date.isoformat(), t.category_id, t.account_id, t.note)
                 for t in items],
            )
        return len(items)

    def update(self, t: Transaction) -> None:
        with self.db.transaction() as cur:
            cur.execute(
                "UPDATE transactions SET type = ?, amount = ?, date = ?, category_id = ?, "
                "account_id = ?, note = ? WHERE id = ?",
                (t.type, t.amount, t.date.isoformat(), t.category_id, t.account_id, t.note, t.id),
            )
            if cur.rowcount == 0:
                raise RepositoryError("Операцію не знайдено.")

    def update_many(self, items: list[Transaction]) -> None:
        with self.db.transaction() as cur:
            for t in items:
                cur.execute(
                    "UPDATE transactions SET type = ?, amount = ?, date = ?, category_id = ?, "
                    "account_id = ?, note = ? WHERE id = ?",
                    (t.type, t.amount, t.date.isoformat(), t.category_id, t.account_id, t.note,
                     t.id),
                )
                if cur.rowcount == 0:
                    raise RepositoryError("Операцію не знайдено.")

    def delete(self, transaction_id: int) -> None:
        with self.db.transaction() as cur:
            cur.execute("DELETE FROM transactions WHERE id = ?", (transaction_id,))

    def delete_many(self, transaction_ids: list[int]) -> None:
        with self.db.transaction() as cur:
            for transaction_id in transaction_ids:
                cur.execute("DELETE FROM transactions WHERE id = ?", (transaction_id,))
                if cur.rowcount == 0:
                    raise RepositoryError("Операцію не знайдено.")

    def get(self, transaction_id: int) -> Optional[Transaction]:
        row = self.db.query_one(self._SELECT + " WHERE t.id = ?", (transaction_id,))
        return self._to_model(row) if row else None

    def list(
        self,
        date_from: Optional[date] = None,
        date_to: Optional[date] = None,
        type_: Optional[str] = None,
        category_id: Optional[int] = None,
        account_id: Optional[int] = None,
        search: str = "",
    ) -> list[Transaction]:
        """Вибірка операцій з динамічним набором фільтрів."""
        conditions, params = [], []
        if date_from:
            conditions.append("t.date >= ?")
            params.append(date_from.isoformat())
        if date_to:
            conditions.append("t.date <= ?")
            params.append(date_to.isoformat())
        if type_:
            conditions.append("t.type = ?")
            params.append(type_)
        if category_id:
            conditions.append("t.category_id = ?")
            params.append(category_id)
        if account_id:
            conditions.append("t.account_id = ?")
            params.append(account_id)
        if search:
            conditions.append("(t.note LIKE ? OR c.name LIKE ?)")
            params.extend([f"%{search}%", f"%{search}%"])
        sql = self._SELECT
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        sql += " ORDER BY t.date DESC, t.id DESC"
        return [self._to_model(r) for r in self.db.query(sql, tuple(params))]

    def totals(self, date_from: date, date_to: date,
               currency: str = "UAH") -> tuple[int, int]:
        """Сумарні доходи та витрати за період у вибраній валюті."""
        row = self.db.query_one(
            """
            SELECT COALESCE(SUM(CASE WHEN type = 'income'  THEN amount END), 0) AS income,
                   COALESCE(SUM(CASE WHEN type = 'expense' THEN amount END), 0) AS expense
            FROM transactions t JOIN accounts a ON a.id = t.account_id
            WHERE date BETWEEN ? AND ? AND a.currency = ?
            """,
            (date_from.isoformat(), date_to.isoformat(), currency),
        )
        return row["income"], row["expense"]

    def totals_by_currency(self, date_from: date, date_to: date) -> dict[str, tuple[int, int]]:
        rows = self.db.query(
            """
            SELECT a.currency,
                   COALESCE(SUM(CASE WHEN t.type = 'income' THEN t.amount END), 0) AS income,
                   COALESCE(SUM(CASE WHEN t.type = 'expense' THEN t.amount END), 0) AS expense
            FROM transactions t JOIN accounts a ON a.id = t.account_id
            WHERE t.date BETWEEN ? AND ?
            GROUP BY a.currency
            """,
            (date_from.isoformat(), date_to.isoformat()),
        )
        return {row["currency"]: (row["income"], row["expense"]) for row in rows}

    def sum_by_category(self, date_from: date, date_to: date, type_: str,
                        currency: str = "UAH") -> list[sqlite3.Row]:
        return self.db.query(
            """
            SELECT c.id, c.name, c.color, SUM(t.amount) AS total, COUNT(*) AS cnt
            FROM transactions t JOIN categories c ON c.id = t.category_id
            JOIN accounts a ON a.id = t.account_id
            WHERE t.type = ? AND t.date BETWEEN ? AND ? AND a.currency = ?
            GROUP BY c.id ORDER BY total DESC
            """,
            (type_, date_from.isoformat(), date_to.isoformat(), currency),
        )

    def monthly_totals(self, year: int, currency: str = "UAH") -> list[sqlite3.Row]:
        return self.db.query(
            """
            SELECT substr(date, 1, 7) AS month,
                   COALESCE(SUM(CASE WHEN type = 'income'  THEN amount END), 0) AS income,
                   COALESCE(SUM(CASE WHEN type = 'expense' THEN amount END), 0) AS expense
            FROM transactions t JOIN accounts a ON a.id = t.account_id
            WHERE substr(date, 1, 4) = ? AND a.currency = ?
            GROUP BY month ORDER BY month
            """,
            (str(year), currency),
        )


class BudgetRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def upsert(self, budget: Budget) -> int:
        """Створює ліміт або оновлює наявний для тієї самої категорії та місяця."""
        with self.db.transaction() as cur:
            cur.execute(
                """
                INSERT INTO budgets(category_id, month, limit_amount, currency)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(category_id, month, currency)
                DO UPDATE SET limit_amount = excluded.limit_amount
                """,
                (budget.category_id, budget.month, budget.limit_amount, budget.currency),
            )
            row = cur.execute(
                "SELECT id FROM budgets WHERE category_id = ? AND month = ? AND currency = ?",
                (budget.category_id, budget.month, budget.currency),
            ).fetchone()
            return row["id"]

    def update(self, budget_id: int, budget: Budget) -> None:
        try:
            with self.db.transaction() as cur:
                cur.execute(
                    "UPDATE budgets SET category_id = ?, month = ?, limit_amount = ?, "
                    "currency = ? WHERE id = ?",
                    (budget.category_id, budget.month, budget.limit_amount, budget.currency,
                     budget_id),
                )
                if cur.rowcount == 0:
                    raise RepositoryError("Ліміт не знайдено.")
        except sqlite3.IntegrityError as exc:
            raise RepositoryError(
                "Ліміт для цієї категорії, місяця та валюти вже існує.") from exc

    def delete(self, budget_id: int) -> None:
        with self.db.transaction() as cur:
            cur.execute("DELETE FROM budgets WHERE id = ?", (budget_id,))

    def list_for_month(self, month: str) -> list[sqlite3.Row]:
        """Ліміти місяця разом із фактичними витратами за категорією."""
        return self.db.query(
            """
            SELECT b.id, b.category_id, b.limit_amount, b.currency,
                   c.name AS category_name,
                   COALESCE((SELECT SUM(t.amount) FROM transactions t
                             JOIN accounts a ON a.id = t.account_id
                             WHERE t.category_id = b.category_id AND t.type = 'expense'
                               AND substr(t.date, 1, 7) = b.month
                               AND a.currency = b.currency), 0) AS spent
            FROM budgets b JOIN categories c ON c.id = b.category_id
            WHERE b.month = ?
            ORDER BY c.name
            """,
            (month,),
        )

    def copy_month(self, source: str, target: str) -> int:
        """Копіює ліміти з одного місяця в інший (без перезапису наявних)."""
        with self.db.transaction() as cur:
            cur.execute(
                """
                INSERT OR IGNORE INTO budgets(category_id, month, limit_amount, currency)
                SELECT category_id, ?, limit_amount, currency FROM budgets WHERE month = ?
                """,
                (target, source),
            )
            return cur.rowcount


class NotesRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def _to_tab(row: sqlite3.Row) -> UserTab:
        return UserTab(row["type"], row["title"], row["id"], bool(row["is_archived"]))

    @staticmethod
    def _to_note(row: sqlite3.Row) -> Note:
        return Note(
            tab_id=row["tab_id"],
            title=row["title"],
            body=row["body"],
            is_financial_event=bool(row["is_financial_event"]),
            event_date=row["event_date"],
            id=row["id"],
        )

    def list_tabs(self, include_archived: bool = False) -> list[UserTab]:
        sql = "SELECT * FROM user_tabs"
        if not include_archived:
            sql += " WHERE is_archived = 0"
        rows = self.db.query(sql + " ORDER BY id")
        return [self._to_tab(row) for row in rows]

    def list_archived_tabs(self) -> list[UserTab]:
        rows = self.db.query("SELECT * FROM user_tabs WHERE is_archived = 1 ORDER BY id")
        return [self._to_tab(row) for row in rows]

    def create_notes_tab(self) -> UserTab:
        with self.db.transaction() as cur:
            existing = cur.execute(
                "SELECT * FROM user_tabs WHERE type = 'notes'"
            ).fetchone()
            if existing:
                tab = self._to_tab(existing)
                if tab.is_archived:
                    raise RepositoryError("Вкладка «Нотатки» в архіві. Відновіть її з меню.")
                return tab
            cur.execute(
                "INSERT INTO user_tabs(type, title) VALUES ('notes', 'Нотатки')"
            )
            row = cur.execute(
                "SELECT * FROM user_tabs WHERE type = 'notes'"
            ).fetchone()
            return self._to_tab(row)

    def archive_tab(self, tab_id: int) -> None:
        with self.db.transaction() as cur:
            cur.execute("UPDATE user_tabs SET is_archived = 1 WHERE id = ? AND is_archived = 0",
                        (tab_id,))
            if cur.rowcount == 0:
                raise RepositoryError("Вкладку не знайдено або її вже видалено.")

    def restore_tab(self, tab_id: int) -> UserTab:
        with self.db.transaction() as cur:
            cur.execute("UPDATE user_tabs SET is_archived = 0 WHERE id = ? AND is_archived = 1",
                        (tab_id,))
            if cur.rowcount == 0:
                raise RepositoryError("Архівовану вкладку не знайдено.")
            row = cur.execute("SELECT * FROM user_tabs WHERE id = ?", (tab_id,)).fetchone()
            return self._to_tab(row)

    def list(self, tab_id: int) -> list[Note]:
        rows = self.db.query(
            "SELECT * FROM notes WHERE tab_id = ? "
            "ORDER BY is_financial_event DESC, event_date IS NULL, event_date, updated_at DESC",
            (tab_id,),
        )
        return [self._to_note(row) for row in rows]

    def add(self, note: Note) -> int:
        with self.db.transaction() as cur:
            cur.execute(
                "INSERT INTO notes(tab_id, title, body, is_financial_event, event_date) "
                "VALUES (?, ?, ?, ?, ?)",
                (note.tab_id, note.title, note.body, int(note.is_financial_event),
                 note.event_date),
            )
            return cur.lastrowid

    def update(self, note: Note) -> None:
        with self.db.transaction() as cur:
            cur.execute(
                "UPDATE notes SET title = ?, body = ?, is_financial_event = ?, "
                "event_date = ?, updated_at = datetime('now') WHERE id = ? AND tab_id = ?",
                (note.title, note.body, int(note.is_financial_event), note.event_date,
                 note.id, note.tab_id),
            )
            if cur.rowcount == 0:
                raise RepositoryError("Нотатку не знайдено.")

    def delete(self, note_id: int, tab_id: int) -> None:
        with self.db.transaction() as cur:
            cur.execute("DELETE FROM notes WHERE id = ? AND tab_id = ?", (note_id, tab_id))
            if cur.rowcount == 0:
                raise RepositoryError("Нотатку не знайдено.")


class TabStateRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def is_archived(self, tab_key: str) -> bool:
        row = self.db.query_one(
            "SELECT is_archived FROM tab_states WHERE tab_key = ?", (tab_key,))
        return bool(row["is_archived"]) if row else False

    def list_archived(self) -> list[str]:
        rows = self.db.query("SELECT tab_key FROM tab_states WHERE is_archived = 1")
        return [row["tab_key"] for row in rows]

    def archive(self, tab_key: str) -> None:
        with self.db.transaction() as cur:
            cur.execute(
                "INSERT INTO tab_states(tab_key, is_archived) VALUES (?, 1) "
                "ON CONFLICT(tab_key) DO UPDATE SET is_archived = 1",
                (tab_key,),
            )

    def restore(self, tab_key: str) -> None:
        with self.db.transaction() as cur:
            cur.execute(
                "UPDATE tab_states SET is_archived = 0 WHERE tab_key = ? AND is_archived = 1",
                (tab_key,),
            )
            if cur.rowcount == 0:
                raise RepositoryError("Архівовану вкладку не знайдено.")
