"""Головне вікно застосунку."""

from __future__ import annotations

import sqlite3
import queue
import subprocess
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, simpledialog, ttk

from .. import __app_name__, __version__
from ..config import CURRENCY_CODES, DATABASE_DIR, THEME_PATH
from ..database import Database
from ..reports import ReportService
from ..repositories import NotesRepository, RepositoryError, TabStateRepository
from ..services import BudgetService
from ..updates import (
    NoPublishedRelease, UpdateError, UpdateRelease, download_installer, get_latest_release,
)
from ..validators import format_money
from .dialogs import TransactionDialog, ask
from .tabs import (BudgetsTab, CalculatorTab, DashboardTab, DirectoriesTab, NotesTab,
                   ReportsTab, TransactionsTab)
from .widgets import (
    COLORS, DEFAULT_HEADER_SUBTITLE, DEFAULT_HEADER_TITLE, FONT_FAMILY, THEME_NAMES,
    THEMES, load_appearance, save_appearance, setup_styles,
)

APP_ICON_PATH = Path(__file__).resolve().parents[2] / "assets" / "homebudget.ico"
APP_USER_MODEL_ID = "HomeBudget.Desktop"


def _set_windows_app_user_model_id() -> None:
    if sys.platform != "win32":
        return
    import ctypes

    set_app_id = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID
    set_app_id.argtypes = [ctypes.c_wchar_p]
    set_app_id.restype = ctypes.c_long
    result = set_app_id(APP_USER_MODEL_ID)
    if result < 0:
        raise OSError(f"Не вдалося задати ідентифікатор HomeBudget: HRESULT {result:#x}")


