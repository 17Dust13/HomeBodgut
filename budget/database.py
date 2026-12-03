"""Підключення до бази даних SQLite та створення схеми."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Union

SCHEMA_VERSION = 6
SUPPORTED_SCHEMA_VERSIONS = (1, 2, 3, 4, 5, SCHEMA_VERSION)

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    name             TEXT    NOT NULL UNIQUE,
    kind             TEXT    NOT NULL DEFAULT 'cash'
                     CHECK (kind IN ('cash', 'card', 'savings')),
    initial_balance  INTEGER NOT NULL DEFAULT 0,
    currency         TEXT    NOT NULL DEFAULT 'UAH'
                     CHECK (currency IN ('UAH', 'USD', 'EUR')),
    created_at       TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS categories (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT    NOT NULL,
    type         TEXT    NOT NULL CHECK (type IN ('income', 'expense')),
    color        TEXT    NOT NULL DEFAULT '#4C72B0',
    is_archived  INTEGER NOT NULL DEFAULT 0 CHECK (is_archived IN (0, 1)),
    UNIQUE (name, type)
);

CREATE TABLE IF NOT EXISTS transactions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    type         TEXT    NOT NULL CHECK (type IN ('income', 'expense')),
    amount       INTEGER NOT NULL CHECK (amount > 0),
    date         TEXT    NOT NULL,
    category_id  INTEGER NOT NULL REFERENCES categories(id) ON DELETE RESTRICT,
    account_id   INTEGER NOT NULL REFERENCES accounts(id)   ON DELETE RESTRICT,
    note         TEXT    NOT NULL DEFAULT '',
    created_at   TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_transactions_date     ON transactions(date);
CREATE INDEX IF NOT EXISTS idx_transactions_category ON transactions(category_id);
CREATE INDEX IF NOT EXISTS idx_transactions_account  ON transactions(account_id);

CREATE TABLE IF NOT EXISTS budgets (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    category_id   INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
    month         TEXT    NOT NULL,
    limit_amount  INTEGER NOT NULL CHECK (limit_amount > 0),
    currency      TEXT    NOT NULL DEFAULT 'UAH'
                  CHECK (currency IN ('UAH', 'USD', 'EUR')),
    UNIQUE (category_id, month, currency)
);

CREATE TABLE IF NOT EXISTS user_tabs (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    type         TEXT    NOT NULL UNIQUE CHECK (type IN ('notes')),
    title        TEXT    NOT NULL,
    is_archived  INTEGER NOT NULL DEFAULT 0 CHECK (is_archived IN (0, 1)),
    created_at   TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS notes (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    tab_id              INTEGER NOT NULL REFERENCES user_tabs(id) ON DELETE CASCADE,
    title               TEXT    NOT NULL,
    body                TEXT    NOT NULL DEFAULT '',
    is_financial_event  INTEGER NOT NULL DEFAULT 0 CHECK (is_financial_event IN (0, 1)),
    event_date          TEXT,
    updated_at          TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_notes_tab_updated ON notes(tab_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS tab_states (
    tab_key      TEXT PRIMARY KEY,
    is_archived  INTEGER NOT NULL DEFAULT 0 CHECK (is_archived IN (0, 1))
);

CREATE TABLE IF NOT EXISTS app_metadata (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);
"""

DEFAULT_CATEGORIES = [
    ("Продукти", "expense", "#E45756"),
    ("Комунальні послуги", "expense", "#4C78A8"),
    ("Транспорт", "expense", "#F58518"),
    ("Здоров'я", "expense", "#54A24B"),
    ("Освіта", "expense", "#B279A2"),
    ("Одяг і взуття", "expense", "#FF9DA6"),
    ("Розваги", "expense", "#EECA3B"),
    ("Зв'язок та інтернет", "expense", "#72B7B2"),
    ("Інші витрати", "expense", "#9D755D"),
    ("Заробітна плата", "income", "#2E7D32"),
    ("Стипендія", "income", "#1565C0"),
    ("Підробіток", "income", "#6A1B9A"),
    ("Подарунки", "income", "#C62828"),
    ("Інші доходи", "income", "#757575"),
]

DEFAULT_ACCOUNTS = [("Готівка", "cash", 0), ("Банківська картка", "card", 0)]


