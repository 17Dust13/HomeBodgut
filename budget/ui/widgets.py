"""Допоміжні віджети: стилі, перемикач місяця, картки показників, діаграми."""

from __future__ import annotations

import sys
import tkinter as tk
import json
import re
from datetime import date
from tkinter import ttk
from typing import Callable

try:  # matplotlib — необов'язкова залежність: без неї застосунок працює без діаграм
    import matplotlib

    matplotlib.use("TkAgg")
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    from matplotlib.figure import Figure

    HAS_MPL = True
except Exception:  # pragma: no cover
    HAS_MPL = False

from ..services import shift_month

MONTHS_UA = ["Січень", "Лютий", "Березень", "Квітень", "Травень", "Червень", "Липень",
             "Серпень", "Вересень", "Жовтень", "Листопад", "Грудень"]
MONTHS_SHORT = ["Січ", "Лют", "Бер", "Кві", "Тра", "Чер", "Лип", "Сер", "Вер", "Жов",
                "Лис", "Гру"]

THEMES = {
    "light": {
        "bg": "#F5F7FA", "panel": "#FFFFFF", "primary": "#1F6FEB",
        "income": "#2E7D32", "expense": "#C62828", "warning": "#B26A00",
        "muted": "#5F6B7A", "border": "#D8DEE6", "text": "#1B1F24",
        "input": "#FFFFFF", "warning_bg": "#FFF4D6", "exceeded_bg": "#FDE2E1",
        "button_active": "#1757B8", "glow": "#8DB8FF", "glow_active": "#4D91FF",
    },
    "dark": {
        "bg": "#181A20", "panel": "#242831", "primary": "#5B8DEF",
        "income": "#66BB6A", "expense": "#EF6A6A", "warning": "#FFB74D",
        "muted": "#AAB2BF", "border": "#3A3F4A", "text": "#F2F4F7",
        "input": "#20242C", "warning_bg": "#4A4024", "exceeded_bg": "#4A2929",
        "button_active": "#4776C7", "glow": "#62DDF5", "glow_active": "#A0F0FF",
    },
    "pink": {
        "bg": "#FFF2F7", "panel": "#FFF9FC", "primary": "#D95FA2",
        "income": "#2E7D32", "expense": "#C62828", "warning": "#B26A00",
        "muted": "#805A70", "border": "#ECC7DA", "text": "#3D2934",
        "input": "#FFFFFF", "warning_bg": "#FFF0C9", "exceeded_bg": "#FDE2EC",
        "button_active": "#BA3F82", "glow": "#F58BC2", "glow_active": "#FF5AAE",
    },
}

THEME_NAMES = {"light": "Світла", "dark": "Темна", "pink": "Рожева"}
COLORS = dict(THEMES["light"])
FONT_SIZE = 11

DEFAULT_HEADER_TITLE = "HomeBudget"
DEFAULT_HEADER_SUBTITLE = "облік доходів і витрат родини"
CUSTOM_COLOR_KEYS = ("bg", "button_bg", "button_fg", "header_bg")

FONT_FAMILY = {
    "win32": "Segoe UI",
    "darwin": "Helvetica",
}.get(sys.platform, "DejaVu Sans")

if HAS_MPL:
    matplotlib.rcParams["font.family"] = FONT_FAMILY
    matplotlib.rcParams["font.size"] = FONT_SIZE


