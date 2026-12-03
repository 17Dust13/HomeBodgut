import unittest
from datetime import date

from budget.database import Database
from budget.models import EXPENSE, INCOME
from budget.repositories import RepositoryError
from budget.services import (BudgetService, ValidationError, forecast_month_total,
                             month_bounds, shift_month)


class ServiceTestCase(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.svc = BudgetService(self.db)
        cats = {c.name: c for c in self.svc.categories.list()}
        self.food = cats["Продукти"].id
        self.salary = cats["Заробітна плата"].id
        self.cash = next(a.id for a in self.svc.accounts.list() if a.kind == "cash")
        self.card = next(a.id for a in self.svc.accounts.list() if a.kind == "card")

    def tearDown(self):
        self.db.close()


class HelpersTests(unittest.TestCase):
    def test_month_bounds(self):
        self.assertEqual(month_bounds("2024-02"), (date(2024, 2, 1), date(2024, 2, 29)))
        self.assertEqual(month_bounds("2026-12"), (date(2026, 12, 1), date(2026, 12, 31)))

    def test_shift_month(self):
        self.assertEqual(shift_month("2026-01", -1), "2025-12")
        self.assertEqual(shift_month("2026-12", 1), "2027-01")
        self.assertEqual(shift_month("2026-05", -17), "2024-12")

    def test_forecast(self):
        # 10 днів листопада (30 днів) — витрачено 3000 грн → прогноз 9000 грн
        self.assertEqual(forecast_month_total(300000, "2026-11", date(2026, 11, 10)), 900000)
        # минулий місяць — прогноз дорівнює факту
        self.assertEqual(forecast_month_total(500, "2026-10", date(2026, 11, 10)), 500)
        # перший день місяця
        self.assertEqual(forecast_month_total(1000, "2026-11", date(2026, 11, 1)), 30000)


class TransactionTests(ServiceTestCase):
    def test_add_and_list(self):
        tid = self.svc.add_transaction(EXPENSE, "250,40", "01.03.2026", self.food, self.cash,
                                       "Сільпо")
        items = self.svc.find_transactions()
        self.assertEqual(len(items), 1)
        t = items[0]
        self.assertEqual((t.id, t.amount, t.category_name, t.note), (tid, 25040, "Продукти",
                                                                      "Сільпо"))

    def test_category_type_must_match(self):
        with self.assertRaises(ValidationError):
            self.svc.add_transaction(INCOME, "100", "01.03.2026", self.food, self.cash)

    def test_required_fields(self):
        with self.assertRaises(ValidationError):
            self.svc.add_transaction(EXPENSE, "100", "01.03.2026", None, self.cash)
        with self.assertRaises(ValidationError):
            self.svc.add_transaction(EXPENSE, "100", "01.03.2026", self.food, 9999)
        with self.assertRaises(ValidationError):
            self.svc.add_transaction("loan", "100", "01.03.2026", self.food, self.cash)

    def test_invalid_data_is_not_saved(self):
        with self.assertRaises(ValidationError):
            self.svc.add_transaction(EXPENSE, "-5", "01.03.2026", self.food, self.cash)
        self.assertEqual(self.svc.find_transactions(), [])

    def test_update_and_delete(self):
        tid = self.svc.add_transaction(EXPENSE, "100", "01.03.2026", self.food, self.cash)
        self.svc.update_transaction(tid, EXPENSE, "120", "02.03.2026", self.food, self.card, "x")
        t = self.svc.transactions.get(tid)
        self.assertEqual((t.amount, t.date, t.account_id), (12000, date(2026, 3, 2), self.card))
        self.svc.delete_transaction(tid)
        self.assertIsNone(self.svc.transactions.get(tid))

    def test_bulk_update_and_delete(self):
        ids = [
            self.svc.add_transaction(EXPENSE, "100", "01.03.2026", self.food, self.cash),
            self.svc.add_transaction(EXPENSE, "200", "02.03.2026", self.food, self.cash),
        ]
        self.svc.update_transactions(ids, EXPENSE, "350", "03.03.2026", self.food, self.card,
                                     "shared")
        for transaction_id in ids:
            transaction = self.svc.transactions.get(transaction_id)
            self.assertEqual((transaction.amount, transaction.date, transaction.account_id,
                              transaction.note),
                             (35000, date(2026, 3, 3), self.card, "shared"))

        self.svc.delete_transactions(ids)
        self.assertEqual(self.svc.find_transactions(), [])

    def test_bulk_update_rolls_back_if_an_operation_is_missing(self):
        first_id = self.svc.add_transaction(
            EXPENSE, "100", "01.03.2026", self.food, self.cash)

        with self.assertRaises(RepositoryError):
            self.svc.update_transactions(
                [first_id, 99999], EXPENSE, "350", "03.03.2026", self.food, self.card)

        transaction = self.svc.transactions.get(first_id)
        self.assertEqual((transaction.amount, transaction.date, transaction.account_id),
                         (10000, date(2026, 3, 1), self.cash))

    def test_filters(self):
        self.svc.add_transaction(EXPENSE, "100", "01.03.2026", self.food, self.cash, "хліб")
        self.svc.add_transaction(EXPENSE, "200", "15.04.2026", self.food, self.card, "м'ясо")
        self.svc.add_transaction(INCOME, "5000", "05.04.2026", self.salary, self.card)
        self.assertEqual(len(self.svc.find_transactions("01.04.2026", "30.04.2026")), 2)
        self.assertEqual(len(self.svc.find_transactions(type_=INCOME)), 1)
        self.assertEqual(len(self.svc.find_transactions(account_id=self.cash)), 1)
        self.assertEqual(len(self.svc.find_transactions(search="хліб")), 1)
        self.assertEqual(len(self.svc.find_transactions(search="Продукти")), 2)
        with self.assertRaises(ValidationError):
            self.svc.find_transactions("30.04.2026", "01.04.2026")

    def test_sql_injection_in_search_is_harmless(self):
        self.svc.add_transaction(EXPENSE, "100", "01.03.2026", self.food, self.cash)
        self.assertEqual(self.svc.find_transactions(search="' OR 1=1; DROP TABLE x; --"), [])
        self.assertEqual(len(self.svc.find_transactions()), 1)


class BalanceTests(ServiceTestCase):
    def test_set_account_balance_preserves_transactions(self):
        transaction_id = self.svc.add_transaction(
            EXPENSE, "100", "01.03.2026", self.food, self.cash)

        self.svc.set_account_balance(self.cash, "250,50")

        account = self.svc.accounts.get(self.cash)
        self.assertEqual(self.svc.accounts.balances()[self.cash], 25050)
        self.assertEqual(account.initial_balance, 35050)
        self.assertIsNotNone(self.svc.transactions.get(transaction_id))

    def test_set_account_balance_accepts_negative_balance(self):
        self.svc.set_account_balance(self.cash, "-25")

        self.assertEqual(self.svc.accounts.balances()[self.cash], -2500)
        self.svc.update_account(self.cash, "Готівка", "cash", "-25", "UAH")
        self.assertEqual(self.svc.accounts.get(self.cash).initial_balance, -2500)

    def test_balances(self):
        self.svc.update_account(self.cash, "Готівка", "cash", "1000", "UAH")
        self.svc.add_transaction(INCOME, "5000", "01.03.2026", self.salary, self.card)
        self.svc.add_transaction(EXPENSE, "300,50", "02.03.2026", self.food, self.cash)
        self.svc.add_transaction(EXPENSE, "1200", "03.03.2026", self.food, self.card)
        balances = {a.id: b for a, b in self.svc.account_balances()}
        self.assertEqual(balances[self.cash], 100000 - 30050)
        self.assertEqual(balances[self.card], 500000 - 120000)
        self.assertEqual(self.svc.total_balance(), 100000 - 30050 + 500000 - 120000)

    def test_month_summary(self):
        self.svc.add_transaction(INCOME, "10000", "01.03.2026", self.salary, self.card)
        self.svc.add_transaction(EXPENSE, "2500", "31.03.2026", self.food, self.card)
        self.svc.add_transaction(EXPENSE, "999", "01.04.2026", self.food, self.card)
        s = self.svc.month_summary("2026-03")
        self.assertEqual((s.income, s.expense, s.balance, s.savings_rate),
                         (1000000, 250000, 750000, 75.0))

    def test_account_rules(self):
        with self.assertRaises(RepositoryError):
            self.svc.add_account("Готівка")
        self.svc.add_transaction(EXPENSE, "1", "01.03.2026", self.food, self.cash)
        with self.assertRaises(RepositoryError):
            self.svc.delete_account(self.cash)
        self.svc.delete_account(self.card)
        with self.assertRaises(ValidationError):
            self.svc.delete_account(self.cash)  # останній рахунок

    def test_currency_balances_are_grouped_and_used_currency_is_immutable(self):
        usd = self.svc.add_account("Долари", "cash", "100", "USD")
        eur_savings = self.svc.add_account("Євро накопичення", "savings", "50", "EUR")
        self.svc.add_transaction(EXPENSE, "10", "01.03.2026", self.food, usd)

        self.assertEqual(self.svc.total_balances(), {"UAH": 0, "USD": 9000, "EUR": 5000})
        self.assertEqual(self.svc.total_balances("savings"), {"EUR": 5000})
        self.assertEqual(self.svc.total_balance("USD"), 9000)
        self.assertEqual(self.svc.find_transactions()[0].currency, "USD")
        with self.assertRaises(ValidationError):
            self.svc.update_account(usd, "Долари", "cash", "100", "EUR")

    def test_existing_transaction_cannot_be_moved_to_another_currency(self):
        usd = self.svc.add_account("Долари", "cash", "0", "USD")
        transaction_id = self.svc.add_transaction(
            EXPENSE, "10", "01.03.2026", self.food, self.cash)

        with self.assertRaises(ValidationError):
            self.svc.update_transaction(
                transaction_id, EXPENSE, "10", "01.03.2026", self.food, usd)

    def test_month_summary_keeps_each_currency_separate(self):
        usd = self.svc.add_account("Долари", "cash", "0", "USD")
        self.svc.add_transaction(INCOME, "1000", "01.03.2026", self.salary, self.card)
        self.svc.add_transaction(EXPENSE, "25", "02.03.2026", self.food, usd)

        summary = self.svc.month_summary("2026-03")
        self.assertEqual(summary.income_by_currency, {"UAH": 100000})
        self.assertEqual(summary.expense_by_currency, {"USD": 2500})
        self.assertEqual(summary.balance_by_currency, {"UAH": 100000, "USD": -2500})


class CategoryTests(ServiceTestCase):
    def test_add_duplicate(self):
        self.svc.add_category("Кава", EXPENSE, "#6F4E37")
        with self.assertRaises(RepositoryError):
            self.svc.add_category("Кава", EXPENSE)
        # однакова назва допустима для іншого типу
        self.svc.add_category("Кава", INCOME)

    def test_delete_unused_and_archive_used(self):
        unused = self.svc.add_category("Тимчасова", EXPENSE)
        self.assertEqual(self.svc.delete_category(unused), "deleted")
        self.svc.add_transaction(EXPENSE, "10", "01.03.2026", self.food, self.cash)
        self.assertEqual(self.svc.delete_category(self.food), "archived")
        self.assertNotIn(self.food, [c.id for c in self.svc.categories.list()])
        with self.assertRaises(ValidationError):
            self.svc.add_transaction(EXPENSE, "10", "01.03.2026", self.food, self.cash)
        self.svc.restore_category(self.food)
        self.assertIn(self.food, [c.id for c in self.svc.categories.list()])


class BudgetTests(ServiceTestCase):
    def test_budget_status_and_alerts(self):
        transport = self.svc.categories.find_by_name("Транспорт", EXPENSE).id
        self.svc.set_budget(self.food, "2026-03", "1000", "UAH")
        self.svc.set_budget(transport, "2026-03", "500", "UAH")
        self.svc.add_transaction(EXPENSE, "1200", "05.03.2026", self.food, self.cash)
        self.svc.add_transaction(EXPENSE, "420", "06.03.2026", transport, self.cash)
        status = {s.category_name: s for s in self.svc.budget_status("2026-03",
                                                                      date(2026, 4, 1))}
        self.assertEqual(status["Продукти"].state(), "exceeded")
        self.assertEqual(status["Продукти"].remaining, -20000)
        self.assertEqual(status["Транспорт"].percent, 84.0)
        self.assertEqual(status["Транспорт"].state(), "warning")
        alerts = self.svc.budget_alerts("2026-03", date(2026, 4, 1))
        self.assertEqual(len(alerts), 2)

    def test_forecast_based_warning(self):
        self.svc.set_budget(self.food, "2026-03", "3000", "UAH")
        self.svc.add_transaction(EXPENSE, "1000", "05.03.2026", self.food, self.cash)
        # на 10 березня витрачено 33% ліміту, але прогноз 3100 грн > 3000 грн
        s = self.svc.budget_status("2026-03", date(2026, 3, 10))[0]
        self.assertEqual(s.forecast, 310000)
        self.assertEqual(s.state(), "warning")

    def test_upsert_and_copy(self):
        self.svc.set_budget(self.food, "2026-03", "1000", "UAH")
        self.svc.set_budget(self.food, "2026-03", "1500", "UAH")
        self.assertEqual(len(self.svc.budget_status("2026-03")), 1)
        self.assertEqual(self.svc.budget_status("2026-03")[0].limit_amount, 150000)
        self.assertEqual(self.svc.copy_budgets("2026-03", "2026-04"), 1)
        self.assertEqual(self.svc.copy_budgets("2026-03", "2026-04"), 0)

    def test_budget_only_for_expense(self):
        with self.assertRaises(ValidationError):
            self.svc.set_budget(self.salary, "2026-03", "1000", "UAH")

    def test_category_month_budgets_are_independent_by_currency(self):
        usd = self.svc.add_account("Долари", "cash", "0", "USD")
        self.svc.set_budget(self.food, "2026-03", "1000", "UAH")
        self.svc.set_budget(self.food, "2026-03", "100", "USD")
        self.svc.add_transaction(EXPENSE, "200", "05.03.2026", self.food, self.cash)
        self.svc.add_transaction(EXPENSE, "25", "06.03.2026", self.food, usd)

        statuses = {status.currency: status for status in self.svc.budget_status(
            "2026-03", date(2026, 4, 1))}
        self.assertEqual(statuses["UAH"].spent, 20000)
        self.assertEqual(statuses["USD"].spent, 2500)
        self.assertEqual(statuses["USD"].limit_amount, 10000)

    def test_editing_budget_currency_updates_the_existing_budget(self):
        budget_id = self.svc.set_budget(self.food, "2026-03", "1000", "UAH")

        self.svc.update_budget(budget_id, self.food, "2026-03", "50", "USD")

        statuses = self.svc.budget_status("2026-03")
        self.assertEqual(len(statuses), 1)
        self.assertEqual((statuses[0].budget_id, statuses[0].currency,
                          statuses[0].limit_amount), (budget_id, "USD", 5000))


if __name__ == "__main__":
    unittest.main()
