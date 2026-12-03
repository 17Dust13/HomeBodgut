"""Налаштування застосунку."""

import os
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
LEGACY_DATA_DIR = Path(
    os.environ.get("HOME_BUDGET_DATA", Path.home() / ".home_budget"))


def _resolve_data_dir() -> Path:
    if "HOME_BUDGET_DATA" in os.environ:
        return Path(os.environ["HOME_BUDGET_DATA"])
    if getattr(sys, "frozen", False):
        appdata = os.environ.get("APPDATA")
        roaming_dir = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
        return roaming_dir / "HomeBudget"
    return PROJECT_DIR


#: Каталог користувацьких файлів застосунку.
DATA_DIR = _resolve_data_dir()
DATABASE_DIR = DATA_DIR / "databases"
LEGACY_DATABASE_DIR = LEGACY_DATA_DIR / "databases"
DATABASE_MIGRATION_STATE = DATABASE_DIR / ".legacy-migration.json"
THEME_PATH = DATA_DIR / "homebudget_theme.json"
CALCULATOR_SETTINGS_PATH = DATA_DIR / "calculator_settings.json"

#: Попереднє розташування бази до переходу на каталог databases.
LEGACY_DB_PATH = LEGACY_DATA_DIR / "budget.db"

#: Повний шлях до файлу бази даних SQLite за замовчуванням.
DB_PATH = Path(os.environ.get("HOME_BUDGET_DB", DATABASE_DIR / "budget.db"))

#: Символ національної валюти.
CURRENCY = "₴"
CURRENCY_CODES = ("UAH", "USD", "EUR")
CURRENCY_SYMBOLS = {"UAH": CURRENCY, "USD": "$", "EUR": "€"}

#: Поріг (у відсотках), після якого бюджет категорії вважається «під загрозою».
BUDGET_WARNING_PERCENT = 80

#: Максимальна сума однієї операції в копійках (10 млн грн).
MAX_AMOUNT = 10_000_000 * 100

#: Формат дати для відображення користувачу.
DATE_DISPLAY_FORMAT = "%d.%m.%Y"

#: Мінімальний рік, який приймає застосунок.
MIN_YEAR = 2000

#: Типи рахунків.
ACCOUNT_KINDS = {
    "cash": "Готівка",
    "card": "Банківська картка",
    "savings": "Заощадження",
}
