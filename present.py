"""Tkinter interface for contextual drink recommendations."""

from __future__ import annotations

import csv
import ctypes
import math
import os
import random
import sqlite3
import tkinter as tk
import webbrowser
from collections import deque
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, ttk

from beverage_core import (
    CAPACITY_FILTERS,
    CsvImportError,
    Drink,
    DrinkRepository,
    caffeine_intake_level,
    eligible_drinks,
    format_caffeine_range,
    import_drink_file,
    rank_eligible_drinks,
    time_period_for,
)


class _NativePoint(ctypes.Structure):
    _fields_ = (("x", ctypes.c_int32), ("y", ctypes.c_int32))


class _NativeMessage(ctypes.Structure):
    _fields_ = (
        ("window", ctypes.c_void_p),
        ("message", ctypes.c_uint32),
        ("wparam", ctypes.c_size_t),
        ("lparam", ctypes.c_ssize_t),
        ("time", ctypes.c_uint32),
        ("point", _NativePoint),
    )


APP_VERSION = "1.5.28"
CHANGELOG = (
    (
        APP_VERSION,
        "提升推薦與資料匯入效能",
        (
            "批次寫入飲品資料，減少匯入資料庫時的 SQL 查詢。",
            "條件未變更時重用飲品篩選與排序結果。",
        ),
    ),
    (
        "1.5.27",
        "簡化價格範圍版面",
        ("簡化價格範圍欄位裝飾，並保留推薦卡上的單杯咖啡因提示。",),
    ),
    (
        "1.5.26",
        "調整推薦條件與價格範圍",
        ("更新推薦條件區的咖啡因提示與最低、最高價格欄位版面。",),
    ),
    (
        "1.5.25",
        "取消每日咖啡因上限並加入單杯攝取提示",
        (
            "移除每日咖啡因上限設定與推薦限制。",
            "依每杯咖啡因含量以綠、黃、紅標示攝取提示。",
        ),
    ),
    (
        "1.5.24",
        "補上龍角飲品情境標籤",
        ("資料缺少情境標籤的飲品會依品名與類別推定分類，並可套用情境篩選。",),
    ),
    (
        "1.5.23",
        "新增彩蛋",
        ("彩蛋就是秘密，不告訴你。",),
    ),
    (
        "1.5.22",
        "條件篩選改回美化下拉選單",
        ("恢復使用下拉式條件篩選，並調整欄位的留白、配色與操作提示。",),
    ),
    (
        "1.5.21",
        "新增日記刪除與按鈕式條件篩選",
        (
            "可刪除選取的飲品日記或清空全部紀錄，並在操作前確認。",
            "將情境、時段、營養偏好與容量改為可直接點選的選項按鈕。",
        ),
    ),
    (
        "1.5.20",
        "飲品日記改為按需展開",
        ("將最近飲品日記收在可展開的按鈕中，預設收合以節省主畫面空間。",),
    ),
    (
        "1.5.19",
        "卡片記錄按鈕改為淺紫色",
        ("將推薦卡片上的「記錄這杯」按鈕調整為淺紫色。",),
    ),
    (
        "1.5.18",
        "簡化飲品記錄操作",
        ("移除隨機選擇與記錄選取飲品按鈕，保留推薦卡片上的單杯記錄功能。",),
    ),
    (
        "1.5.17",
        "穩定推薦卡片並調整推薦按鈕位置",
        ("固定推薦卡片版面，避免切換推薦時跳動；將重新推薦按鈕移至推薦條件區。",),
    ),
    (
        "1.5.16",
        "全介面調整為淺粉色系",
        ("統一主背景、條件區、表格、輸入欄位與按鈕色彩，採用更柔和的粉色主題。",),
    ),
    (
        "1.5.15",
        "推薦卡片改為粉色系",
        ("將推薦飲品卡片、資訊區塊與記錄按鈕調整為柔和粉色主題。",),
    ),
    (
        "1.5.14",
        "改版推薦飲品卡片",
        ("以自適應卡片呈現飲品資訊，新增單杯記錄按鈕並改善小視窗閱讀。",),
    ),
    (
        "1.5.13",
        "新增品牌條件與視窗觸控捲動",
        ("推薦可依品牌篩選；更新日誌與飲品資料庫支援觸控板上下滑動。",),
    ),
    (
        "1.5.12",
        "提升推薦與資料庫瀏覽效能",
        ("重用已載入的飲品資料，減少重複篩選與排序工作。",),
    ),
    (
        "1.5.11",
        "修正原生觸控板訊息處理",
        ("將 Windows 滾輪訊息排入 Tk 事件迴圈處理，避免掛鉤回呼中直接呼叫 Tk。",),
    ),
    (
        "1.5.10",
        "觸控板捲動不受游標位置限制",
        ("程式位於前景時，即使游標不在程式視窗內也可使用觸控板上下捲動。",),
    ),
    (
        "1.5.9",
        "支援 Windows 指標滾輪事件",
        ("在程式訊息佇列接收觸控板指標滾輪與一般滑鼠滾輪事件。",),
    ),
    (
        "1.5.8",
        "診斷 Windows 原生滾動訊號",
        ("加入原生滾動訊號診斷，確認觸控板事件是否送達程式。",),
    ),
    (
        "1.5.7",
        "支援 Windows 原生觸控板捲動",
        ("加入 Windows 原生滾輪監聽，並在程式關閉時解除。",),
    ),
    (
        "1.5.6",
        "加入觸控板事件診斷提示",
        ("診斷 Tk 是否收到觸控板滾動事件。",),
    ),
    (
        "1.5.5",
        "修正觸控板滾動被表格攔截",
        ("在表格預設事件前接收觸控板滾動，表格到邊界時接續捲動主畫面。",),
    ),
    (
        "1.5.4",
        "支援觸控板捲動",
        ("改善觸控板上下滑動支援，並可在表格無法繼續捲動時帶動主畫面。",),
    ),
    (
        "1.5.3",
        "支援觸控板捲動",
        ("加入小幅度滾輪與跨平台捲動事件支援。",),
    ),
    (
        "1.5.2",
        "更新日誌連結完整顯示",
        ("將製作人 IG 移至標題列，縮小視窗時仍清楚顯示。",),
    ),
    (
        "1.5.1",
        "修正捲動畫面時日記區塊伸縮",
        ("固定推薦區依內容顯示，避免日記區塊因視窗高度變化而被拉長。",),
    ),
    (
        "1.5.0",
        "支援視窗縮放與小螢幕瀏覽",
        ("視窗較窄時自動重排推薦條件、調整推薦表格欄寬，主畫面可垂直捲動。",),
    ),
    (
        "1.4.1",
        "推薦條件欄位間距調整",
        ("拉開容量與價格範圍欄位的距離，讓條件區更清楚好讀。",),
    ),
    (
        "1.4.0",
        "新增製作人 IG 連結與價格範圍",
        (
            "更新日誌角落新增製作人 Instagram 快速連結。",
            "推薦條件新增最低與最高價格範圍，會自動儲存並排除未標價飲品。",
        ),
    ),
    (
        "1.3.0",
        "新增得正資料庫並改用內建品牌資料",
        (
            "加入得正飲品資料，並隨程式載入龍角、清心與得正內建資料庫。",
            "移除自行匯入飲品資料及匯出範本的操作。",
        ),
    ),
    (
        "1.2.0",
        "飲品日誌詳情與介面優化",
        (
            "將最近飲品日記改為表格，顯示時間、品牌、品項、容量、咖啡因與選擇方式。",
            "點選品項可查看營養與記錄詳情，並新增無日記時的提示。",
        ),
    ),
    (
        "1.1.0",
        "容量篩選與版本資訊",
        (
            "新增大/L、M、未標示容量條件，並自動儲存選擇。",
            "新增版本號與更新日誌檢視。",
        ),
    ),
    (
        "1.0.0",
        "初始版本",
        (
            "提供情境飲品推薦、咖啡因管理、資料庫檢視與飲品日記。",
        ),
    ),
)
_BUILTIN_CATALOG_FILES = (
    "龍角飲品.csv",
    "飲品資料庫 - 清心.csv",
    "飲品資料庫 - 得正.csv",
)
_CONTEXT_UNLIMITED = "不限"
_BRAND_UNLIMITED = "不限"
_APP_BG = "#FFF5F8"
_PANEL_BG = "#FFFBFC"
_PANEL_BORDER = "#F4DDE5"
_FIELD_BG = "#FFFFFF"
_PINK_LIGHT = "#FFF0F4"
_PINK_HIGHLIGHT = "#FCE8EE"
_PINK_PRIMARY = "#E7ADC0"
_PINK_ACTIVE = "#D991AC"
_PINK_ACCENT = "#A94F6E"
_PINK_TEXT = "#563C46"
_PINK_MUTED = "#866F79"
_RECOMMENDATION_CARD_BG = _PANEL_BG
_RECOMMENDATION_METRIC_BG = _PINK_LIGHT
_RECOMMENDATION_BORDER = "#F1D3DE"
_RECOMMENDATION_SELECTED_BORDER = _PINK_ACTIVE
_RECOMMENDATION_ACCENT_BG = _PINK_HIGHLIGHT
_RECOMMENDATION_ACCENT = _PINK_ACCENT
_RECOMMENDATION_BUTTON = "#EDE4F7"
_RECOMMENDATION_BUTTON_ACTIVE = "#DCCCED"
_RECOMMENDATION_TEXT = _PINK_TEXT
_RECOMMENDATION_MUTED = _PINK_MUTED
_STATUS_SUCCESS = _PINK_ACCENT
_STATUS_ERROR = "#B7435C"
_CAFFEINE_LEVEL_COLORS = {
    "green": ("#E6F3E9", "#28734A"),
    "yellow": ("#FFF2CC", "#936200"),
    "red": ("#FBE5E7", "#B43E4A"),
    "unknown": (_RECOMMENDATION_METRIC_BG, _RECOMMENDATION_TEXT),
}
_CAFFEINE_LEVEL_LABELS = {
    "green": "綠色・低",
    "yellow": "黃色・中",
    "red": "紅色・高",
    "unknown": "未標示・無法判定",
}
_TIME_OPTIONS = {
    "依目前時間": None,
    "早上": "morning",
    "中午": "midday",
    "下午": "afternoon",
    "晚上": "evening",
    "深夜": "late_night",
    "不限": "afternoon",
}
_TIME_LABELS = {
    "morning": "早上",
    "midday": "中午",
    "afternoon": "下午",
    "evening": "晚上",
    "late_night": "深夜",
}
_PREFERENCE_OPTIONS = {
    "均衡": "balanced",
    "低熱量優先": "lower_calories",
    "低糖優先": "lower_sugar",
}


