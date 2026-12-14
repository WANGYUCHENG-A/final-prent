"""Data and recommendation logic for the beverage pairing app."""

from __future__ import annotations

import csv
import io
import math
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TextIO


CSV_HEADERS = (
    "名稱",
    "品牌",
    "類別",
    "容量(ml)",
    "容量規格",
    "咖啡因(mg)",
    "糖量(g)",
    "熱量(kcal)",
    "情境標籤",
    "價格",
    "資料來源",
)

CONTEXT_CATEGORIES = (
    "清爽茶香",
    "酸甜果香",
    "奶香濃醇",
    "咀嚼飽足",
    "低卡輕盈",
    "回甘解膩",
    "咖啡提神",
    "暖飲療癒",
    "其他",
)
CAPACITY_FILTERS = ("不限", "大/L", "M", "未標示")
_SQLITE_NOCASE_TRANSLATION = str.maketrans(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz"
)

_CONTEXT_RULES = (
    ("清爽茶香", ("清爽", "清甜", "清香", "冰涼", "純茶", "茶香", "招牌", "冬瓜")),
    (
        "酸甜果香",
        (
            "酸甜",
            "果香",
            "果醋",
            "果茶",
            "果粒",
            "果肉",
            "乳酸",
            "梅",
            "柚",
            "柳橙",
            "芭樂",
            "荔枝",
            "蜜桃",
            "鳳梨",
            "金桔",
            "檸檬",
            "莓果",
            "鮮榨",
            "維他命C",
        ),
    ),
    (
        "奶香濃醇",
        ("奶", "鮮乳", "杏仁", "可可", "芝麻", "黑糖", "炭焙", "香醇", "滑順"),
    ),
    ("咀嚼飽足", ("咀嚼", "珍珠", "茶凍", "果凍", "飽足", "爽脆")),
    ("低卡輕盈", ("低卡", "低負擔", "輕負擔")),
    ("回甘解膩", ("回甘", "解膩", "蔗香", "蜜香", "古早味", "溫潤")),
    ("咖啡提神", ("咖啡", "提神", "能量")),
    ("暖飲療癒", ("冬季", "暖身", "熱飲")),
)


def classify_context_tag(tag: str) -> tuple[str, ...]:
    categories = {
        category
        for category, keywords in _CONTEXT_RULES
        if any(keyword in tag for keyword in keywords)
    }
    if not categories:
        return ("其他",)
    return tuple(category for category in CONTEXT_CATEGORIES if category in categories)


def classify_contexts(tags: tuple[str, ...]) -> tuple[str, ...]:
    categories = {category for tag in tags for category in classify_context_tag(tag)}
    return tuple(category for category in CONTEXT_CATEGORIES if category in categories)


def infer_contexts(name: str, category: str) -> tuple[str, ...]:
    categories = {
        context
        for context in classify_context_tag(name)
        if context != "其他"
    }
    name_folded = name.casefold()
    category_folded = category.casefold()

    if any(term in category_folded for term in ("tea", "茶")):
        categories.update(("清爽茶香", "回甘解膩"))
    if any(term in category_folded for term in ("fruit", "果茶", "果醋")):
        categories.add("酸甜果香")
    if any(term in category_folded for term in ("milk", "牛奶", "鮮乳", "奶茶")):
        categories.add("奶香濃醇")
    if "coffee" in category_folded or any(
        term in name_folded for term in ("咖啡", "美式", "拿鐵")
    ):
        categories.add("咖啡提神")
    if any(term in name for term in ("凍", "珍珠", "芋圓", "仙草")):
        categories.add("咀嚼飽足")

    if not categories:
        categories.add("其他")
    return tuple(context for context in CONTEXT_CATEGORIES if context in categories)