class Database:
    """Обгортка над з'єднанням SQLite.

    Для тестів можна передати шлях ':memory:'.
    """

    def __init__(self, path: Union[str, Path] = ":memory:", seed: bool = True) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self._init_schema(seed)

    def _init_schema(self, seed: bool) -> None:
        with self.transaction() as cur:
            cur.executescript(SCHEMA)
            tab_columns = {row["name"] for row in cur.execute("PRAGMA table_info(user_tabs)")}
            if "is_archived" not in tab_columns:
                cur.execute(
                    "ALTER TABLE user_tabs ADD COLUMN is_archived INTEGER NOT NULL DEFAULT 0 "
                    "CHECK (is_archived IN (0, 1))"
                )
            account_columns = {row["name"] for row in cur.execute("PRAGMA table_info(accounts)")}
            if "currency" not in account_columns:
                cur.execute(
                    "ALTER TABLE accounts ADD COLUMN currency TEXT NOT NULL DEFAULT 'UAH' "
                    "CHECK (currency IN ('UAH', 'USD', 'EUR'))"
                )
            budget_columns = {row["name"] for row in cur.execute("PRAGMA table_info(budgets)")}
            if "currency" not in budget_columns:
                cur.execute(
                    """
                    CREATE TABLE budgets_v6 (
                        id            INTEGER PRIMARY KEY AUTOINCREMENT,
                        category_id   INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
                        month         TEXT    NOT NULL,
                        limit_amount  INTEGER NOT NULL CHECK (limit_amount > 0),
                        currency      TEXT    NOT NULL DEFAULT 'UAH'
                                      CHECK (currency IN ('UAH', 'USD', 'EUR')),
                        UNIQUE (category_id, month, currency)
                    )
                    """
                )
                cur.execute(
                    "INSERT INTO budgets_v6(id, category_id, month, limit_amount, currency) "
                    "SELECT id, category_id, month, limit_amount, 'UAH' FROM budgets"
                )
                cur.execute("DROP TABLE budgets")
                cur.execute("ALTER TABLE budgets_v6 RENAME TO budgets")
            version = cur.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                if seed:
                    cur.executemany(
                        "INSERT OR IGNORE INTO categories(name, type, color) VALUES (?, ?, ?)",
                        DEFAULT_CATEGORIES,
                    )
                    cur.executemany(
                        "INSERT OR IGNORE INTO accounts(name, kind, initial_balance) "
                        "VALUES (?, ?, ?)",
                        DEFAULT_ACCOUNTS,
                    )
            if version < SCHEMA_VERSION:
                cur.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    @staticmethod
    def normalize_display_name(name: str) -> str:
        normalized = name.strip()
        if not normalized:
            raise ValueError("Введіть назву бази даних.")
        if len(normalized) > 80:
            raise ValueError("Назва бази даних має містити не більше 80 символів.")
        return normalized

    @property
    def display_name(self) -> str | None:
        row = self.query_one("SELECT value FROM app_metadata WHERE key = 'display_name'")
        return row["value"] if row else None

    def set_display_name(self, name: str) -> None:
        normalized = self.normalize_display_name(name)
        with self.transaction() as cur:
            cur.execute(
                "INSERT INTO app_metadata(key, value) VALUES ('display_name', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (normalized,),
            )

    @classmethod
    def read_display_name(cls, path: Union[str, Path]) -> str | None:
        source = Path(path).resolve()
        connection = sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)
        try:
            metadata_table = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'app_metadata'"
            ).fetchone()
            if not metadata_table:
                return None
            row = connection.execute(
                "SELECT value FROM app_metadata WHERE key = 'display_name'"
            ).fetchone()
            return row[0] if row and row[0].strip() else None
        finally:
            connection.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Cursor]:
        """Контекстний менеджер транзакції: commit у разі успіху, rollback — у разі помилки."""
        cur = self.conn.cursor()
        try:
            yield cur
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        finally:
            cur.close()

    def query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, params).fetchall()

    def query_one(self, sql: str, params: tuple = ()):
        return self.conn.execute(sql, params).fetchone()

    @staticmethod
    def _validate_connection(connection: sqlite3.Connection) -> None:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()
        if not integrity or integrity[0] != "ok":
            raise ValueError("Файл бази даних пошкоджений.")
        required = {"accounts", "categories", "transactions", "budgets"}
        existing = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        if not required.issubset(existing):
            raise ValueError("Файл не є базою даних HomeBudget.")
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version not in SUPPORTED_SCHEMA_VERSIONS:
            raise ValueError("Непідтримувана версія бази даних.")
        if connection.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("База даних має порушені зовнішні ключі.")

    @classmethod
    def validate_file(cls, path: Union[str, Path]) -> None:
        source = Path(path).resolve()
        if not source.is_file():
            raise ValueError("Файл бази даних не знайдено.")
        connection = None
        try:
            connection = sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)
            cls._validate_connection(connection)
        except sqlite3.DatabaseError as exc:
            raise ValueError("Вибраний файл не є коректною базою SQLite.") from exc
        finally:
            if connection is not None:
                connection.close()

    @classmethod
    def copy_file(cls, source: Union[str, Path], target: Union[str, Path]) -> None:
        source = Path(source).resolve()
        target = Path(target).resolve()
        if source == target:
            raise ValueError("Вихідний і цільовий файли бази мають відрізнятися.")
        if target.exists():
            raise ValueError("Цільовий файл бази даних уже існує.")
        cls.validate_file(source)
        target.parent.mkdir(parents=True, exist_ok=True)
        source_connection = None
        target_connection = None
        created = False
        copied = False
        try:
            with target.open("xb"):
                created = True
            source_connection = sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)
            target_connection = sqlite3.connect(str(target))
            source_connection.backup(target_connection)
            copied = True
        finally:
            if source_connection is not None:
                source_connection.close()
            if target_connection is not None:
                target_connection.close()
            if created and not copied:
                target.unlink()

    def backup_to(self, target: Union[str, Path]) -> None:
        """Створює резервну копію бази даних."""
        dst = sqlite3.connect(str(target))
        try:
            self.conn.backup(dst)
        finally:
            dst.close()

    def restore_from(self, source: Union[str, Path]) -> None:
        """Перевіряє SQLite-копію до запису та відновлює через SQLite backup API.

        Некоректний файл ніколи не перезаписує робочу базу.
        """
        source = Path(source).resolve()
        if not source.is_file():
            raise ValueError("Файл резервної копії не знайдено.")
        if self.path != ":memory:" and source == Path(self.path).resolve():
            raise ValueError("Оберіть інший файл, а не робочу базу даних.")
        # mode=ro не дозволяє створити порожню БД замість невалідного файлу.
        backup = None
        try:
            backup = sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)
            try:
                self._validate_connection(backup)
                # API backup виконує безпечне копіювання сторінок SQLite, не shutil.copyfile.
                backup.backup(self.conn)
            finally:
                backup.close()
            self.conn.execute("PRAGMA foreign_keys = ON")
            self._init_schema(seed=False)
        except sqlite3.DatabaseError as exc:
            raise ValueError("Вибраний файл не є коректною базою даних SQLite.") from exc

    def close(self) -> None:
        self.conn.close()
