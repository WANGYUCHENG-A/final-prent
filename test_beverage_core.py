import io
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from beverage_core import (
    CONTEXT_CATEGORIES,
    CsvImportError,
    Drink,
    DrinkRepository,
    caffeine_intake_level,
    classify_context_tag,
    eligible_drinks,
    import_drink_csv,
    import_drink_file,
    rank_eligible_drinks,
    recommend_drinks,
    time_period_for,
)


class BeverageCoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.repository = DrinkRepository(
            str(Path(self.temporary_directory.name) / "test.sqlite3")
        )

    def tearDown(self) -> None:
        self.repository.close()
        self.temporary_directory.cleanup()

    def test_imports_chinese_csv_and_updates_matching_drink(self) -> None:
        contents = (
            "名稱,品牌,類別,容量(ml),咖啡因(mg),糖量(g),熱量(kcal),情境標籤,價格,資料來源\n"
            "青茶,好茶店,茶,500,35,0,10,通勤|讀書,35,官方營養頁\n"
        )
        imported = import_drink_csv(self.repository, io.StringIO(contents))
        self.assertEqual((imported.inserted, imported.updated), (1, 0))
        updated = contents.replace(",35,0,10,", ",20,0,5,")
        updated_result = import_drink_csv(self.repository, io.StringIO(updated))
        self.assertEqual((updated_result.inserted, updated_result.updated), (0, 1))

        drinks = self.repository.get_drinks()
        self.assertEqual(len(drinks), 1)
        self.assertEqual(drinks[0].caffeine_mg, 20)
        self.assertEqual(drinks[0].contexts, ("通勤", "讀書"))
        self.assertEqual(drinks[0].source, "官方營養頁")

    def test_bulk_upsert_preserves_case_insensitive_identity_counts(self) -> None:
        inserted, updated = self.repository.upsert_drinks(
            [
                Drink(
                    "Black Tea", "Tea Shop", "tea", 500, 20, 3, 80, (), 30,
                    size_label="M",
                ),
                Drink(
                    "black tea", "tea shop", "tea", 500, 20, 4, 90, (), 35,
                    size_label="m",
                ),
                Drink("Straße", "Brand", "tea", 500, 0, 0, 0, (), 10),
                Drink("STRASSE", "Brand", "tea", 500, 0, 0, 0, (), 10),
            ]
        )

        self.assertEqual((inserted, updated), (3, 1))
        drinks = self.repository.get_drinks()
        self.assertEqual(len(drinks), 3)
        black_tea = next(drink for drink in drinks if drink.name.casefold() == "black tea")
        self.assertEqual((black_tea.sugar_g, black_tea.price), (4, 35))
        self.assertEqual(
            self.repository.upsert_drinks([]),
            (0, 0),
        )

    def test_invalid_csv_does_not_partially_import_rows(self) -> None:
        contents = (
            "name,brand,category,volume_ml,caffeine_mg,sugar_g,calories_kcal,"
            "contexts,price\n"
            "青茶,好茶店,茶,500,35,0,10,通勤,35\n"
            "奶茶,好茶店,奶茶,500,40,-1,250,下午茶,60\n"
        )
        with self.assertRaisesRegex(CsvImportError, "第 3 列"):
            import_drink_csv(self.repository, io.StringIO(contents))
        self.assertEqual(self.repository.get_drinks(), [])

    def test_imports_cp950_source_with_size_and_caffeine_range(self) -> None:
        contents = (
            "飲品店營養資料\n備註：全糖數據\n\n"
            "品名,類別,容量規格,咖啡因,糖分 (g),熱量 (kcal),價格 (元)\n"
            "青茶,純茶,M,100-200毫克 (黃燈),25.2,105.6,\n"
            '全品項平均值 / 價格總計,1 筆規格,-,-,25.2,105.6,"$5,387"\n'
        )
        path = Path(self.temporary_directory.name) / "Tea Shop.csv"
        path.write_bytes(contents.encode("cp950"))

        result = import_drink_file(self.repository, path)

        self.assertEqual((result.inserted, result.updated, result.skipped_rows), (1, 0, 1))
        drink = self.repository.get_drinks()[0]
        self.assertEqual(drink.brand, "Tea Shop")
        self.assertEqual(drink.serving_display, "M")
        self.assertIsNone(drink.volume_ml)
        self.assertEqual((drink.caffeine_min_mg, drink.caffeine_max_mg), (100, 200))
        self.assertEqual(drink.caffeine_display, "100–200")
        self.assertIsNone(drink.price)
        self.assertEqual(drink.source, "Tea Shop.csv")

    def test_imports_all_bundled_brand_catalogs(self) -> None:
        catalog_directory = Path(__file__).with_name("data")
        expected_counts = {
            "龍角": 103,
            "清心": 91,
            "得正": 90,
        }

        for filename in (
            "龍角飲品.csv",
            "飲品資料庫 - 清心.csv",
            "飲品資料庫 - 得正.csv",
        ):
            result = import_drink_file(self.repository, catalog_directory / filename)
            self.assertEqual(result.updated, 0)

        drinks = self.repository.get_drinks()
        brand_counts = {
            brand: sum(drink.brand == brand for drink in drinks)
            for brand in expected_counts
        }
        self.assertEqual(brand_counts, expected_counts)
        dragon_corner_drinks = [
            drink for drink in drinks if drink.brand == "龍角"
        ]
        self.assertEqual(len(dragon_corner_drinks), expected_counts["龍角"])
        self.assertTrue(all(drink.contexts for drink in dragon_corner_drinks))
        dragon_contexts = {
            context
            for drink in dragon_corner_drinks
            for context in drink.contexts
        }
        self.assertTrue(
            {"清爽茶香", "酸甜果香", "奶香濃醇", "咖啡提神"}
            <= dragon_contexts
        )
        self.assertTrue(
            eligible_drinks(dragon_corner_drinks, context="奶香濃醇")
        )
        dezheng_oolong = next(
            drink
            for drink in drinks
            if drink.brand == "得正" and drink.name == "春烏龍(大)"
        )
        self.assertEqual(dezheng_oolong.caffeine_max_mg, 100)

    def test_import_infers_contexts_when_csv_context_field_is_blank(self) -> None:
        contents = (
            "name,brand,category,volume_ml,caffeine_mg,sugar_g,calories_kcal,"
            "contexts,price\n"
            "Green tea,Shop,Tea,500,20,0,10,,30\n"
            "Milk tea,Shop,Milk Tea,500,20,5,100,,40\n"
        )
        import_drink_csv(self.repository, io.StringIO(contents))

        drinks = {drink.name: drink for drink in self.repository.get_drinks()}
        self.assertEqual(
            drinks["Green tea"].contexts, ("清爽茶香", "回甘解膩")
        )
        self.assertIn("奶香濃醇", drinks["Milk tea"].contexts)

    def test_caffeine_range_is_conservative_for_limits_and_diary_totals(self) -> None:
        ranged = Drink(
            "範圍茶", "品牌", "茶", None, 200, 1, 10, (), 30,
            caffeine_min_mg=101, caffeine_max_mg=200,
        )
        open_ended = Drink(
            "高咖啡因茶", "品牌", "茶", None, 201, 1, 10, (), 30,
            caffeine_min_mg=201,
        )
        unknown = Drink("咖啡因未標示", "品牌", "茶", None, None, 1, 10, (), None)

        self.assertEqual(
            [drink.name for drink in recommend_drinks(
                [ranged, open_ended, unknown], caffeine_remaining_mg=200
            )],
            ["範圍茶"],
        )
        self.repository.log_consumption(ranged, "推薦")
        self.repository.log_consumption(unknown, "推薦")
        self.assertEqual(self.repository.today_caffeine_total(), 200)
        self.assertEqual(self.repository.today_uncertain_caffeine_count(), 1)

    def test_recommendations_apply_context_caffeine_and_time_preference(self) -> None:
        caffeinated = Drink(
            "濃茶", "好茶店", "茶", 500, 100, 10, 100, ("通勤",), 40
        )
        decaf = Drink(
            "無咖啡因茶", "好茶店", "茶", 500, 0, 5, 200, ("通勤",), 40
        )
        unrelated = Drink(
            "檸檬水", "好茶店", "果汁", 500, 0, 5, 20, ("放鬆",), 40
        )
        drinks = [caffeinated, decaf, unrelated]

        afternoon = recommend_drinks(
            drinks, context="通勤", preference="balanced", time_period="afternoon"
        )
        evening = recommend_drinks(
            drinks, context="通勤", preference="balanced", time_period="evening"
        )
        within_limit = recommend_drinks(
            drinks, context="通勤", caffeine_remaining_mg=20
        )

        self.assertEqual(afternoon[0].name, "濃茶")
        self.assertEqual(evening[0].name, "無咖啡因茶")
        self.assertEqual([drink.name for drink in within_limit], ["無咖啡因茶"])
        self.assertNotIn(unrelated, afternoon)

    def test_nutrition_preferences_change_ranking(self) -> None:
        low_calorie = Drink(
            "低熱高糖", "品牌", "茶", 500, 0, 20, 80, (), 30
        )
        low_sugar = Drink(
            "低糖高熱", "品牌", "茶", 500, 0, 1, 400, (), 30
        )

        calories_first = recommend_drinks(
            [low_calorie, low_sugar], preference="lower_calories"
        )
        sugar_first = recommend_drinks(
            [low_calorie, low_sugar], preference="lower_sugar"
        )

        self.assertEqual(calories_first[0].name, "低熱高糖")
        self.assertEqual(sugar_first[0].name, "低糖高熱")

    def test_recommendations_include_other_brands_when_eligible(self) -> None:
        light_drink = Drink("Light", "Brand A", "tea", 500, 0, 0, 10, (), 30)
        richer_drink = Drink("Richer", "Brand B", "tea", 500, 0, 0, 300, (), 30)
        another_light_drink = Drink(
            "Light 2", "Brand A", "tea", 500, 0, 0, 12, (), 30
        )

        recommendations = recommend_drinks(
            [light_drink, richer_drink, another_light_drink], limit=3
        )

        self.assertEqual(recommendations[0].brand, "Brand A")
        self.assertEqual(recommendations[1].brand, "Brand B")
        self.assertEqual(len(recommendations), 3)

        one_brand_only = recommend_drinks(
            [light_drink, another_light_drink], limit=3
        )
        self.assertEqual(len(one_brand_only), 2)
        self.assertEqual({drink.brand for drink in one_brand_only}, {"Brand A"})

    def test_full_ranking_preserves_brand_diversity_and_recommendation_prefix(self) -> None:
        best_a = Drink("A best", "Brand A", "tea", 500, 0, 0, 10, (), 30)
        best_b = Drink("B best", "Brand B", "tea", 500, 0, 0, 15, (), 30)
        second_a = Drink("A second", "Brand A", "tea", 500, 0, 0, 20, (), 30)
        best_c = Drink("C best", "Brand C", "tea", 500, 0, 0, 30, (), 30)
        drinks = [best_a, best_b, second_a, best_c, best_a]

        ranked = rank_eligible_drinks(drinks)

        self.assertEqual(
            [drink.name for drink in ranked],
            ["A best", "B best", "C best", "A second"],
        )
        self.assertEqual(
            recommend_drinks(drinks, limit=3),
            ranked[:3],
        )
        self.assertEqual(
            rank_eligible_drinks(drinks, limit=2),
            ranked[:2],
        )

    def test_capacity_filter_matches_labels_without_guessing_numeric_sizes(self) -> None:
        drinks = [
            Drink("大杯", "品牌", "茶", None, 0, 0, 0, (), None, size_label="大"),
            Drink("L杯", "品牌", "茶", None, 0, 0, 0, (), None, size_label="L"),
            Drink("M杯", "品牌", "茶", None, 0, 0, 0, (), None, size_label="M"),
            Drink("未標示", "品牌", "茶", None, 0, 0, 0, (), None, size_label="未標示"),
            Drink("數字容量", "品牌", "茶", 500, 0, 0, 0, (), None),
            Drink("S杯", "品牌", "茶", None, 0, 0, 0, (), None, size_label="S"),
        ]

        self.assertEqual(
            {drink.name for drink in eligible_drinks(drinks, capacity_filter="大/L")},
            {"大杯", "L杯"},
        )
        self.assertEqual(
            [drink.name for drink in recommend_drinks(drinks, capacity_filter="M")],
            ["M杯"],
        )
        self.assertEqual(
            [drink.name for drink in eligible_drinks(drinks, capacity_filter="未標示")],
            ["未標示"],
        )
        self.assertEqual(len(eligible_drinks(drinks)), len(drinks))

    def test_price_range_filters_and_excludes_unknown_prices_only_when_active(self) -> None:
        drinks = [
            Drink("低價", "品牌", "茶", 500, 0, 0, 0, (), 30),
            Drink("區間內", "品牌", "茶", 500, 0, 0, 0, (), 50),
            Drink("高價", "品牌", "茶", 500, 0, 0, 0, (), 80),
            Drink("未標價", "品牌", "茶", 500, 0, 0, 0, (), None),
        ]

        self.assertEqual(
            [drink.name for drink in eligible_drinks(drinks, min_price_ntd=40, max_price_ntd=60)],
            ["區間內"],
        )
        self.assertEqual(
            {drink.name for drink in recommend_drinks(drinks, min_price_ntd=40)},
            {"區間內", "高價"},
        )
        self.assertEqual(
            [drink.name for drink in eligible_drinks(drinks, max_price_ntd=40)],
            ["低價"],
        )
        self.assertEqual(
            {drink.name for drink in eligible_drinks(drinks)},
            {"低價", "區間內", "高價", "未標價"},
        )
        with self.assertRaises(ValueError):
            eligible_drinks(drinks, min_price_ntd=60, max_price_ntd=40)

    def test_brand_filter_is_case_insensitive_and_applies_to_recommendations(self) -> None:
        drinks = [
            Drink("青茶", "TeaShop", "茶", 500, 20, 0, 10, (), 30),
            Drink("烏龍", "Other", "茶", 500, 30, 0, 20, (), 35),
        ]

        self.assertEqual(
            [drink.brand for drink in eligible_drinks(drinks, brand_filter="teashop")],
            ["TeaShop"],
        )
        self.assertEqual(
            [drink.brand for drink in recommend_drinks(drinks, brand_filter="Other")],
            ["Other"],
        )

    def test_daily_total_uses_date_and_records_choice_snapshot(self) -> None:
        drink = Drink("青茶", "好茶店", "茶", 500, 35, 0, 10, (), 35)
        today = datetime(2026, 12, 7, 9, 0)
        self.repository.log_consumption(drink, "推薦", consumed_at=today)
        self.repository.log_consumption(
            drink, "隨機", consumed_at=today - timedelta(days=1)
        )

        self.assertEqual(self.repository.today_caffeine_total(today), 35)
        entries = self.repository.recent_entries()
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0]["drink_name"], "青茶")
        self.assertEqual(entries[0]["selection_kind"], "推薦")

    def test_diary_entries_can_be_deleted_individually_or_cleared(self) -> None:
        drink = Drink("青茶", "好茶店", "茶", 500, 35, 0, 10, (), 35)
        self.repository.log_consumption(drink, "推薦")
        self.repository.log_consumption(drink, "推薦")
        entries = self.repository.recent_entries()

        self.assertTrue(self.repository.delete_diary_entry(entries[0]["id"]))
        self.assertFalse(self.repository.delete_diary_entry(entries[0]["id"]))
        self.assertEqual(len(self.repository.recent_entries()), 1)
        self.assertEqual(self.repository.clear_diary(), 1)
        self.assertEqual(self.repository.clear_diary(), 0)
        self.assertEqual(self.repository.recent_entries(), [])

    def test_per_cup_caffeine_intake_levels_use_requested_thresholds(self) -> None:
        self.assertEqual(caffeine_intake_level(0), "green")
        self.assertEqual(caffeine_intake_level(100), "green")
        self.assertEqual(caffeine_intake_level(100.1), "yellow")
        self.assertEqual(caffeine_intake_level(199.9), "yellow")
        self.assertEqual(caffeine_intake_level(200), "red")
        self.assertEqual(caffeine_intake_level(None), "unknown")
        self.assertEqual(caffeine_intake_level(100, 50, 100), "green")
        self.assertEqual(caffeine_intake_level(200, 101, 200), "red")
        self.assertEqual(caffeine_intake_level(50, 50, None), "unknown")

    def test_removes_obsolete_daily_caffeine_limit_setting(self) -> None:
        database_path = Path(self.temporary_directory.name) / "legacy-limit.sqlite3"
        connection = sqlite3.connect(database_path)
        connection.execute(
            "CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?)",
            ("daily_caffeine_limit_mg", "200"),
        )
        connection.commit()
        connection.close()

        repository = DrinkRepository(str(database_path))
        try:
            row = repository._connection.execute(
                "SELECT value FROM settings WHERE key = ?",
                ("daily_caffeine_limit_mg",),
            ).fetchone()
            self.assertIsNone(row)
        finally:
            repository.close()

    def test_context_tags_are_reduced_to_broad_groups(self) -> None:
        self.assertEqual(
            classify_context_tag("清爽低卡"),
            ("清爽茶香", "低卡輕盈"),
        )
        self.assertEqual(
            classify_context_tag("酸甜果香咀嚼"),
            ("酸甜果香", "咀嚼飽足"),
        )
        self.assertEqual(classify_context_tag("人氣隱藏版"), ("其他",))
        self.repository.upsert_drinks(
            [
                Drink("A", "B", "tea", 500, 0, 0, 0, ("清爽低卡",), 10),
                Drink("C", "B", "tea", 500, 0, 0, 0, ("酸甜果香咀嚼",), 10),
            ]
        )
        self.assertEqual(
            self.repository.get_contexts(),
            ["清爽茶香", "酸甜果香", "咀嚼飽足", "低卡輕盈"],
        )
        self.assertLessEqual(len(CONTEXT_CATEGORIES), 9)

    def test_contexts_can_be_calculated_from_preloaded_drinks(self) -> None:
        drinks = [
            Drink("青茶", "品牌", "茶", 500, 0, 0, 0, ("清爽低卡",), 30)
        ]

        self.assertEqual(
            self.repository.get_contexts(drinks),
            ["清爽茶香", "低卡輕盈"],
        )
        self.assertEqual(self.repository.get_drinks(), [])

    def test_recommendation_preferences_are_persisted(self) -> None:
        expected = {
            "recommendation_context": "低卡輕盈",
            "recommendation_time": "晚上",
            "nutrition_preference": "低糖優先",
            "capacity_preference": "M",
            "brand_preference": "清心",
            "min_price_ntd": "30",
            "max_price_ntd": "60",
        }
        self.assertEqual(
            self.repository.get_recommendation_preferences()["capacity_preference"],
            "不限",
        )
        self.assertEqual(
            self.repository.get_recommendation_preferences()["brand_preference"],
            "不限",
        )
        self.assertEqual(
            self.repository.get_recommendation_preferences()["min_price_ntd"], ""
        )
        self.repository.set_recommendation_preferences(
            "低卡輕盈", "晚上", "低糖優先", "M", 30, 60, "清心"
        )
        self.assertEqual(self.repository.get_recommendation_preferences(), expected)
        with self.assertRaises(ValueError):
            self.repository.set_recommendation_preferences(
                "低卡輕盈", "晚上", "低糖優先", "M", 60, 30
            )
        self.assertEqual(self.repository.get_recommendation_preferences(), expected)

    def test_migrates_existing_database_without_losing_diary_entries(self) -> None:
        legacy_path = Path(self.temporary_directory.name) / "legacy.sqlite3"
        connection = sqlite3.connect(legacy_path)
        connection.executescript(
            """
            CREATE TABLE drinks (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                brand TEXT NOT NULL,
                category TEXT NOT NULL,
                volume_ml INTEGER NOT NULL,
                caffeine_mg REAL NOT NULL,
                sugar_g REAL NOT NULL,
                calories_kcal REAL NOT NULL,
                contexts TEXT NOT NULL,
                price REAL NOT NULL,
                source TEXT NOT NULL DEFAULT '',
                UNIQUE (name COLLATE NOCASE, brand COLLATE NOCASE, volume_ml)
            );
            CREATE TABLE diary_entries (
                id INTEGER PRIMARY KEY,
                drink_name TEXT NOT NULL,
                brand TEXT NOT NULL,
                volume_ml INTEGER NOT NULL,
                caffeine_mg REAL NOT NULL,
                sugar_g REAL NOT NULL,
                calories_kcal REAL NOT NULL,
                consumed_at TEXT NOT NULL,
                selection_kind TEXT NOT NULL
            );
            INSERT INTO drinks VALUES
                (1, 'Green tea', 'Tea shop', 'tea', 500, 35, 0, 10, '', 30, '');
            INSERT INTO diary_entries VALUES
                (1, 'Green tea', 'Tea shop', 500, 35, 0, 10, '2026-12-07T09:00:00', '推薦');
            """
        )
        connection.close()

        migrated = DrinkRepository(str(legacy_path))
        try:
            drink = migrated.get_drinks()[0]
            entry = migrated.recent_entries()[0]
            self.assertEqual(drink.serving_display, "500 ml")
            self.assertEqual(drink.caffeine_display, "35")
            self.assertEqual(entry["size_label"], "500 ml")
            self.assertEqual(entry["caffeine_max_mg"], 35)
        finally:
            migrated.close()

    def test_time_period_boundaries(self) -> None:
        self.assertEqual(time_period_for(4), "late_night")
        self.assertEqual(time_period_for(5), "morning")
        self.assertEqual(time_period_for(11), "midday")
        self.assertEqual(time_period_for(14), "afternoon")
        self.assertEqual(time_period_for(18), "evening")
        self.assertEqual(time_period_for(22), "late_night")


if __name__ == "__main__":
    unittest.main()