_HEADER_ALIASES = {
    "name": "name",
    "名稱": "name",
    "品名": "name",
    "brand": "brand",
    "品牌": "brand",
    "category": "category",
    "類別": "category",
    "volume_ml": "volume_ml",
    "容量(ml)": "volume_ml",
    "容量（ml）": "volume_ml",
    "size_label": "size_label",
    "容量規格": "size_label",
    "規格": "size_label",
    "caffeine_mg": "caffeine_mg",
    "咖啡因": "caffeine_mg",
    "咖啡因(mg)": "caffeine_mg",
    "咖啡因（mg）": "caffeine_mg",
    "sugar_g": "sugar_g",
    "糖量(g)": "sugar_g",
    "糖分": "sugar_g",
    "糖分 (g)": "sugar_g",
    "糖量 (g)": "sugar_g",
    "糖量（g）": "sugar_g",
    "糖分(g)": "sugar_g",
    "calories_kcal": "calories_kcal",
    "熱量": "calories_kcal",
    "熱量 (kcal)": "calories_kcal",
    "熱量(kcal)": "calories_kcal",
    "熱量（kcal）": "calories_kcal",
    "contexts": "contexts",
    "情境標籤": "contexts",
    "情境": "contexts",
    "price": "price",
    "價格": "price",
    "價格 (元)": "price",
    "價格(元)": "price",
    "source": "source",
    "資料來源": "source",
    "來源": "source",
}

_REQUIRED_FIELDS = {
    "name",
    "category",
    "caffeine_mg",
    "sugar_g",
    "calories_kcal",
}
_FIELD_LABELS = {
    "name": "名稱",
    "brand": "品牌",
    "category": "類別",
    "volume_ml": "容量（ml）",
    "caffeine_mg": "咖啡因（mg）",
    "sugar_g": "糖量（g）",
    "calories_kcal": "熱量（kcal）",
    "contexts": "情境標籤",
    "price": "價格",
}


class CsvImportError(ValueError):
    """Raised when a beverage CSV cannot be imported safely."""


@dataclass(frozen=True)
class Drink:
    name: str
    brand: str
    category: str
    volume_ml: int | None
    caffeine_mg: float | None
    sugar_g: float
    calories_kcal: float
    contexts: tuple[str, ...]
    price: float | None
    source: str = ""
    id: int | None = None
    size_label: str = ""
    caffeine_min_mg: float | None = None
    caffeine_max_mg: float | None = None
    caffeine_label: str = ""

    @property
    def caffeine_lower_bound_mg(self) -> float | None:
        if self.caffeine_min_mg is not None:
            return self.caffeine_min_mg
        return self.caffeine_mg

    @property
    def caffeine_upper_bound_mg(self) -> float | None:
        if self.caffeine_min_mg is not None or self.caffeine_max_mg is not None:
            return self.caffeine_max_mg
        return self.caffeine_mg

    @property
    def caffeine_display(self) -> str:
        lower = self.caffeine_lower_bound_mg
        upper = self.caffeine_upper_bound_mg
        if lower is None and upper is None:
            return "未標示"
        if lower is None:
            return f"≤{upper:g}"
        if upper is None:
            return f"≥{lower:g}"
        if lower == 0 and upper > 0:
            return f"≤{upper:g}"
        if lower == upper:
            return f"{upper:g}"
        return f"{lower:g}–{upper:g}"

    @property
    def serving_display(self) -> str:
        if self.size_label:
            return self.size_label
        if self.volume_ml is not None:
            return f"{self.volume_ml} ml"
        return "未標示"


def _nonnegative_number(value: str, field: str, row_number: int) -> float:
    normalized = value.strip().replace(",", "").replace("$", "")
    normalized = re.sub(r"(?:kcal|毫克|mg|g|元)$", "", normalized, flags=re.IGNORECASE).strip()
    try:
        number = float(normalized)
    except (AttributeError, ValueError) as error:
        raise CsvImportError(
            f"第 {row_number} 列「{_FIELD_LABELS.get(field, field)}」必須是數字。"
        ) from error
    if not math.isfinite(number) or number < 0:
        raise CsvImportError(
            f"第 {row_number} 列「{_FIELD_LABELS.get(field, field)}」必須是大於或等於 0 的有限數字。"
        )
    return number


def _parse_caffeine_range(
    value: str, row_number: int
) -> tuple[float | None, float | None, float | None, str]:
    label = value.strip()
    normalized = label.lower().replace(",", "")
    if not normalized or normalized in {"-", "—", "–"}:
        return None, None, None, label
    if "無咖啡因" in label:
        return 0.0, 0.0, 0.0, label

    numbers = [float(number) for number in re.findall(r"\d+(?:\.\d+)?", normalized)]
    if not numbers:
        raise CsvImportError(f"第 {row_number} 列「咖啡因」無法辨識：{label}")
    if any(not math.isfinite(number) or number < 0 for number in numbers):
        raise CsvImportError(f"第 {row_number} 列「咖啡因」不是有效數值：{label}")

    if len(numbers) >= 2:
        lower, upper = numbers[:2]
        if upper < lower:
            raise CsvImportError(f"第 {row_number} 列「咖啡因」範圍上下限顛倒：{label}")
    elif any(marker in normalized for marker in ("以上", "大於", ">", "至少")):
        lower, upper = numbers[0], None
    elif any(marker in normalized for marker in ("以下", "小於", "<")):
        lower, upper = 0.0, numbers[0]
    else:
        lower = upper = numbers[0]
    conservative_value = upper if upper is not None else lower
    return lower, upper, conservative_value, label


