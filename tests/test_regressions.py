"""Regression tests for reported restore and CSV import defects."""
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from budget.database import Database
from budget.reports import ReportService, CSV_HEADER
from budget.services import BudgetService
from budget.models import EXPENSE


class RegressionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'working.db'
        self.db = Database(self.path)
        self.svc = BudgetService(self.db)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_restore_rejects_non_sqlite_without_data_loss(self):
        category = self.svc.categories.find_by_name('Продукти', EXPENSE)
        account = self.svc.accounts.list()[0]
        self.svc.add_transaction(EXPENSE, '12', '01.03.2026', category.id, account.id)
        before = len(self.svc.find_transactions())
        bad = Path(self.tmp.name) / 'fake.db'
        bad.write_text('not an sqlite database')
        with self.assertRaises(ValueError):
            self.db.restore_from(bad)
        self.assertEqual(len(self.svc.find_transactions()), before)
        check_db = sqlite3.connect(self.path)
        try:
            self.assertEqual(check_db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        finally:
            check_db.close()

    def test_restore_valid_backup(self):
        backup = Path(self.tmp.name) / 'backup.db'
        self.db.backup_to(backup)
        cat = self.svc.categories.find_by_name('Продукти', EXPENSE)
        self.svc.add_transaction(EXPENSE, '25', '01.03.2026', cat.id, self.svc.accounts.list()[0].id)
        self.assertEqual(len(self.svc.find_transactions()), 1)
        self.db.restore_from(backup)
        self.assertEqual(len(self.svc.find_transactions()), 0)

    def test_rejected_csv_row_does_not_create_category(self):
        csv_path = Path(self.tmp.name) / 'bad.csv'
        csv_path.write_text(';'.join(CSV_HEADER) + '\n'
                            '01.03.2026;Витрата;НоваКатегорія;Готівка;-2;\n', encoding='utf-8')
        result = ReportService(self.svc).import_csv(csv_path)
        self.assertEqual(result.imported, 0)
        self.assertEqual(len(result.errors), 1)
        self.assertIsNone(self.svc.categories.find_by_name('НоваКатегорія', EXPENSE))

    def test_valid_new_category_and_invalid_row(self):
        csv_path = Path(self.tmp.name) / 'mixed.csv'
        csv_path.write_text(';'.join(CSV_HEADER) + '\n'
                            '01.03.2026;Витрата;Кава;Готівка;25;\n'
                            '01.03.2026;Витрата;Помилка;Готівка;-5;\n', encoding='utf-8')
        result = ReportService(self.svc).import_csv(csv_path)
        self.assertEqual((result.imported, len(result.errors)), (1, 1))
        self.assertIsNotNone(self.svc.categories.find_by_name('Кава', EXPENSE))
        self.assertIsNone(self.svc.categories.find_by_name('Помилка', EXPENSE))