def default_database_path() -> Path:
    data_directory = os.environ.get("LOCALAPPDATA")
    if data_directory:
        directory = Path(data_directory) / "DrinkPairing"
    else:
        directory = Path.home() / ".drink_pairing"
    directory.mkdir(parents=True, exist_ok=True)
    return directory / "drinks.sqlite3"


class BeverageApp:
    def __init__(self, root: tk.Tk, repository: DrinkRepository):
        self.root = root
        self.repository = repository
        self._catalog_drinks: list[Drink] = []
        self._listed_drinks: dict[str, Drink] = {}
        self._selected_drink_id: str | None = None
        self._recommendation_cards: list[tk.Frame] = []
        self._recommendation_card_data: list[dict[str, tk.Widget]] = []
        self._recommendation_card_ids: list[str | None] = [None, None, None]
        self._recommendation_card_count = 0
        self._recommendation_columns: int | None = None
        self._recommendation_laid_out_count = -1
        self._recommendation_offset = 0
        self._recommendation_cache_key: tuple[object, ...] | None = None
        self._recommendation_cache_value: tuple[list[Drink], list[Drink]] | None = None
        self._price_easter_egg_visible = False
        self._diary_open = False
        self._database_window: tk.Toplevel | None = None
        self._database_tree: ttk.Treeview | None = None
        self._database_search_var: tk.StringVar | None = None
        self._database_count_label: ttk.Label | None = None
        self._database_drinks: list[Drink] = []
        self._diary_entries: dict[str, sqlite3.Row] = {}
        self._changelog_window: tk.Toplevel | None = None
        self._changelog_text: tk.Text | None = None
        self._condition_autosave_enabled = False
        self._price_save_after_id: str | None = None
        self._compact_settings: bool | None = None
        self._scroll_bindtag = f"MainPageScroll_{id(self)}"
        self._native_user32: ctypes.CDLL | None = None
        self._native_message_hook: int | None = None
        self._native_message_callback: object | None = None
        self._native_scroll_events: deque[tuple[int, int, int]] = deque()
        self._native_scroll_after_id: str | None = None
        self.root.title(f"飲品搭配與咖啡因 v{APP_VERSION}")
        initial_width = min(1020, max(680, self.root.winfo_screenwidth() - 80))
        initial_height = min(780, max(500, self.root.winfo_screenheight() - 120))
        self.root.geometry(f"{initial_width}x{initial_height}")
        self.root.minsize(680, 500)
        self.root.configure(bg=_APP_BG)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self._build_interface()
        self._install_scroll_bindings()
        self._install_windows_scroll_message_hook()
        self._load_builtin_catalogs()
        self._refresh_catalog()
        self._restore_recommendation_preferences()
        self.context_var.trace_add("write", self._save_recommendation_preferences)
        self.time_var.trace_add("write", self._save_recommendation_preferences)
        self.preference_var.trace_add("write", self._save_recommendation_preferences)
        self.brand_var.trace_add("write", self._save_recommendation_preferences)
        self.capacity_var.trace_add("write", self._save_recommendation_preferences)
        self.min_price_var.trace_add("write", self._schedule_price_save)
        self.max_price_var.trace_add("write", self._schedule_price_save)
        self._condition_autosave_enabled = True
        self._refresh_recommendations()
        self._refresh_diary()

    def _build_interface(self) -> None:
        style = ttk.Style(self.root)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure(
            ".",
            background=_APP_BG,
            foreground=_PINK_TEXT,
            font=("Microsoft JhengHei", 9),
        )
        style.configure("TFrame", background=_APP_BG)
        style.configure("TLabel", background=_APP_BG, foreground=_PINK_TEXT)
        style.configure(
            "TLabelframe",
            background=_APP_BG,
            bordercolor=_PANEL_BORDER,
        )
        style.configure(
            "TLabelframe.Label",
            background=_APP_BG,
            foreground=_PINK_ACCENT,
        )
        style.configure(
            "TButton",
            background=_PINK_HIGHLIGHT,
            foreground=_PINK_ACCENT,
            bordercolor=_PANEL_BORDER,
            focuscolor=_PINK_PRIMARY,
            padding=(10, 5),
        )
        style.configure(
            "Danger.TButton",
            background=_PINK_LIGHT,
            foreground=_STATUS_ERROR,
            bordercolor=_PANEL_BORDER,
            padding=(10, 5),
        )
        style.map(
            "TButton",
            background=[("pressed", _PINK_PRIMARY), ("active", _PINK_LIGHT)],
            foreground=[("disabled", _PINK_MUTED)],
        )
        style.configure(
            "TEntry",
            fieldbackground=_FIELD_BG,
            foreground=_PINK_TEXT,
            insertcolor=_PINK_ACCENT,
            bordercolor=_PANEL_BORDER,
        )
        style.configure(
            "Price.TEntry",
            fieldbackground=_PANEL_BG,
            foreground=_PINK_TEXT,
            insertcolor=_PINK_ACCENT,
            bordercolor=_PANEL_BORDER,
            padding=(7, 5),
            relief="flat",
        )
        style.configure(
            "TCombobox",
            fieldbackground=_FIELD_BG,
            foreground=_PINK_TEXT,
            background=_PINK_HIGHLIGHT,
            arrowcolor=_PINK_ACCENT,
            bordercolor=_PANEL_BORDER,
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", _FIELD_BG), ("disabled", _PINK_LIGHT)],
            selectbackground=[("readonly", _PINK_HIGHLIGHT)],
            selectforeground=[("readonly", _PINK_TEXT)],
        )
        style.configure(
            "Filter.TCombobox",
            padding=(10, 7),
            fieldbackground=_PANEL_BG,
            foreground=_PINK_TEXT,
            background=_PINK_HIGHLIGHT,
            arrowcolor=_PINK_ACCENT,
            bordercolor=_PANEL_BORDER,
            relief="flat",
        )
        style.map(
            "Filter.TCombobox",
            fieldbackground=[("readonly", _PANEL_BG), ("disabled", _PINK_LIGHT)],
            selectbackground=[("readonly", _PINK_HIGHLIGHT)],
            selectforeground=[("readonly", _PINK_TEXT)],
        )
        style.configure(
            "TScrollbar",
            background=_PINK_HIGHLIGHT,
            troughcolor=_PINK_LIGHT,
            arrowcolor=_PINK_ACCENT,
            bordercolor=_PANEL_BORDER,
        )
        style.configure(
            "Treeview",
            rowheight=28,
            background=_FIELD_BG,
            fieldbackground=_FIELD_BG,
            foreground=_PINK_TEXT,
        )
        style.map(
            "Treeview",
            background=[("selected", _PINK_HIGHLIGHT)],
            foreground=[("selected", _PINK_TEXT)],
        )
        style.configure(
            "Treeview.Heading",
            background=_PINK_HIGHLIGHT,
            foreground=_PINK_ACCENT,
            bordercolor=_PANEL_BORDER,
        )
        style.map("Treeview.Heading", background=[("active", _PINK_LIGHT)])
        style.configure(
            "Title.TLabel",
            background=_APP_BG,
            foreground=_PINK_TEXT,
            font=("Microsoft JhengHei", 20, "bold"),
        )
        style.configure(
            "Section.TLabelframe.Label",
            background=_APP_BG,
            foreground=_PINK_ACCENT,
            font=("Microsoft JhengHei", 11, "bold"),
        )
        style.configure(
            "Diary.Treeview",
            font=("Microsoft JhengHei", 9),
            rowheight=30,
        )
        style.configure(
            "Diary.Treeview.Heading",
            font=("Microsoft JhengHei", 9, "bold"),
        )

        content = ttk.Frame(self.root)
        content.pack(fill="both", expand=True)
        self.page_canvas = tk.Canvas(
            content, background=_APP_BG, borderwidth=0, highlightthickness=0
        )
        page_scrollbar = ttk.Scrollbar(
            content, orient="vertical", command=self.page_canvas.yview
        )
        self.page_canvas.configure(yscrollcommand=page_scrollbar.set)
        page_scrollbar.pack(side="right", fill="y")
        self.page_canvas.pack(side="left", fill="both", expand=True)
        page = ttk.Frame(self.page_canvas, padding=18)
        page_window = self.page_canvas.create_window((0, 0), window=page, anchor="nw")
        page.bind(
            "<Configure>",
            lambda _event: self.page_canvas.configure(
                scrollregion=self.page_canvas.bbox("all")
            ),
        )
        self.page_canvas.bind(
            "<Configure>",
            lambda event: self.page_canvas.itemconfigure(
                page_window, width=event.width
            ),
        )
        header = ttk.Frame(page)
        header.pack(fill="x")
        ttk.Label(header, text="今天想喝什麼？", style="Title.TLabel").pack(side="left")
        ttk.Button(
            header,
            text=f"v{APP_VERSION} 更新日誌",
            command=self._open_changelog_view,
        ).pack(side="right", pady=(6, 0))
        ttk.Label(
            page,
            text="依情境、時段、品牌、容量、價格與營養偏好，從內建品牌資料庫挑選飲品。",
        ).pack(anchor="w", pady=(2, 14))

        data_bar = ttk.Frame(page)
        data_bar.pack(fill="x", pady=(0, 12))
        ttk.Button(data_bar, text="查看飲品資料庫", command=self._open_database_view).pack(
            side="left"
        )
        self.catalog_label = ttk.Label(data_bar, text="")
        self.catalog_label.pack(side="right")

        settings = ttk.LabelFrame(page, text="推薦條件", style="Section.TLabelframe", padding=12)
        settings.pack(fill="x", pady=(0, 12))
        self.context_var = tk.StringVar(value=_CONTEXT_UNLIMITED)
        self.time_var = tk.StringVar(value="依目前時間")
        self.preference_var = tk.StringVar(value="均衡")
        self.brand_var = tk.StringVar(value=_BRAND_UNLIMITED)
        self.capacity_var = tk.StringVar(value="不限")
        self.min_price_var = tk.StringVar()
        self.max_price_var = tk.StringVar()

        self.context_label = ttk.Label(settings, text="情境")
        self.context_label.grid(row=0, column=0, sticky="w")
        self.context_box = ttk.Combobox(
            settings,
            textvariable=self.context_var,
            state="readonly",
            width=18,
            style="Filter.TCombobox",
        )
        self.context_box.grid(row=1, column=0, padx=(0, 12), sticky="ew")

        self.time_label = ttk.Label(settings, text="時段")
        self.time_label.grid(row=0, column=1, sticky="w")
        self.time_box = ttk.Combobox(
            settings,
            textvariable=self.time_var,
            values=tuple(_TIME_OPTIONS),
            state="readonly",
            width=14,
            style="Filter.TCombobox",
        )
        self.time_box.grid(row=1, column=1, padx=(0, 12), sticky="ew")

        self.preference_label = ttk.Label(settings, text="營養偏好")
        self.preference_label.grid(row=0, column=2, sticky="w")
        self.preference_box = ttk.Combobox(
            settings,
            textvariable=self.preference_var,
            values=tuple(_PREFERENCE_OPTIONS),
            state="readonly",
            width=14,
            style="Filter.TCombobox",
        )
        self.preference_box.grid(row=1, column=2, padx=(0, 12), sticky="ew")

        self.brand_label = ttk.Label(settings, text="品牌")
        self.brand_label.grid(row=2, column=0, sticky="w", pady=(8, 0))
        self.brand_box = ttk.Combobox(
            settings,
            textvariable=self.brand_var,
            values=(_BRAND_UNLIMITED,),
            state="readonly",
            width=14,
            style="Filter.TCombobox",
        )
        self.brand_box.grid(row=3, column=0, padx=(0, 12), sticky="ew")

        self.capacity_label = ttk.Label(settings, text="容量")
        self.capacity_label.grid(row=2, column=1, sticky="w", pady=(8, 0))
        self.capacity_box = ttk.Combobox(
            settings,
            textvariable=self.capacity_var,
            values=CAPACITY_FILTERS,
            state="readonly",
            width=14,
            style="Filter.TCombobox",
        )
        self.capacity_box.grid(row=3, column=1, padx=(0, 12), sticky="ew")

        self.price_label = ttk.Label(settings, text="價格範圍（NT$；留白不限）")
        self.price_label.grid(
            row=2, column=2, sticky="w", padx=(12, 0), pady=(8, 0)
        )
        self.price_frame = tk.Frame(
            settings,
            background=_PINK_LIGHT,
            bd=0,
            padx=10,
            pady=8,
        )
        self.price_frame.grid(
            row=3, column=2, columnspan=2, padx=(12, 0), sticky="ew"
        )
        self.price_min_group = tk.Frame(
            self.price_frame,
            background=_PINK_LIGHT,
            bd=0,
        )
        self.price_min_group.pack(side="left")
        tk.Label(
            self.price_min_group,
            text="最低",
            background=_PINK_LIGHT,
            foreground=_PINK_ACCENT,
            font=("Microsoft JhengHei", 9, "bold"),
        ).pack(anchor="w", pady=(0, 4))
        self.min_price_field = tk.Frame(
            self.price_min_group, background=_PINK_LIGHT, bd=0
        )
        self.min_price_field.pack()
        tk.Label(
            self.min_price_field,
            text="NT$",
            background=_PINK_LIGHT,
            foreground=_PINK_MUTED,
            font=("Microsoft JhengHei", 9),
        ).pack(side="left", padx=(0, 5))
        self.min_price_entry = ttk.Entry(
            self.min_price_field,
            textvariable=self.min_price_var,
            width=9,
            justify="center",
            style="Price.TEntry",
        )
        self.min_price_entry.pack(side="left")

        tk.Label(
            self.price_frame,
            text="至",
            background=_PINK_LIGHT,
            foreground=_PINK_MUTED,
            font=("Microsoft JhengHei", 10),
            padx=12,
        ).pack(side="left", anchor="n", pady=(14, 0))
        self.price_max_group = tk.Frame(
            self.price_frame,
            background=_PINK_LIGHT,
            bd=0,
        )
        self.price_max_group.pack(side="left")
        tk.Label(
            self.price_max_group,
            text="最高",
            background=_PINK_LIGHT,
            foreground=_PINK_ACCENT,
            font=("Microsoft JhengHei", 9, "bold"),
        ).pack(anchor="w", pady=(0, 4))
        self.max_price_field = tk.Frame(
            self.price_max_group, background=_PINK_LIGHT, bd=0
        )
        self.max_price_field.pack()
        tk.Label(
            self.max_price_field,
            text="NT$",
            background=_PINK_LIGHT,
            foreground=_PINK_MUTED,
            font=("Microsoft JhengHei", 9),
        ).pack(side="left", padx=(0, 5))
        self.max_price_entry = ttk.Entry(
            self.max_price_field,
            textvariable=self.max_price_var,
            width=9,
            justify="center",
            style="Price.TEntry",
        )
        self.max_price_entry.pack(side="left")
        self.min_price_entry.bind("<Return>", self._save_price_automatically)
        self.min_price_entry.bind("<FocusOut>", self._save_price_automatically)
        self.max_price_entry.bind("<Return>", self._save_price_automatically)
        self.max_price_entry.bind("<FocusOut>", self._save_price_automatically)
        self.price_status = ttk.Label(settings, text="", foreground=_PINK_MUTED)
        self.price_status.grid(row=3, column=4, sticky="w", padx=(4, 0))

        self.reset_conditions_button = ttk.Button(
            settings, text="重設全部條件", command=self._reset_conditions
        )
        self.reset_conditions_button.grid(
            row=0, column=4, rowspan=2, padx=(12, 0), sticky="e"
        )
        for column in range(4):
            settings.columnconfigure(column, weight=1)
        self.preferences_status = ttk.Label(
            settings,
            text="選擇條件後會自動儲存並更新推薦",
            foreground=_PINK_MUTED,
        )
        self.preferences_status.grid(
            row=4, column=0, columnspan=4, sticky="w", pady=(8, 0)
        )
        self.reroll_button = ttk.Button(
            settings,
            text="重新推薦",
            command=self._next_recommendation_batch,
        )
        self.reroll_button.grid(row=4, column=4, sticky="e", padx=(12, 0))
        self.settings_frame = settings
        settings.bind("<Configure>", self._layout_recommendation_conditions)

        self.daily_summary = ttk.Label(page, text="", font=("Microsoft JhengHei", 10, "bold"))
        self.daily_summary.pack(anchor="w", pady=(0, 8))
        self.caffeine_guidance = ttk.Label(
            page,
            text=(
                "單杯提示：100 mg 以下為綠色；高於 100 且未滿 200 mg 為黃色；"
                "200 mg 以上為紅色。範圍值依上限提示，未標示者無法判定。"
            ),
            foreground=_PINK_MUTED,
            wraplength=950,
            justify="left",
        )
        self.caffeine_guidance.pack(anchor="w", pady=(0, 8))
        self.time_hint = ttk.Label(page, text="", foreground=_PINK_MUTED)
        self.time_hint.pack(anchor="w", pady=(0, 8))

        recommendation = ttk.LabelFrame(
            page, text="推薦飲品（最多 3 杯）", style="Section.TLabelframe", padding=10
        )
        recommendation.pack(fill="x")
        self.recommendation_display_frame = ttk.Frame(recommendation)
        self.recommendation_display_frame.pack(fill="x")
        self.recommendation_cards_frame = ttk.Frame(
            self.recommendation_display_frame
        )
        self.recommendation_cards_frame.pack(fill="x")
        for rank in range(1, 4):
            card = tk.Frame(
                self.recommendation_cards_frame,
                background=_RECOMMENDATION_CARD_BG,
                height=320,
                highlightthickness=2,
                highlightbackground=_RECOMMENDATION_BORDER,
                highlightcolor=_RECOMMENDATION_SELECTED_BORDER,
                bd=0,
            )
            card.pack_propagate(False)
            card_content = tk.Frame(
                card, background=_RECOMMENDATION_CARD_BG, padx=12, pady=12
            )
            card_content.pack(fill="both", expand=True)
            header = tk.Frame(card_content, background=_RECOMMENDATION_CARD_BG)
            header.pack(fill="x")
            rank_label = tk.Label(
                header,
                text=f"推薦 {rank}",
                background=_RECOMMENDATION_ACCENT_BG,
                foreground=_RECOMMENDATION_ACCENT,
                font=("Microsoft JhengHei", 9, "bold"),
                padx=8,
                pady=3,
            )
            rank_label.pack(side="left", anchor="n")
            name_label = tk.Label(
                header,
                text="",
                background=_RECOMMENDATION_CARD_BG,
                foreground=_RECOMMENDATION_TEXT,
                font=("Microsoft JhengHei", 12, "bold"),
                anchor="w",
                justify="left",
                height=2,
                wraplength=230,
            )
            name_label.pack(side="left", fill="x", expand=True, padx=(8, 0))
            brand_label = tk.Label(
                card_content,
                text="",
                background=_RECOMMENDATION_CARD_BG,
                foreground=_RECOMMENDATION_MUTED,
                font=("Microsoft JhengHei", 9),
                anchor="w",
                justify="left",
                height=2,
                wraplength=280,
            )
            brand_label.pack(fill="x", pady=(8, 10))
            metrics_frame = tk.Frame(
                card_content, background=_RECOMMENDATION_CARD_BG
            )
            metrics_frame.pack(fill="x")
            metric_values: dict[str, tk.Widget] = {}
            for index, (key, title) in enumerate(
                (
                    ("caffeine", "咖啡因"),
                    ("calories", "熱量"),
                    ("sugar", "糖"),
                    ("price", "價格"),
                )
            ):
                cell = tk.Frame(
                    metrics_frame,
                    background=_RECOMMENDATION_METRIC_BG,
                    padx=8,
                    pady=6,
                )
                cell.grid(
                    row=index // 2,
                    column=index % 2,
                    sticky="ew",
                    padx=(0, 5) if index % 2 == 0 else (5, 0),
                    pady=(0, 5) if index < 2 else (5, 0),
                )
                tk.Label(
                    cell,
                    text=title,
                    background=_RECOMMENDATION_METRIC_BG,
                    foreground=_RECOMMENDATION_MUTED,
                    font=("Microsoft JhengHei", 8),
                    anchor="w",
                ).pack(anchor="w")
                value_label = tk.Label(
                    cell,
                    text="—",
                    background=_RECOMMENDATION_METRIC_BG,
                    foreground=_RECOMMENDATION_TEXT,
                    font=("Microsoft JhengHei", 10, "bold"),
                    anchor="w",
                )
                value_label.pack(anchor="w", fill="x")
                metric_values[key] = value_label
            metrics_frame.columnconfigure(0, weight=1)
            metrics_frame.columnconfigure(1, weight=1)
            record_button = tk.Button(
                card_content,
                text="記錄這杯",
                background=_RECOMMENDATION_BUTTON,
                foreground=_PINK_TEXT,
                activebackground=_RECOMMENDATION_BUTTON_ACTIVE,
                activeforeground=_PINK_TEXT,
                relief="flat",
                borderwidth=0,
                padx=10,
                pady=7,
                font=("Microsoft JhengHei", 9, "bold"),
                cursor="hand2",
                state="disabled",
            )
            record_button.pack(fill="x", pady=(8, 0))
            self._recommendation_cards.append(card)
            self._recommendation_card_data.append(
                {
                    "name": name_label,
                    "brand": brand_label,
                    "caffeine": metric_values["caffeine"],
                    "calories": metric_values["calories"],
                    "sugar": metric_values["sugar"],
                    "price": metric_values["price"],
                    "record": record_button,
                }
            )
        self.source_label = ttk.Label(
            self.recommendation_display_frame,
            text="點選卡片查看資料來源；也可直接記錄單杯推薦。",
            wraplength=900,
            foreground=_PINK_MUTED,
        )
        self.source_label.pack(anchor="w", fill="x", pady=(8, 0))
        self.price_easter_egg = tk.Label(
            self.recommendation_display_frame,
            text="你沒錢",
            background=_PINK_HIGHLIGHT,
            foreground=_PINK_ACCENT,
            font=("Microsoft JhengHei", 24, "bold"),
            padx=24,
            pady=32,
        )
        self.recommendation_cards_frame.bind(
            "<Configure>", self._layout_recommendation_cards
        )

        self.recommendation_status = ttk.Label(page, text="")
        self.recommendation_status.pack(fill="x", pady=(10, 4))

        diary_section = ttk.Frame(page)
        diary_section.pack(fill="x", pady=(10, 0))
        self.diary_toggle_button = ttk.Button(
            diary_section,
            text="打開最近飲品日記",
            command=self._toggle_diary,
        )
        self.diary_toggle_button.pack(anchor="w")
        diary = ttk.LabelFrame(
            diary_section,
            text="最近飲品日記",
            style="Section.TLabelframe",
            padding=10,
        )
        diary_header = ttk.Frame(diary)
        diary_header.pack(fill="x", pady=(0, 6))
        ttk.Label(
            diary_header,
            text="點選品項可查看飲用時間與營養資訊",
            foreground=_PINK_MUTED,
        ).pack(side="left")
        self.diary_count_label = ttk.Label(diary_header, text="")
        self.diary_count_label.pack(side="right")
        self.diary_frame = diary

        diary_table_frame = ttk.Frame(diary)
        diary_table_frame.pack(fill="x")
        diary_columns = ("time", "brand", "name", "size", "caffeine", "kind")
        self.diary_tree = ttk.Treeview(
            diary_table_frame,
            columns=diary_columns,
            show="headings",
            selectmode="browse",
            height=4,
            style="Diary.Treeview",
        )
        diary_headers = {
            "time": ("記錄時間", 150),
            "brand": ("品牌", 100),
            "name": ("飲品", 180),
            "size": ("容量", 90),
            "caffeine": ("咖啡因", 100),
            "kind": ("選擇方式", 90),
        }
        for column, (heading, width) in diary_headers.items():
            self.diary_tree.heading(column, text=heading)
            self.diary_tree.column(
                column, width=width, minwidth=65, anchor="center"
            )
        diary_scrollbar = ttk.Scrollbar(
            diary_table_frame, orient="vertical", command=self.diary_tree.yview
        )
        self.diary_tree.configure(yscrollcommand=diary_scrollbar.set)
        self.diary_tree.grid(row=0, column=0, sticky="ew")
        diary_scrollbar.grid(row=0, column=1, sticky="ns")
        diary_table_frame.columnconfigure(0, weight=1)
        self.diary_tree.tag_configure("even", background=_FIELD_BG)
        self.diary_tree.tag_configure("odd", background=_PINK_LIGHT)
        self.diary_tree.bind(
            "<<TreeviewSelect>>", self._on_diary_selection_changed
        )
        diary_actions = ttk.Frame(diary)
        diary_actions.pack(fill="x", pady=(8, 0))
        self.delete_diary_button = ttk.Button(
            diary_actions,
            text="刪除選取紀錄",
            command=self._delete_selected_diary_entry,
            state="disabled",
        )
        self.delete_diary_button.pack(side="right", padx=(8, 0))
        self.clear_diary_button = ttk.Button(
            diary_actions,
            text="清空全部日記",
            command=self._clear_diary,
            style="Danger.TButton",
            state="disabled",
        )
        self.clear_diary_button.pack(side="right")
        diary_detail_frame = ttk.LabelFrame(
            diary, text="品項詳細", style="Section.TLabelframe", padding=8
        )
        diary_detail_frame.pack(fill="x", pady=(8, 0))
        self.diary_detail = ttk.Label(
            diary_detail_frame,
            text="選取一筆日記即可查看詳細資訊。",
            foreground=_PINK_TEXT,
            wraplength=950,
            justify="left",
        )
        self.diary_detail.pack(anchor="w", fill="x")
        ttk.Label(
            page,
            text="營養數值以飲品資料庫為準；推薦及提醒僅供飲品選擇參考。",
            foreground=_PINK_MUTED,
        ).pack(anchor="w", pady=(8, 0))

    def _install_scroll_bindings(self) -> None:
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.root.bind_class(
                self._scroll_bindtag, sequence, self._scroll_main_page
            )

        self._add_scroll_bindtag(self.root)

    def _add_scroll_bindtag(self, widget: tk.Misc) -> None:
        tags = widget.bindtags()
        if self._scroll_bindtag not in tags:
            widget.bindtags((self._scroll_bindtag, *tags))
        for child in widget.winfo_children():
            self._add_scroll_bindtag(child)

    def _scroll_main_page(self, event: tk.Event) -> str | None:
        if self._route_scroll_input(
            event.widget,
            getattr(event, "delta", 0),
            getattr(event, "num", None),
        ):
            return "break"
        return None

    def _route_scroll_input(
        self,
        widget: tk.Misc,
        delta: int,
        button: int | None,
    ) -> bool:
        if button == 4:
            direction = -1
            units = 1
        elif button == 5:
            direction = 1
            units = 1
        elif delta:
            direction = -1 if delta > 0 else 1
            units = max(1, abs(delta) // 120)
        else:
            return False

        top_level = widget.winfo_toplevel()
        if top_level is self._changelog_window and self._changelog_text is not None:
            self._changelog_text.yview_scroll(direction * units, "units")
            return True
        if top_level is self._database_window and self._database_tree is not None:
            self._database_tree.yview_scroll(direction * units, "units")
            return True
        if top_level is not self.root:
            return False

        if isinstance(widget, ttk.Treeview):
            first, last = widget.yview()
            if (direction < 0 and first > 0) or (direction > 0 and last < 1):
                widget.yview_scroll(direction * units, "units")
                return True
        self.page_canvas.yview_scroll(direction * units, "units")
        return True

    def _install_windows_scroll_message_hook(self) -> None:
        if os.name != "nt":
            return

        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        callback_type = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t,
            ctypes.c_int,
            ctypes.c_size_t,
            ctypes.c_ssize_t,
        )
        user32.SetWindowsHookExW.argtypes = [
            ctypes.c_int,
            callback_type,
            wintypes.HINSTANCE,
            wintypes.DWORD,
        ]
        user32.SetWindowsHookExW.restype = wintypes.HHOOK
        user32.CallNextHookEx.argtypes = [
            wintypes.HHOOK,
            ctypes.c_int,
            ctypes.c_size_t,
            ctypes.c_ssize_t,
        ]
        user32.CallNextHookEx.restype = ctypes.c_ssize_t
        user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
        user32.UnhookWindowsHookEx.restype = wintypes.BOOL
        kernel32.GetCurrentThreadId.restype = wintypes.DWORD

        self._native_user32 = user32
        callback = callback_type(self._handle_windows_scroll_message)
        hook = user32.SetWindowsHookExW(
            3,
            callback,
            None,
            kernel32.GetCurrentThreadId(),
        )
        if not hook:
            error = ctypes.WinError(ctypes.get_last_error())
            self._native_user32 = None
            messagebox.showerror(
                "觸控板支援無法啟用",
                f"Windows 訊息監聽安裝失敗：{error}",
                parent=self.root,
            )
            return
        self._native_message_callback = callback
        self._native_message_hook = int(hook)
        self._native_scroll_after_id = self.root.after(
            16, self._process_native_scroll_events
        )

    def _handle_windows_scroll_message(
        self, code: int, remove_message: int, data_pointer: int
    ) -> int:
        user32 = self._native_user32
        hook = self._native_message_hook
        if user32 is None:
            return 0
        if hook is None:
            return int(
                user32.CallNextHookEx(None, code, remove_message, data_pointer)
            )
        if code >= 0 and remove_message and data_pointer:
            data = ctypes.cast(
                data_pointer, ctypes.POINTER(_NativeMessage)
            ).contents
            if data.message in (0x020A, 0x024E):
                delta = ctypes.c_int16((data.wparam >> 16) & 0xFFFF).value
                if delta:
                    data.message = 0
                    data.wparam = 0
                    data.lparam = 0
                    self._native_scroll_events.append((
                        delta,
                        data.point.x,
                        data.point.y,
                    ))
        return int(
            user32.CallNextHookEx(hook, code, remove_message, data_pointer)
        )

    def _dispatch_native_mousewheel(
        self, delta: int, x: int, y: int
    ) -> None:
        if (
            self._window_contains_point(self._changelog_window, x, y)
            and self._changelog_text is not None
        ):
            self._route_scroll_input(self._changelog_text, delta, None)
            return
        if (
            self._window_contains_point(self._database_window, x, y)
            and self._database_tree is not None
        ):
            self._route_scroll_input(self._database_tree, delta, None)
            return
        widget = self.root.winfo_containing(x, y) or self.root
        self._route_scroll_input(widget, delta, None)

    @staticmethod
    def _window_contains_point(
        window: tk.Toplevel | None, x: int, y: int
    ) -> bool:
        if window is None or not window.winfo_exists() or not window.winfo_ismapped():
            return False
        left = window.winfo_rootx()
        top = window.winfo_rooty()
        return (
            left <= x < left + window.winfo_width()
            and top <= y < top + window.winfo_height()
        )

    def _process_native_scroll_events(self) -> None:
        self._native_scroll_after_id = None
        while self._native_scroll_events:
            self._dispatch_native_mousewheel(
                *self._native_scroll_events.popleft()
            )
        if self._native_message_hook is not None:
            self._native_scroll_after_id = self.root.after(
                16, self._process_native_scroll_events
            )

    def _uninstall_windows_scroll_message_hook(self) -> None:
        user32 = self._native_user32
        hook = self._native_message_hook
        if self._native_scroll_after_id is not None:
            self.root.after_cancel(self._native_scroll_after_id)
            self._native_scroll_after_id = None
        self._native_scroll_events.clear()
        if user32 is not None and hook is not None:
            if not user32.UnhookWindowsHookEx(hook):
                error = ctypes.WinError(ctypes.get_last_error())
                messagebox.showerror(
                    "觸控板監聽解除失敗",
                    f"Windows 訊息監聽解除失敗：{error}",
                    parent=self.root,
                )
        self._native_message_hook = None
        self._native_message_callback = None
        self._native_user32 = None

    def _layout_recommendation_conditions(self, event: tk.Event) -> None:
        compact = event.width < 960
        if compact == self._compact_settings:
            return
        self._compact_settings = compact
        for column in range(5):
            self.settings_frame.columnconfigure(column, weight=0)

        if compact:
            self.settings_frame.columnconfigure(0, weight=1)
            self.settings_frame.columnconfigure(1, weight=1)
            self.context_label.grid_configure(row=0, column=0)
            self.context_box.grid_configure(row=1, column=0, padx=(0, 12))
            self.time_label.grid_configure(row=0, column=1, padx=(12, 0))
            self.time_box.grid_configure(row=1, column=1, padx=(12, 0))
            self.preference_label.grid_configure(
                row=2, column=0, pady=(8, 0)
            )
            self.preference_box.grid_configure(
                row=3, column=0, padx=(0, 12)
            )
            self.brand_label.grid_configure(
                row=4, column=0, padx=0, pady=(8, 0)
            )
            self.brand_box.grid_configure(
                row=5, column=0, padx=(0, 12)
            )
            self.capacity_label.grid_configure(
                row=2, column=1, padx=(12, 0), pady=(8, 0)
            )
            self.capacity_box.grid_configure(
                row=3, column=1, padx=(12, 0)
            )
            self.price_label.grid_configure(
                row=4, column=0, columnspan=2, padx=0, pady=(8, 0)
            )
            self.price_frame.grid_configure(
                row=5, column=0, columnspan=2, padx=0, sticky="ew"
            )
            self.price_status.grid_configure(
                row=6, column=0, columnspan=2, padx=0
            )
            self.reset_conditions_button.grid_configure(
                row=7, column=0, columnspan=2, padx=0, sticky="e"
            )
            self.preferences_status.grid_configure(
                row=8, column=0, columnspan=2
            )
            self.reroll_button.grid_configure(
                row=9, column=0, columnspan=2, padx=0, sticky="e"
            )
            return

        for column in range(4):
            self.settings_frame.columnconfigure(column, weight=1)
        self.context_label.grid_configure(row=0, column=0, padx=0)
        self.context_box.grid_configure(row=1, column=0, padx=(0, 12))
        self.time_label.grid_configure(row=0, column=1, padx=0)
        self.time_box.grid_configure(row=1, column=1, padx=(0, 12))
        self.preference_label.grid_configure(row=0, column=2, padx=0)
        self.preference_box.grid_configure(row=1, column=2, padx=(0, 12))
        self.brand_label.grid_configure(row=2, column=0, padx=0, pady=(8, 0))
        self.brand_box.grid_configure(row=3, column=0, padx=(0, 12))
        self.capacity_label.grid_configure(row=2, column=1, padx=0, pady=(8, 0))
        self.capacity_box.grid_configure(row=3, column=1, padx=(0, 12))
        self.price_label.grid_configure(
            row=2, column=2, padx=(12, 0), pady=(8, 0)
        )
        self.price_frame.grid_configure(
            row=3, column=2, columnspan=2, padx=(12, 0), sticky="ew"
        )
        self.price_status.grid_configure(row=3, column=4, padx=(4, 0))
        self.reset_conditions_button.grid_configure(
            row=0, column=4, rowspan=2, padx=(12, 0)
        )
        self.preferences_status.grid_configure(
            row=4, column=0, columnspan=4
        )
        self.reroll_button.grid_configure(
            row=4, column=4, padx=(12, 0), sticky="e"
        )

    def _load_builtin_catalogs(self) -> None:
        catalog_directory = Path(__file__).resolve().parent / "data"
        errors: list[str] = []
        for filename in _BUILTIN_CATALOG_FILES:
            path = catalog_directory / filename
            try:
                import_drink_file(self.repository, path)
            except (OSError, UnicodeDecodeError, csv.Error, CsvImportError, sqlite3.Error) as error:
                errors.append(f"{filename}: {error}")
        if errors:
            messagebox.showerror(
                "內建飲品資料載入失敗",
                "\n".join(errors),
                parent=self.root,
            )

    def _refresh_catalog(self) -> None:
        drinks = self.repository.get_drinks()
        self._catalog_drinks = drinks
        self._recommendation_cache_key = None
        self._recommendation_cache_value = None
        brands = sorted({drink.brand for drink in drinks}, key=str.casefold)
        brand_values = [_BRAND_UNLIMITED, *brands]
        selected_brand = self.brand_var.get()
        self.brand_box.configure(values=brand_values)
        self.brand_var.set(
            selected_brand if selected_brand in brand_values else _BRAND_UNLIMITED
        )
        contexts = [
            _CONTEXT_UNLIMITED,
            *self.repository.get_contexts(drinks),
        ]
        selected_context = self.context_var.get()
        self.context_box.configure(values=contexts)
        self.context_var.set(selected_context if selected_context in contexts else _CONTEXT_UNLIMITED)
        self.catalog_label.configure(text=f"資料庫：{len(drinks)} 種飲品")

    def _restore_recommendation_preferences(self) -> None:
        saved = self.repository.get_recommendation_preferences()
        context_values = self.context_box.cget("values")
        saved_context = saved["recommendation_context"]
        self.context_var.set(
            saved_context if saved_context in context_values else _CONTEXT_UNLIMITED
        )
        saved_time = saved["recommendation_time"]
        self.time_var.set(saved_time if saved_time in _TIME_OPTIONS else "依目前時間")
        saved_preference = saved["nutrition_preference"]
        self.preference_var.set(
            saved_preference if saved_preference in _PREFERENCE_OPTIONS else "均衡"
        )
        saved_capacity = saved["capacity_preference"]
        self.capacity_var.set(
            saved_capacity if saved_capacity in CAPACITY_FILTERS else "不限"
        )
        saved_brand = saved["brand_preference"]
        self.brand_var.set(
            saved_brand
            if saved_brand in self.brand_box.cget("values")
            else _BRAND_UNLIMITED
        )
        self.min_price_var.set(saved["min_price_ntd"])
        self.max_price_var.set(saved["max_price_ntd"])
        self.price_status.configure(
            text="價格不限"
            if not saved["min_price_ntd"] and not saved["max_price_ntd"]
            else "已儲存（未標價排除）",
            foreground=_PINK_MUTED,
        )

    def _open_changelog_view(self) -> None:
        if self._changelog_window is not None and self._changelog_window.winfo_exists():
            self._changelog_window.deiconify()
            self._changelog_window.lift()
            return

        window = tk.Toplevel(self.root)
        self._changelog_window = window
        window.configure(bg=_APP_BG)
        window.title(f"更新日誌 - v{APP_VERSION}")
        window_width = min(540, max(420, self.root.winfo_screenwidth() - 80))
        window_height = min(400, max(300, self.root.winfo_screenheight() - 120))
        window.geometry(f"{window_width}x{window_height}")
        window.minsize(420, 300)
        window.protocol("WM_DELETE_WINDOW", self._close_changelog_view)

        container = ttk.Frame(window, padding=14)
        container.pack(fill="both", expand=True)
        header = ttk.Frame(container)
        header.pack(fill="x", pady=(0, 10))
        ttk.Label(
            header,
            text=f"目前版本：v{APP_VERSION}",
            font=("Microsoft JhengHei", 13, "bold"),
        ).pack(side="left")
        instagram_link = ttk.Label(
            header,
            text="製作人 IG：@daawan06",
            foreground=_PINK_ACCENT,
            cursor="hand2",
        )
        instagram_link.pack(side="right")
        instagram_link.bind("<Button-1>", self._open_creator_instagram)

        text_frame = ttk.Frame(container)
        text_frame.pack(fill="both", expand=True)
        changelog_text = tk.Text(
            text_frame,
            wrap="word",
            state="disabled",
            background=_PANEL_BG,
            foreground=_PINK_TEXT,
            selectbackground=_PINK_HIGHLIGHT,
            selectforeground=_PINK_TEXT,
            insertbackground=_PINK_ACCENT,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
        )
        self._changelog_text = changelog_text
        scrollbar = ttk.Scrollbar(
            text_frame, orient="vertical", command=changelog_text.yview
        )
        changelog_text.configure(yscrollcommand=scrollbar.set)
        changelog_text.tag_configure(
            "version", font=("Microsoft JhengHei", 11, "bold"), spacing1=8
        )
        changelog_text.tag_configure(
            "entry", font=("Microsoft JhengHei", 10), lmargin1=12, lmargin2=12
        )
        changelog_text.configure(state="normal")
        for version, title, entries in CHANGELOG:
            changelog_text.insert("end", f"v{version} - {title}\n", "version")
            for entry in entries:
                changelog_text.insert("end", f"- {entry}\n", "entry")
            changelog_text.insert("end", "\n")
        changelog_text.configure(state="disabled")
        changelog_text.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        text_frame.rowconfigure(0, weight=1)
        text_frame.columnconfigure(0, weight=1)
        self._add_scroll_bindtag(window)

    def _open_creator_instagram(self, _event: tk.Event[tk.Misc]) -> None:
        try:
            opened = webbrowser.open("https://www.instagram.com/daawan06/", new=2)
        except (OSError, webbrowser.Error) as error:
            messagebox.showerror(
                "無法開啟 Instagram",
                str(error),
                parent=self._changelog_window or self.root,
            )
            return
        if not opened:
            messagebox.showerror(
                "無法開啟 Instagram",
                "請確認預設瀏覽器設定，或手動開啟 https://www.instagram.com/daawan06/。",
                parent=self._changelog_window or self.root,
            )

    def _close_changelog_view(self) -> None:
        window = self._changelog_window
        self._changelog_window = None
        self._changelog_text = None
        if window is not None and window.winfo_exists():
            window.destroy()

    def _open_database_view(self) -> None:
        if self._database_window is not None and self._database_window.winfo_exists():
            self._database_window.deiconify()
            self._database_window.lift()
            self._refresh_database_view()
            return

        window = tk.Toplevel(self.root)
        self._database_window = window
        window.configure(bg=_APP_BG)
        window.title("飲品資料庫")
        window.geometry("1180x560")
        window.minsize(900, 420)
        window.protocol("WM_DELETE_WINDOW", self._close_database_view)

        container = ttk.Frame(window, padding=12)
        container.pack(fill="both", expand=True)
        search_bar = ttk.Frame(container)
        search_bar.pack(fill="x", pady=(0, 8))
        ttk.Label(search_bar, text="搜尋").pack(side="left")
        self._database_search_var = tk.StringVar(master=window)
        search_entry = ttk.Entry(search_bar, textvariable=self._database_search_var, width=36)
        search_entry.pack(side="left", padx=(8, 12))
        self._database_count_label = ttk.Label(search_bar, text="")
        self._database_count_label.pack(side="left")

        columns = (
            "brand",
            "name",
            "category",
            "size",
            "caffeine",
            "sugar",
            "calories",
            "price",
            "contexts",
            "source",
        )
        tree_frame = ttk.Frame(container)
        tree_frame.pack(fill="both", expand=True)
        self._database_tree = ttk.Treeview(
            tree_frame, columns=columns, show="headings", selectmode="browse"
        )
        headings = {
            "brand": ("品牌", 100),
            "name": ("飲品", 180),
            "category": ("類別", 120),
            "size": ("容量/規格", 85),
            "caffeine": ("咖啡因 mg", 100),
            "sugar": ("糖 g", 75),
            "calories": ("熱量 kcal", 90),
            "price": ("價格", 70),
            "contexts": ("情境標籤", 180),
            "source": ("資料來源", 160),
        }
        for column, (heading, width) in headings.items():
            self._database_tree.heading(column, text=heading)
            self._database_tree.column(column, width=width, minwidth=60, anchor="center")

        vertical_scrollbar = ttk.Scrollbar(
            tree_frame, orient="vertical", command=self._database_tree.yview
        )
        horizontal_scrollbar = ttk.Scrollbar(
            tree_frame, orient="horizontal", command=self._database_tree.xview
        )
        self._database_tree.configure(
            yscrollcommand=vertical_scrollbar.set,
            xscrollcommand=horizontal_scrollbar.set,
        )
        self._database_tree.grid(row=0, column=0, sticky="nsew")
        vertical_scrollbar.grid(row=0, column=1, sticky="ns")
        horizontal_scrollbar.grid(row=1, column=0, sticky="ew")
        tree_frame.rowconfigure(0, weight=1)
        tree_frame.columnconfigure(0, weight=1)
        self._database_search_var.trace_add(
            "write", lambda *_args: self._refresh_database_view()
        )
        self._refresh_database_view()
        self._add_scroll_bindtag(window)

    def _refresh_database_view(self) -> None:
        tree = self._database_tree
        if tree is None or self._database_count_label is None:
            return
        query = self._database_search_var.get().strip().casefold() if self._database_search_var else ""
        self._database_drinks = self._catalog_drinks
        tree.delete(*tree.get_children())
        visible_count = 0
        for index, drink in enumerate(self._database_drinks):
            values = (
                drink.brand,
                drink.name,
                drink.category,
                drink.serving_display,
                drink.caffeine_display,
                f"{drink.sugar_g:g}",
                f"{drink.calories_kcal:g}",
                f"{drink.price:g}" if drink.price is not None else "未提供",
                "、".join(drink.contexts) if drink.contexts else "未標示",
                drink.source or "未提供",
            )
            if query and query not in " ".join(values).casefold():
                continue
            item_id = str(drink.id) if drink.id is not None else f"row-{index}"
            tree.insert("", "end", iid=item_id, values=values)
            visible_count += 1
        self._database_count_label.configure(
            text=f"顯示 {visible_count} / {len(self._database_drinks)} 種飲品"
        )

    def _close_database_view(self) -> None:
        window = self._database_window
        self._database_window = None
        self._database_tree = None
        self._database_search_var = None
        self._database_count_label = None
        if window is not None and window.winfo_exists():
            window.destroy()

    def _reset_conditions(self) -> None:
        self._recommendation_offset = 0
        if self._price_save_after_id is not None:
            self.root.after_cancel(self._price_save_after_id)
            self._price_save_after_id = None
        self._condition_autosave_enabled = False
        try:
            self.context_var.set(_CONTEXT_UNLIMITED)
            self.time_var.set("依目前時間")
            self.preference_var.set("均衡")
            self.brand_var.set(_BRAND_UNLIMITED)
            self.capacity_var.set("不限")
            self.min_price_var.set("")
            self.max_price_var.set("")
        finally:
            self._condition_autosave_enabled = True
        self._refresh_catalog()
        self._save_recommendation_preferences(price_bounds=(None, None))
        self._refresh_recommendations()
        self.preferences_status.configure(
            text="情境、時段、營養偏好、品牌、容量與價格條件已重設",
            foreground=_STATUS_SUCCESS,
        )

    def _selected_period(self) -> str:
        selected = self.time_var.get()
        period = _TIME_OPTIONS.get(selected)
        if period is None:
            return time_period_for(datetime.now().hour)
        return period

    def _selected_capacity_filter(self) -> str:
        selected = self.capacity_var.get()
        return selected if selected in CAPACITY_FILTERS else "不限"

    def _saved_price_bounds(self) -> tuple[float | None, float | None]:
        saved = self.repository.get_recommendation_preferences()
        min_price = self._parse_price_bound(saved["min_price_ntd"], "最低")
        max_price = self._parse_price_bound(saved["max_price_ntd"], "最高")
        if min_price is not None and max_price is not None and min_price > max_price:
            raise ValueError("最低價格不可高於最高價格。")
        return min_price, max_price

    @staticmethod
    def _parse_price_bound(value: str, label: str) -> float | None:
        raw_value = value.strip()
        if not raw_value:
            return None
        try:
            amount = float(raw_value)
        except ValueError as error:
            raise ValueError(f"{label}價格請輸入數字。") from error
        if not math.isfinite(amount) or amount < 0:
            raise ValueError(f"{label}價格必須是大於或等於 0 的有限數字。")
        return amount

    def _set_price_easter_egg(self, visible: bool) -> None:
        if visible == self._price_easter_egg_visible:
            return
        self._price_easter_egg_visible = visible
        if visible:
            self.recommendation_cards_frame.pack_forget()
            self.source_label.pack_forget()
            self.price_easter_egg.pack(fill="x", pady=(8, 0))
            return
        self.price_easter_egg.pack_forget()
        self.recommendation_cards_frame.pack(fill="x")
        self.source_label.pack(anchor="w", fill="x", pady=(8, 0))

    def _refresh_recommendations(self) -> None:
        drinks = self._catalog_drinks
        consumed = self.repository.today_caffeine_total()
        uncertain_entries = self.repository.today_uncertain_caffeine_count()
        context = self.context_var.get()
        if context == _CONTEXT_UNLIMITED:
            context = None
        preference = _PREFERENCE_OPTIONS.get(self.preference_var.get(), "balanced")
        selected_brand = self.brand_var.get()
        brand_filter = (
            selected_brand
            if selected_brand in self.brand_box.cget("values")
            and selected_brand != _BRAND_UNLIMITED
            else None
        )
        capacity_filter = self._selected_capacity_filter()
        min_price, max_price = self._saved_price_bounds()
        self._set_price_easter_egg(max_price is not None and max_price >= 10000)
        period = self._selected_period()
        self.time_hint.configure(
            text=f"推薦時段：{_TIME_LABELS[period]}；晚上與深夜會降低含咖啡因飲品的排序。"
        )
        self._update_daily_summary(consumed, uncertain_entries)

        cache_key = (
            id(drinks),
            context,
            preference,
            period,
            capacity_filter,
            min_price,
            max_price,
            brand_filter,
        )
        if (
            cache_key == self._recommendation_cache_key
            and self._recommendation_cache_value is not None
        ):
            condition_eligible, recommendations = self._recommendation_cache_value
        else:
            condition_eligible = eligible_drinks(
                drinks,
                context,
                capacity_filter=capacity_filter,
                min_price_ntd=min_price,
                max_price_ntd=max_price,
                brand_filter=brand_filter,
            )
            recommendations = rank_eligible_drinks(
                condition_eligible,
                preference=preference,
                time_period=period,
            )
            self._recommendation_cache_key = cache_key
            self._recommendation_cache_value = (
                condition_eligible,
                recommendations,
            )
        eligible_count = len(condition_eligible)
        condition_description = "情境、品牌與容量條件"
        if min_price is not None or max_price is not None:
            condition_description = "情境、品牌、容量與價格範圍條件"
        page_count = max(1, (eligible_count + 2) // 3)
        self._recommendation_offset = (
            self._recommendation_offset // 3 % page_count
        ) * 3
        start = self._recommendation_offset
        recommendations = recommendations[start : start + 3]
        self._listed_drinks.clear()
        self._selected_drink_id = None
        self._recommendation_card_ids = [None, None, None]
        self.source_label.configure(text="點選卡片查看資料來源；也可直接記錄單杯推薦。")
        self._recommendation_card_count = 0
        for card, card_data in zip(
            self._recommendation_cards, self._recommendation_card_data
        ):
            card.configure(
                highlightbackground=_RECOMMENDATION_BORDER,
                highlightthickness=2,
            )
            card_data["record"].configure(state="disabled")
        for index, drink in enumerate(recommendations):
            if drink.id is None:
                continue
            item_id = str(drink.id)
            self._listed_drinks[item_id] = drink
            self._recommendation_card_ids[index] = item_id
            card = self._recommendation_cards[index]
            card_data = self._recommendation_card_data[index]
            caffeine_level = caffeine_intake_level(
                drink.caffeine_mg,
                drink.caffeine_min_mg,
                drink.caffeine_max_mg,
            )
            caffeine_background, caffeine_foreground = (
                _CAFFEINE_LEVEL_COLORS[caffeine_level]
            )
            card_data["name"].configure(text=drink.name)
            card_data["brand"].configure(
                text=f"{drink.brand}  ·  {drink.category}  ·  {drink.serving_display}"
            )
            card_data["caffeine"].configure(
                text=(
                    f"{drink.caffeine_display} mg・"
                    f"{_CAFFEINE_LEVEL_LABELS[caffeine_level]}"
                    if drink.caffeine_display != "未標示"
                    else _CAFFEINE_LEVEL_LABELS[caffeine_level]
                ),
                background=caffeine_background,
                foreground=caffeine_foreground,
            )
            card_data["calories"].configure(text=f"{drink.calories_kcal:g} kcal")
            card_data["sugar"].configure(text=f"{drink.sugar_g:g} g")
            card_data["price"].configure(
                text=f"NT$ {drink.price:g}" if drink.price is not None else "未提供"
            )
            card_data["record"].configure(
                state="normal",
                command=lambda selected_id=item_id: self._record_recommendation(
                    selected_id
                ),
            )
            self._bind_recommendation_card_selection(card, item_id)
            self._recommendation_card_count += 1
        self._layout_recommendation_cards()

        if not drinks:
            status = "內建飲品資料庫目前沒有資料，請確認應用程式資料檔。"
        elif not recommendations:
            status = f"目前沒有符合{condition_description}的飲品。"
        elif eligible_count <= 3:
            status = f"目前有 {eligible_count} 種符合{condition_description}的飲品。"
        else:
            status = (
                f"{condition_description}符合 {eligible_count} 種，顯示第 "
                f"{start + 1}–{start + len(recommendations)} 名（兼顧品牌多樣）。"
            )
        self.recommendation_status.configure(text=status)

    def _next_recommendation_batch(self) -> None:
        self._recommendation_offset += 3
        self._refresh_recommendations()

    def _layout_recommendation_cards(
        self, event: tk.Event[tk.Misc] | None = None
    ) -> None:
        width = (
            event.width
            if event is not None
            else self.recommendation_cards_frame.winfo_width()
        )
        if width <= 1:
            width = self.root.winfo_width()
        columns = 3 if width >= 900 else 2 if width >= 620 else 1
        columns_changed = columns != self._recommendation_columns
        cards_changed = (
            self._recommendation_card_count != self._recommendation_laid_out_count
        )
        if columns_changed or cards_changed:
            self._recommendation_columns = columns
            self._recommendation_laid_out_count = self._recommendation_card_count
            for column in range(3):
                self.recommendation_cards_frame.columnconfigure(
                    column,
                    weight=1 if column < columns else 0,
                    uniform=(
                        "recommendation_cards" if column < columns else ""
                    ),
                )
            for index, card in enumerate(self._recommendation_cards):
                if index >= self._recommendation_card_count:
                    card.grid_remove()
                    continue
                card.grid(
                    row=index // columns,
                    column=index % columns,
                    sticky="nsew",
                    padx=(0, 8),
                    pady=(0, 8),
                )
        for index in range(self._recommendation_card_count):
            card_data = self._recommendation_card_data[index]
            card_data["name"].configure(
                wraplength=max(140, width // columns - 95)
            )
            card_data["brand"].configure(
                wraplength=max(160, width // columns - 32)
            )

    def _bind_recommendation_card_selection(
        self, widget: tk.Widget, drink_id: str
    ) -> None:
        if isinstance(widget, tk.Button):
            return
        widget.bind(
            "<Button-1>",
            lambda _event, selected_id=drink_id: self._select_recommendation_card(
                selected_id
            ),
        )
        for child in widget.winfo_children():
            self._bind_recommendation_card_selection(child, drink_id)

    def _select_recommendation_card(self, drink_id: str) -> None:
        drink = self._listed_drinks.get(drink_id)
        if drink is None:
            return
        self._selected_drink_id = drink_id
        for index, card in enumerate(self._recommendation_cards):
            is_selected = self._recommendation_card_ids[index] == drink_id
            card.configure(
                highlightbackground=(
                    _RECOMMENDATION_SELECTED_BORDER
                    if is_selected
                    else _RECOMMENDATION_BORDER
                ),
                highlightthickness=2,
            )
        source = (
            f"資料來源：{drink.source}"
            if drink.source
            else "未提供資料來源；請自行核實此飲品的營養數據。"
        )
        self.source_label.configure(text=source)

    def _record_recommendation(self, drink_id: str) -> None:
        drink = self._listed_drinks.get(drink_id)
        if drink is None:
            messagebox.showerror(
                "無法記錄",
                "這杯飲品已不在目前推薦清單中，請重新推薦。",
                parent=self.root,
            )
            return
        self._record_drink(drink, "推薦")

    def _update_daily_summary(
        self, consumed: float, uncertain_entries: int
    ) -> None:
        text = f"今日已記錄咖啡因攝取量：{consumed:g} mg。"
        if uncertain_entries:
            text += f"另有 {uncertain_entries} 杯未標示咖啡因。"
        self.daily_summary.configure(text=text)

    def _save_recommendation_preferences(
        self,
        *_args: str,
        price_bounds: tuple[float | None, float | None] | None = None,
    ) -> None:
        if not self._condition_autosave_enabled:
            return
        context = self.context_var.get()
        if context not in self.context_box.cget("values"):
            context = _CONTEXT_UNLIMITED
        time_preference = self.time_var.get()
        if time_preference not in _TIME_OPTIONS:
            time_preference = "依目前時間"
        nutrition_preference = self.preference_var.get()
        if nutrition_preference not in _PREFERENCE_OPTIONS:
            nutrition_preference = "均衡"
        capacity_preference = self._selected_capacity_filter()
        brand_preference = self.brand_var.get()
        if brand_preference not in self.brand_box.cget("values"):
            brand_preference = _BRAND_UNLIMITED
        try:
            min_price, max_price = (
                self._saved_price_bounds()
                if price_bounds is None
                else price_bounds
            )
            self.repository.set_recommendation_preferences(
                context,
                time_preference,
                nutrition_preference,
                capacity_preference,
                min_price,
                max_price,
                brand_preference,
            )
        except ValueError as error:
            self.price_status.configure(
                text=str(error), foreground=_STATUS_ERROR
            )
            return
        except sqlite3.Error as error:
            self.preferences_status.configure(
                text=f"推薦條件自動儲存失敗：{error}",
                foreground=_STATUS_ERROR,
            )
            return
        if price_bounds is not None:
            self.price_status.configure(
                text="價格不限"
                if min_price is None and max_price is None
                else "已儲存（未標價排除）",
                foreground=(
                    _PINK_MUTED
                    if min_price is None and max_price is None
                    else _STATUS_SUCCESS
                ),
            )
        self.preferences_status.configure(
            text="推薦條件已自動儲存", foreground=_STATUS_SUCCESS
        )
        self._recommendation_offset = 0
        self._refresh_recommendations()

    def _schedule_price_save(self, *_args: str) -> None:
        if not self._condition_autosave_enabled:
            return
        if self._price_save_after_id is not None:
            self.root.after_cancel(self._price_save_after_id)
        self._price_save_after_id = self.root.after(
            500, self._save_price_automatically
        )

    def _save_price_automatically(
        self, _event: tk.Event[tk.Misc] | None = None
    ) -> None:
        if self._price_save_after_id is not None:
            self.root.after_cancel(self._price_save_after_id)
            self._price_save_after_id = None
        try:
            min_price = self._parse_price_bound(self.min_price_var.get(), "最低")
            max_price = self._parse_price_bound(self.max_price_var.get(), "最高")
        except ValueError as error:
            self.price_status.configure(
                text=str(error), foreground=_STATUS_ERROR
            )
            return
        self._recommendation_offset = 0
        self._save_recommendation_preferences(
            price_bounds=(min_price, max_price)
        )

    def _choose_random(self) -> None:
        drinks = self._catalog_drinks
        context = self.context_var.get()
        if context == _CONTEXT_UNLIMITED:
            context = None
        min_price, max_price = self._saved_price_bounds()
        selected_brand = self.brand_var.get()
        brand_filter = (
            selected_brand
            if selected_brand in self.brand_box.cget("values")
            and selected_brand != _BRAND_UNLIMITED
            else None
        )
        candidates = eligible_drinks(
            drinks,
            context,
            None,
            self._selected_capacity_filter(),
            min_price,
            max_price,
            brand_filter,
        )
        if not candidates:
            messagebox.showinfo("沒有可選飲品", "目前沒有符合條件的飲品，請調整推薦條件。", parent=self.root)
            return
        drink = random.choice(candidates)
        self._record_drink(drink, "隨機")

    def _record_selected(self) -> None:
        if self._selected_drink_id is None:
            messagebox.showinfo("尚未選取", "請先選擇一杯推薦飲品。", parent=self.root)
            return
        self._record_recommendation(self._selected_drink_id)

    def _record_drink(self, drink: Drink, selection_kind: str) -> None:
        try:
            self.repository.log_consumption(drink, selection_kind)
        except sqlite3.Error as error:
            messagebox.showerror("記錄失敗", str(error), parent=self.root)
            return
        self._refresh_diary()
        self._refresh_database_view()
        self._refresh_recommendations()
        self.recommendation_status.configure(text=f"已記錄：{drink.brand} {drink.name}")

    def _toggle_diary(self) -> None:
        self._diary_open = not self._diary_open
        if self._diary_open:
            self.diary_frame.pack(fill="x", pady=(8, 0))
            self.diary_toggle_button.configure(text="收起最近飲品日記")
        else:
            self.diary_frame.pack_forget()
            self.diary_toggle_button.configure(
                text=f"打開最近飲品日記（{len(self._diary_entries)} 筆）"
            )

    def _refresh_diary(self) -> None:
        self.diary_tree.delete(*self.diary_tree.get_children())
        self._diary_entries.clear()
        entries = self.repository.recent_entries()
        for index, entry in enumerate(entries):
            item_id = str(entry["id"])
            self._diary_entries[item_id] = entry
            timestamp = entry["consumed_at"].replace("T", " ")
            caffeine = format_caffeine_range(
                entry["caffeine_min_mg"],
                entry["caffeine_max_mg"],
                entry["caffeine_mg"],
            )
            size_label = entry["size_label"] or (
                f'{entry["volume_ml"]} ml'
                if entry["volume_ml"] is not None
                else "未標示"
            )
            self.diary_tree.insert(
                "",
                "end",
                iid=item_id,
                values=(
                    timestamp,
                    entry["brand"],
                    entry["drink_name"],
                    size_label,
                    f"{caffeine} mg" if caffeine != "未標示" else caffeine,
                    entry["selection_kind"],
                ),
                tags=("even" if index % 2 == 0 else "odd",),
            )
        self.diary_count_label.configure(text=f"最近 {len(entries)} 筆")
        if not self._diary_open:
            self.diary_toggle_button.configure(
                text=f"打開最近飲品日記（{len(entries)} 筆）"
            )
        if entries:
            self.diary_detail.configure(text="選取一筆日記即可查看詳細資訊。")
        else:
            self.diary_detail.configure(
                text="尚無飲品日記；記錄飲品後，這裡會顯示飲用與營養資訊。"
            )
        self._update_diary_action_states()

    def _on_diary_selection_changed(self, event: tk.Event[tk.Misc]) -> None:
        self._show_selected_diary_detail(event)
        self._update_diary_action_states()

    def _update_diary_action_states(self) -> None:
        has_entries = bool(self._diary_entries)
        has_selection = bool(self.diary_tree.selection())
        self.delete_diary_button.configure(
            state="normal" if has_selection else "disabled"
        )
        self.clear_diary_button.configure(
            state="normal" if has_entries else "disabled"
        )

    def _delete_selected_diary_entry(self) -> None:
        selection = self.diary_tree.selection()
        if not selection:
            return
        entry = self._diary_entries.get(selection[0])
        if entry is None:
            return
        drink_label = f'{entry["brand"]} {entry["drink_name"]}'
        if not messagebox.askyesno(
            "刪除飲品紀錄",
            f"確定刪除「{drink_label}」這筆日記嗎？",
            parent=self.root,
        ):
            return
        try:
            deleted = self.repository.delete_diary_entry(int(selection[0]))
        except sqlite3.Error as error:
            messagebox.showerror("刪除失敗", str(error), parent=self.root)
            return
        if not deleted:
            messagebox.showinfo(
                "日記已更新",
                "這筆紀錄已不存在，日記清單已重新整理。",
                parent=self.root,
            )
        self._refresh_diary()
        self._refresh_recommendations()
        if deleted:
            self.recommendation_status.configure(text=f"已刪除日記：{drink_label}")

    def _clear_diary(self) -> None:
        if not self._diary_entries:
            return
        if not messagebox.askyesno(
            "清空飲品日記",
            "確定刪除全部飲品日記嗎？此操作無法復原。",
            parent=self.root,
        ):
            return
        try:
            deleted_count = self.repository.clear_diary()
        except sqlite3.Error as error:
            messagebox.showerror("清空失敗", str(error), parent=self.root)
            return
        self._refresh_diary()
        self._refresh_recommendations()
        if deleted_count:
            self.recommendation_status.configure(
                text=f"已清空飲品日記（{deleted_count} 筆）"
            )
        else:
            messagebox.showinfo(
                "日記已更新",
                "目前沒有飲品日記可刪除。",
                parent=self.root,
            )

    def _show_selected_diary_detail(self, _event: tk.Event[tk.Misc]) -> None:
        selection = self.diary_tree.selection()
        entry = self._diary_entries.get(selection[0]) if selection else None
        if entry is None:
            prompt = (
                "選取一筆日記即可查看詳細資訊。"
                if self._diary_entries
                else "尚無飲品日記；記錄飲品後，這裡會顯示飲用與營養資訊。"
            )
            self.diary_detail.configure(text=prompt)
            return

        caffeine = format_caffeine_range(
            entry["caffeine_min_mg"],
            entry["caffeine_max_mg"],
            entry["caffeine_mg"],
        )
        if caffeine != "未標示":
            caffeine = f"{caffeine} mg"
        size_label = entry["size_label"] or (
            f'{entry["volume_ml"]} ml'
            if entry["volume_ml"] is not None
            else "未標示"
        )
        timestamp = entry["consumed_at"].replace("T", " ")
        details = (
            f'{entry["brand"]} {entry["drink_name"]}｜容量 {size_label}｜'
            f"咖啡因 {caffeine}\n"
            f'糖 {entry["sugar_g"]:g} g｜熱量 {entry["calories_kcal"]:g} kcal｜'
            f'記錄方式 {entry["selection_kind"]}｜時間 {timestamp}'
        )
        self.diary_detail.configure(text=details)

    def close(self) -> None:
        if self._price_save_after_id is not None:
            self._save_price_automatically()
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.root.unbind_class(self._scroll_bindtag, sequence)
        self._uninstall_windows_scroll_message_hook()
        self.repository.close()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    repository = DrinkRepository(str(default_database_path()))
    BeverageApp(root, repository)
    root.mainloop()


if __name__ == "__main__":
    main()