def _canonical_header(header: str) -> str | None:
    normalized = (header or "").strip()
    return _HEADER_ALIASES.get(normalized) or _HEADER_ALIASES.get(normalized.lower())


def _is_summary_row(values: dict[str, str]) -> bool:
    name = values.get("name", "")
    category = values.get("category", "")
    return "平均值" in name or "總計" in name or "筆規格" in category


def parse_drink_csv(
    file: TextIO,
    default_brand: str | None = None,
    source: str = "",
) -> tuple[list[Drink], int]:
    rows = list(csv.reader(file))
    header_index = next(
        (
            index
            for index, row in enumerate(rows)
            if {"name", "category", "caffeine_mg", "sugar_g", "calories_kcal"}
            <= {
                field
                for header in row
                if (field := _canonical_header(header)) is not None
            }
        ),
        None,
    )
    if header_index is None:
        raise CsvImportError("CSV 缺少標題列。")

    fields: dict[str, str] = {}
    for header in rows[header_index]:
        field = _canonical_header(header)
        if field:
            if field in fields:
                raise CsvImportError(f"CSV 有重複欄位：「{header.strip()}」。")
            fields[field] = header

    missing = sorted(_REQUIRED_FIELDS - fields.keys())
    if missing:
        missing_labels = "、".join(_FIELD_LABELS[field] for field in missing)
        raise CsvImportError(f"CSV 缺少必要欄位：{missing_labels}。")

    if "brand" not in fields and not default_brand:
        raise CsvImportError("CSV 缺少品牌欄位，且無法從檔名取得品牌。")

    drinks: list[Drink] = []
    seen: set[tuple[str, str, str]] = set()
    skipped_rows = 0
    for row_number, row in enumerate(rows[header_index + 1 :], start=header_index + 2):
        if not any(value.strip() for value in row):
            continue
        if len(row) > len(rows[header_index]):
            raise CsvImportError(f"第 {row_number} 列欄位數多於標題列。")
        row += [""] * (len(rows[header_index]) - len(row))
        values = {
            field: (row[rows[header_index].index(header)] or "").strip()
            for field, header in fields.items()
        }
        if _is_summary_row(values):
            skipped_rows += 1
            continue
        for field in ("name", "category"):
            if not values.get(field):
                raise CsvImportError(f"第 {row_number} 列「{_FIELD_LABELS[field]}」不可空白。")

        brand = values.get("brand") or default_brand or ""
        if not brand:
            raise CsvImportError(f"第 {row_number} 列「品牌」不可空白。")
        size_label = values.get("size_label", "")
        volume_ml: int | None = None
        raw_volume = values.get("volume_ml", "")
        if raw_volume:
            try:
                volume_ml = int(re.sub(r"\s*ml$", "", raw_volume, flags=re.IGNORECASE).strip())
            except ValueError as error:
                raise CsvImportError(
                    f"第 {row_number} 列「容量（ml）」必須是正整數。"
                ) from error
            if volume_ml <= 0:
                raise CsvImportError(f"第 {row_number} 列「容量（ml）」必須是正整數。")
            if not size_label:
                size_label = f"{volume_ml} ml"
        if not size_label:
            size_match = re.search(r"[（(](大)[）)]$", values["name"])
            size_label = size_match.group(1) if size_match else "未標示"

        caffeine_min, caffeine_max, caffeine_value, caffeine_label = _parse_caffeine_range(
            values.get("caffeine_mg", ""), row_number
        )
        raw_sugar = values.get("sugar_g", "")
        raw_calories = values.get("calories_kcal", "")
        if not raw_sugar or not raw_calories:
            raise CsvImportError(f"第 {row_number} 列糖分與熱量欄位不可空白。")
        raw_price = values.get("price", "")
        contexts = tuple(
            tag.strip()
            for tag in values.get("contexts", "").replace("；", "|").replace(";", "|").split("|")
            if tag.strip()
        )
        if not contexts:
            contexts = infer_contexts(values["name"], values["category"])
        drink = Drink(
            name=values["name"],
            brand=brand,
            category=values["category"],
            volume_ml=volume_ml,
            caffeine_mg=caffeine_value,
            sugar_g=_nonnegative_number(raw_sugar, "sugar_g", row_number),
            calories_kcal=_nonnegative_number(raw_calories, "calories_kcal", row_number),
            contexts=contexts,
            price=_nonnegative_number(raw_price, "price", row_number) if raw_price else None,
            source=values.get("source") or source,
            size_label=size_label,
            caffeine_min_mg=caffeine_min,
            caffeine_max_mg=caffeine_max,
            caffeine_label=caffeine_label,
        )
        key = (drink.name.casefold(), drink.brand.casefold(), drink.serving_display.casefold())
        if key in seen:
            raise CsvImportError(f"第 {row_number} 列與 CSV 內其他飲品名稱、品牌及容量重複。")
        seen.add(key)
        drinks.append(drink)

    if not drinks:
        raise CsvImportError("CSV 沒有任何飲品資料列。")
    return drinks, skipped_rows