class MainWindow(tk.Tk):
    def __init__(self, db: Database) -> None:
        _set_windows_app_user_model_id()
        super().__init__()
        if APP_ICON_PATH.is_file():
            self.iconbitmap(str(APP_ICON_PATH))
        self.db = db
        self._update_results: queue.Queue[
            tuple[str, UpdateRelease | Path | None, UpdateError | None]
        ] = queue.Queue()
        self._update_operation_running = False
        self._update_manual_check = False
        self.service = BudgetService(db)
        self.reports = ReportService(self.service)
        self.notes_repository = NotesRepository(db)
        self.tab_states = TabStateRepository(db)
        self.title(f"{__app_name__} — домашній бюджет")
        self.geometry("1180x720")
        self.minsize(1000, 620)
        self.appearance = load_appearance(THEME_PATH)
        self.theme_name = self.appearance["theme"]
        setup_styles(self, self.theme_name, self.appearance)
        self._build_menu()

        header = ttk.Frame(self, style="Header.TFrame", padding=(16, 10))
        header.pack(fill="x")
        self.header_title = ttk.Label(
            header, text=self.appearance["header_title"], style="Header.TLabel")
        self.header_title.pack(side="left")
        self.header_subtitle = ttk.Label(
            header, text=self.appearance["header_subtitle"], style="HeaderSub.TLabel")
        self.header_subtitle.pack(side="left", padx=12)

        self.header_totals = ttk.Frame(header, style="Header.TFrame")
        self.header_totals.pack(side="right")
        self.header_savings = ttk.Frame(header, style="Header.TFrame")
        self.header_savings.pack(side="right", padx=(12, 0))
        ttk.Separator(
            self.header_totals, orient="vertical", style="HeaderSeparator.TSeparator"
        ).pack(side="left", fill="y", padx=(0, 12))
        ttk.Label(
            self.header_savings, text="Заощадження",
            style="HeaderSectionTitle.TLabel"
        ).pack(anchor="e")
        ttk.Label(
            self.header_totals, text="Усього коштів",
            style="HeaderSectionTitle.TLabel"
        ).pack(anchor="e")
        self.savings_labels: dict[str, ttk.Label] = {}
        self.total_labels: dict[str, ttk.Label] = {}
        for currency in CURRENCY_CODES:
            self.savings_labels[currency] = ttk.Label(
                self.header_savings, text="", style="HeaderValue.TLabel")
            self.savings_labels[currency].pack(anchor="e")
            self.total_labels[currency] = ttk.Label(
                self.header_totals, text="", style="HeaderValue.TLabel")
            self.total_labels[currency].pack(anchor="e")

        self.notebook = ttk.Notebook(self)
        self.tabs = {
            "Огляд": DashboardTab(self.notebook, self),
            "Операції": TransactionsTab(self.notebook, self),
            "Калькулятор": CalculatorTab(self.notebook, self),
            "Бюджети": BudgetsTab(self.notebook, self),
            "Звіти": ReportsTab(self.notebook, self),
            "Довідники": DirectoriesTab(self.notebook, self),
        }
        self._builtin_order = list(self.tabs)
        self._builtin_tab_keys = {
            "Огляд": "overview",
            "Операції": "transactions",
            "Калькулятор": "calculator",
            "Бюджети": "budgets",
            "Звіти": "reports",
            "Довідники": "directories",
        }
        self._builtin_titles = {key: title for title, key in self._builtin_tab_keys.items()}
        for title, tab in self.tabs.items():
            if not self.tab_states.is_archived(self._builtin_tab_keys[title]):
                self.notebook.add(tab, text=title)
        self._user_tab_widgets = {}
        self._load_user_tabs()
        self.notebook.bind("<<NotebookTabChanged>>", self._on_notebook_tab_changed, add="+")
        self._tab_drag = {
            "widget": "", "moved": False, "ghost": None, "ghost_pos": None,
            "ghost_target": None, "ghost_animation_id": None,
        }
        self.notebook.bind("<ButtonPress-1>", self._start_tab_drag, add="+")
        self.notebook.bind("<B1-Motion>", self._track_tab_drag, add="+")
        self.notebook.bind("<ButtonRelease-1>", self._finish_tab_drag, add="+")

        tab_actions = ttk.Frame(self)
        tab_actions.pack(fill="x", padx=8, pady=(0, 0))
        self.create_tab_button = ttk.Button(
            tab_actions, text="+ Вкладка", command=self.show_tabs_menu)
        self.create_tab_button.pack(side="right")
        self.restore_button_menu = tk.Menu(tab_actions, tearoff=False)
        self.restore_tab_button = ttk.Menubutton(
            tab_actions, text="Відновити вкладку", menu=self.restore_button_menu)
        self.restore_tab_button.pack(side="right", padx=6)
        self.notebook.pack(fill="both", expand=True, padx=8, pady=8)
        self._update_tabs_menu()

        self.status = ttk.Label(self, text="Готово", style="Status.TLabel", anchor="w")
        self.status.pack(fill="x", side="bottom")
        if sys.platform == "win32":
            self.bind("<Control-KeyPress>", self._handle_new_transaction_shortcut)
        else:
            self.bind("<Control-n>", lambda e: self.add_transaction("expense"))
            self.bind("<Control-i>", lambda e: self.add_transaction("income"))
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.refresh_all()
        setup_styles(self, self.theme_name, self.appearance)

    def _build_menu(self) -> None:
        menu = tk.Menu(self)
        file_menu = tk.Menu(menu, tearoff=False)
        file_menu.add_command(label="Створити нову чисту базу…",
                              command=self.create_clean_database)
        file_menu.add_command(label="Відкрити базу даних…", command=self.open_database)
        file_menu.add_command(label="Назвати поточну базу…",
                              command=self.rename_current_database)
        database_menu = tk.Menu(file_menu, tearoff=False)
        self.database_menu = database_menu
        database_menu.configure(postcommand=self._update_database_menu)
        file_menu.add_cascade(label="Перейти до бази даних", menu=database_menu)
        file_menu.add_command(label="Відкрити папку баз даних",
                              command=self.open_database_folder)
        file_menu.add_separator()
        file_menu.add_command(label="Резервна копія бази…", command=self.backup)
        file_menu.add_command(label="Відновити з копії…", command=self.restore)
        file_menu.add_separator()
        file_menu.add_command(label="Вихід", command=self.on_close)
        menu.add_cascade(label="Файл", menu=file_menu)
        ops = tk.Menu(menu, tearoff=False)
        ops.add_command(label="Новий дохід", accelerator="Ctrl+I",
                        command=lambda: self.add_transaction("income"))
        ops.add_command(label="Нова витрата", accelerator="Ctrl+N",
                        command=lambda: self.add_transaction("expense"))
        ops.add_separator()
        ops.add_command(
            label="Обрати всі видимі операції", accelerator="Ctrl+A",
            command=lambda: self.tabs["Операції"].select_all())
        ops.add_command(
            label="Редагувати обрані операції", accelerator="Ctrl+E",
            command=lambda: self.tabs["Операції"].edit())
        ops.add_command(
            label="Видалити обрані операції", accelerator="Delete",
            command=lambda: self.tabs["Операції"].delete())
        self.operations_menu = ops
        ops.configure(postcommand=self._update_operations_menu)
        menu.add_cascade(label="Операції", menu=ops)
        budgets = tk.Menu(menu, tearoff=False)
        budgets.add_command(
            label="Обрати всі видимі ліміти", accelerator="Ctrl+A",
            command=lambda: self.tabs["Бюджети"].select_all())
        budgets.add_command(
            label="Редагувати обрані ліміти", accelerator="Ctrl+E",
            command=lambda: self.tabs["Бюджети"].edit())
        budgets.add_command(
            label="Видалити обрані ліміти", accelerator="Delete",
            command=lambda: self.tabs["Бюджети"].delete())
        self.budgets_menu = budgets
        budgets.configure(postcommand=self._update_budgets_menu)
        menu.add_cascade(label="Бюджети", menu=budgets)
        directories = tk.Menu(menu, tearoff=False)
        directories.add_command(
            label="Обрати всі видимі записи", accelerator="Ctrl+A",
            command=lambda: self.tabs["Довідники"].select_all())
        directories.add_command(
            label="Редагувати обрані записи", accelerator="Ctrl+E",
            command=lambda: self.tabs["Довідники"].edit_selected())
        directories.add_command(
            label="Видалити обрані записи", accelerator="Delete",
            command=lambda: self.tabs["Довідники"].delete_selected())
        directories.add_command(
            label="Відновити обрані категорії",
            command=lambda: self.tabs["Довідники"].restore_category())
        self.directories_menu = directories
        directories.configure(postcommand=self._update_directories_menu)
        menu.add_cascade(label="Довідники", menu=directories)
        tabs_menu = tk.Menu(menu, tearoff=False)
        tabs_menu.add_command(label="Створити вкладку «Нотатки»", command=self.add_notes_tab)
        restore_menu = tk.Menu(tabs_menu, tearoff=False)
        self.restore_tabs_menu = restore_menu
        tabs_menu.add_cascade(label="Відновити вкладку", menu=restore_menu)
        tabs_menu.add_separator()
        tabs_menu.add_command(label="Приховати поточну вкладку",
                              command=self.archive_current_tab)
        self.tabs_menu = tabs_menu
        tabs_menu.configure(postcommand=self._update_tabs_menu)
        menu.add_cascade(label="Вкладки", menu=tabs_menu)
        appearance = tk.Menu(menu, tearoff=False)
        for theme_name, label in THEME_NAMES.items():
            appearance.add_radiobutton(
                label=label, value=theme_name,
                command=lambda name=theme_name: self.set_theme(name))
        appearance.add_separator()
        appearance.add_command(label="Налаштувати оформлення…",
                               command=self.configure_appearance)
        self.appearance_menu = appearance
        menu.add_cascade(label="Вигляд", menu=appearance)
        help_menu = tk.Menu(menu, tearoff=False)
        help_menu.add_command(label="Перевірити оновлення…", command=self.check_for_updates)
        help_menu.add_separator()
        help_menu.add_command(label="Про програму", command=self.about)
        menu.add_cascade(label="Довідка", menu=help_menu)
        self.config(menu=menu)
        self._theme_var = tk.StringVar(value=self.theme_name)
        for theme_name in THEME_NAMES:
            appearance.entryconfigure(
                THEME_NAMES[theme_name],
                variable=self._theme_var, value=theme_name,
                command=lambda name=theme_name: self.set_theme(name))
        self._update_theme_menu()

    def _update_theme_menu(self) -> None:
        for theme_name, label in THEME_NAMES.items():
            self.appearance_menu.entryconfigure(
                label,
                variable=self._theme_var,
                value=theme_name,
            )

    def set_theme(self, theme_name: str) -> None:
        if theme_name not in THEME_NAMES:
            return
        self.theme_name = theme_name
        self.appearance["theme"] = theme_name
        self._theme_var.set(theme_name)
        setup_styles(self, theme_name, self.appearance)
        self._save_appearance()
        self.refresh_all(f"Тему змінено: {THEME_NAMES[theme_name]}")

    def _save_appearance(self) -> None:
        try:
            save_appearance(THEME_PATH, self.appearance)
        except OSError as exc:
            messagebox.showerror(
                "Налаштування оформлення",
                f"Не вдалося зберегти налаштування:\n{exc}",
                parent=self)

    def _appearance_color(self, key: str) -> str:
        custom = self.appearance.get("colors", {})
        if key in custom:
            return custom[key]
        palette = THEMES[self.theme_name]
        return {
            "button_bg": palette["panel"],
            "button_fg": palette["text"],
            "header_bg": palette["primary"],
        }.get(key, palette.get(key, "#FFFFFF"))

    def configure_appearance(self) -> None:
        dialog = tk.Toplevel(self)
        dialog.title("Налаштування оформлення")
        dialog.transient(self)
        dialog.resizable(False, False)
        body = ttk.Frame(dialog, padding=16)
        body.pack(fill="both", expand=True)
        color_vars = {}

        color_options = (
            ("Фон вікна", "bg"),
            ("Фон кнопок", "button_bg"),
            ("Текст кнопок", "button_fg"),
            ("Колір верхньої панелі", "header_bg"),
        )
        for row, (label, key) in enumerate(color_options):
            ttk.Label(body, text=label).grid(row=row, column=0, sticky="w", pady=4, padx=(0, 12))
            color_var = tk.StringVar(value=self._appearance_color(key))
            color_vars[key] = color_var

            def choose_color(color_key=key, variable=color_var) -> None:
                chosen, _ = colorchooser.askcolor(
                    color=variable.get(), parent=dialog, title="Оберіть колір")
                if chosen:
                    variable.set("#{0:02X}{1:02X}{2:02X}".format(*map(round, chosen)))

            ttk.Button(body, textvariable=color_var, command=choose_color,
                       width=12).grid(row=row, column=1, sticky="w", pady=4)

        row = len(color_options)
        ttk.Label(body, text="Розмір шрифту").grid(
            row=row, column=0, sticky="w", pady=4, padx=(0, 12))
        font_size = tk.IntVar(value=self.appearance["font_size"])
        ttk.Spinbox(body, from_=8, to=24, textvariable=font_size, width=8).grid(
            row=row, column=1, sticky="w", pady=4)

        title_var = tk.StringVar(value=self.appearance["header_title"])
        subtitle_var = tk.StringVar(value=self.appearance["header_subtitle"])
        ttk.Label(body, text="Заголовок верхньої панелі").grid(
            row=row + 1, column=0, sticky="w", pady=4, padx=(0, 12))
        ttk.Entry(body, textvariable=title_var, width=32).grid(
            row=row + 1, column=1, sticky="ew", pady=4)
        ttk.Label(body, text="Підзаголовок верхньої панелі").grid(
            row=row + 2, column=0, sticky="w", pady=4, padx=(0, 12))
        ttk.Entry(body, textvariable=subtitle_var, width=32).grid(
            row=row + 2, column=1, sticky="ew", pady=4)

        def reset() -> None:
            for key, variable in color_vars.items():
                variable.set(self._theme_color(key))
            font_size.set(11)
            title_var.set(DEFAULT_HEADER_TITLE)
            subtitle_var.set(DEFAULT_HEADER_SUBTITLE)

        def apply() -> None:
            title = title_var.get().strip()
            subtitle = subtitle_var.get().strip()
            if not title or len(title) > 80 or len(subtitle) > 80:
                messagebox.showwarning(
                    "Налаштування оформлення",
                    "Заголовок має містити 1–80 символів, підзаголовок — не більше 80.",
                    parent=dialog)
                return
            try:
                size = max(8, min(24, int(font_size.get())))
            except (ValueError, tk.TclError):
                messagebox.showwarning(
                    "Налаштування оформлення", "Розмір шрифту має бути від 8 до 24.",
                    parent=dialog)
                return
            self.appearance.update({
                "colors": {
                    key: variable.get()
                    for key, variable in color_vars.items()
                    if variable.get().lower() != self._theme_color(key).lower()
                },
                "font_size": size,
                "header_title": title,
                "header_subtitle": subtitle,
            })
            self.theme_name = self.appearance["theme"]
            setup_styles(self, self.theme_name, self.appearance)
            if getattr(sys, "frozen", False):
                self.after(1800, lambda: self.check_for_updates(manual=False))
            self.header_title.configure(text=title)
            self.header_subtitle.configure(text=subtitle)
            self._save_appearance()
            self.refresh_all("Оформлення оновлено")
            dialog.destroy()

        buttons = ttk.Frame(body)
        buttons.grid(row=row + 3, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        ttk.Button(buttons, text="За замовчуванням", command=reset).pack(side="left")
        ttk.Button(buttons, text="Скасувати", command=dialog.destroy).pack(side="right")
        ttk.Button(buttons, text="Застосувати", style="Accent.TButton",
                   command=apply).pack(side="right", padx=(0, 8))
        dialog.bind("<Escape>", lambda _event: dialog.destroy())
        dialog.grab_set()
        dialog.focus_set()

    def _theme_color(self, key: str) -> str:
        palette = THEMES[self.theme_name]
        return {
            "button_bg": palette["panel"],
            "button_fg": palette["text"],
            "header_bg": palette["primary"],
        }.get(key, palette.get(key, "#FFFFFF"))

    def _load_user_tabs(self) -> None:
        for tab in self.notes_repository.list_tabs():
            if tab.type == "notes":
                self._add_notes_tab_widget(tab)

    def _add_notes_tab_widget(self, tab) -> None:
        if tab.id is None:
            raise ValueError("Для вкладки «Нотатки» не визначено ідентифікатор.")
        key = f"user:{tab.id}"
        if key in self.tabs:
            return
        widget = NotesTab(self.notebook, self, tab)
        self.notebook.add(widget, text=tab.title)
        self.tabs[key] = widget
        self._user_tab_widgets[tab.id] = widget

    def add_notes_tab(self) -> None:
        active = next((tab for tab in self.notes_repository.list_tabs()
                       if tab.type == "notes"), None)
        if active:
            self.notebook.select(self._user_tab_widgets[active.id])
            self.set_status("Вкладка «Нотатки» вже відкрита")
            return
        try:
            tab = self.notes_repository.create_notes_tab()
        except RepositoryError as exc:
            messagebox.showerror("Вкладки", str(exc), parent=self)
            return
        self._add_notes_tab_widget(tab)
        widget = self._user_tab_widgets[tab.id]
        self.notebook.select(widget)
        self._update_tabs_menu()
        self.set_status("Вкладку «Нотатки» створено")

    def _update_tabs_menu(self) -> None:
        active = self.notes_repository.list_tabs()
        archived_notes = self.notes_repository.list_archived_tabs()
        archived_builtin = self.tab_states.list_archived()
        has_notes = any(tab.type == "notes" for tab in active)
        self.tabs_menu.entryconfigure(
            "Створити вкладку «Нотатки»",
            state=tk.DISABLED if has_notes or archived_notes else tk.NORMAL)
        self.tabs_menu.entryconfigure(
            "Приховати поточну вкладку",
            state=tk.NORMAL if self.notebook.select() else tk.DISABLED)
        has_archived = bool(archived_notes or archived_builtin)
        for restore_menu in (self.restore_tabs_menu, self.restore_button_menu):
            restore_menu.delete(0, "end")
            for title in self._builtin_order:
                key = self._builtin_tab_keys[title]
                if key in archived_builtin:
                    restore_menu.add_command(
                        label=title,
                        command=lambda tab_key=key: self.restore_builtin_tab(tab_key))
            for tab in archived_notes:
                restore_menu.add_command(
                    label=tab.title,
                    command=lambda tab_id=tab.id: self.restore_user_tab(tab_id))
            if not has_archived:
                restore_menu.add_command(label="Немає вкладок для відновлення",
                                         state=tk.DISABLED)
        self.restore_tab_button.configure(
            state=tk.NORMAL if has_archived else tk.DISABLED)
        self.tabs_menu.entryconfigure(
            "Відновити вкладку",
            state=tk.NORMAL if has_archived else tk.DISABLED)

    def show_tabs_menu(self) -> None:
        self._update_tabs_menu()
        try:
            self.tabs_menu.tk_popup(self.winfo_pointerx(), self.winfo_pointery())
        finally:
            self.tabs_menu.grab_release()

    def _update_database_menu(self) -> None:
        DATABASE_DIR.mkdir(parents=True, exist_ok=True)
        self.database_menu.delete(0, "end")
        paths = sorted(
            (path for path in DATABASE_DIR.iterdir()
             if path.is_file() and path.suffix.lower() in {".db", ".sqlite", ".sqlite3"}),
            key=lambda path: path.name.casefold(),
        )
        if not paths:
            self.database_menu.add_command(label="Немає збережених баз", state=tk.DISABLED)
            return
        current = Path(self.db.path).resolve() if self.db.path != ":memory:" else None
        for path in paths:
            active = current is not None and path.resolve() == current
            try:
                display_name = Database.read_display_name(path)
            except (OSError, sqlite3.DatabaseError):
                display_name = None
            label = f"{display_name} ({path.name})" if display_name else path.name
            if active:
                label += "  ✓"
            self.database_menu.add_command(
                label=label, state=tk.DISABLED if active else tk.NORMAL,
                command=lambda selected=path: self.switch_database(selected))

    def open_database_folder(self) -> None:
        DATABASE_DIR.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            command = ["explorer", str(DATABASE_DIR)]
        elif sys.platform == "darwin":
            command = ["open", str(DATABASE_DIR)]
        else:
            command = ["xdg-open", str(DATABASE_DIR)]
        try:
            subprocess.Popen(command)
        except OSError as exc:
            messagebox.showerror(
                "Папка баз даних",
                f"Не вдалося відкрити каталог:\n{DATABASE_DIR}\n\n{exc}",
                parent=self)

    def archive_current_tab(self) -> None:
        widget = self.current_tab()
        if widget is None:
            return
        if isinstance(widget, NotesTab) and not widget.confirm_close():
            return
        title = self.notebook.tab(widget, "text")
        if not messagebox.askyesno(
                "Приховати вкладку",
                f"Приховати вкладку «{title}»? Її можна буде відновити з меню.",
                parent=self):
            return
        start_x, start_y = self._tab_center(widget)
        try:
            if isinstance(widget, NotesTab):
                tab_id = widget.tab_id
                self.notes_repository.archive_tab(tab_id)
            else:
                tab_id = None
                tab_title = next(
                    (tab_title for tab_title, item in self.tabs.items() if item is widget), None)
                if tab_title not in self._builtin_tab_keys:
                    return
                self.tab_states.archive(self._builtin_tab_keys[tab_title])
        except RepositoryError as exc:
            messagebox.showerror("Вкладки", str(exc), parent=self)
            return
        self.notebook.forget(widget)
        if tab_id is not None:
            self.tabs.pop(f"user:{tab_id}", None)
            self._user_tab_widgets.pop(tab_id, None)
            widget.destroy()
        ghost = self._create_tab_ghost(title, start_x, start_y)
        end_x = self.restore_tab_button.winfo_rootx() + self.restore_tab_button.winfo_width() // 2
        end_y = self.restore_tab_button.winfo_rooty() + self.restore_tab_button.winfo_height() // 2
        self._animate_tab_ghost(ghost, start_x, start_y, end_x, end_y)
        self._update_tabs_menu()
        self.set_status(f"Вкладку «{title}» приховано")

    def restore_user_tab(self, tab_id: int) -> None:
        try:
            tab = self.notes_repository.restore_tab(tab_id)
        except RepositoryError as exc:
            messagebox.showerror("Вкладки", str(exc), parent=self)
            self._update_tabs_menu()
            return
        self._add_notes_tab_widget(tab)
        self.notebook.select(self._user_tab_widgets[tab_id])
        self._update_tabs_menu()
        self.set_status(f"Вкладку «{tab.title}» відновлено")

    def restore_builtin_tab(self, tab_key: str) -> None:
        title = self._builtin_titles.get(tab_key)
        if title is None:
            return
        try:
            self.tab_states.restore(tab_key)
        except RepositoryError as exc:
            messagebox.showerror("Вкладки", str(exc), parent=self)
            self._update_tabs_menu()
            return
        widget = self.tabs[title]
        self.notebook.add(widget, text=title)
        self.notebook.select(widget)
        self._update_tabs_menu()
        self.set_status(f"Вкладку «{title}» відновлено")

    def _builtin_insert_index(self, title: str) -> int:
        position = self._builtin_order.index(title)
        visible = set(self.notebook.tabs())
        return sum(
            1 for earlier in self._builtin_order[:position]
            if str(self.tabs[earlier]) in visible
        )

    def _sync_builtin_tabs(self) -> None:
        visible = set(self.notebook.tabs())
        for title in self._builtin_order:
            widget = self.tabs[title]
            key = self._builtin_tab_keys[title]
            is_visible = str(widget) in visible
            if self.tab_states.is_archived(key) and is_visible:
                self.notebook.forget(widget)
                visible.remove(str(widget))
            elif not self.tab_states.is_archived(key) and not is_visible:
                self.notebook.insert(self._builtin_insert_index(title), widget, text=title)
                visible.add(str(widget))

    def _sync_user_tabs(self) -> None:
        for key in [key for key in self.tabs if key.startswith("user:")]:
            widget = self.tabs.pop(key)
            self.notebook.forget(widget)
            widget.destroy()
        self._user_tab_widgets.clear()
        self._load_user_tabs()
        self._update_tabs_menu()

    def current_tab(self):
        selected = self.notebook.select()
        return self.nametowidget(selected) if selected else None

    def _on_notebook_tab_changed(self, _event=None) -> None:
        tab = self.current_tab()
        if tab is not None:
            tab.refresh()

    def _tab_index_at(self, x: int, y: int) -> int | None:
        if self.notebook.identify(x, y) not in {
                "tab", "focus", "label", "padding", "HomeBudget.SpacedNotebookTab"}:
            return None
        try:
            return self.notebook.index(f"@{x},{y}")
        except tk.TclError:
            return None

    def _start_tab_drag(self, event) -> None:
        index = self._tab_index_at(event.x, event.y)
        self._tab_drag["widget"] = self.notebook.tabs()[index] if index is not None else ""
        self._tab_drag["moved"] = False
        self._tab_drag["ghost"] = None
        self._tab_drag["ghost_pos"] = None
        self._tab_drag["ghost_target"] = None
        self._tab_drag["ghost_animation_id"] = None

    def _track_tab_drag(self, event) -> None:
        dragged = self._tab_drag["widget"]
        if not dragged:
            return
        target = self._tab_index_at(event.x, event.y)
        try:
            current = self.notebook.index(dragged)
        except tk.TclError:
            self._tab_drag["widget"] = ""
            return
        if target is not None and target != current:
            self._tab_drag["moved"] = True
            if self._tab_drag["ghost"] is None:
                title = self.notebook.tab(dragged, "text")
                position = (event.x_root + 12, event.y_root + 12)
                self._tab_drag["ghost"] = self._create_tab_ghost(title, *position)
                self._tab_drag["ghost_pos"] = position
            self.notebook.insert(target, dragged)
        ghost = self._tab_drag["ghost"]
        if ghost is not None:
            self._tab_drag["ghost_target"] = (event.x_root + 12, event.y_root + 12)
            if self._tab_drag["ghost_animation_id"] is None:
                self._tab_drag["ghost_animation_id"] = self.after(
                    12, self._animate_drag_ghost)

    def _finish_tab_drag(self, event):
        dragged = self._tab_drag["widget"]
        moved = self._tab_drag["moved"]
        ghost = self._tab_drag["ghost"]
        animation_id = self._tab_drag["ghost_animation_id"]
        if animation_id is not None:
            self.after_cancel(animation_id)
        ghost_pos = self._tab_drag["ghost_pos"]
        self._tab_drag["widget"] = ""
        self._tab_drag["moved"] = False
        self._tab_drag["ghost"] = None
        self._tab_drag["ghost_pos"] = None
        self._tab_drag["ghost_target"] = None
        self._tab_drag["ghost_animation_id"] = None
        if not dragged or not moved:
            if ghost is not None:
                ghost.destroy()
            return
        try:
            self.notebook.index(dragged)
        except tk.TclError:
            return
        self.notebook.select(dragged)
        if ghost is not None:
            end_x, end_y = self._tab_center(dragged)
            self._animate_tab_ghost(
                ghost, *(ghost_pos or (event.x_root + 12, event.y_root + 12)),
                end_x, end_y)
        return "break"

    def _animate_drag_ghost(self) -> None:
        ghost = self._tab_drag["ghost"]
        if ghost is None or not ghost.winfo_exists():
            self._tab_drag["ghost_animation_id"] = None
            return
        current_x, current_y = self._tab_drag["ghost_pos"]
        target_x, target_y = self._tab_drag["ghost_target"]
        delta_x, delta_y = target_x - current_x, target_y - current_y
        if abs(delta_x) < 1 and abs(delta_y) < 1:
            self._tab_drag["ghost_pos"] = (target_x, target_y)
            self._move_tab_ghost(ghost, target_x, target_y)
            self._tab_drag["ghost_animation_id"] = None
            return
        current_x += delta_x * 0.45
        current_y += delta_y * 0.45
        self._tab_drag["ghost_pos"] = (current_x, current_y)
        self._move_tab_ghost(ghost, round(current_x), round(current_y))
        self._tab_drag["ghost_animation_id"] = self.after(
            12, self._animate_drag_ghost)

    def _tab_center(self, widget) -> tuple[int, int]:
        target = self.notebook.index(widget)
        width = self.notebook.winfo_width()
        height = min(self.notebook.winfo_height(), 32)
        for y in range(height):
            xs = [x for x in range(width) if self._tab_index_at(x, y) == target]
            if xs:
                return (self.notebook.winfo_rootx() + (min(xs) + max(xs)) // 2,
                        self.notebook.winfo_rooty() + y)
        return self.winfo_pointerx(), self.winfo_pointery()

    def _create_tab_ghost(self, text: str, x: int, y: int) -> tk.Toplevel:
        ghost = tk.Toplevel(self)
        ghost.overrideredirect(True)
        try:
            ghost.attributes("-alpha", 0.88)
            ghost.attributes("-topmost", True)
        except tk.TclError:
            pass
        tk.Label(
            ghost, text=text, padx=12, pady=5, background=COLORS["primary"],
            foreground="white", font=(FONT_FAMILY, 11, "bold"),
            relief="solid", borderwidth=1,
        ).pack()
        ghost.geometry(f"+{x}+{y}")
        ghost.lift()
        return ghost

    @staticmethod
    def _move_tab_ghost(ghost: tk.Toplevel, x: int, y: int) -> None:
        try:
            ghost.geometry(f"+{x}+{y}")
        except tk.TclError:
            pass

    def _animate_tab_ghost(
        self, ghost: tk.Toplevel, start_x: int, start_y: int, end_x: int, end_y: int,
        step: int = 0,
    ) -> None:
        frames = 18
        if step >= frames:
            ghost.destroy()
            return
        progress = (step + 1) / frames
        eased = progress * progress * (3 - 2 * progress)
        x = round(start_x + (end_x - start_x) * eased)
        y = round(start_y + (end_y - start_y) * eased)
        try:
            ghost.attributes("-alpha", 0.88 * (1 - progress))
        except tk.TclError:
            label = ghost.winfo_children()[0]
            label.configure(background=self._blend_color(
                COLORS["primary"], COLORS["bg"], progress))
            label.configure(foreground=self._blend_color("#FFFFFF", COLORS["muted"], progress))
        ghost.geometry(f"+{x}+{y}")
        self.after(12, lambda: self._animate_tab_ghost(
            ghost, start_x, start_y, end_x, end_y, step + 1))

    @staticmethod
    def _blend_color(start: str, end: str, fraction: float) -> str:
        start_rgb = tuple(int(start[index:index + 2], 16) for index in (1, 3, 5))
        end_rgb = tuple(int(end[index:index + 2], 16) for index in (1, 3, 5))
        result = tuple(round(a + (b - a) * fraction) for a, b in zip(start_rgb, end_rgb))
        return "#" + "".join(f"{channel:02X}" for channel in result)

    def _handle_new_transaction_shortcut(self, event):
        # Windows virtual-key codes keep the physical letter key stable across layouts.
        if event.keycode == 0x4E:
            self.add_transaction("expense")
            return "break"
        if event.keycode == 0x49:
            self.add_transaction("income")
            return "break"

    def _update_operations_menu(self) -> None:
        self._set_menu_actions_state(
            self.operations_menu, "Операції",
            ("Обрати всі видимі операції", "Редагувати обрані операції",
             "Видалити обрані операції"))

    def _update_budgets_menu(self) -> None:
        self._set_menu_actions_state(
            self.budgets_menu, "Бюджети",
            ("Обрати всі видимі ліміти", "Редагувати обрані ліміти",
             "Видалити обрані ліміти"))

    def _update_directories_menu(self) -> None:
        self._set_menu_actions_state(
            self.directories_menu, "Довідники",
            ("Обрати всі видимі записи", "Редагувати обрані записи",
             "Видалити обрані записи", "Відновити обрані категорії"))

    def _set_menu_actions_state(self, menu, tab_name: str, labels: tuple[str, ...]) -> None:
        state = tk.NORMAL if self.notebook.select() == str(self.tabs[tab_name]) else tk.DISABLED
        for label in labels:
            menu.entryconfigure(label, state=state)

    def set_status(self, text: str) -> None:
        self.status.configure(text=f"{datetime.now():%H:%M:%S}  {text}")

    def refresh_all(self, status: str = "") -> None:
        for tab in self.tabs.values():
            tab.refresh()
        totals = self.service.total_balances()
        savings = self.service.total_balances("savings")
        for currency in CURRENCY_CODES:
            total = totals.get(currency)
            if total is None:
                self.total_labels[currency].pack_forget()
            else:
                self.total_labels[currency].configure(
                    text=f"{currency}: {format_money(total, currency=currency)}")
                self.total_labels[currency].pack(anchor="e")
            saving = savings.get(currency)
            if saving is None:
                self.savings_labels[currency].pack_forget()
            else:
                self.savings_labels[currency].configure(
                    text=f"{currency}: {format_money(saving, currency=currency)}")
                self.savings_labels[currency].pack(anchor="e")
        if status:
            self.set_status(status)

    def add_transaction(self, type_: str) -> None:
        if ask(lambda: TransactionDialog(self, self.service, type_)):
            self.refresh_all("Операцію додано")

    def backup(self) -> None:
        DATABASE_DIR.mkdir(parents=True, exist_ok=True)
        path = filedialog.asksaveasfilename(
            parent=self, initialdir=str(DATABASE_DIR), defaultextension=".db",
            filetypes=[("База даних", "*.db")],
            initialfile=f"budget_backup_{datetime.now():%Y%m%d}.db")
        if path:
            self.db.backup_to(path)
            self.set_status(f"Резервну копію збережено: {path}")

    def create_clean_database(self) -> None:
        DATABASE_DIR.mkdir(parents=True, exist_ok=True)
        options = {
            "parent": self,
            "initialdir": str(DATABASE_DIR),
            "defaultextension": ".db",
            "filetypes": [("База даних", "*.db")],
            "initialfile": f"homebudget_new_{datetime.now():%Y%m%d_%H%M%S}.db",
        }
        path = filedialog.asksaveasfilename(**options)
        if not path:
            return
        if Path(path).resolve().parent != DATABASE_DIR.resolve():
            messagebox.showerror(
                "Нова база даних",
                f"Зберігайте бази у каталозі:\n{DATABASE_DIR}",
                parent=self)
            return
        if Path(path).exists():
            messagebox.showerror(
                "Нова база даних",
                "Файл уже існує. Виберіть нове ім'я, щоб зберегти наявну базу.",
                parent=self)
            return
        if not messagebox.askyesno(
                "Нова база даних",
                "Створити чисту базу та перейти до неї? Поточний файл залишиться без змін.",
                parent=self):
            return
        if not self._confirm_notes_before_switch():
            return
        display_name = simpledialog.askstring(
            "Назва бази даних", "Введіть назву для нової бази:",
            initialvalue=Path(path).stem, parent=self)
        if display_name is None:
            return
        try:
            display_name = Database.normalize_display_name(display_name)
        except ValueError as exc:
            messagebox.showerror("Назва бази даних", str(exc), parent=self)
            return
        new_db = None
        try:
            new_db = Database(path)
            new_db.set_display_name(display_name)
        except (OSError, sqlite3.Error) as exc:
            if new_db is not None:
                new_db.close()
            messagebox.showerror("Нова база даних", str(exc), parent=self)
            return
        self._activate_database(new_db, "Створено чисту базу; попередню збережено")

    def rename_current_database(self) -> None:
        if self.db.path == ":memory:":
            messagebox.showerror(
                "Назва бази даних", "Спочатку відкрийте або створіть файл бази даних.",
                parent=self)
            return
        display_name = simpledialog.askstring(
            "Назва бази даних", "Введіть назву для поточної бази:",
            initialvalue=self.db.display_name or Path(self.db.path).stem,
            parent=self)
        if display_name is None:
            return
        try:
            self.db.set_display_name(display_name)
        except (ValueError, sqlite3.Error) as exc:
            messagebox.showerror("Назва бази даних", str(exc), parent=self)
            return
        self._update_database_menu()
        self.set_status(f"Назву бази змінено на «{self.db.display_name}»")

    def open_database(self) -> None:
        DATABASE_DIR.mkdir(parents=True, exist_ok=True)
        path = filedialog.askopenfilename(
            parent=self, initialdir=str(DATABASE_DIR),
            filetypes=[("Бази HomeBudget", "*.db *.sqlite *.sqlite3"),
                       ("Усі файли", "*.*")])
        if not path:
            return
        selected = Path(path).resolve()
        if selected.parent != DATABASE_DIR.resolve():
            if not messagebox.askyesno(
                    "Імпорт бази даних",
                    f"Створити копію «{selected.name}» у каталозі баз даних?\n"
                    "Оригінальний файл залишиться без змін.",
                    parent=self):
                return
            destination = DATABASE_DIR / selected.name
            if destination.exists():
                stem, suffix = selected.stem, selected.suffix
                index = 2
                while destination.exists():
                    destination = DATABASE_DIR / f"{stem}_{index}{suffix}"
                    index += 1
            try:
                Database.copy_file(selected, destination)
            except (OSError, ValueError, sqlite3.Error) as exc:
                messagebox.showerror("Імпорт бази даних", str(exc), parent=self)
                return
            selected = destination.resolve()
        self.switch_database(selected)

    def _confirm_notes_before_switch(self) -> bool:
        return all(tab.confirm_close() for tab in self._user_tab_widgets.values())

    def switch_database(self, path: str | Path) -> None:
        selected = Path(path).resolve()
        if self.db.path != ":memory:" and selected == Path(self.db.path).resolve():
            self.set_status(f"Ця база вже активна: {selected.name}")
            return
        try:
            Database.validate_file(selected)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Відкриття бази даних", str(exc), parent=self)
            return
        if not self._confirm_notes_before_switch():
            return
        try:
            new_db = Database(selected)
        except (OSError, sqlite3.Error) as exc:
            messagebox.showerror("Відкриття бази даних", str(exc), parent=self)
            return
        self._activate_database(new_db, f"Відкрито базу: {selected.name}")

    def _activate_database(self, new_db: Database, status: str) -> None:
        old_db = self.db
        self.db = new_db
        self.service = BudgetService(new_db)
        self.reports = ReportService(self.service)
        self.notes_repository = NotesRepository(new_db)
        self.tab_states = TabStateRepository(new_db)
        for tab in self.tabs.values():
            tab.service = self.service
            tab.reports = self.reports
        self._sync_builtin_tabs()
        self._sync_user_tabs()
        self.refresh_all(status)
        old_db.close()

    def restore(self) -> None:
        DATABASE_DIR.mkdir(parents=True, exist_ok=True)
        path = filedialog.askopenfilename(
            parent=self, initialdir=str(DATABASE_DIR), filetypes=[("База даних", "*.db")])
        if not path or not messagebox.askyesno(
                "Відновлення", "Поточні дані буде замінено даними з копії. Продовжити?",
                parent=self):
            return
        try:
            self.db.restore_from(path)
        except (ValueError, OSError) as exc:
            messagebox.showerror("Помилка відновлення", str(exc), parent=self)
            return
        self._sync_builtin_tabs()
        self._sync_user_tabs()
        self.refresh_all("Дані відновлено з резервної копії")

    def about(self) -> None:
        messagebox.showinfo("Про програму", f"{__app_name__} {__version__}\n\n"
                            "Застосунок для обліку доходів, витрат і планування "
                            "домашнього бюджету.\nPython 3 · Tkinter · SQLite", parent=self)

    def check_for_updates(self, manual: bool = True) -> None:
        if not getattr(sys, "frozen", False):
            if manual:
                messagebox.showinfo(
                    "Оновлення HomeBudget",
                    "Перевірка оновлень доступна у встановленій версії програми.",
                    parent=self)
            return
        if self._update_operation_running:
            if manual:
                messagebox.showinfo(
                    "Оновлення HomeBudget", "Перевірка або завантаження вже триває.",
                    parent=self)
            return
        self._update_operation_running = True
        self._update_manual_check = manual
        self.set_status("Перевірка оновлень…")
        threading.Thread(
            target=self._run_update_operation, args=("check", None), daemon=True).start()
        self.after(100, self._poll_update_results)

    def _start_update_download(self, release: UpdateRelease) -> None:
        self._update_operation_running = True
        self.set_status(f"Завантаження HomeBudget {release.version}…")
        threading.Thread(
            target=self._run_update_operation, args=("download", release), daemon=True).start()
        self.after(100, self._poll_update_results)

    def _run_update_operation(
        self, operation: str, release: UpdateRelease | None,
    ) -> None:
        try:
            if operation == "check":
                result = get_latest_release()
            elif operation == "download" and release is not None:
                result = download_installer(release)
            else:
                raise UpdateError("Невідома операція оновлення.")
            self._update_results.put((operation, result, None))
        except (UpdateError, OSError) as exc:
            error = exc if isinstance(exc, UpdateError) else UpdateError(str(exc))
            self._update_results.put((operation, None, error))

    def _poll_update_results(self) -> None:
        try:
            operation, result, error = self._update_results.get_nowait()
        except queue.Empty:
            if self.winfo_exists():
                self.after(100, self._poll_update_results)
            return
        self._update_operation_running = False

        if error is not None:
            if isinstance(error, NoPublishedRelease):
                self.set_status("Оновлень поки не опубліковано")
                if self._update_manual_check:
                    messagebox.showinfo(
                        "Оновлення HomeBudget", str(error), parent=self)
                return
            self.set_status("Не вдалося перевірити або завантажити оновлення")
            if self._update_manual_check or operation == "download":
                messagebox.showerror("Оновлення HomeBudget", str(error), parent=self)
            return

        if operation == "check":
            release = result
            if release is None:
                self.set_status("Версія HomeBudget актуальна")
                if self._update_manual_check:
                    messagebox.showinfo(
                        "Оновлення HomeBudget", "У вас встановлена остання версія.",
                        parent=self)
                return
            if isinstance(release, UpdateRelease) and messagebox.askyesno(
                    "Доступно оновлення",
                    f"Доступна версія {release.version} "
                    f"(встановлена {__version__}).\nЗавантажити та встановити її зараз?",
                    parent=self):
                self._start_update_download(release)
            return

        if isinstance(result, Path):
            self._install_downloaded_update(result)

    def _install_downloaded_update(self, installer: Path) -> None:
        if any(not tab.confirm_close() for tab in self._user_tab_widgets.values()):
            installer.unlink(missing_ok=True)
            return
        try:
            subprocess.Popen(
                [str(installer), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
                 "/CLOSEAPPLICATIONS"],
                cwd=str(installer.parent),
                close_fds=True,
            )
        except OSError as exc:
            installer.unlink(missing_ok=True)
            messagebox.showerror(
                "Оновлення HomeBudget", f"Не вдалося запустити установник:\n{exc}",
                parent=self)
            return
        self.db.close()
        self.destroy()

    def on_close(self) -> None:
        if any(not tab.confirm_close() for tab in self._user_tab_widgets.values()):
            return
        self.db.close()
        self.destroy()
