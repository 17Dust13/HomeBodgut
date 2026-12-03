"""Допоміжні віджети: стилі, перемикач місяця, картки показників, діаграми."""

from __future__ import annotations

import sys
import tkinter as tk
import json
import re
from datetime import date
from tkinter import ttk
from typing import Callable

from PIL import Image, ImageDraw, ImageTk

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
        "bg": "#F3F6F7", "panel": "#FFFFFF", "hero_bg": "#E7F1EF",
        "primary": "#356F73", "income": "#327A66", "income_active": "#286552",
        "expense": "#B9605D", "expense_active": "#994D4A", "warning": "#9B722F",
        "muted": "#68777D", "border": "#DFE7E7", "text": "#243237",
        "input": "#FBFCFC", "warning_bg": "#F8F1E2", "exceeded_bg": "#F8EAE8",
        "button_active": "#2B5B5F",
    },
    "dark": {
        "bg": "#20272A", "panel": "#293235", "hero_bg": "#303F40",
        "primary": "#78AAA3", "income": "#77B49A", "income_active": "#61977F",
        "expense": "#D5867D", "expense_active": "#BB7069", "warning": "#D5B276",
        "muted": "#A4B2B4", "border": "#3B484A", "text": "#EDF3F2",
        "input": "#252E31", "warning_bg": "#443D2E", "exceeded_bg": "#493434",
        "button_active": "#628F8A",
    },
    "pink": {
        "bg": "#FAF4F5", "panel": "#FFFFFF", "hero_bg": "#F4E8EC",
        "primary": "#A45F78", "income": "#4B806D", "income_active": "#3B6958",
        "expense": "#B96468", "expense_active": "#9A4F55", "warning": "#967143",
        "muted": "#806D73", "border": "#E9DDE0", "text": "#392F33",
        "input": "#FFFCFC", "warning_bg": "#F5EFE1", "exceeded_bg": "#F5E5E5",
        "button_active": "#865066",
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


def _configure_spaced_notebook_tabs(root: tk.Tk, style: ttk.Style) -> None:
    images = getattr(root, "_homebudget_notebook_tab_images", None)
    if images is None:
        normal = ImageTk.PhotoImage(_notebook_tab_image(COLORS["panel"]), master=root)
        selected = ImageTk.PhotoImage(_notebook_tab_image(COLORS["primary"]), master=root)
        style.element_create(
            "HomeBudget.SpacedNotebookTab", "image", normal, ("selected", selected),
            border=(18, 12, 18, 12), sticky="nswe")
        images = (normal, selected)
        setattr(root, "_homebudget_notebook_tab_images", images)
    else:
        normal, selected = images
        normal.paste(_notebook_tab_image(COLORS["panel"]))
        selected.paste(_notebook_tab_image(COLORS["primary"]))
    style.layout("TNotebook.Tab", [
        ("HomeBudget.SpacedNotebookTab", {"sticky": "nswe", "children": [
            ("Notebook.padding", {"side": "top", "sticky": "nswe", "children": [
                ("Notebook.label", {"side": "top", "sticky": ""}),
            ]}),
        ]}),
    ])


def _notebook_tab_image(color: str) -> Image.Image:
    image = Image.new("RGBA", (48, 40), (0, 0, 0, 0))
    ImageDraw.Draw(image).rounded_rectangle((6, 0, 41, 39), radius=12, fill=color)
    return image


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
    style.configure("Card.TFrame", background=COLORS["panel"], relief="flat", borderwidth=0)
    style.configure("FeaturedCard.TFrame", background=COLORS["hero_bg"],
                    relief="flat", borderwidth=0)
    style.configure("TLabel", background=COLORS["bg"])
    style.configure("Card.TLabel", background=COLORS["panel"], foreground=COLORS["muted"])
    style.configure("FeaturedCard.TLabel", background=COLORS["hero_bg"],
                    foreground=COLORS["muted"])
    style.configure("CardValue.TLabel", background=COLORS["panel"],
                    foreground=COLORS["text"], font=(FONT_FAMILY, FONT_SIZE + 7, "bold"))
    style.configure("FeaturedCardValue.TLabel", background=COLORS["hero_bg"],
                    foreground=COLORS["text"], font=(FONT_FAMILY, FONT_SIZE + 8, "bold"))
    style.configure("Header.TLabel", font=(FONT_FAMILY, FONT_SIZE + 5, "bold"),
                    background=COLORS.get("header_bg", COLORS["primary"]), foreground="white")
    style.configure("HeaderSub.TLabel", font=(FONT_FAMILY, FONT_SIZE),
                    background=COLORS.get("header_bg", COLORS["primary"]), foreground="white")
    style.configure("Header.TFrame", background=COLORS.get("header_bg", COLORS["primary"]))
    style.configure("HeaderSectionTitle.TLabel",
                    font=(FONT_FAMILY, max(8, FONT_SIZE - 2), "bold"),
                    background=COLORS.get("header_bg", COLORS["primary"]),
                    foreground="#DCEBEE")
    style.configure("HeaderValue.TLabel", font=(FONT_FAMILY, FONT_SIZE, "bold"),
                    background=COLORS.get("header_bg", COLORS["primary"]),
                    foreground="white")
    style.configure("HeaderSeparator.TSeparator",
                    background="#8AB0B2")
    style.configure("Title.TLabel", font=(FONT_FAMILY, FONT_SIZE + 2, "bold"))
    style.configure("Section.TLabel", background=COLORS["panel"], foreground=COLORS["text"],
                    font=(FONT_FAMILY, FONT_SIZE + 1, "bold"))
    style.configure("Error.TLabel", foreground=COLORS["expense"])
    style.configure("Status.TLabel", foreground=COLORS["muted"], padding=(8, 3))
    style.configure("TNotebook", background=COLORS["bg"], borderwidth=0,
                    tabmargins=(2, 6, 2, 0))
    style.configure("TNotebook.Tab", padding=(18, 10), background=COLORS["panel"],
                    foreground=COLORS["text"], font=(FONT_FAMILY, FONT_SIZE, "bold"))
    _configure_spaced_notebook_tabs(root, style)
    style.map("TNotebook.Tab",
              background=[("selected", COLORS["primary"])],
              foreground=[("selected", "white")])
    style.configure("Treeview", rowheight=32, fieldbackground=COLORS["input"],
                    background=COLORS["input"], foreground=COLORS["text"], font=base_font)
    style.configure("Treeview.Heading", background=COLORS["panel"],
                    foreground=COLORS["muted"], font=(FONT_FAMILY, FONT_SIZE, "bold"),
                    padding=(9, 7))
    style.map("Treeview", background=[("selected", COLORS["primary"])],
              foreground=[("selected", "white")])
    style.configure("TEntry", fieldbackground=COLORS["input"], foreground=COLORS["text"])
    style.configure("CalculatorDisplay.TEntry", font=(FONT_FAMILY, FONT_SIZE + 8, "bold"))
    style.configure("CalculatorImage.TLabel", background=COLORS["panel"],
                    foreground=COLORS["muted"])
    style.configure("TCombobox", fieldbackground=COLORS["input"], foreground=COLORS["text"])
    style.map("TCombobox", fieldbackground=[("readonly", COLORS["input"])])
    style.configure("TCheckbutton", background=COLORS["bg"], foreground=COLORS["text"])
    style.configure("TRadiobutton", background=COLORS["bg"], foreground=COLORS["text"])
    custom_button_bg = COLORS.get("button_bg")
    custom_button_fg = COLORS.get("button_fg")
    button_bg = custom_button_bg or COLORS["panel"]
    button_fg = custom_button_fg or COLORS["text"]
    style.configure("TButton", background=button_bg, foreground=button_fg,
                    padding=(11, 6))
    style.map("TButton", background=[
        ("active", custom_button_bg or COLORS["border"])])
    accent_bg = custom_button_bg or COLORS["primary"]
    style.configure("Accent.TButton", foreground=custom_button_fg or "white",
                    background=accent_bg, padding=(12, 7))
    style.map("Accent.TButton", background=[
        ("active", custom_button_bg or COLORS["button_active"])])
    income_bg = custom_button_bg or COLORS["income"]
    expense_bg = custom_button_bg or COLORS["expense"]
    semantic_button_fg = custom_button_fg or "white"
    style.configure("Income.TButton", foreground=semantic_button_fg, background=income_bg,
                    padding=(12, 7))
    style.map("Income.TButton", background=[
        ("active", custom_button_bg or COLORS["income_active"])])
    style.configure("Expense.TButton", foreground=semantic_button_fg, background=expense_bg,
                    padding=(12, 7))
    style.map("Expense.TButton", background=[
        ("active", custom_button_bg or COLORS["expense_active"])])
    for button_style in ("TButton", "Accent.TButton", "Income.TButton", "Expense.TButton"):
        style.configure(button_style, bordercolor=COLORS["border"],
                        lightcolor=COLORS["panel"], darkcolor=COLORS["border"],
                        borderwidth=1, relief="flat")
        style.map(button_style, bordercolor=[
            ("active", COLORS["primary"]), ("pressed", COLORS["primary"])])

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
        featured = kw.pop("featured", False)
        super().__init__(
            master, style="FeaturedCard.TFrame" if featured else "Card.TFrame",
            padding=(18, 14), **kw)
        label_style = "FeaturedCard.TLabel" if featured else "Card.TLabel"
        value_style = "FeaturedCardValue.TLabel" if featured else "CardValue.TLabel"
        ttk.Label(self, text=title, style=label_style).pack(anchor="w")
        self.value = ttk.Label(self, text="—", style=value_style)
        self.value.pack(anchor="w", pady=(4, 0))
        self.hint = ttk.Label(self, text="", style=label_style)
        self.hint.pack(anchor="w")

    def set(self, value: str, color: str = None, hint: str = "") -> None:
        if color is None:
            color = COLORS["text"]
        self.value.configure(text=value, foreground=color)
        self.hint.configure(text=hint)


class ChartFrame(ttk.Frame):
    """Контейнер для діаграми matplotlib (або повідомлення, якщо бібліотеки немає)."""

    def __init__(self, master, width: float = 5, height: float = 3.2, **kw) -> None:
        super().__init__(master, style="Card.TFrame", padding=10, **kw)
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
                               wedgeprops={"width": 0.42, "edgecolor": COLORS["panel"],
                                           "linewidth": 1.5})
            total = sum(values)
            legend = [f"{l} — {v * 100 / total:.0f}%" for l, v in zip(labels, values)]
            legend_artist = ax.legend(
                wedges, legend, loc="center left", bbox_to_anchor=(1.0, 0.5),
                frameon=False, fontsize=10)
            for text in legend_artist.get_texts():
                text.set_color(COLORS["text"])
        else:
            ax.text(0.5, 0.5, "Немає даних", ha="center", va="center",
                    color=COLORS["muted"])
            ax.axis("off")
        ax.set_title(title, fontsize=12, fontweight="bold", color=COLORS["text"])
        self.figure.subplots_adjust(left=0.03, right=0.72, top=0.9, bottom=0.08)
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
        ax.grid(axis="y", alpha=0.45, color=COLORS["border"])
        legend = ax.legend(frameon=False, fontsize=10)
        for text in legend.get_texts():
            text.set_color(COLORS["text"])
        ax.set_title(title, fontsize=12, fontweight="bold", color=COLORS["text"])
        self.figure.subplots_adjust(left=0.1, right=0.98, top=0.88, bottom=0.18)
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
