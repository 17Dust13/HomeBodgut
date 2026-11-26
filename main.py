"""Точка входу застосунку HomeBudget.

Запуск:
    python main.py                  — звичайний запуск
    python main.py --db my.db       — робота з іншим файлом бази даних
    python main.py --demo           — заповнити базу демонстраційними даними
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

from budget.config import (
    DATABASE_DIR, DATABASE_MIGRATION_STATE, DB_PATH, LEGACY_DATABASE_DIR, LEGACY_DB_PATH,
)
from budget.database import Database


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="HomeBudget — управління домашнім бюджетом")
    parser.add_argument("--db", default=str(DB_PATH), help="шлях до файлу бази даних")
    parser.add_argument("--demo", action="store_true",
                        help="додати демонстраційні дані (якщо база порожня)")
    return parser.parse_args(argv)


def _migrate_legacy_database(database_path: str) -> None:
    if "HOME_BUDGET_DB" in os.environ or Path(database_path).resolve() != DB_PATH.resolve():
        return

    legacy_paths = []
    if LEGACY_DATABASE_DIR.resolve() != DATABASE_DIR.resolve() and LEGACY_DATABASE_DIR.is_dir():
        legacy_paths.extend(
            path for path in LEGACY_DATABASE_DIR.iterdir()
            if path.is_file() and path.suffix.lower() in {".db", ".sqlite", ".sqlite3"}
        )
    if LEGACY_DB_PATH.is_file() and LEGACY_DB_PATH not in legacy_paths:
        legacy_paths.append(LEGACY_DB_PATH)
    if not legacy_paths:
        return

    state = {}
    if DATABASE_MIGRATION_STATE.is_file():
        try:
            state = json.loads(DATABASE_MIGRATION_STATE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(
                f"Не вдалося прочитати файл стану перенесення баз: "
                f"{DATABASE_MIGRATION_STATE}") from exc
        if not isinstance(state, dict):
            raise ValueError("Файл стану перенесення баз має неправильний формат.")

    DATABASE_DIR.mkdir(parents=True, exist_ok=True)
    for source in sorted(legacy_paths, key=lambda path: path.name.casefold()):
        source = source.resolve()
        source_stat = source.stat()
        source_key = str(source)
        previous = state.get(source_key)
        if (isinstance(previous, dict)
                and previous.get("size") == source_stat.st_size
                and previous.get("mtime_ns") == source_stat.st_mtime_ns
                and isinstance(previous.get("target"), str)
                and Path(previous["target"]).name == previous["target"]
                and (DATABASE_DIR / previous["target"]).is_file()):
            continue

        destination = DATABASE_DIR / source.name
        index = 2
        while destination.exists():
            destination = DATABASE_DIR / f"{source.stem}_{index}{source.suffix}"
            index += 1
        Database.copy_file(source, destination)
        state[source_key] = {
            "target": destination.name,
            "size": source_stat.st_size,
            "mtime_ns": source_stat.st_mtime_ns,
        }
        temporary_state = DATABASE_MIGRATION_STATE.with_suffix(".tmp")
        temporary_state.write_text(
            json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary_state.replace(DATABASE_MIGRATION_STATE)


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        import tkinter  # noqa: F401
    except ImportError:
        print("Помилка: не знайдено модуль tkinter. Встановіть Python з підтримкою Tk "
              "(у Linux: sudo apt install python3-tk).", file=sys.stderr)
        return 1
    try:
        _migrate_legacy_database(args.db)
        DATABASE_DIR.mkdir(parents=True, exist_ok=True)
        db = Database(args.db)
    except (OSError, ValueError, sqlite3.Error) as exc:
        from tkinter import messagebox

        messagebox.showerror("База даних HomeBudget", str(exc))
        return 1
    if args.demo:
        from demo_data import fill_demo_data
        fill_demo_data(db)
    from budget.ui.app import MainWindow
    MainWindow(db).mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
