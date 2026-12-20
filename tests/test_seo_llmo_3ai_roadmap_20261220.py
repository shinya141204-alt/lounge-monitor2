"""
test_seo_llmo_3ai_roadmap_20261220.py - 3社合意 SEO × LLMO 統合施策（Step 1〜Step 3＋クロス監査境界条件）回帰テスト
"""

import datetime
import json
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

from bs4 import BeautifulSoup

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

_TMP = tempfile.mkdtemp(prefix="aiseki_seo_llmo_20261220_")
os.environ.setdefault("DISABLE_SCHEDULER", "1")
os.environ.setdefault("DISABLE_SHEETS", "1")
os.environ.setdefault("LOCAL_DB_PATH", os.path.join(_TMP, "test.db"))
os.environ.setdefault("JOB_STATE_DIR", os.path.join(_TMP, "state"))
os.environ.setdefault("APP_LOG_PATH", os.path.join(_TMP, "app.log"))
os.environ.setdefault("LATEST_STATUS_SNAPSHOT_FILE", os.path.join(_TMP, "latest_status_cache.json"))
os.environ.setdefault("SECRET_KEY", "test-secret-seo-llmo-20261220")

import analytics  # noqa: E402
import app as app_module  # noqa: E402
import indexnow_client  # noqa: E402
import seo_store_experiment  # noqa: E402

app_module.local_db.init_db()

JST = datetime.timezone(datetime.timedelta(hours=9))