def load_appearance(theme_path) -> dict:
    appearance = {
        "theme": "light",
        "colors": {},
        "font_size": 11,
        "header_title": DEFAULT_HEADER_TITLE,
        "header_subtitle": DEFAULT_HEADER_SUBTITLE,
    }
    try:
        data = json.loads(theme_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return appearance
        if data.get("theme") in THEMES:
            appearance["theme"] = data["theme"]
        colors = data.get("colors")
        if isinstance(colors, dict):
            appearance["colors"] = {
                key: value for key, value in colors.items()
                if key in CUSTOM_COLOR_KEYS and isinstance(value, str)
                and re.fullmatch(r"#[0-9A-Fa-f]{6}", value)
            }
        font_size = data.get("font_size")
        if isinstance(font_size, int) and not isinstance(font_size, bool):
            appearance["font_size"] = max(8, min(24, font_size))
        for key in ("header_title", "header_subtitle"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                appearance[key] = value.strip()[:80]
    except (OSError, json.JSONDecodeError):
        return appearance
    return appearance


def save_appearance(theme_path, appearance: dict) -> None:
    theme_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = theme_path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(appearance, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(theme_path)


def setup_styles(root: tk.Tk, theme: str = "light", appearance: dict | None = None) -> None:
    """Налаштовує єдиний візуальний стиль застосунку."""
    global FONT_SIZE
    if theme not in THEMES:
        theme = "light"
    COLORS.clear()
    COLORS.update(THEMES[theme])
    appearance = appearance or {}
    custom_colors = appearance.get("colors", {})
    if isinstance(custom_colors, dict):
        for key in CUSTOM_COLOR_KEYS:
            color = custom_colors.get(key)
            if isinstance(color, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
                COLORS[key] = color
    FONT_SIZE = max(8, min(24, appearance.get("font_size", 11)))
    if HAS_MPL:
        matplotlib.rcParams["font.size"] = FONT_SIZE
    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")
    base_font = (FONT_FAMILY, FONT_SIZE)
    root.option_add("*Font", base_font)
    root.configure(bg=COLORS["bg"])
    style.configure(".", background=COLORS["bg"], foreground=COLORS["text"], font=base_font)
    style.configure("TFrame", background=COLORS["bg"])
    style.configure("TLabelframe", background=COLORS["bg"], foreground=COLORS["text"])
    style.configure("TLabelframe.Label", background=COLORS["bg"], foreground=COLORS["text"])
    style.configure("Card.TFrame", background=COLORS["panel"], relief="solid", borderwidth=1)
    style.configure("TLabel", background=COLORS["bg"])
    style.configure("Card.TLabel", background=COLORS["panel"], foreground=COLORS["muted"])
    style.configure("CardValue.TLabel", background=COLORS["panel"],
                    foreground=COLORS["text"], font=(FONT_FAMILY, FONT_SIZE + 5, "bold"))
    style.configure("Header.TLabel", font=(FONT_FAMILY, FONT_SIZE + 5, "bold"),
                    background=COLORS.get("header_bg", COLORS["primary"]), foreground="white")
    style.configure("HeaderSub.TLabel", font=(FONT_FAMILY, FONT_SIZE),
                    background=COLORS.get("header_bg", COLORS["primary"]), foreground="white")
    style.configure("Header.TFrame", background=COLORS.get("header_bg", COLORS["primary"]))
    style.configure("Title.TLabel", font=(FONT_FAMILY, FONT_SIZE + 2, "bold"))
    style.configure("Error.TLabel", foreground=COLORS["expense"])
    style.configure("Status.TLabel", foreground=COLORS["muted"], padding=(8, 3))
    style.configure("TNotebook", background=COLORS["bg"], borderwidth=0)
    style.configure("TNotebook.Tab", padding=(16, 8), background=COLORS["panel"],
                    foreground=COLORS["text"], font=(FONT_FAMILY, FONT_SIZE, "bold"))
    style.map("TNotebook.Tab",
              background=[("selected", COLORS["primary"])],
              foreground=[("selected", "white")])
    style.layout("TNotebook.Tab", [
        ("Notebook.tab", {"sticky": "nswe", "children": [
            ("Notebook.padding", {"side": "top", "sticky": "nswe", "children": [
                ("Notebook.label", {"side": "top", "sticky": ""}),
            ]}),
        ]}),
    ])
    style.configure("Treeview", rowheight=28, fieldbackground=COLORS["input"],
                    background=COLORS["input"], foreground=COLORS["text"], font=base_font)
    style.configure("Treeview.Heading", background=COLORS["panel"],
                    foreground=COLORS["text"], font=(FONT_FAMILY, FONT_SIZE, "bold"))
    style.map("Treeview", background=[("selected", COLORS["primary"])],
              foreground=[("selected", "white")])
    style.configure("TEntry", fieldbackground=COLORS["input"], foreground=COLORS["text"])
    style.configure("CalculatorDisplay.TEntry", font=(FONT_FAMILY, FONT_SIZE + 8, "bold"))
    style.configure("TCombobox", fieldbackground=COLORS["input"], foreground=COLORS["text"])
    style.map("TCombobox", fieldbackground=[("readonly", COLORS["input"])])
    style.configure("TCheckbutton", background=COLORS["bg"], foreground=COLORS["text"])
    style.configure("TRadiobutton", background=COLORS["bg"], foreground=COLORS["text"])
    custom_button_bg = COLORS.get("button_bg")
    custom_button_fg = COLORS.get("button_fg")
    button_bg = custom_button_bg or COLORS["panel"]
    button_fg = custom_button_fg or COLORS["text"]
    style.configure("TButton", background=button_bg, foreground=button_fg)
    style.map("TButton", background=[
        ("active", custom_button_bg or COLORS["border"])])
    accent_bg = custom_button_bg or COLORS["primary"]
    style.configure("Accent.TButton", foreground=custom_button_fg or "white",
                    background=accent_bg)
    style.map("Accent.TButton", background=[
        ("active", custom_button_bg or COLORS["button_active"])])
    income_bg = custom_button_bg or COLORS["income"]
    expense_bg = custom_button_bg or COLORS["expense"]
    semantic_button_fg = custom_button_fg or "white"
    style.configure("Income.TButton", foreground=semantic_button_fg, background=income_bg)
    style.map("Income.TButton", background=[
        ("active", custom_button_bg or "#22602A")])
    style.configure("Expense.TButton", foreground=semantic_button_fg, background=expense_bg)
    style.map("Expense.TButton", background=[
        ("active", custom_button_bg or "#9E1F1F")])
    for button_style in ("TButton", "Accent.TButton", "Income.TButton", "Expense.TButton"):
        style.configure(button_style, bordercolor=COLORS["glow"],
                        lightcolor=COLORS["glow"], darkcolor=COLORS["glow"],
                        borderwidth=1, relief="solid")
        style.map(button_style, bordercolor=[
            ("active", COLORS["glow_active"]), ("pressed", COLORS["glow_active"])])

    def apply_native(widget) -> None:
        if isinstance(widget, tk.Listbox):
            options = {"background": COLORS["input"], "foreground": COLORS["text"],
                       "highlightbackground": COLORS["border"],
                       "highlightcolor": COLORS["primary"]}
        elif isinstance(widget, tk.Text):
            options = {"background": COLORS["input"], "foreground": COLORS["text"],
                       "highlightbackground": COLORS["border"],
                       "highlightcolor": COLORS["primary"]}
        elif isinstance(widget, tk.Entry):
            options = {"background": COLORS["input"], "foreground": COLORS["text"],
                       "highlightbackground": COLORS["border"],
                       "highlightcolor": COLORS["primary"]}
        elif isinstance(widget, tk.Spinbox):
            options = {"background": COLORS["input"], "foreground": COLORS["text"],
                       "highlightbackground": COLORS["border"],
                       "highlightcolor": COLORS["primary"],
                       "font": (FONT_FAMILY, FONT_SIZE)}
        else:
            options = None
        if options:
            for option, value in options.items():
                try:
                    widget.configure(**{option: value})
                except tk.TclError:
                    pass
        for child in widget.winfo_children():
            apply_native(child)

    apply_native(root)
    def apply_menu_theme(menu: tk.Menu) -> None:
        menu.configure(background=COLORS["panel"], foreground=COLORS["text"],
                       activebackground=COLORS["primary"], activeforeground="white")
        for index in range(menu.index("end") + 1 if menu.index("end") is not None else 0):
            try:
                submenu = menu.entrycget(index, "menu")
                if submenu:
                    apply_menu_theme(menu.nametowidget(submenu))
            except (tk.TclError, KeyError):
                pass

    try:
        menu_name = root.cget("menu")
        if menu_name:
            apply_menu_theme(root.nametowidget(menu_name))
    except tk.TclError:
        pass


def month_title(month: str) -> str:
    year, mon = map(int, month.split("-"))
    return f"{MONTHS_UA[mon - 1]} {year}"


class MonthSelector(ttk.Frame):
    """Перемикач місяця «◀ Листопад 2026 ▶»."""

    def __init__(self, master, on_change: Callable[[str], None], **kw) -> None:
        super().__init__(master, **kw)
        self.on_change = on_change
        self.month = date.today().strftime("%Y-%m")
        ttk.Button(self, text="◀", width=3, command=lambda: self.shift(-1)).pack(side="left")
        self.label = ttk.Label(self, width=16, anchor="center", style="Title.TLabel")
        self.label.pack(side="left", padx=4)
        ttk.Button(self, text="▶", width=3, command=lambda: self.shift(1)).pack(side="left")
        ttk.Button(self, text="Сьогодні", command=self.reset).pack(side="left", padx=(6, 0))
        self._update_label()

    def _update_label(self) -> None:
        self.label.configure(text=month_title(self.month))

    def shift(self, delta: int) -> None:
        self.set(shift_month(self.month, delta))

    def reset(self) -> None:
        self.set(date.today().strftime("%Y-%m"))

    def set(self, month: str) -> None:
        self.month = month
        self._update_label()
        self.on_change(month)


class StatCard(ttk.Frame):
    """Картка з назвою показника та значенням."""

    def __init__(self, master, title: str, **kw) -> None:
        super().__init__(master, style="Card.TFrame", padding=(14, 10), **kw)
        ttk.Label(self, text=title, style="Card.TLabel").pack(anchor="w")
        self.value = ttk.Label(self, text="—", style="CardValue.TLabel")
        self.value.pack(anchor="w", pady=(4, 0))
        self.hint = ttk.Label(self, text="", style="Card.TLabel")
        self.hint.pack(anchor="w")

    def set(self, value: str, color: str = None, hint: str = "") -> None:
        if color is None:
            color = COLORS["text"]
        self.value.configure(text=value, foreground=color)
        self.hint.configure(text=hint)


class ChartFrame(ttk.Frame):
    """Контейнер для діаграми matplotlib (або повідомлення, якщо бібліотеки немає)."""

    def __init__(self, master, width: float = 5, height: float = 3.2, **kw) -> None:
        super().__init__(master, style="Card.TFrame", padding=4, **kw)
        if HAS_MPL:
            self.figure = Figure(figsize=(width, height), dpi=90, facecolor=COLORS["panel"])
            self.canvas = FigureCanvasTkAgg(self.figure, master=self)
            self.canvas.get_tk_widget().pack(fill="both", expand=True)
        else:
            ttk.Label(self, text="Діаграми недоступні: встановіть пакет matplotlib",
                      style="Card.TLabel").pack(expand=True)

    def pie(self, labels, values, colors, title: str) -> None:
        if not HAS_MPL:
            return
        self.figure.clear()
        self.figure.set_facecolor(COLORS["panel"])
        ax = self.figure.add_subplot(111)
        ax.set_facecolor(COLORS["panel"])
        ax.title.set_color(COLORS["text"])
        if values:
            wedges, _ = ax.pie(values, colors=colors, startangle=90,
                               wedgeprops={"width": 0.42, "edgecolor": "white"})
            total = sum(values)
            legend = [f"{l} — {v * 100 / total:.0f}%" for l, v in zip(labels, values)]
            ax.legend(wedges, legend, loc="center left", bbox_to_anchor=(1.0, 0.5),
                      frameon=False, fontsize=9)
        else:
            ax.text(0.5, 0.5, "Немає даних", ha="center", va="center", color="#888")
            ax.axis("off")
        ax.set_title(title, fontsize=11, fontweight="bold")
        self.figure.tight_layout()
        self.canvas.draw_idle()

    def bars(self, labels, incomes, expenses, title: str) -> None:
        if not HAS_MPL:
            return
        self.figure.clear()
        self.figure.set_facecolor(COLORS["panel"])
        ax = self.figure.add_subplot(111)
        ax.set_facecolor(COLORS["panel"])
        ax.title.set_color(COLORS["text"])
        ax.tick_params(axis="x", colors=COLORS["muted"])
        ax.tick_params(axis="y", colors=COLORS["muted"])
        for spine in ax.spines.values():
            spine.set_edgecolor(COLORS["border"])
        x = range(len(labels))
        ax.bar([i - 0.2 for i in x], incomes, width=0.4, color=COLORS["income"], label="Доходи")
        ax.bar([i + 0.2 for i in x], expenses, width=0.4, color=COLORS["expense"],
               label="Витрати")
        ax.set_xticks(list(x))
        ax.set_xticklabels(labels, fontsize=9)
        ax.tick_params(axis="y", labelsize=9)
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(axis="y", alpha=0.3)
        ax.legend(frameon=False, fontsize=9)
        ax.set_title(title, fontsize=11, fontweight="bold")
        self.figure.tight_layout()
        self.canvas.draw_idle()


def make_tree(master, columns: list[tuple[str, str, int, str]], height: int = 12) -> ttk.Treeview:
    """Створює таблицю Treeview зі смугою прокручування.

    columns: (ідентифікатор, заголовок, ширина, вирівнювання 'w'|'e'|'center').
    """
    frame = ttk.Frame(master)
    tree = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings",
                        height=height, selectmode="browse")

    def clear_selection_on_blank(event) -> None:
        if tree.identify_region(event.x, event.y) == "nothing":
            selected = tree.selection()
            if selected:
                tree.selection_remove(*selected)

    tree.bind("<ButtonPress-1>", clear_selection_on_blank, add="+")
    for cid, title, width, anchor in columns:
        tree.heading(cid, text=title)
        tree.column(cid, width=width, anchor=anchor, stretch=cid == columns[-1][0])
    scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=scroll.set)
    tree.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")
    tree.container = frame  # type: ignore[attr-defined]
    tree.tag_configure("income", foreground=COLORS["income"])
    tree.tag_configure("expense", foreground=COLORS["expense"])
    tree.tag_configure("warning", background=COLORS["warning_bg"])
    tree.tag_configure("exceeded", background=COLORS["exceeded_bg"])
    tree.tag_configure("archived", foreground=COLORS["muted"])
    return tree


def progress_text(percent: float, width: int = 10) -> str:
    """Текстовий індикатор заповнення: ███████░░░."""
    filled = max(0, min(width, round(percent / 100 * width)))
    return "█" * filled + "░" * (width - filled)
