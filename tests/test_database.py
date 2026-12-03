import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from budget.database import DEFAULT_ACCOUNTS, DEFAULT_CATEGORIES, Database
from budget.models import Note
from budget.repositories import NotesRepository, RepositoryError, TabStateRepository
import main as app_main


class DatabaseTests(unittest.TestCase):
    def test_schema_and_seed(self):
        db = Database(":memory:")
        tables = {r["name"] for r in db.query("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue({"accounts", "categories", "transactions", "budgets"} <= tables)
        self.assertEqual(db.query_one("SELECT COUNT(*) c FROM categories")["c"],
                         len(DEFAULT_CATEGORIES))
        self.assertEqual(db.query_one("SELECT COUNT(*) c FROM accounts")["c"], len(DEFAULT_ACCOUNTS))
        db.close()

    def test_constraints(self):
        db = Database(":memory:")
        with self.assertRaises(sqlite3.IntegrityError):
            with db.transaction() as cur:
                cur.execute("INSERT INTO transactions(type, amount, date, category_id, account_id)"
                            " VALUES ('expense', -1, '2026-01-01', 1, 1)")
        with self.assertRaises(sqlite3.IntegrityError):  # зовнішній ключ
            with db.transaction() as cur:
                cur.execute("INSERT INTO transactions(type, amount, date, category_id, account_id)"
                            " VALUES ('expense', 10, '2026-01-01', 999, 1)")
        db.close()

    def test_rollback_on_error(self):
        db = Database(":memory:")
        try:
            with db.transaction() as cur:
                cur.execute("INSERT INTO accounts(name) VALUES ('A')")
                raise RuntimeError("збій")
        except RuntimeError:
            pass
        self.assertIsNone(db.query_one("SELECT * FROM accounts WHERE name = 'A'"))
        db.close()

    def test_file_persistence_and_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "sub", "b.db")
            db = Database(path)
            with db.transaction() as cur:
                cur.execute("INSERT INTO accounts(name) VALUES ('Сейф')")
            backup = os.path.join(tmp, "copy.db")
            db.backup_to(backup)
            db.close()
            reopened = Database(path)  # повторне відкриття не дублює початкові дані
            self.assertEqual(reopened.query_one("SELECT COUNT(*) c FROM categories")["c"],
                             len(DEFAULT_CATEGORIES))
            reopened.close()
            copy = Database(backup)
            self.assertIsNotNone(copy.query_one("SELECT * FROM accounts WHERE name='Сейф'"))
            copy.close()

    def test_new_database_keeps_existing_database_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            old_path = os.path.join(tmp, "existing.db")
            new_path = os.path.join(tmp, "clean.db")
            old_db = Database(old_path)
            with old_db.transaction() as cur:
                cur.execute("INSERT INTO accounts(name) VALUES ('Збережений рахунок')")

            new_db = Database(new_path)
            self.assertIsNone(new_db.query_one(
                "SELECT id FROM accounts WHERE name = 'Збережений рахунок'"))
            self.assertEqual(new_db.query_one("SELECT COUNT(*) c FROM transactions")["c"], 0)
            old_db.close()

            reopened = Database(old_path)
            self.assertIsNotNone(reopened.query_one(
                "SELECT id FROM accounts WHERE name = 'Збережений рахунок'"))
            reopened.close()
            new_db.close()

    def test_copy_database_preserves_source_and_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            source_path = os.path.join(tmp, "old.db")
            target_path = os.path.join(tmp, "databases", "old.db")
            source = Database(source_path)
            with source.transaction() as cur:
                cur.execute("INSERT INTO accounts(name) VALUES ('Архів')")
            source.set_display_name("Архів 2026")
            source.close()

            Database.copy_file(source_path, target_path)
            self.assertTrue(os.path.isfile(source_path))
            Database.validate_file(target_path)
            copied = Database(target_path)
            self.assertIsNotNone(copied.query_one(
                "SELECT id FROM accounts WHERE name = 'Архів'"))
            self.assertEqual(copied.display_name, "Архів 2026")
            copied.close()

    def test_database_display_name_persists_and_can_be_read_without_opening(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "family.db")
            db = Database(path)
            self.assertIsNone(db.display_name)
            db.set_display_name("  Сімейний бюджет  ")
            self.assertEqual(db.display_name, "Сімейний бюджет")
            db.close()

            self.assertEqual(Database.read_display_name(path), "Сімейний бюджет")
            reopened = Database(path)
            self.assertEqual(reopened.display_name, "Сімейний бюджет")
            with self.assertRaises(ValueError):
                reopened.set_display_name("   ")
            with self.assertRaises(ValueError):
                reopened.set_display_name("x" * 81)
            reopened.close()

    def test_legacy_database_without_display_name_metadata_is_upgraded(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "legacy.db")
            db = Database(path)
            with db.transaction() as cur:
                cur.execute("DROP TABLE app_metadata")
                cur.execute("PRAGMA user_version = 4")
            db.close()

            self.assertIsNone(Database.read_display_name(path))
            Database.validate_file(path)
            upgraded = Database(path)
            self.assertIsNone(upgraded.display_name)
            self.assertEqual(upgraded.query_one("PRAGMA user_version")[0], 6)
            upgraded.close()

    def test_startup_migrates_default_database_without_deleting_old_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            old_path = os.path.join(tmp, "budget.db")
            new_path = os.path.join(tmp, "databases", "budget.db")
            old_db = Database(old_path)
            with old_db.transaction() as cur:
                cur.execute("INSERT INTO accounts(name) VALUES ('Старий рахунок')")
            old_db.close()
            with patch.object(app_main, "DB_PATH", Path(new_path)), \
                    patch.object(app_main, "DATABASE_DIR", Path(new_path).parent), \
                    patch.object(app_main, "DATABASE_MIGRATION_STATE",
                                 Path(new_path).parent / ".migration.json"), \
                    patch.object(app_main, "LEGACY_DATABASE_DIR",
                                 Path(old_path).parent / "databases"), \
                    patch.object(app_main, "LEGACY_DB_PATH", Path(old_path)):
                with patch.dict(os.environ):
                    os.environ.pop("HOME_BUDGET_DB", None)
                    app_main._migrate_legacy_database(new_path)

            self.assertTrue(os.path.isfile(old_path))
            migrated = Database(new_path)
            self.assertIsNotNone(migrated.query_one(
                "SELECT id FROM accounts WHERE name = 'Старий рахунок'"))
            migrated.close()

    def test_startup_copies_legacy_database_library_once_and_keeps_conflicts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            legacy_data = root / "legacy"
            legacy_dir = legacy_data / "databases"
            project_dir = root / "project"
            database_dir = project_dir / "databases"
            legacy_dir.mkdir(parents=True)
            database_dir.mkdir(parents=True)
            legacy_default = Database(legacy_data / "budget.db")
            legacy_default.close()
            legacy_archive = Database(legacy_dir / "archive.db")
            legacy_archive.set_display_name("Архів")
            legacy_archive.close()
            existing = Database(database_dir / "archive.db")
            with existing.transaction() as cur:
                cur.execute("INSERT INTO accounts(name) VALUES ('Не перезаписувати')")
            existing.close()

            target_default = database_dir / "budget.db"
            migration_state = database_dir / ".legacy-migration.json"
            with patch.object(app_main, "DB_PATH", target_default), \
                    patch.object(app_main, "DATABASE_DIR", database_dir), \
                    patch.object(app_main, "DATABASE_MIGRATION_STATE", migration_state), \
                    patch.object(app_main, "LEGACY_DATABASE_DIR", legacy_dir), \
                    patch.object(app_main, "LEGACY_DB_PATH", legacy_data / "budget.db"):
                with patch.dict(os.environ):
                    os.environ.pop("HOME_BUDGET_DB", None)
                    app_main._migrate_legacy_database(str(target_default))
                    app_main._migrate_legacy_database(str(target_default))

            self.assertTrue((legacy_data / "budget.db").is_file())
            self.assertTrue((legacy_dir / "archive.db").is_file())
            self.assertTrue((database_dir / "budget.db").is_file())
            self.assertTrue((database_dir / "archive_2.db").is_file())
            self.assertFalse((database_dir / "archive_3.db").exists())
            copied = Database(database_dir / "archive_2.db")
            self.assertEqual(copied.display_name, "Архів")
            copied.close()
            existing_copy = Database(database_dir / "archive.db")
            self.assertIsNotNone(existing_copy.query_one(
                "SELECT id FROM accounts WHERE name = 'Не перезаписувати'"))
            existing_copy.close()

    def test_notes_tab_and_financial_events(self):
        db = Database(":memory:")
        repository = NotesRepository(db)
        tab = repository.create_notes_tab()
        self.assertEqual((tab.title, tab.type), ("Нотатки", "notes"))
        self.assertEqual(repository.create_notes_tab().id, tab.id)

        note = Note(tab.id, "Оплата оренди", "До 10 числа", True, "2026-12-10")
        note.id = repository.add(note)
        saved = repository.list(tab.id)[0]
        self.assertEqual(
            (saved.title, saved.body, saved.is_financial_event, saved.event_date),
            ("Оплата оренди", "До 10 числа", True, "2026-12-10"),
        )

        saved.body = "Оплачено"
        saved.is_financial_event = False
        saved.event_date = None
        repository.update(saved)
        updated = repository.list(tab.id)[0]
        self.assertEqual((updated.body, updated.is_financial_event, updated.event_date),
                         ("Оплачено", False, None))
        repository.delete(saved.id, tab.id)
        self.assertEqual(repository.list(tab.id), [])
        db.close()

    def test_archived_notes_tab_can_be_restored_with_data(self):
        db = Database(":memory:")
        repository = NotesRepository(db)
        tab = repository.create_notes_tab()
        note_id = repository.add(Note(tab.id, "Річний платіж", "У грудні", True))

        repository.archive_tab(tab.id)
        self.assertEqual(repository.list_tabs(), [])
        self.assertEqual([item.id for item in repository.list_archived_tabs()], [tab.id])
        self.assertEqual(repository.list(tab.id)[0].id, note_id)
        with self.assertRaises(RepositoryError):
            repository.create_notes_tab()

        restored = repository.restore_tab(tab.id)
        self.assertFalse(restored.is_archived)
        self.assertEqual(repository.list_tabs()[0].id, tab.id)
        self.assertEqual(repository.list(tab.id)[0].title, "Річний платіж")
        db.close()

    def test_restore_upgrades_backup_without_notes_tables(self):
        with tempfile.TemporaryDirectory() as tmp:
            legacy = Database(os.path.join(tmp, "legacy.db"))
            with legacy.transaction() as cur:
                cur.execute("DROP TABLE notes")
                cur.execute("DROP TABLE user_tabs")
                cur.execute("PRAGMA user_version = 1")
            backup = os.path.join(tmp, "legacy-backup.db")
            legacy.backup_to(backup)
            legacy.close()

            current = Database(":memory:")
            current.restore_from(backup)
            tables = {row["name"] for row in current.query(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertTrue({"notes", "user_tabs"} <= tables)
            self.assertEqual(current.query_one("PRAGMA user_version")[0], 6)
            current.close()

    def test_v5_database_preserves_balances_and_migrates_currency_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "v5.db")
            connection = sqlite3.connect(path)
            connection.executescript("""
                CREATE TABLE accounts (
                    id INTEGER PRIMARY KEY, name TEXT UNIQUE, kind TEXT,
                    initial_balance INTEGER, created_at TEXT DEFAULT (datetime('now'))
                );
                CREATE TABLE categories (
                    id INTEGER PRIMARY KEY, name TEXT, type TEXT, color TEXT,
                    is_archived INTEGER DEFAULT 0, UNIQUE(name, type)
                );
                CREATE TABLE transactions (
                    id INTEGER PRIMARY KEY, type TEXT, amount INTEGER, date TEXT,
                    category_id INTEGER, account_id INTEGER, note TEXT DEFAULT '',
                    created_at TEXT DEFAULT (datetime('now'))
                );
                CREATE TABLE budgets (
                    id INTEGER PRIMARY KEY, category_id INTEGER, month TEXT,
                    limit_amount INTEGER, UNIQUE(category_id, month)
                );
                INSERT INTO accounts(id, name, kind, initial_balance)
                    VALUES (1, 'Старий рахунок', 'cash', 25000);
                INSERT INTO categories(id, name, type, color)
                    VALUES (1, 'Їжа', 'expense', '#000000');
                INSERT INTO transactions(type, amount, date, category_id, account_id)
                    VALUES ('expense', 5000, '2026-03-01', 1, 1);
                INSERT INTO budgets(id, category_id, month, limit_amount)
                    VALUES (1, 1, '2026-03', 10000);
                PRAGMA user_version = 5;
            """)
            connection.close()

            migrated = Database(path, seed=False)
            account = migrated.query_one("SELECT currency FROM accounts WHERE id = 1")
            budget = migrated.query_one(
                "SELECT currency, limit_amount FROM budgets WHERE id = 1")
            self.assertEqual(account["currency"], "UAH")
            self.assertEqual((budget["currency"], budget["limit_amount"]), ("UAH", 10000))
            self.assertEqual(migrated.query_one("PRAGMA user_version")[0], 6)
            migrated.close()

    def test_v2_database_adds_tab_archive_flag(self):
        db = Database(":memory:")
        with db.transaction() as cur:
            cur.execute("DROP TABLE notes")
            cur.execute("DROP TABLE user_tabs")
            cur.execute(
                "CREATE TABLE user_tabs (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "type TEXT NOT NULL UNIQUE, title TEXT NOT NULL, "
                "created_at TEXT NOT NULL DEFAULT (datetime('now')))"
            )
            cur.execute("INSERT INTO user_tabs(type, title) VALUES ('notes', 'Нотатки')")
            cur.execute("PRAGMA user_version = 2")

        db._init_schema(seed=False)
        tab = NotesRepository(db).list_tabs()[0]
        self.assertEqual((tab.title, tab.is_archived), ("Нотатки", False))
        db.close()

    def test_builtin_tab_archive_state_can_be_restored(self):
        db = Database(":memory:")
        repository = TabStateRepository(db)
        self.assertFalse(repository.is_archived("transactions"))
        repository.archive("transactions")
        self.assertEqual(repository.list_archived(), ["transactions"])
        self.assertTrue(repository.is_archived("transactions"))
        repository.restore("transactions")
        self.assertFalse(repository.is_archived("transactions"))
        db.close()


if __name__ == "__main__":
    unittest.main()
