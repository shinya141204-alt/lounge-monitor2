import datetime
import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault("DISABLE_SHEETS", "1")
os.environ.setdefault("DISABLE_SCHEDULER", "1")

import job_state
import moshimo_reel_queue
import shorts_release_gate
import youtube_poster

JST = datetime.timezone(datetime.timedelta(hours=9))


class ShortsStudioV2ReleaseGateTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self._prev_dir = os.environ.get("JOB_STATE_DIR")
        os.environ["JOB_STATE_DIR"] = self._tmpdir.name
        with job_state._lock:
            job_state._keys = None
            job_state._kv = None
            job_state._kv_ts = None
            job_state._local_loaded = False
            job_state._sheets_loaded = True
            job_state._turbo_loaded = False
            job_state._neg_cache.clear()

    def tearDown(self):
        if self._prev_dir is None:
            os.environ.pop("JOB_STATE_DIR", None)
        else:
            os.environ["JOB_STATE_DIR"] = self._prev_dir
        self._tmpdir.cleanup()

    def test_all_queued_episode_public_copy_passes_g2_g3_g6_compliance(self):
        episodes = moshimo_reel_queue.get_all_moshimo_episodes(allow_blocking=False)
        self.assertGreaterEqual(len(episodes), 26)
        for ep in episodes:
            violations = shorts_release_gate.validate_public_copy_compliance(
                title=str(ep.get("youtube_title") or ep.get("title") or ""),
                caption=str(ep.get("caption") or ""),
                pinned_comment=str(ep.get("pinned_comment") or ""),
            )
            self.assertEqual(
                violations,
                [],
                f"Episode {ep['ep_id']} failed G2/G3/G6 public copy compliance: {violations}",
            )
            yt_desc = moshimo_reel_queue.build_youtube_shorts_description(ep)
            yt_violations = shorts_release_gate.validate_public_copy_compliance(
                title=str(ep.get("youtube_title") or ep.get("title") or ""),
                caption=yt_desc,
                pinned_comment=moshimo_reel_queue.build_youtube_shorts_pinned_comment(ep),
            )
            self.assertEqual(
                yt_violations,
                [],
                f"Episode {ep['ep_id']} YouTube description failed G2/G3/G6: {yt_violations}",
            )

    def test_filter_releasable_is_strictly_fail_closed(self):
        cands = [{"ep_id": "ep24_skit_first_stop_counter"}]
        with self.assertRaises(shorts_release_gate.ReleaseGateError):
            shorts_release_gate.filter_releasable(cands, gate=None)  # type: ignore[arg-type]

        with self.assertRaises(shorts_release_gate.ReleaseGateError):
            shorts_release_gate.filter_releasable(cands, gate={"schema_version": "wrong", "episodes": {}})

        real_gate = shorts_release_gate.load_release_gate()
        self.assertEqual(shorts_release_gate.filter_releasable(cands, gate=real_gate), [])

    def test_fly_production_env_enforces_release_gate_by_default(self):
        with patch.dict(os.environ, {"FLY_APP_NAME": "aiseki-navi-tokyo"}, clear=False):
            os.environ.pop("SHORTS_RELEASE_GATE_ENFORCED", None)
            self.assertTrue(shorts_release_gate.is_release_gate_enforced())

        with patch.dict(os.environ, {"SHORTS_RELEASE_GATE_ENFORCED": "1"}, clear=False):
            self.assertTrue(shorts_release_gate.is_release_gate_enforced())

    def test_malformed_or_unknown_status_gate_file_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            missing_p = os.path.join(tmpdir, "missing.json")
            with self.assertRaises(shorts_release_gate.ReleaseGateError):
                shorts_release_gate.load_release_gate(missing_p)

            bad_status_p = os.path.join(tmpdir, "bad_status.json")
            with open(bad_status_p, "w", encoding="utf-8") as fp:
                json.dump(
                    {
                        "schema_version": "shorts_release_gate_v2",
                        "episodes": {"ep24_skit_first_stop_counter": {"status": "ship_it_now"}},
                    },
                    fp,
                )
            with self.assertRaises(shorts_release_gate.ReleaseGateError):
                shorts_release_gate.load_release_gate(bad_status_p)

    def test_tonight_2000_slot_quarantines_ep24_on_ig_and_youtube_without_fallback(self):
        tonight_2000 = datetime.datetime(2026, 12, 21, 20, 0, 5, tzinfo=JST)
        # Mark earlier episodes ep1..ep23 as already posted so ep24 is the exact due candidate tonight
        for ep in moshimo_reel_queue.get_all_moshimo_episodes(allow_blocking=False):
            if ep["order"] <= 23:
                job_state.mark_done(f"{moshimo_reel_queue.MOSHIMO_EPISODE_DONE_PREFIX}{ep['ep_id']}")
                job_state.mark_done(f"{youtube_poster.YOUTUBE_EPISODE_DONE_PREFIX}{ep['ep_id']}")

        mock_ig_post = MagicMock(return_value={"status": "success", "id": "should_never_fire"})
        mock_live_reel = MagicMock(return_value={"status": "success", "id": "live_should_never_fire"})
        mock_yt_upload = MagicMock(return_value={"ok": True, "video_id": "yt_should_never_fire"})

        with patch.dict(os.environ, {"SHORTS_RELEASE_GATE_ENFORCED": "1"}, clear=False), patch(
            "instagram_poster.is_reel_auto_schedule_enabled", return_value=True
        ), patch(
            "instagram_poster.check_ig_auto_post_cooldown", return_value=(False, "")
        ), patch(
            "instagram_poster.refresh_ig_token_if_needed"
        ) as mock_ig_refresh, patch(
            "instagram_poster.post_reel_to_instagram", mock_ig_post
        ), patch(
            "instagram_poster.publish_live_reel_to_instagram", mock_live_reel
        ), patch(
            "youtube_poster.is_youtube_auto_post_enabled", return_value=True
        ), patch(
            "youtube_poster._check_connected_with_upload_scope", return_value=True
        ), patch(
            "youtube_poster._check_connected_with_comment_scope", return_value=False
        ), patch(
            "youtube_poster.check_youtube_auto_post_cooldown", return_value=(False, "")
        ), patch(
            "youtube_poster.upload_short_video_to_youtube", mock_yt_upload
        ):
            ig_res = moshimo_reel_queue.dispatch_scheduled_ig_reel(
                stores=[{"name": "オリエンタルラウンジ 渋谷本店", "women": 62, "men": 37}],
                slot_label="20:00",
                is_seed=False,
                now_jst=tonight_2000,
            )
            self.assertFalse(ig_res.get("ok"))
            self.assertTrue(ig_res.get("quarantined"))
            self.assertEqual(ig_res.get("ep_id"), "ep24_skit_first_stop_counter")
            mock_ig_refresh.assert_not_called()
            mock_ig_post.assert_not_called()
            mock_live_reel.assert_not_called()

            yt_res = youtube_poster.dispatch_scheduled_youtube_short(
                stores=[],
                slot_label="20:00",
                is_seed=False,
                now_jst=tonight_2000,
            )
            self.assertFalse(yt_res.get("ok"))
            self.assertTrue(yt_res.get("quarantined"))
            self.assertEqual(yt_res.get("ep_id"), "ep24_skit_first_stop_counter")
            mock_yt_upload.assert_not_called()

    def test_sha256_binding_and_preview_vs_release_enforcement(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            mp4_file = os.path.join(tmpdir, "ep_test.mp4")
            with open(mp4_file, "wb") as fp:
                fp.write(b"\x00\x00\x00\x18ftypmp42_v2_verified_payload")

            ep = {
                "ep_id": "ep_v2_draft4",
                "youtube_title": "下書き4回、返事1行 #相席ラウンジ #Shorts",
                "caption": "3時間悩んで送った1通、返事は1行。\n\n#相席ラウンジ #LINE誤爆 #相席ナビ",
                "pinned_comment": "送らずに消した翌朝の下書き、正直に置いていってください笑",
            }
            mp4_sha = shorts_release_gate.compute_file_sha256(mp4_file)
            copy_sha = shorts_release_gate.compute_copy_sha256(
                title=ep["youtube_title"],
                caption=ep["caption"],
                pinned_comment=ep["pinned_comment"],
            )

            # 1) preview_ok MUST NOT be allowed to publish
            preview_gate = {
                "schema_version": "shorts_release_gate_v2",
                "episodes": {
                    "ep_v2_draft4": {
                        "status": "preview_ok",
                        "mp4_sha256": mp4_sha,
                        "copy_sha256": copy_sha,
                        "approved_by": "shinya",
                        "approved_at": "2026-12-21T19:00:00+09:00",
                    }
                },
            }
            ok, reason = shorts_release_gate.evaluate_candidate_release(ep, gate=preview_gate, mp4_path=mp4_file)
            self.assertFalse(ok)
            self.assertIn("preview_ok", reason)

            # 2) release_ok with valid hashes & human sign-off -> ALLOWED
            release_gate = {
                "schema_version": "shorts_release_gate_v2",
                "episodes": {
                    "ep_v2_draft4": {
                        "status": "release_ok",
                        "mp4_sha256": mp4_sha,
                        "copy_sha256": copy_sha,
                        "approved_by": "shinya",
                        "approved_at": "2026-12-21T19:00:00+09:00",
                    }
                },
            }
            ok, reason = shorts_release_gate.evaluate_candidate_release(ep, gate=release_gate, mp4_path=mp4_file)
            self.assertTrue(ok, reason)

            # 3) Mutate 1 byte of MP4 after sign-off -> BLOCKED
            with open(mp4_file, "ab") as fp:
                fp.write(b"X")
            ok_mut_mp4, reason_mp4 = shorts_release_gate.evaluate_candidate_release(
                ep, gate=release_gate, mp4_path=mp4_file
            )
            self.assertFalse(ok_mut_mp4)
            self.assertIn("MP4 SHA-256 mismatch", reason_mp4)

            # Restore MP4, mutate 1 char of caption -> BLOCKED
            with open(mp4_file, "wb") as fp:
                fp.write(b"\x00\x00\x00\x18ftypmp42_v2_verified_payload")
            tampered_ep = dict(ep, caption=ep["caption"] + "！")
            ok_mut_copy, reason_copy = shorts_release_gate.evaluate_candidate_release(
                tampered_ep, gate=release_gate, mp4_path=mp4_file
            )
            self.assertFalse(ok_mut_copy)
            self.assertIn("Public copy SHA-256 mismatch", reason_copy)

            # 4) Even if hashes match, G2/G3/G6 violation (e.g., 'OLG' or '/link/') MUST BLOCK
            bad_ep = dict(ep, caption="昨日のOLG最高！ https://aiseki-navi.com/link/oriental")
            bad_sha = shorts_release_gate.compute_copy_sha256(
                title=bad_ep["youtube_title"],
                caption=bad_ep["caption"],
                pinned_comment=bad_ep["pinned_comment"],
            )
            bad_gate = {
                "schema_version": "shorts_release_gate_v2",
                "episodes": {
                    "ep_v2_draft4": {
                        "status": "release_ok",
                        "mp4_sha256": mp4_sha,
                        "copy_sha256": bad_sha,
                        "approved_by": "shinya",
                        "approved_at": "2026-12-21T19:00:00+09:00",
                    }
                },
            }
            ok_bad, reason_bad = shorts_release_gate.evaluate_candidate_release(
                bad_ep, gate=bad_gate, mp4_path=mp4_file
            )
            self.assertFalse(ok_bad)
            self.assertIn("G2/G3/G6", reason_bad)


if __name__ == "__main__":
    unittest.main()
