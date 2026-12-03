import os
import tempfile
import unittest
from datetime import date

from budget.database import Database
from budget.models import EXPENSE, INCOME
from budget.reports import CSV_HEADER, ReportService
from budget.services import BudgetService, ValidationError


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")
        self.svc = BudgetService(self.db)
        self.rep = ReportService(self.svc)
        self.cats = {c.name: c.id for c in self.svc.categories.list()}
        self.card = next(a.id for a in self.svc.accounts.list() if a.kind == "card")
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def _add(self, type_, amount, d, cat):
        self.svc.add_transaction(type_, amount, d, self.cats[cat], self.card)

    def test_category_breakdown(self):
        self._add(EXPENSE, "300", "01.03.2026", "Продукти")
        self._add(EXPENSE, "100", "02.03.2026", "Транспорт")
        shares = self.rep.category_breakdown(date(2026, 3, 1), date(2026, 3, 31))
        self.assertEqual([(s.name, s.percent) for s in shares],
                         [("Продукти", 75.0), ("Транспорт", 25.0)])
        self.assertEqual(self.rep.category_breakdown(date(2026, 4, 1), date(2026, 4, 30)), [])

    def test_monthly_dynamics(self):
        self._add(INCOME, "1000", "10.01.2026", "Стипендія")
        self._add(EXPENSE, "400", "10.03.2026", "Продукти")
        data = self.rep.monthly_dynamics(2026)
        self.assertEqual(len(data), 12)
        self.assertEqual(data[0], ("2026-01", 100000, 0))
        self.assertEqual(data[2], ("2026-03", 0, 40000))
        self.assertEqual(self.rep.average_monthly_expense(2026), 40000)

    def test_reports_never_combine_different_currencies(self):
        usd = self.svc.add_account("Долари", "cash", "0", "USD")
        self.svc.add_transaction(EXPENSE, "50", "10.03.2026", self.cats["Продукти"], usd)

        uah = self.rep.monthly_dynamics(2026, "UAH")
        dollars = self.rep.monthly_dynamics(2026, "USD")
        self.assertEqual(uah[2], ("2026-03", 0, 0))
        self.assertEqual(dollars[2], ("2026-03", 0, 5000))
        shares = self.rep.category_breakdown(
            date(2026, 3, 1), date(2026, 3, 31), currency="USD")
        self.assertEqual([(share.name, share.total) for share in shares], [("Продукти", 5000)])

    def test_export_import_roundtrip(self):
        self._add(EXPENSE, "123,45", "01.03.2026", "Продукти")
        self._add(INCOME, "5000", "02.03.2026", "Заробітна плата")
        path = os.path.join(self.tmp.name, "ops.csv")
        self.assertEqual(self.rep.export_csv(path, self.svc.find_transactions()), 2)

        other_db = Database(":memory:")
        other = ReportService(BudgetService(other_db))
        result = other.import_csv(path)
        self.assertEqual((result.imported, result.errors), (2, []))
        amounts = sorted(t.amount for t in other.service.find_transactions())
        self.assertEqual(amounts, [12345, 500000])
        other_db.close()

    def test_currency_csv_roundtrip_and_currency_mismatch(self):
        usd = self.svc.add_account("Долари", "cash", "0", "USD")
        self.svc.add_transaction(EXPENSE, "12,50", "01.03.2026",
                                 self.cats["Продукти"], usd)
        path = os.path.join(self.tmp.name, "usd.csv")
        self.rep.export_csv(path, self.svc.find_transactions())

        other_db = Database(":memory:")
        other_service = BudgetService(other_db)
        other_service.add_account("Долари", "cash", "0", "USD")
        other = ReportService(other_service)
        result = other.import_csv(path)
        self.assertEqual((result.imported, result.errors), (1, []))
        self.assertEqual(other.service.find_transactions()[0].currency, "USD")
        other_db.close()

        mismatch_db = Database(":memory:")
        mismatch_service = BudgetService(mismatch_db)
        mismatch_service.add_account("Долари")
        mismatch = ReportService(mismatch_service).import_csv(path)
        self.assertEqual(mismatch.imported, 0)
        self.assertIn("не збігається", mismatch.errors[0])
        mismatch_db.close()

    def test_import_reports_bad_rows_and_creates_categories(self):
        path = os.path.join(self.tmp.name, "bad.csv")
        with open(path, "w", encoding="utf-8") as f:
            f.write(";".join(CSV_HEADER) + "\n")
            f.write("01.03.2026;Витрата;Кава;Банківська картка;55,00;\n")
            f.write("32.03.2026;Витрата;Продукти;Банківська картка;10;\n")
            f.write("01.03.2026;Позика;Продукти;Банківська картка;10;\n")
            f.write("01.03.2026;Витрата;Продукти;Сейф;10;\n")
            f.write("01.03.2026;Витрата;Продукти;Банківська картка;-10;\n")
        result = self.rep.import_csv(path)
        self.assertEqual(result.imported, 1)
        self.assertEqual(len(result.errors), 4)
        self.assertTrue(result.errors[0].startswith("Рядок 3"))
        self.assertIsNotNone(self.svc.categories.find_by_name("Кава", EXPENSE))

    def test_import_wrong_header(self):
        path = os.path.join(self.tmp.name, "wrong.csv")
        with open(path, "w", encoding="utf-8") as f:
            f.write("a;b;c\n1;2;3\n")
        with self.assertRaises(ValidationError):
            self.rep.import_csv(path)


if __name__ == "__main__":
    unittest.main()
