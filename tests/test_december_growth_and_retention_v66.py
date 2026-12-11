"""
Tests for v66 December Peak Growth & Repeat-Frequency Mechanics:
1. SERP <title> & Brand Hub live headcount snippet (`#brand-live-headcount-snippet`, zero prohibited `オリラジ` / `#OLG`)
2. Store detail walkable / same-area rival live bar (`#hero-nearby-live-strip`) & 1-tap LINE consult / watch buttons (`#hero-quick-utility-row`)
3. `?s=line_share` & `?s=x_dome` inflow normalization in `analytics.py`
4. Daytime "Last Night Answer Key & Tonight Outlook" briefing (`local_db.get_daytime_briefing_summary`, `#daytime-forecast-banner`, `#store-offhours-recap`)
5. Top `/` post-pin watch/PWA prompt (`#pin-watch-prompt`) & modal top consult bar (`#modal-top-consult-bar`)
"""
import datetime
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("DISABLE_SHEETS", "1")
os.environ.setdefault("DISABLE_SCHEDULER", "1")

import analytics
import app as app_module
import local_db
import portal_guides


class TestDecemberGrowthAndRetentionV66(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()
        app_module.clear_fast_http_caches()

    def test_inflow_source_accepts_line_share_and_x_dome(self):
        self.assertEqual(analytics.normalize_inflow_source("line_share"), "line_share")
        self.assertEqual(analytics.normalize_inflow_source("line_share_20261209"), "line_share")
        self.assertEqual(analytics.normalize_inflow_source("x_dome_20261210"), "x_dome")
        self.assertIn("LINE", analytics.describe_inflow_tag("line_share"))
        self.assertIn("ドーム", analytics.describe_inflow_tag("x_dome"))

    def test_serp_titles_and_brand_headcount_snippet_no_prohibited_terms(self):
        for bkey, bmeta in portal_guides.BRAND_GUIDES.items():
            self.assertNotIn("オリラジ", bmeta.get("seo_keywords", ""), bkey)
            self.assertIn("人数", bmeta.get("seo_title", ""), bkey)

        r_price = self.client.get("/price-comparison?staff_test=1").get_data(as_text=True)
        self.assertIn("オリエンタルラウンジ・ASOBIBAR（アソビバー）・ag（アグ）・JIS（ジス）", r_price)

        r_comp = self.client.get("/guide/brand-comparison?staff_test=1").get_data(as_text=True)
        self.assertIn("<title>ag（アグ）・オリエンタルラウンジ・JIS（ジス）の違い｜", r_comp)

        r_dress = self.client.get("/guide/dress-code-cleanliness?staff_test=1").get_data(as_text=True)
        self.assertIn("<title>相席ラウンジの服装・NG基準｜オリエンタルラウンジ・ASOBIBAR（アソビバー）", r_dress)

        with app_module.data_lock:
            orig_data = list(app_module.latest_data.get("full_data") or [])
            orig_ts = app_module.latest_data.get("last_updated")
            app_module.latest_data["full_data"] = [
                {"name": "JIS 梅田", "women": 28, "men": 14, "region": "Kinki"},
                {"name": "JIS 新宿", "women": 22, "men": 19, "region": "Kanto"},
            ]
            app_module.latest_data["last_updated"] = "2026-12-09 21:15:00"
        try:
            app_module.clear_fast_http_caches()
            r_jis = self.client.get("/jis?staff_test=1").get_data(as_text=True)
            self.assertIn('id="brand-live-headcount-snippet"', r_jis)
            self.assertIn("女性50名・男性33名", r_jis)
            self.assertIn("JIS（ジス）梅田", r_jis)
        finally:
            with app_module.data_lock:
                app_module.latest_data["full_data"] = orig_data
                app_module.latest_data["last_updated"] = orig_ts
            app_module.clear_fast_http_caches()

    def test_store_detail_hero_nearby_strip_and_consult_controls(self):
        with app_module.data_lock:
            orig_data = list(app_module.latest_data.get("full_data") or [])
            orig_ts = app_module.latest_data.get("last_updated")
            app_module.latest_data["full_data"] = [
                {"name": "JIS 梅田", "women": 30, "men": 10, "region": "Kinki"},
                {"name": "OLG 大阪駅前", "women": 15, "men": 25, "region": "Kinki"},
                {"name": "OLG ag 梅田", "women": 18, "men": 12, "region": "Kinki"},
            ]
            app_module.latest_data["last_updated"] = "2026-12-09 21:20:00"
        try:
            app_module.clear_fast_http_caches()
            html = self.client.get("/store/jis-umeda?staff_test=1").get_data(as_text=True)
            self.assertIn('id="hero-nearby-live-strip"', html)
            self.assertIn("徒歩圏の他店の今", html)
            self.assertIn("男女比 最大", html)
            self.assertIn('id="hero-line-consult-btn"', html)
            self.assertIn("相方にLINEで送る", html)
            self.assertIn('id="hero-quick-watch-btn"', html)
            self.assertNotIn("#OLG", html)
            self.assertNotIn("1名入店1名入店", html)
        finally:
            with app_module.data_lock:
                app_module.latest_data["full_data"] = orig_data
                app_module.latest_data["last_updated"] = orig_ts
            app_module.clear_fast_http_caches()

    def test_top_page_has_pin_watch_prompt_and_modal_consult_bar(self):
        html = self.client.get("/?staff_test=1").get_data(as_text=True)
        self.assertIn('id="pin-watch-prompt"', html)
        self.assertIn('id="modal-top-consult-bar"', html)
        self.assertIn("/stats/weekend-index", html)
        with open("static/app.js", "r", encoding="utf-8") as f:
            app_js = f.read()
        self.assertIn("?s=line_share", app_js)
        self.assertNotIn("` #${bInfo.code}`", app_js)

    def test_daytime_briefing_summary_from_rollups_without_dummy_numbers(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_db = os.path.join(tmpdir, "test_briefing.db")
            with mock.patch.object(local_db, "DB_PATH", tmp_db), \
                 mock.patch("turbo_store.is_postgres_active", return_value=False):
                local_db._daytime_briefing_cache.clear()
                local_db.init_db()
                conn = sqlite3.connect(tmp_db)
                cur = conn.cursor()
                # Insert yesterday (2026-12-08) peak & past 2 Wednesdays (2026-12-02, 2026-11-25) 21h/22h rollups
                rows = [
                    ("2026-12-08", 22, "2026-12-08", "JIS 梅田", 12, 34.0, 42, 20.0, 26, 62.0),
                    ("2026-12-08", 21, "2026-12-08", "OLG 渋谷本店", 12, 24.0, 30, 18.0, 22, 57.0),
                    ("2026-12-02", 21, "2026-12-02", "JIS 梅田", 12, 26.0, 31, 18.0, 21, 59.0),
                    ("2026-11-25", 22, "2026-11-25", "JIS 梅田", 12, 30.0, 35, 22.0, 25, 58.0),
                ]
                cur.executemany(
                    """
                    INSERT INTO store_hourly_rollups
                    (date_jst, hour_jst, business_date, store_name, sample_count,
                     avg_women, max_women, avg_men, max_men, avg_wpct)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    rows,
                )
                conn.commit()
                conn.close()

                now_dt = datetime.datetime(2026, 12, 9, 15, 0, 0)
                brief = local_db.get_daytime_briefing_summary(now_jst=now_dt, allow_blocking=True)
                self.assertTrue(brief["has_yesterday_data"])
                self.assertEqual(brief["yesterday_top"]["seo_name"], "JIS（ジス）梅田")
                self.assertEqual(brief["yesterday_top"]["max_women"], 42)
                self.assertIn("JIS 梅田", brief["per_store_tonight_wd"])
                self.assertEqual(brief["per_store_tonight_wd"]["JIS 梅田"]["avg_women"], 28)

        # Verify Kinshicho is never misclassified into Nagoya hub, and line_share maps to line_retention in PDCA
        self.assertEqual(local_db._detect_briefing_hub_ja("OLG 錦糸町", "オリエンタルラウンジ 錦糸町", "kinshicho"), "")
        import pdca_engine
        self.assertEqual(pdca_engine._classify_sns_tag("line_share")[0], "line_retention")
        self.assertEqual(pdca_engine._classify_sns_tag("push_watch")[0], "line_retention")
        self.assertEqual(pdca_engine._classify_sns_tag("x_dome")[0], "x")

        # Verify women_comfort condition is accepted by /api/watch-intent
        r_wi = self.client.post(
            "/api/watch-intent?staff_test=1",
            json={"store_name": "JIS UMEDA", "target_cond": "women_comfort", "staff_test": True},
        )
        self.assertEqual(r_wi.status_code, 200)

    def test_temporarily_closed_jis_kumamoto_and_matsuyama_honesty_and_bridges(self):
        import concierge_matcher
        import store_hours
        import store_master

        store_master._cache = None
        self.assertTrue(store_master.is_temporarily_closed("JIS KUMAMOTO"))
        self.assertTrue(store_master.is_temporarily_closed("JIS MATSUYAMA"))
        self.assertFalse(store_master.is_temporarily_closed("JIS UMEDA"))

        # Even during Friday 21:30 JST evening hours, 0-guest suspended stores must NOT claim open
        fri_night = datetime.datetime(2026, 12, 11, 21, 30, tzinfo=store_hours.JST)
        st_kuma = store_hours.get_business_hours_status("JIS KUMAMOTO", now_jst=fri_night, total_guests=0)
        st_matsu = store_hours.get_business_hours_status("JIS MATSUYAMA", now_jst=fri_night, total_guests=0)
        self.assertFalse(st_kuma["is_open_now"])
        self.assertTrue(st_kuma["is_suspended"])
        self.assertFalse(st_matsu["is_open_now"])
        self.assertTrue(st_matsu["is_suspended"])

        with app_module.data_lock:
            orig_data = list(app_module.latest_data.get("full_data") or [])
            orig_ts = app_module.latest_data.get("last_updated")
            app_module.latest_data["full_data"] = [
                {"name": "OLG 熊本", "women": 24, "men": 16, "region": "Kyushu"},
                {"name": "JIS KUMAMOTO", "women": 0, "men": 0, "region": "Kyushu"},
                {"name": "JIS MATSUYAMA", "women": 0, "men": 0, "region": "Shikoku"},
                {"name": "OLG ag広島", "women": 20, "men": 14, "region": "Chugoku"},
            ]
            app_module.latest_data["last_updated"] = "2026-12-11 21:30:00"
        try:
            app_module.clear_fast_http_caches()
            import re as _re
            h_kuma = self.client.get("/store/jis-kumamoto?staff_test=1").get_data(as_text=True)
            vis_kuma = _re.sub(r"<script.*?</script>", "", h_kuma, flags=_re.S)
            self.assertIn("長期休業中（公式発表）", vis_kuma)
            self.assertIn('data-suspension-badge="長期休業中（公式発表）"', h_kuma)
            self.assertIn("/store/oriental-lounge-kumamoto", vis_kuma)
            self.assertNotIn("0 : 0（空席）", vis_kuma)

            h_matsu = self.client.get("/store/jis-matsuyama?staff_test=1").get_data(as_text=True)
            vis_matsu = _re.sub(r"<script.*?</script>", "", h_matsu, flags=_re.S)
            self.assertIn("休業・公式配信休止中", vis_matsu)
            self.assertIn('data-suspension-badge="休業・公式配信休止中"', h_matsu)
            self.assertIn("/area/chugoku-shikoku", vis_matsu)
            self.assertIn("閉店確認", vis_matsu)
            self.assertNotIn("0 : 0（空席）", vis_matsu)

            # Active store OLG 熊本 must NOT suggest hopping to suspended JIS 熊本
            h_olg_kuma = self.client.get("/store/oriental-lounge-kumamoto?staff_test=1").get_data(as_text=True)
            self.assertNotIn('data-hero-nearby-pill="JIS（ジス）熊本"', h_olg_kuma)

            # Concierge must NOT recommend suspended 0-guest stores
            plan = concierge_matcher.diagnose_tonight_plan(
                live_stores=app_module.latest_data["full_data"],
                area="fukuoka",
                audience="men",
                now_jst=fri_night,
            )
            self.assertNotEqual(plan["primary"]["raw_name"], "JIS KUMAMOTO")
        finally:
            with app_module.data_lock:
                app_module.latest_data["full_data"] = orig_data
                app_module.latest_data["last_updated"] = orig_ts
            app_module.clear_fast_http_caches()


if __name__ == "__main__":
    unittest.main()