class SeoLlmo3AiRoadmapTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()
        app_module.clear_fast_http_caches()

    def test_step1_llms_offhours_residual_suspended_partial_and_outage_boundaries(self):
        """営業時間外残存正数・休業店残存正数・片側欠測・NaN・営業時間中全店取得障害の厳密境界検証"""
        import importlib
        seo_bp = importlib.import_module("routes.seo_feeds_bp")

        with app_module.data_lock:
            saved_full = list(app_module.latest_data.get("full_data") or [])
            saved_lu = app_module.latest_data.get("last_updated")
            saved_seed = app_module.latest_data.get("is_seed")
            app_module.latest_data["is_seed"] = False
            # Daytime residual positive counts + suspended store positive count + malformed NaN/negative
            app_module.latest_data["full_data"] = [
                {"name": "OLG ag渋谷", "women": 18, "men": 12, "region": "Kanto"},
                {"name": "JIS MATSUYAMA", "women": 10, "men": 8, "region": "Chugoku"},
                {"name": "JIS UMEDA", "women": 0, "men": 0, "region": "Kinki"},
            ]
            app_module.latest_data["last_updated"] = "2026-12-20 11:00:00"

        sample_30d = {
            "window_days": 30,
            "data_status": "ok",
            "stores_with_samples": 59,
            "total_hourly_samples": 104738,
            "csv_download_url": "https://aiseki-navi.com/stats/monthly.csv",
            "interactive_waveform_url": "https://aiseki-navi.com/stats#hourly-stats",
            "license": "https://creativecommons.org/licenses/by/4.0/",
            "top_stores_30d_avg_women": [
                {
                    "store_slug": "jis-umeda",
                    "store_name": "JIS（ジス）梅田",
                    "brand_name": "JIS（ジス）",
                    "area_label": "大阪・梅田",
                    "sample_count": 2083,
                    "avg_women": 72.1,
                    "peak_women": 205,
                    "avg_men": 59.0,
                    "avg_female_ratio_pct": 60.1,
                    "store_url": "https://aiseki-navi.com/store/jis-umeda",
                }
            ],
        }
        try:
            # 1) Daytime 11:00 JST -> residual positive counts MUST become null (closed_off_hours / temporarily_closed)
            day_dt = datetime.datetime(2026, 12, 20, 11, 0, 0, tzinfo=JST)
            with mock.patch.object(seo_bp, "_current_jst_now", return_value=day_dt), \
                 mock.patch.object(seo_bp, "_get_stable_30d_summary_cached", return_value=sample_30d):
                app_module.clear_fast_http_caches()
                facts_day = self.client.get("/api/llms-facts.json?staff_test=1").get_json()
                llms_day = self.client.get("/llms.txt?staff_test=1").get_data(as_text=True)

            self.assertEqual(facts_day["schema_version"], "2.2")
            ds_day = facts_day["dataset_summary"]
            self.assertEqual(ds_day["national_live_status"], "closed_off_hours")
            self.assertIsNone(ds_day["national_live_women"])
            self.assertIsNone(ds_day["national_live_men"])
            self.assertIsNone(ds_day["national_live_total"])

            ag_day = next(s for s in facts_day["stores"] if s["slug"] == "ag-shibuya")
            self.assertEqual(ag_day["live_status"], "closed_off_hours")
            self.assertIsNone(ag_day["women"])
            self.assertIsNone(ag_day["men"])

            matsu_day = next(s for s in facts_day["stores"] if s["slug"] == "jis-matsuyama")
            self.assertEqual(matsu_day["live_status"], "temporarily_closed")
            self.assertIsNone(matsu_day["women"])

            self.assertNotIn("女性 0 名 : 男性 0 名", llms_day)
            self.assertIn("closed_off_hours", llms_day)
            self.assertIn("104,738", llms_day)

            # 2) Evening 21:30 JST with scraper outage (empty full_data) -> national_live_status == 'no_data' (NOT closed_off_hours!)
            night_dt = datetime.datetime(2026, 12, 20, 21, 30, 0, tzinfo=JST)
            with app_module.data_lock:
                app_module.latest_data["full_data"] = []
                app_module.latest_data["last_updated"] = "2026-12-20 21:30:00"
            with mock.patch.object(seo_bp, "_current_jst_now", return_value=night_dt), \
                 mock.patch.object(app_module, "restore_latest_data_if_empty", return_value=False):
                app_module.clear_fast_http_caches()
                facts_outage = self.client.get("/api/llms-facts.json?staff_test=1").get_json()
                llms_outage = self.client.get("/llms.txt?staff_test=1").get_data(as_text=True)
            self.assertEqual(facts_outage["dataset_summary"]["national_live_status"], "no_data")
            self.assertIn("no_data", llms_outage)

            # 3) Evening 21:30 JST -> active store (>0), open empty store (0:0), one-sided None (no_data), NaN/negative (no_data), suspended positive (temporarily_closed)
            with app_module.data_lock:
                app_module.latest_data["is_seed"] = False
                app_module.latest_data["full_data"] = [
                    {"name": "OLG ag渋谷", "women": 24, "men": 16, "region": "Kanto"},
                    {"name": "JIS UMEDA", "women": 0, "men": 0, "region": "Kinki"},
                    {"name": "OLG 恵比寿", "women": 15, "men": None, "region": "Kanto"},
                    {"name": "OLG 新宿", "women": float("nan"), "men": -3, "region": "Kanto"},
                    {"name": "JIS MATSUYAMA", "women": 12, "men": 9, "region": "Chugoku"},
                ]
                app_module.latest_data["last_updated"] = "2026-12-20 21:30:00"
            with mock.patch.object(seo_bp, "_current_jst_now", return_value=night_dt):
                app_module.clear_fast_http_caches()
                facts_night = self.client.get("/api/llms-facts.json?staff_test=1").get_json()

            ds_night = facts_night["dataset_summary"]
            self.assertEqual(ds_night["national_live_status"], "live_open")
            self.assertEqual(ds_night["national_live_women"], 24)
            self.assertEqual(ds_night["national_live_men"], 16)
            by_slug = {s["slug"]: s for s in facts_night["stores"]}
            self.assertEqual(by_slug["ag-shibuya"]["live_status"], "measured")
            self.assertEqual(by_slug["ag-shibuya"]["women"], 24)
            self.assertEqual(by_slug["jis-umeda"]["live_status"], "measured")
            self.assertEqual(by_slug["jis-umeda"]["women"], 0)
            self.assertIsNone(by_slug["jis-umeda"]["female_ratio_pct"])
            self.assertEqual(by_slug["oriental-lounge-ebisu"]["live_status"], "no_data")
            self.assertIsNone(by_slug["oriental-lounge-ebisu"]["women"])
            self.assertEqual(by_slug["oriental-lounge-shinjuku"]["live_status"], "no_data")
            self.assertEqual(by_slug["jis-matsuyama"]["live_status"], "temporarily_closed")
            self.assertIsNone(by_slug["jis-matsuyama"]["women"])
        finally:
            with app_module.data_lock:
                app_module.latest_data["full_data"] = saved_full
                app_module.latest_data["last_updated"] = saved_lu
                app_module.latest_data["is_seed"] = saved_seed
            app_module.clear_fast_http_caches()

    def test_step1_ai_bot_crawl_telemetry_isolated_from_human_pv(self):
        """AIボット巡回は ai_bot_crawl のみに記録され、page_view / human_pv を一切汚染しないこと"""
        self.assertIn("ai_bot_crawl", analytics.ALLOWED_EVENTS)
        self.assertNotIn("ai_bot_crawl", app_module._BEACON_ALLOWED_EVENTS)

        with analytics._lock:
            before_pv = sum(v for (_, ev, _), v in analytics._pending.items() if ev == "page_view")
            before_ai = dict(analytics._pending)

        r1 = self.client.get(
            "/llms.txt",
            headers={"User-Agent": "Mozilla/5.0 (compatible; OAI-SearchBot/1.0; +https://openai.com/searchbot)"},
        )
        r2 = self.client.get(
            "/store/ag-shibuya",
            headers={"User-Agent": "Mozilla/5.0 (compatible; PerplexityBot/1.0; +https://perplexity.ai/perplexitybot)"},
        )
        r_staff = self.client.get(
            "/api/llms-facts.json?staff_test=1",
            headers={"User-Agent": "Mozilla/5.0 (compatible; Claude-SearchBot/1.0)"},
        )
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r_staff.status_code, 200)

        r_spoof = self.client.post(
            "/api/track",
            json={"event": "ai_bot_crawl", "label": "OAI-SearchBot @ /llms.txt"},
            headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) Safari/605.1.15"},
        )
        self.assertEqual(r_spoof.status_code, 204)

        today = analytics._today()
        with analytics._lock:
            after_pv = sum(v for (_, ev, _), v in analytics._pending.items() if ev == "page_view")
            oai_cnt = analytics._pending.get((today, "ai_bot_crawl", "OAI-SearchBot @ /llms.txt"), 0) - before_ai.get(
                (today, "ai_bot_crawl", "OAI-SearchBot @ /llms.txt"), 0
            )
            ppx_cnt = analytics._pending.get((today, "ai_bot_crawl", "PerplexityBot @ /store/*"), 0) - before_ai.get(
                (today, "ai_bot_crawl", "PerplexityBot @ /store/*"), 0
            )
            claude_staff_cnt = analytics._pending.get(
                (today, "ai_bot_crawl", "Claude-SearchBot @ /api/llms-facts.json"), 0
            ) - before_ai.get((today, "ai_bot_crawl", "Claude-SearchBot @ /api/llms-facts.json"), 0)

        self.assertEqual(after_pv, before_pv, "AI crawler requests must never increment human page_view")
        self.assertEqual(oai_cnt, 1)
        self.assertEqual(ppx_cnt, 1)
        self.assertEqual(claude_staff_cnt, 0, "staff_test=1 probes must not increment ai_bot_crawl")

    def test_step1_indexnow_endpoint_allowlist_and_testing_guard(self):
        """IndexNow 検証キー配信・許可リスト正規表現（/./link/ 遮断）・テスト環境自動抑止の検証"""
        key = indexnow_client.get_indexnow_key()
        resp = self.client.get(f"/{key}.txt")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_data(as_text=True), key)
        self.assertEqual(self.client.get("/indexnow-key.txt").status_code, 404)

        cleaned = indexnow_client.sanitize_indexnow_urls([
            "/store/ag-shibuya",
            "https://aiseki-navi.com/guide/brand-comparison",
            "https://aiseki-navi.com/stats/year-end-2026",
            "https://aiseki-navi.com/./link/dating_bachelor",
            "https://aiseki-navi.com/link/dating_bachelor",
            "/link/night_care_supplement?from=/for-women",
            "https://aiseki-navi.com/staff/analytics",
            "https://aiseki-navi.com/api/status",
            "https://aiseki-navi.com/store/ag-shibuya?staff_test=1",
            "https://evil.example.com/store/ag-shibuya",
        ])
        self.assertEqual(
            cleaned,
            [
                "https://aiseki-navi.com/store/ag-shibuya",
                "https://aiseki-navi.com/guide/brand-comparison",
                "https://aiseki-navi.com/stats/year-end-2026",
            ],
        )
        # Under test env (DISABLE_SHEETS=1 / TESTING), notify_indexnow_urls without dry_run MUST NOT perform network I/O
        res_disabled = indexnow_client.notify_indexnow_urls(cleaned)
        self.assertEqual(res_disabled["status"], "disabled")
        self.assertEqual(res_disabled["url_count"], 0)

        res_dry = indexnow_client.notify_indexnow_urls(cleaned, dry_run=True)
        self.assertEqual(res_dry["status"], "dry_run")
        self.assertEqual(res_dry["url_count"], 3)

    def test_step1_and_step3_store_jsonld_entity_separation_and_abba_cohort_isolation(self):
        """JSON-LD WebPage + BarOrPub 主体分離、ABBA均衡14ペア整合、対照群リンクスピルオーバー抑止の検証"""
        self.assertEqual(len(seo_store_experiment.MATCHED_STORE_PAIRS), 14)
        self.assertEqual(len(seo_store_experiment.TREATMENT_SLUGS), 14)
        self.assertEqual(len(seo_store_experiment.CONTROL_SLUGS), 14)
        self.assertTrue(seo_store_experiment.TREATMENT_SLUGS.isdisjoint(seo_store_experiment.CONTROL_SLUGS))
        self.assertEqual(set(seo_store_experiment._TREATMENT_CUSTOM_TITLES), set(seo_store_experiment.TREATMENT_SLUGS))
        self.assertEqual(set(seo_store_experiment._DISTRICT_LABELS), set(seo_store_experiment.TREATMENT_SLUGS))

        seen_titles = set()
        for slug in sorted(seo_store_experiment.TREATMENT_SLUGS):
            resp = self.client.get(f"/store/{slug}?staff_test=1")
            self.assertEqual(resp.status_code, 200, slug)
            html = resp.get_data(as_text=True)
            soup = BeautifulSoup(html, "html.parser")
            title = (soup.title.string or "").strip()
            self.assertLessEqual(len(title), 68, f"{slug} title too long: {title}")
            self.assertNotIn("ラウンジ オリエンタルラウンジ", title)
            self.assertNotIn("YATAKOI", title)
            self.assertNotIn("OLG", title)
            self.assertNotIn(title, seen_titles, f"Duplicate title on {slug}")
            seen_titles.add(title)
            self.assertIn('data-seo-cohort="treatment_v1"', html)
            mat = soup.find(id="store-previsit-decision-matrix")
            self.assertIsNotNone(mat, f"Treatment store {slug} missing #store-previsit-decision-matrix")
            self.assertNotIn("/link/", str(mat))
            self.assertNotIn("None", mat.get_text(" ", strip=True))
            # Ensure no newly added cross-links inside #store-previsit-decision-matrix point to Control cohort slugs
            for a_tag in mat.find_all("a", href=True):
                href = a_tag["href"]
                if href.startswith("/store/"):
                    target_slug = href.split("/store/", 1)[1].split("?", 1)[0].strip("/")
                    self.assertNotIn(target_slug, seo_store_experiment.CONTROL_SLUGS, f"Spillover link {href} on {slug}")

        # Verify JSON-LD entity separation & category accuracy (ag-umeda -> 相席ラウンジ, asobibar-shinjuku -> 相席バー, xix-okayama -> no double prefix)
        for check_slug, expected_url, expected_desc_prefix in (
            ("ag-umeda", "https://ag-ree.jp/", "相席ラウンジ ag（アグ）梅田"),
            ("asobibar-shinjuku", "https://asobibar.net/", "相席バー ASOBIBAR（アソビバー）新宿"),
            ("xix-okayama", "https://xix-thelounge.com/", "相席ラウンジXIX"),
        ):
            r_st = self.client.get(f"/store/{check_slug}?staff_test=1").get_data(as_text=True)
            soup_st = BeautifulSoup(r_st, "html.parser")
            ld_nodes = []
            for sc in soup_st.find_all("script", attrs={"type": "application/ld+json"}):
                parsed = json.loads(sc.string)
                ld_nodes.extend(parsed if isinstance(parsed, list) else [parsed])
            wp_node = next((n for n in ld_nodes if n.get("@type") == "WebPage"), None)
            venue_node = next((n for n in ld_nodes if isinstance(n.get("@type"), list) and "BarOrPub" in n["@type"]), None)
            self.assertIsNotNone(wp_node)
            self.assertIsNotNone(venue_node)
            self.assertEqual(wp_node["url"], f"https://aiseki-navi.com/store/{check_slug}")
            self.assertEqual(wp_node["publisher"]["name"], "相席ナビ編集部")
            self.assertEqual(wp_node["about"]["@id"], venue_node["@id"])
            self.assertEqual(venue_node["url"], expected_url)
            self.assertEqual(venue_node["sameAs"], [expected_url])
            self.assertTrue(venue_node["description"].startswith(expected_desc_prefix), venue_node["description"])
            self.assertNotIn("相席ラウンジ 相席", venue_node["description"])

        # Verify all 14 Control stores do NOT render treatment decision matrix
        for slug in sorted(seo_store_experiment.CONTROL_SLUGS):
            resp = self.client.get(f"/store/{slug}?staff_test=1")
            self.assertEqual(resp.status_code, 200, slug)
            html = resp.get_data(as_text=True)
            self.assertIn('data-seo-cohort="control_v1"', html, slug)
            self.assertNotIn('id="store-previsit-decision-matrix"', html, slug)

    def test_step3_page1_low_ctr_columns_have_upfront_tables_and_zero_direct_affiliate(self):
        """1ページ目低CTRコラム2本の即答比較表（<main>先頭3.5KB以内）・税込整合・直 /link/ ゼロの検証"""
        for path, expected_snippet in (
            ("/guide/brand-comparison", "結論：オリエンタルラウンジ・ag（アグ）・JIS（ジス）・ASOBIBAR（アソビバー）の違い早見表"),
            ("/guide/dress-code-cleanliness", "受付で迷わない「アイテム別の入店OK／NG」即答早見表"),
        ):
            resp = self.client.get(f"{path}?staff_test=1")
            self.assertEqual(resp.status_code, 200, path)
            html = resp.get_data(as_text=True)
            self.assertIn(expected_snippet, html)
            main_pos = html.index("<main>")
            self.assertLess(html.index(expected_snippet) - main_pos, 3500, f"Upfront table too deep in <main> on {path}")
            self.assertNotIn("/link/", html)


if __name__ == "__main__":
    unittest.main()
