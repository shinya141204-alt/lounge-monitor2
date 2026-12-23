import datetime
import io
import os
import tempfile
import unittest
from unittest import mock

from PIL import Image

import app as app_module
import job_state
import note_poster
import ogp_generator
import pdca_engine
import peak_calendar
import sns_editorial
import sns_insights_loop
import sns_workflows
import store_master
import threads_poster
import x_poster

JST = datetime.timezone(datetime.timedelta(hours=9))


class SnsOverhaul20261223Tests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self._orig_state_file = job_state._LOCAL_FILE
        self._orig_testing = app_module.app.testing
        job_state._LOCAL_FILE = os.path.join(self._tmpdir.name, "job_state.json")
        job_state.reset_cache_for_tests()
        app_module.app.testing = True
        app_module.clear_fast_http_caches()
        self.client = app_module.app.test_client()

    def tearDown(self):
        app_module.app.testing = self._orig_testing
        app_module.clear_fast_http_caches()
        job_state._LOCAL_FILE = self._orig_state_file
        job_state.reset_cache_for_tests()
        self._tmpdir.cleanup()

    def test_peak_calendar_christmas_year_end_and_auto_revert(self):
        # 2026-12-23 (Wed) -> regular
        self.assertEqual(peak_calendar.night_tier("2026-12-23"), "regular")
        self.assertEqual(peak_calendar.resolve_x_search_slots("2026-12-23"), ())
        self.assertFalse(peak_calendar.should_pause_x_data_law("2026-12-23"))

        # 2026-12-24 (Thu: Christmas Eve) -> special_peak
        self.assertEqual(peak_calendar.night_tier("2026-12-24"), "special_peak")
        self.assertEqual(peak_calendar.resolve_x_search_slots("2026-12-24"), ("22:00", "23:30"))
        self.assertTrue(peak_calendar.should_pause_x_data_law("2026-12-24"))

        # 07:00 JST business-day boundary: 2026-12-25 01:30 JST belongs to 2026-12-24 business night
        late_xmas_eve = datetime.datetime(2026, 12, 25, 1, 30, tzinfo=JST)
        self.assertEqual(peak_calendar.coerce_biz_date(late_xmas_eve).isoformat(), "2026-12-24")

        # 2026-12-26 (Sat) -> 3 slots including 20:15
        self.assertEqual(peak_calendar.resolve_x_search_slots("2026-12-26"), ("20:15", "22:00", "23:30"))

        # 2026-12-28..30 (Mon-Wed Year-End peak) -> special_peak
        for d in ("2026-12-28", "2026-12-29", "2026-12-30"):
            self.assertEqual(peak_calendar.night_tier(d), "special_peak")
            self.assertEqual(peak_calendar.resolve_x_search_slots(d), ("22:00", "23:30"))

        # 2026-12-31 (Thu) & 2027-01-06 (Wed) -> automatic revert to regular
        self.assertEqual(peak_calendar.night_tier("2026-12-31"), "regular")
        self.assertEqual(peak_calendar.resolve_x_search_slots("2026-12-31"), ())
        self.assertEqual(peak_calendar.night_tier("2027-01-06"), "regular")

        # Data-Law pauses on special_peak (12/24) unless force=True
        xmas_1915 = datetime.datetime(2026, 12, 24, 19, 20, tzinfo=JST)
        res = sns_workflows.execute_scheduled_x_data_law_post(slot_label="19:15", force=False, now_jst=xmas_1915)
        self.assertEqual(res["status"], "skipped")
        self.assertIn("special peak", res["reason"])

    def test_x_search_catcher_same_hub_gap_regional_b_slot_and_rotation(self):
        stores = [
            {"name": "JIS SHINJUKU", "women": 82, "men": 28, "region": "Kanto"},
            {"name": "OLG 新宿", "women": 16, "men": 34, "region": "Kanto"},
            {"name": "JIS UMEDA", "women": 76, "men": 30, "region": "Kinki"},
            {"name": "OLG 梅田", "women": 18, "men": 32, "region": "Kinki"},
            {"name": "OLG 大分", "women": 22, "men": 12, "region": "Kyushu"},
            {"name": "CLOVERS HIROSHIMA", "women": 19, "men": 11, "region": "Chugoku"},
            {"name": "OLG 熊本", "women": 15, "men": 10, "region": "Kyushu"},
            {"name": "OLG 渋谷", "women": None, "men": None, "region": "Kanto"},  # missing counts excluded
        ]
        dt1 = datetime.datetime(2026, 12, 24, 22, 10, tzinfo=JST)
        txt1, rep1 = x_poster.build_x_search_catcher_post(stores, slot_label="22:00", now_jst=dt1, record_rotation=True)
        self.assertLessEqual(x_poster.compute_twitter_weight(txt1), 272)
        self.assertNotIn("渋谷", txt1)  # None counts never printed as 0名
        # Both Shinjuku stores + 1 regional store + deep-link area=shinjuku
        self.assertIn("JIS（ジス）新宿", txt1)
        self.assertIn("オリエンタルラウンジ 新宿", txt1)
        self.assertIn("pt", txt1)
        self.assertIn("&area=shinjuku", rep1)

        # Next slot rotates away from Shinjuku to Umeda!
        dt2 = datetime.datetime(2026, 12, 24, 23, 35, tzinfo=JST)
        txt2, rep2 = x_poster.build_x_search_catcher_post(stores, slot_label="23:30", now_jst=dt2, record_rotation=True)
        self.assertIn("JIS（ジス）梅田", txt2)
        self.assertIn("オリエンタルラウンジ 梅田", txt2)
        self.assertIn("&area=umeda", rep2)
        self.assertNotEqual(txt1, txt2)

        # Single-store-per-hub fallback never falsely claims "同じ駅でも...割れている"
        single_stores = [
            {"name": "JIS SHINJUKU", "women": 24, "men": 18, "region": "Kanto"},
            {"name": "OLG 梅田", "women": 20, "men": 16, "region": "Kinki"},
        ]
        txt_single, _ = x_poster.build_x_search_catcher_post(single_stores, slot_label="22:00", now_jst=dt1)
        self.assertNotIn("同じ駅でも", txt_single)
        self.assertNotIn("割れている", txt_single)

    def test_note_attribution_separation_and_title_issue_non_collision(self):
        self.assertEqual(pdca_engine._classify_sns_tag("note_fri21")[0], "note")
        self.assertEqual(pdca_engine._classify_sns_tag("note_bio")[0], "note")
        self.assertEqual(pdca_engine._classify_sns_tag("ref_note")[0], "note")
        self.assertEqual(pdca_engine._classify_sns_tag("threads_bio")[0], "threads")

        sig_2026 = note_poster._normalize_title_signature(
            "【2026年末・国内59店舗の一次統計】相席ラウンジの混雑と男女比を公開します（104,738観測）"
        )
        sig_2027 = note_poster._normalize_title_signature(
            "【2027年1月・国内59店舗の一次統計】相席ラウンジの混雑と男女比を公開します（112,400観測）"
        )
        self.assertNotEqual(sig_2026, sig_2027)

        rep = note_poster.build_note_reply_text(
            "https://note.com/aiseki_navi/n/n1ecf3d399e20",
            title="【2026年末・国内59店舗の一次統計】相席ラウンジの混雑と男女比を公開します",
        )
        self.assertIn("/stats?s=note_x_reply", rep)

    def test_delivery_status_token_refresh_does_not_wipe_publish_error_and_balanced_pruning(self):
        t1 = datetime.datetime(2026, 12, 22, 21, 20, tzinfo=JST)
        t2 = datetime.datetime(2026, 12, 22, 21, 26, tzinfo=JST)
        sns_editorial.record_sns_delivery_status("threads", "error", slot_label="21:15", detail="Step2 HTTP 400", now_jst=t1)
        sns_editorial.record_sns_delivery_status("threads", "token_refreshed", detail="weekly refresh", now_jst=t2)

        health = sns_editorial.get_sns_delivery_health(allow_blocking=True)
        self.assertEqual(health["threads"]["state"], "error")
        self.assertIn("Step2 HTTP 400", health["threads"]["last_error"])
        self.assertTrue(health["threads"]["last_token_refresh_at"])

        # Per-channel pruning keeps Threads & note posts alive when X adds 90 posts
        many_posts = [
            {"channel": "threads", "post_id": f"th_{i}", "published_at": f"2026-11-{10 + i:02d} 21:20:00"}
            for i in range(6)
        ] + [
            {"channel": "note", "post_id": f"nt_{i}", "published_at": f"2026-11-{10 + i:02d} 12:20:00"}
            for i in range(4)
        ] + [
            {"channel": "x", "post_id": f"x_{i}", "published_at": f"2026-12-{(i % 20) + 1:02d} 22:00:00"}
            for i in range(90)
        ]
        pruned = sns_insights_loop._prune_posts_per_channel(many_posts, max_total=50, min_per_channel=6)
        self.assertEqual(sum(1 for p in pruned if p["channel"] == "threads"), 6)
        self.assertEqual(sum(1 for p in pruned if p["channel"] == "note"), 4)

    def test_all_63_stores_dynamic_ogp_header_watch_btn_and_line_bot_filter(self):
        master_stores = store_master.load() or {}
        self.assertGreaterEqual(len(master_stores), 60)

        # Verify live + off-hours store OGP image rendering and /store/<slug> meta tag wiring
        sample_slug = "jis-umeda"
        r_page = self.client.get(f"/store/{sample_slug}?staff_test=1")
        self.assertEqual(r_page.status_code, 200)
        html = r_page.get_data(as_text=True)
        self.assertIn(f"https://aiseki-navi.com/ogp/store/{sample_slug}.png?s=", html)
        self.assertNotIn("https://aiseki-navi.com/ogp/live.png", html)

        # Check /ogp/store/<slug>.png returns a valid 1200x630 PNG across every registered store slug
        checked = 0
        for canonical_name, meta in master_stores.items():
            sl = str((meta or {}).get("slug") or "") or store_master.slug_of(canonical_name)
            resp = self.client.get(f"/ogp/store/{sl}.png")
            self.assertEqual(resp.status_code, 200, f"Failed OGP for {canonical_name} ({sl})")
            self.assertEqual(resp.mimetype, "image/png")
            if checked < 3:
                im = Image.open(io.BytesIO(resp.data))
                self.assertEqual(im.size, (1200, 630))
            checked += 1
        self.assertEqual(checked, len(master_stores))

        # Verify PC header #header-x-btn is an in-site button (no external x.com link) while preserving .beacon-dot
        r_home = self.client.get("/?staff_test=1")
        home_html = r_home.get_data(as_text=True)
        self.assertIn('id="header-x-btn"', home_html)
        self.assertIn('data-ui-click="triggerHeaderWatchNotify"', home_html)
        self.assertNotIn('id="header-x-btn" href="https://x.com', home_html)

        # Verify LINE crawler UAs are classified as bots
        for ua in ("facebookexternalhit/1.1;line-poker/1.0", "Linespider/1.1", "Twitterbot/1.0"):
            with app_module.app.test_request_context("/store/" + sample_slug + "?s=line_share", headers={"User-Agent": ua}):
                self.assertTrue(app_module._is_bot_request(), ua)


if __name__ == "__main__":
    unittest.main()