def _caffeine_bounds(drink: Drink) -> tuple[float | None, float | None]:
    if drink.caffeine_min_mg is not None or drink.caffeine_max_mg is not None:
        return drink.caffeine_min_mg, drink.caffeine_max_mg
    return drink.caffeine_mg, drink.caffeine_mg


def format_caffeine_range(
    lower: float | None, upper: float | None, fallback: float | None = None
) -> str:
    if lower is None and upper is None:
        if fallback is None:
            return "未標示"
        lower = upper = fallback
    if lower is None:
        return f"≤{upper:g}"
    if upper is None:
        return f"≥{lower:g}"
    if lower == upper:
        return f"{upper:g}"
    return f"{lower:g}–{upper:g}"


@dataclass(frozen=True)
class ImportResult:
    inserted: int
    updated: int
    skipped_rows: int = 0


def _validate_price_range(
    min_price_ntd: float | None,
    max_price_ntd: float | None,
) -> None:
    for label, amount in (("最低", min_price_ntd), ("最高", max_price_ntd)):
        if amount is not None and (not math.isfinite(amount) or amount < 0):
            raise ValueError(f"{label}價格必須是大於或等於 0 的有限數字。")
    if (
        min_price_ntd is not None
        and max_price_ntd is not None
        and min_price_ntd > max_price_ntd
    ):
        raise ValueError("最低價格不可高於最高價格。")


