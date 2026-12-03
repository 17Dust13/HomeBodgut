"""Генерування демонстраційних даних за останні місяці (для показу та тестування)."""

from __future__ import annotations

import random
from datetime import date, timedelta

from budget.database import Database
from budget.models import EXPENSE, INCOME, Transaction
from budget.services import BudgetService, shift_month

# (категорія, мін. сума, макс. сума, середня кількість операцій на місяць)
EXPENSE_PLAN = [
    ("Продукти", 150, 1400, 14),
    ("Транспорт", 30, 400, 8),
    ("Розваги", 200, 1200, 3),
    ("Здоров'я", 150, 900, 2),
    ("Одяг і взуття", 600, 3000, 1),
    ("Інші витрати", 50, 500, 3),
]
NOTES = {
    "Продукти": ["Супермаркет", "Ринок", "Хліб і молоко", "Закупівля на тиждень", ""],
    "Транспорт": ["Метро", "Таксі", "Маршрутка", "Пальне", ""],
    "Розваги": ["Кінотеатр", "Кафе", "Концерт", "Книги"],
    "Здоров'я": ["Аптека", "Стоматолог", "Аналізи"],
    "Одяг і взуття": ["Куртка", "Кросівки", "Одяг дитині"],
    "Інші витрати": ["Побутова хімія", "Подарунок другу", "Ремонт телефону", ""],
}
FIXED = [("Комунальні послуги", 3200, 15), ("Зв'язок та інтернет", 450, 5),
         ("Освіта", 1800, 3)]


def fill_demo_data(db: Database, months: int = 10, seed: int = 2026,
                   today: date | None = None) -> int:
    """Заповнює порожню базу правдоподібними даними. Повертає кількість операцій."""
    svc = BudgetService(db)
    if svc.transactions.list():
        return 0
    rnd = random.Random(seed)
    today = today or date.today()
    cat = {c.name: c.id for c in svc.categories.list()}
    accounts = svc.accounts.list()
    card = next(a.id for a in accounts if a.kind == "card")
    cash = next(a.id for a in accounts if a.kind == "cash")
    svc.add_account("Скарбничка", "savings", "5000")
    items: list[Transaction] = []
    month = shift_month(today.strftime("%Y-%m"), -(months - 1))
    for _ in range(months):
        y, m = map(int, month.split("-"))
        first = date(y, m, 1)
        last_day = (date(y + m // 12, m % 12 + 1, 1) - timedelta(days=1)).day

        def day(d: int) -> date | None:
            value = first + timedelta(days=min(d, last_day) - 1)
            return value if value <= today else None

        for d, amount, name, acc in [(5, 24000, "Заробітна плата", card),
                                     (20, 9000, "Заробітна плата", cash),
                                     (10, 2000, "Стипендія", card)]:
            if day(d):
                items.append(Transaction(INCOME, amount * 100, day(d), cat[name], acc,
                                         "Надходження"))
        if rnd.random() < 0.5 and day(25):
            items.append(Transaction(INCOME, rnd.randint(15, 40) * 100 * 100, day(25),
                                     cat["Підробіток"], card, "Фриланс-замовлення"))
        for name, amount, d in FIXED:
            if day(d):
                items.append(Transaction(EXPENSE, amount * 100 + rnd.randint(-300, 300) * 100,
                                         day(d), cat[name], card, "Щомісячний платіж"))
        for name, lo, hi, freq in EXPENSE_PLAN:
            for _ in range(max(0, freq + rnd.randint(-1, 2))):
                d = day(rnd.randint(1, last_day))
                if d:
                    items.append(Transaction(EXPENSE, rnd.randint(lo, hi) * 100, d, cat[name],
                                             rnd.choice([card, card, cash]),
                                             rnd.choice(NOTES[name])))
        svc.set_budget(cat["Продукти"], month, "9000", "UAH")
        svc.set_budget(cat["Транспорт"], month, "2000", "UAH")
        svc.set_budget(cat["Розваги"], month, "1500", "UAH")
        svc.set_budget(cat["Одяг і взуття"], month, "2500", "UAH")
        svc.set_budget(cat["Комунальні послуги"], month, "3500", "UAH")
        month = shift_month(month, 1)
    return svc.transactions.add_many(items)


if __name__ == "__main__":
    import sys
    from budget.config import DB_PATH

    path = sys.argv[1] if len(sys.argv) > 1 else DB_PATH
    print("Додано операцій:", fill_demo_data(Database(path)))
