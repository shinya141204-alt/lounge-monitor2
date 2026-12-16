import datetime
import os
import pathlib
import re
import tempfile
import unittest

os.environ.setdefault("DISABLE_SHEETS", "1")
os.environ.setdefault("DISABLE_SCHEDULER", "1")

import app as app_module
import column_editorial
import job_state
import moshimo_reel_queue
import store_master


JST = datetime.timezone(datetime.timedelta(hours=9))
REPO_ROOT = pathlib.Path(moshimo_reel_queue._REPO_DIR)


class Season3AndStoreReviewSeoTests(unittest.TestCase):
    def test_season3_queue_ready_when_ep1_to_ep15_done(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            prev_dir = os.environ.get("JOB_STATE_DIR")
            os.environ["JOB_STATE_DIR"] = tmpdir
            try:
                with job_state._lock:
                    job_state._keys = None
                    job_state._kv = None
                    job_state._kv_ts = None
                    job_state._local_loaded = False
                    job_state._sheets_loaded = True
                    job_state._turbo_loaded = False
                    job_state._neg_cache.clear()

                for ep in moshimo_reel_queue.MOSHIMO_EPISODES[:15]:
                    job_state.mark_done(f"{moshimo_reel_queue.MOSHIMO_EPISODE_DONE_PREFIX}{ep['ep_id']}")

                now_dec2 = datetime.datetime(2026, 12, 2, 10, 0, tzinfo=JST)
                st = moshimo_reel_queue.get_moshimo_queue_status(now_jst=now_dec2, allow_blocking=False)
                total_eps = len(moshimo_reel_queue.MOSHIMO_EPISODES)
                self.assertGreaterEqual(total_eps, 26)
                self.assertEqual(st["total_episodes"], total_eps)
                self.assertEqual(st["remaining_count"], total_eps - 15)
                self.assertFalse(st["runway_low"])
                self.assertEqual(st["due_today"], "ep16_no_early_bird")
            finally:
                if prev_dir is None:
                    os.environ.pop("JOB_STATE_DIR", None)
                else:
                    os.environ["JOB_STATE_DIR"] = prev_dir

    def test_large_vs_small_lounge_editorial_and_brand_sync(self):
        self.assertIn("large-vs-small-lounge", column_editorial.RESERVED_STATIC_SLUGS)
        cols_html = (REPO_ROOT / "templates" / "columns.html").read_text(encoding="utf-8")
        self.assertIn("large-vs-small", cols_html)
        guide_html = (REPO_ROOT / "templates" / "guide_large_vs_small_lounge.html").read_text(encoding="utf-8")
        self.assertIn("JIS（ジス）梅田", guide_html)
        self.assertNotIn("JIS梅田", guide_html)

    def test_all_63_stores_review_seo_and_aliases(self):
        self.assertIn("アグ渋谷", store_master.search_aliases("OLG ag渋谷"))
        self.assertIn("ジス梅田", store_master.search_aliases("JIS UMEDA"))
        self.assertIn("アソビバー新宿", store_master.search_aliases("ASOBIBAR 新宿"))

        client = app_module.app.test_client()
        seen_titles = set()
        seen_descs = set()
        rendered = 0
        for sname in store_master.load().keys():
            slug = store_master.slug_of(sname)
            resp = client.get(f"/store/{slug}")
            if resp.status_code != 200:
                continue
            rendered += 1
            html = resp.data.decode("utf-8")
            vis = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", html, flags=re.S)
            vis = re.sub(r"<[^>]+>", " ", vis)
            self.assertNotIn("None", vis, f"{slug}: leaked 'None' in visible text")

            title = re.search(r"<title>(.*?)</title>", html, re.S).group(1).strip()
            desc = re.search(r'<meta name="description" content="(.*?)">', html, re.S).group(1).strip()
            self.assertTrue(18 <= len(title) <= 72, f"{slug}: bad title len {len(title)}: {title}")
            self.assertTrue(50 <= len(desc) <= 175, f"{slug}: bad desc len {len(desc)}: {desc}")
            self.assertNotIn(title, seen_titles, f"Duplicate title on {slug}")
            self.assertNotIn(desc, seen_descs, f"Duplicate desc on {slug}")
            seen_titles.add(title)
            seen_descs.add(desc)
            if "ソウル" not in sname:
                self.assertIn("現在人数・レビュー評判", title, f"{slug}: missing upfront review keyword")
            self.assertIn("store-review-digest", html, f"{slug}: missing #store-review-digest")
            self.assertIn("客層・レビュー評判傾向と時間帯別の立ち回りメモ", html, f"{slug}: missing dossier heading")

        self.assertEqual(rendered, 63)


if __name__ == "__main__":
    unittest.main()