class DrinkRepository:
    """SQLite persistence for drink catalog, preferences, and diary entries."""

    def __init__(self, database: str):
        self._connection = sqlite3.connect(database)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._create_tables()

    def _create_tables(self) -> None:
        with self._connection:
            drink_columns = self._table_columns("drinks")
            if not drink_columns:
                self._create_drinks_table()
            elif "size_label" not in drink_columns:
                self._migrate_drinks_table()

            diary_columns = self._table_columns("diary_entries")
            if not diary_columns:
                self._create_diary_table()
            elif "size_label" not in diary_columns:
                self._migrate_diary_table()

            self._connection.execute(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            self._connection.execute(
                "DELETE FROM settings WHERE key = 'daily_caffeine_limit_mg'"
            )
            self._connection.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS idx_drinks_identity
                ON drinks(name COLLATE NOCASE, brand COLLATE NOCASE, size_label COLLATE NOCASE)
                """
            )

    def _table_columns(self, table_name: str) -> set[str]:
        exists = self._connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (table_name,),
        ).fetchone()
        if not exists:
            return set()
        return {
            row["name"]
            for row in self._connection.execute(f"PRAGMA table_info({table_name})").fetchall()
        }

    def _create_drinks_table(self) -> None:
        self._connection.execute(
            """
            CREATE TABLE drinks (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                brand TEXT NOT NULL,
                category TEXT NOT NULL,
                volume_ml INTEGER CHECK (volume_ml IS NULL OR volume_ml > 0),
                size_label TEXT NOT NULL,
                caffeine_mg REAL CHECK (caffeine_mg IS NULL OR caffeine_mg >= 0),
                caffeine_min_mg REAL CHECK (caffeine_min_mg IS NULL OR caffeine_min_mg >= 0),
                caffeine_max_mg REAL CHECK (caffeine_max_mg IS NULL OR caffeine_max_mg >= 0),
                sugar_g REAL NOT NULL CHECK (sugar_g >= 0),
                calories_kcal REAL NOT NULL CHECK (calories_kcal >= 0),
                contexts TEXT NOT NULL,
                price REAL CHECK (price IS NULL OR price >= 0),
                source TEXT NOT NULL DEFAULT ''
            )
            """
        )

    def _migrate_drinks_table(self) -> None:
        self._connection.execute("ALTER TABLE drinks RENAME TO drinks_legacy")
        self._create_drinks_table()
        self._connection.execute(
            """
            INSERT INTO drinks (
                id, name, brand, category, volume_ml, size_label, caffeine_mg,
                caffeine_min_mg, caffeine_max_mg, sugar_g, calories_kcal,
                contexts, price, source
            )
            SELECT id, name, brand, category, volume_ml,
                   CAST(volume_ml AS TEXT) || ' ml', caffeine_mg, caffeine_mg,
                   caffeine_mg, sugar_g, calories_kcal, contexts, price, source
            FROM drinks_legacy
            """
        )
        self._connection.execute("DROP TABLE drinks_legacy")

    def _create_diary_table(self) -> None:
        self._connection.execute(
            """
            CREATE TABLE diary_entries (
                id INTEGER PRIMARY KEY,
                drink_name TEXT NOT NULL,
                brand TEXT NOT NULL,
                volume_ml INTEGER,
                size_label TEXT NOT NULL,
                caffeine_mg REAL,
                caffeine_min_mg REAL,
                caffeine_max_mg REAL,
                sugar_g REAL NOT NULL,
                calories_kcal REAL NOT NULL,
                consumed_at TEXT NOT NULL,
                selection_kind TEXT NOT NULL
            )
            """
        )

    def _migrate_diary_table(self) -> None:
        self._connection.execute("ALTER TABLE diary_entries RENAME TO diary_entries_legacy")
        self._create_diary_table()
        self._connection.execute(
            """
            INSERT INTO diary_entries (
                id, drink_name, brand, volume_ml, size_label, caffeine_mg,
                caffeine_min_mg, caffeine_max_mg, sugar_g, calories_kcal,
                consumed_at, selection_kind
            )
            SELECT id, drink_name, brand, volume_ml,
                   CAST(volume_ml AS TEXT) || ' ml', caffeine_mg, caffeine_mg,
                   caffeine_mg, sugar_g, calories_kcal, consumed_at, selection_kind
            FROM diary_entries_legacy
            """
        )
        self._connection.execute("DROP TABLE diary_entries_legacy")

    @staticmethod
    def _from_row(row: sqlite3.Row) -> Drink:
        return Drink(
            id=row["id"],
            name=row["name"],
            brand=row["brand"],
            category=row["category"],
            volume_ml=row["volume_ml"],
            caffeine_mg=row["caffeine_mg"],
            sugar_g=row["sugar_g"],
            calories_kcal=row["calories_kcal"],
            contexts=tuple(tag for tag in row["contexts"].split("|") if tag),
            price=row["price"],
            source=row["source"],
            size_label=row["size_label"],
            caffeine_min_mg=row["caffeine_min_mg"],
            caffeine_max_mg=row["caffeine_max_mg"],
        )

    def upsert_drinks(self, drinks: list[Drink]) -> tuple[int, int]:
        if not drinks:
            return 0, 0
        inserted = 0
        updated = 0
        rows: list[tuple[object, ...]] = []
        with self._connection:
            existing_identities = {
                (
                    row["name"].translate(_SQLITE_NOCASE_TRANSLATION),
                    row["brand"].translate(_SQLITE_NOCASE_TRANSLATION),
                    row["size_label"].translate(_SQLITE_NOCASE_TRANSLATION),
                )
                for row in self._connection.execute(
                    "SELECT name, brand, size_label FROM drinks"
                )
            }
            for drink in drinks:
                size_label = drink.size_label or drink.serving_display
                caffeine_min, caffeine_max = _caffeine_bounds(drink)
                caffeine_value = drink.caffeine_mg
                if caffeine_value is None and caffeine_max is not None:
                    caffeine_value = caffeine_max
                identity = (
                    drink.name.translate(_SQLITE_NOCASE_TRANSLATION),
                    drink.brand.translate(_SQLITE_NOCASE_TRANSLATION),
                    size_label.translate(_SQLITE_NOCASE_TRANSLATION),
                )
                if identity in existing_identities:
                    updated += 1
                else:
                    inserted += 1
                    existing_identities.add(identity)
                rows.append(
                    (
                        drink.name,
                        drink.brand,
                        drink.category,
                        drink.volume_ml,
                        size_label,
                        caffeine_value,
                        caffeine_min,
                        caffeine_max,
                        drink.sugar_g,
                        drink.calories_kcal,
                        "|".join(drink.contexts),
                        drink.price,
                        drink.source,
                    )
                )
            self._connection.executemany(
                """
                INSERT INTO drinks (
                    name, brand, category, volume_ml, size_label, caffeine_mg,
                    caffeine_min_mg, caffeine_max_mg, sugar_g, calories_kcal,
                    contexts, price, source
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(name, brand, size_label) DO UPDATE SET
                    category = excluded.category,
                    volume_ml = excluded.volume_ml,
                    caffeine_mg = excluded.caffeine_mg,
                    caffeine_min_mg = excluded.caffeine_min_mg,
                    caffeine_max_mg = excluded.caffeine_max_mg,
                    sugar_g = excluded.sugar_g,
                    calories_kcal = excluded.calories_kcal,
                    contexts = excluded.contexts,
                    price = excluded.price,
                    source = excluded.source
                """,
                rows,
            )
        return inserted, updated

    def get_drinks(self) -> list[Drink]:
        rows = self._connection.execute(
            "SELECT * FROM drinks ORDER BY name COLLATE NOCASE, brand COLLATE NOCASE"
        ).fetchall()
        return [self._from_row(row) for row in rows]

    def get_contexts(self, drinks: list[Drink] | None = None) -> list[str]:
        if drinks is None:
            drinks = self.get_drinks()
        categories = {
            category
            for drink in drinks
            for category in classify_contexts(drink.contexts)
        }
        return [category for category in CONTEXT_CATEGORIES if category in categories]

    def get_recommendation_preferences(self) -> dict[str, str]:
        defaults = {
            "recommendation_context": "不限",
            "recommendation_time": "依目前時間",
            "nutrition_preference": "均衡",
            "capacity_preference": "不限",
            "brand_preference": "不限",
            "min_price_ntd": "",
            "max_price_ntd": "",
        }
        rows = self._connection.execute(
            """
            SELECT key, value FROM settings
            WHERE key IN (
                'recommendation_context',
                'recommendation_time',
                'nutrition_preference',
                'capacity_preference',
                'brand_preference',
                'min_price_ntd',
                'max_price_ntd'
            )
            """
        ).fetchall()
        defaults.update({row["key"]: row["value"] for row in rows})
        return defaults

    def set_recommendation_preferences(
        self,
        context: str,
        time_preference: str,
        nutrition_preference: str,
        capacity_preference: str = "不限",
        min_price_ntd: float | None = None,
        max_price_ntd: float | None = None,
        brand_preference: str = "不限",
    ) -> None:
        if capacity_preference not in CAPACITY_FILTERS:
            raise ValueError("容量條件不在允許的選項中。")
        _validate_price_range(min_price_ntd, max_price_ntd)
        settings = (
            ("recommendation_context", context),
            ("recommendation_time", time_preference),
            ("nutrition_preference", nutrition_preference),
            ("capacity_preference", capacity_preference),
            ("brand_preference", brand_preference),
            ("min_price_ntd", "" if min_price_ntd is None else f"{min_price_ntd:g}"),
            ("max_price_ntd", "" if max_price_ntd is None else f"{max_price_ntd:g}"),
        )
        with self._connection:
            self._connection.executemany(
                """
                INSERT INTO settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                settings,
            )

    def log_consumption(
        self,
        drink: Drink,
        selection_kind: str,
        consumed_at: datetime | None = None,
    ) -> None:
        timestamp = (consumed_at or datetime.now().astimezone()).isoformat(timespec="seconds")
        caffeine_min, caffeine_max = _caffeine_bounds(drink)
        with self._connection:
            self._connection.execute(
                """
                INSERT INTO diary_entries (
                    drink_name, brand, volume_ml, size_label, caffeine_mg,
                    caffeine_min_mg, caffeine_max_mg, sugar_g, calories_kcal,
                    consumed_at, selection_kind
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    drink.name,
                    drink.brand,
                    drink.volume_ml,
                    drink.size_label or drink.serving_display,
                    drink.caffeine_mg,
                    caffeine_min,
                    caffeine_max,
                    drink.sugar_g,
                    drink.calories_kcal,
                    timestamp,
                    selection_kind,
                ),
            )

    def today_caffeine_total(self, now: datetime | None = None) -> float:
        today = (now or datetime.now().astimezone()).date().isoformat()
        row = self._connection.execute(
            """
            SELECT COALESCE(SUM(caffeine_max_mg), 0) AS total
            FROM diary_entries
            WHERE substr(consumed_at, 1, 10) = ?
            """,
            (today,),
        ).fetchone()
        return float(row["total"])

    def today_uncertain_caffeine_count(self, now: datetime | None = None) -> int:
        today = (now or datetime.now().astimezone()).date().isoformat()
        row = self._connection.execute(
            """
            SELECT COUNT(*) AS count
            FROM diary_entries
            WHERE substr(consumed_at, 1, 10) = ?
              AND caffeine_max_mg IS NULL
            """,
            (today,),
        ).fetchone()
        return int(row["count"])

    def recent_entries(self, limit: int = 10) -> list[sqlite3.Row]:
        if limit <= 0:
            raise ValueError("日記筆數必須大於 0。")
        return self._connection.execute(
            """
            SELECT * FROM diary_entries
            ORDER BY consumed_at DESC, id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

    def delete_diary_entry(self, entry_id: int) -> bool:
        with self._connection:
            cursor = self._connection.execute(
                "DELETE FROM diary_entries WHERE id = ?",
                (entry_id,),
            )
        return cursor.rowcount > 0

    def clear_diary(self) -> int:
        with self._connection:
            cursor = self._connection.execute("DELETE FROM diary_entries")
        return cursor.rowcount

    def close(self) -> None:
        self._connection.close()


def caffeine_intake_level(
    caffeine_mg: float | None,
    caffeine_min_mg: float | None = None,
    caffeine_max_mg: float | None = None,
) -> str:
    if caffeine_max_mg is not None:
        amount = caffeine_max_mg
    elif caffeine_min_mg is not None:
        if caffeine_min_mg >= 200:
            return "red"
        if caffeine_min_mg > 100:
            return "yellow"
        return "unknown"
    else:
        amount = caffeine_mg

    if amount is None:
        return "unknown"
    if amount >= 200:
        return "red"
    if amount > 100:
        return "yellow"
    return "green"


def import_drink_csv(
    repository: DrinkRepository,
    file: TextIO,
    default_brand: str | None = None,
    source: str = "",
) -> ImportResult:
    """Validate the entire CSV before writing any rows."""
    drinks, skipped_rows = parse_drink_csv(file, default_brand, source)
    inserted, updated = repository.upsert_drinks(drinks)
    return ImportResult(inserted, updated, skipped_rows)


def import_drink_file(repository: DrinkRepository, path: str | Path) -> ImportResult:
    csv_path = Path(path)
    content = csv_path.read_bytes()
    decoded: str | None = None
    for encoding in ("utf-8-sig", "cp950"):
        try:
            decoded = content.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if decoded is None:
        raise CsvImportError("無法解讀 CSV 編碼；請使用 UTF-8 或繁體中文 Windows（CP950）格式。")

    brand = csv_path.stem.replace("飲品資料庫 - ", "").strip()
    if brand.endswith("飲品"):
        brand = brand[: -len("飲品")].strip()
    if not brand:
        brand = None
    return import_drink_csv(
        repository,
        io.StringIO(decoded, newline=""),
        default_brand=brand,
        source=csv_path.name,
    )


def time_period_for(hour: int) -> str:
    if 5 <= hour < 11:
        return "morning"
    if 11 <= hour < 14:
        return "midday"
    if 14 <= hour < 18:
        return "afternoon"
    if 18 <= hour < 22:
        return "evening"
    return "late_night"


def eligible_drinks(
    drinks: list[Drink],
    context: str | None = None,
    caffeine_remaining_mg: float | None = None,
    capacity_filter: str = "不限",
    min_price_ntd: float | None = None,
    max_price_ntd: float | None = None,
    brand_filter: str | None = None,
) -> list[Drink]:
    if capacity_filter not in CAPACITY_FILTERS:
        raise ValueError("容量條件不在允許的選項中。")
    _validate_price_range(min_price_ntd, max_price_ntd)
    eligible = []
    for drink in drinks:
        if brand_filter and drink.brand.casefold() != brand_filter.casefold():
            continue
        if context and not (
            context in classify_contexts(drink.contexts)
            or any(tag.casefold() == context.casefold() for tag in drink.contexts)
        ):
            continue
        if not _matches_capacity_filter(drink, capacity_filter):
            continue
        if min_price_ntd is not None or max_price_ntd is not None:
            if drink.price is None:
                continue
            if min_price_ntd is not None and drink.price < min_price_ntd:
                continue
            if max_price_ntd is not None and drink.price > max_price_ntd:
                continue
        if caffeine_remaining_mg is not None:
            caffeine_upper = drink.caffeine_upper_bound_mg
            if caffeine_upper is None or caffeine_upper > caffeine_remaining_mg:
                continue
        eligible.append(drink)
    return eligible


def _matches_capacity_filter(drink: Drink, capacity_filter: str) -> bool:
    if capacity_filter == "不限":
        return True
    label = (drink.size_label or drink.serving_display).strip().casefold()
    if capacity_filter == "大/L":
        return label in {"大", "l", "大/l"}
    if capacity_filter == "M":
        return label == "m"
    return label in {"", "未標示"}


def recommendation_score(
    drink: Drink,
    preference: str = "balanced",
    time_period: str = "afternoon",
) -> float:
    if preference == "lower_calories":
        score = drink.calories_kcal + drink.sugar_g * 0.5
    elif preference == "lower_sugar":
        score = drink.sugar_g * 5 + drink.calories_kcal * 0.2
    else:
        score = drink.calories_kcal + drink.sugar_g * 2

    caffeine = drink.caffeine_upper_bound_mg
    if caffeine is None:
        caffeine = drink.caffeine_lower_bound_mg
    if caffeine is None:
        caffeine = 200
    if time_period == "evening":
        score += caffeine * 1.5
    elif time_period == "late_night":
        score += caffeine * 2.5
    return score


def rank_eligible_drinks(
    drinks: list[Drink],
    preference: str = "balanced",
    time_period: str = "afternoon",
    limit: int | None = None,
) -> list[Drink]:
    if limit is not None and limit <= 0:
        raise ValueError("推薦筆數必須大於 0。")
    ranked = sorted(
        drinks,
        key=lambda drink: (
            recommendation_score(drink, preference, time_period),
            drink.caffeine_upper_bound_mg
            if drink.caffeine_upper_bound_mg is not None
            else float("inf"),
            drink.name.casefold(),
            drink.brand.casefold(),
        ),
    )
    recommendations: list[Drink] = []
    represented_brands: set[str] = set()
    represented_drinks: set[Drink] = set()
    for drink in ranked:
        brand = drink.brand.casefold()
        if brand not in represented_brands:
            recommendations.append(drink)
            represented_brands.add(brand)
            represented_drinks.add(drink)
            if limit is not None and len(recommendations) == limit:
                return recommendations
    for drink in ranked:
        if drink not in represented_drinks:
            recommendations.append(drink)
            represented_drinks.add(drink)
            if limit is not None and len(recommendations) == limit:
                break
    return recommendations


def recommend_drinks(
    drinks: list[Drink],
    context: str | None = None,
    caffeine_remaining_mg: float | None = None,
    preference: str = "balanced",
    time_period: str = "afternoon",
    limit: int = 3,
    capacity_filter: str = "不限",
    min_price_ntd: float | None = None,
    max_price_ntd: float | None = None,
    brand_filter: str | None = None,
) -> list[Drink]:
    if limit <= 0:
        raise ValueError("推薦筆數必須大於 0。")
    candidates = eligible_drinks(
        drinks,
        context,
        caffeine_remaining_mg,
        capacity_filter,
        min_price_ntd,
        max_price_ntd,
        brand_filter,
    )
    return rank_eligible_drinks(
        candidates, preference, time_period, limit
    )


if __name__ == "__main__":
    from present import main

    main()
