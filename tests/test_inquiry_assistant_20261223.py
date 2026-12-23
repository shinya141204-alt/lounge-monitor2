import json
import os
import tempfile
import unittest
from unittest import mock

import app as app_module
import contact_form
import inquiry_assistant
import job_state
import ops_governance


class InquiryAssistant20261223Tests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self._orig_state_file = job_state._LOCAL_FILE
        self._orig_env_dir = os.environ.get("JOB_STATE_DIR")
        self._orig_testing = app_module.app.testing
        os.environ["JOB_STATE_DIR"] = self._tmpdir.name
        job_state._LOCAL_FILE = os.path.join(self._tmpdir.name, "job_state.json")
        job_state.reset_cache_for_tests()
        ops_governance.invalidate_governance_cache()
        inquiry_assistant._last_sheets_backfill_mono = 0.0
        app_module.app.testing = True
        app_module.clear_fast_http_caches()
        self.client = app_module.app.test_client()

    def tearDown(self):
        app_module.app.testing = self._orig_testing
        app_module.clear_fast_http_caches()
        if self._orig_env_dir is None:
            os.environ.pop("JOB_STATE_DIR", None)
        else:
            os.environ["JOB_STATE_DIR"] = self._orig_env_dir
        job_state._LOCAL_FILE = self._orig_state_file
        job_state.reset_cache_for_tests()
        ops_governance.invalidate_governance_cache()
        self._tmpdir.cleanup()

    def _login_master(self):
        with self.client.session_transaction() as sess:
            sess["is_staff"] = True
            sess["is_master"] = True
            sess["auth_gen"] = app_module._compute_session_auth_gen(True)

    def _login_field_staff(self):
        with self.client.session_transaction() as sess:
            sess["is_staff"] = True
            sess["is_master"] = False
            sess["auth_gen"] = app_module._compute_session_auth_gen(False)

    def test_triage_classification_and_smart_draft_for_real_inbox_patterns(self):
        # 1. IBJ "相席寿司" -> Tier S Partner
        ibj_inq = {
            "id": "inq_ibj",
            "category": "business",
            "category_label": "取材・広告・提携のご相談",
            "name": "株式会社IBJ",
            "email": "t***@ibjapan.jp",
            "has_email": True,
            "message": (
                "ご担当者様\n\n株式会社IBJの谷本と申します。\n\n"
                "弊社では、レストラン「SHARI」と連携し、上質なお寿司と出会いを楽しめる「相席寿司」を展開しております。\n"
                "貴サイトでのご紹介・掲載をご相談できればと思い、ご連絡いたしました。\n"
                "掲載可否や掲載条件等についてお伺いできますと幸いです。"
            ),
        }
        tri_ibj = inquiry_assistant.classify_inquiry(ibj_inq)
        self.assertEqual(tri_ibj["tier"], "tier_s_partner")
        self.assertTrue(tri_ibj["reply_needed"])
        self.assertFalse(tri_ibj["auto_collapse"])

        draft_ibj = inquiry_assistant.build_reply_draft(ibj_inq, triage=tri_ibj, mode="positive")
        self.assertEqual(draft_ibj["addressee"], "株式会社IBJ 谷本様")
        self.assertIn("「相席寿司」", draft_ibj["subject"])
        self.assertIn("株式会社IBJ 谷本様", draft_ibj["body"])
        self.assertIn("「相席寿司」", draft_ibj["body"])
        # Must never invent fake yen prices
        self.assertNotIn("万円", draft_ibj["body"])

        # 2. Affiliate CPA pitch from Gmail -> Tier B Affiliate
        aff_inq = {
            "id": "inq_aff",
            "category": "business",
            "name": "佐々木 奎輔",
            "email": "z***@gmail.com",
            "has_email": True,
            "message": "合同会社パルメディアの佐々木と申します。マッチングアプリ・出会い系案件を成果報酬型で広告掲載いただける媒体を探しております。テスト掲載からご検討ください。",
        }
        tri_aff = inquiry_assistant.classify_inquiry(aff_inq)
        self.assertEqual(tri_aff["tier"], "tier_b_affiliate")
        draft_aff = inquiry_assistant.build_reply_draft(aff_inq, triage=tri_aff)
        self.assertIn("合同会社パルメディア", draft_aff["addressee"])

        # 3. M&A / SEO report / Foreign travel catalog -> Cold Pitch Noise (even if category='correction')
        for noise_inq in (
            {
                "id": "n1",
                "category": "other",
                "name": "RIKKA M&A 運営事務局",
                "email": "s***@contact.rikkama.jp",
                "message": "事業を売買できる場です。売却価格の目安は無料で試算できます。",
            },
            {
                "id": "n2",
                "category": "other",
                "name": "竹田",
                "email": "i***@risingsun-info.tokyo",
                "message": "Googleマップの順位・無料でレポートをお作りします。診断希望とご返信ください。",
            },
            {
                "id": "n3",
                "category": "correction",
                "name": "Martin Lang",
                "email": "m***@touristcove.com",
                "message": "Hi, I would like to list aiseki-navi.com in Tourist, a travel catalog.",
            },
        ):
            tri_n = inquiry_assistant.classify_inquiry(noise_inq)
            self.assertEqual(tri_n["tier"], "cold_pitch_noise", noise_inq["id"])
            self.assertTrue(tri_n["auto_collapse"])
            self.assertFalse(tri_n["reply_needed"])

        # Foreign travel catalog bot is also caught at form gate
        self.assertTrue(
            contact_form.detect_spam_reason(
                {"name": "Martin", "email": "m@touristcove.com", "message": "I would like to list in Tourist, a travel catalog."}
            )
        )

        # 4. Legitimate Japanese takedown/correction -> Urgent Compliance
        rem_inq = {
            "id": "inq_rem",
            "category": "removal",
            "name": "店舗責任者 佐藤",
            "email": "s***@lounge-example.jp",
            "has_email": True,
            "message": "当店の営業時間表記に誤りがあるため訂正をお願いいたします。",
        }
        self.assertEqual(inquiry_assistant.classify_inquiry(rem_inq)["tier"], "urgent_compliance")

    def test_encrypted_email_vault_and_sheets_hmac_backfill(self):
        with mock.patch("sheets_store.is_disabled", return_value=True), \
             mock.patch("health.send_alert", return_value=True):
            contact_form.store_inquiry(
                {
                    "category": "business",
                    "name": "株式会社IBJ",
                    "email": "tanimoto.secret@ibjapan.jp",
                    "message": "株式会社IBJの谷本と申します。「相席寿司」の掲載可否・掲載条件についてご相談です。",
                },
                ip_hash="a4ac4fb598768373",
            )

        inqs = ops_governance.list_inquiries(allow_blocking=True)
        self.assertEqual(len(inqs), 1)
        self.assertEqual(inqs[0]["email"], "t***@ibjapan.jp")

        # Verify raw job_state.json on disk NEVER contains plaintext email (encrypted via AES-256-GCM obf2:)
        with open(job_state._resolve_local_file(), "r", encoding="utf-8") as f:
            disk_raw = f.read()
        self.assertNotIn("tanimoto.secret@ibjapan.jp", disk_raw)
        self.assertIn("obf2:", disk_raw)

        # Master resolution decrypts exact recipient address
        self.assertEqual(inquiry_assistant.resolve_inquiry_raw_email(inqs[0], allow_sheets_backfill=False), "tanimoto.secret@ibjapan.jp")

        # Simulate pre-upgrade inquiry without vault entry -> backfills via cryptographic email_hash match from Sheets
        job_state.set_value("token:inquiry_emails", "")
        fake_sheet_rows = [
            ["2026-12-23 17:09:28", "取材・広告・提携のご相談", "無関係", "wrong@ibjapan.jp", "別件", "0000", "ua"],
            ["2026-12-23 17:09:28", "取材・広告・提携のご相談", "株式会社IBJ", "tanimoto.secret@ibjapan.jp", "本文", "a4ac", "ua"],
        ]
        inquiry_assistant._last_sheets_backfill_mono = 0.0
        with mock.patch("sheets_store.is_disabled", return_value=False), \
             mock.patch("sheets_store._read_ws_rows_or_none", return_value=fake_sheet_rows):
            restored = inquiry_assistant.resolve_inquiry_raw_email(inqs[0], allow_sheets_backfill=True)
        self.assertEqual(restored, "tanimoto.secret@ibjapan.jp")

    def test_master_auth_header_injection_direct_send_and_noise_archive(self):
        with mock.patch("sheets_store.is_disabled", return_value=True), \
             mock.patch("health.send_alert", return_value=True):
            contact_form.store_inquiry(
                {
                    "category": "business",
                    "name": "株式会社IBJ",
                    "email": "tanimoto@ibjapan.jp",
                    "message": "株式会社IBJの谷本と申します。「相席寿司」の掲載可否・掲載条件についてご相談です。",
                },
                ip_hash="1111222233334444",
            )
            contact_form.store_inquiry(
                {
                    "category": "other",
                    "name": "RIKKA M&A",
                    "email": "sales@contact.rikkama.jp",
                    "message": "事業を売買できる場です。売却価格の目安は無料で試算できます。",
                },
                ip_hash="5555666677778888",
            )

        inqs = ops_governance.list_inquiries(allow_blocking=True)
        ibj_id = next(it["id"] for it in inqs if "IBJ" in it["name"])

        # Field staff and anonymous users must be blocked (401)
        self._login_field_staff()
        r_unauth = self.client.post(
            "/api/ops/governance",
            json={"action": "send_inquiry_reply", "inquiry_id": ibj_id, "subject": "件名", "body": "テスト本文1234567890"},
            headers={"Origin": "http://localhost"},
        )
        self.assertEqual(r_unauth.status_code, 401)

        # Master login
        self._login_master()
        hdr = {"Origin": "http://localhost"}

        # Safari / iCloud Keychain auto-generated password (xxxxxx-xxxxxx-xxxxxx) must be rejected upfront with clear guidance
        r_keychain_bad = self.client.post(
            "/api/ops/governance",
            json={
                "action": "save_mail_sender",
                "provider": "smtp",
                "smtp_host": "smtp.gmail.com",
                "smtp_port": 465,
                "smtp_user": "owner@gmail.com",
                "smtp_password": "hyrab1-cdef23-ghij45",
            },
            headers=hdr,
        )
        self.assertEqual(r_keychain_bad.status_code, 400)
        self.assertIn("自動生成パスワード", r_keychain_bad.get_json()["error"])

        # Save SMTP sender config (spaces in 16-char Gmail App Password stripped & secret masked)
        r_cfg = self.client.post(
            "/api/ops/governance",
            json={
                "action": "save_mail_sender",
                "provider": "smtp",
                "from_name": "相席ナビ運営事務局",
                "smtp_host": "smtp.gmail.com",
                "smtp_port": 465,
                "smtp_user": "owner@gmail.com",
                "smtp_password": "abcd efgh ijkl mnop",
            },
            headers=hdr,
        )
        self.assertEqual(r_cfg.status_code, 200)
        cfg_json = r_cfg.get_json()
        self.assertTrue(cfg_json["ok"])
        self.assertTrue(cfg_json["mail_sender"]["configured"])
        # Secret password must never leak in API response or /staff/ops?format=json
        self.assertNotIn("abcdefghijklmnop", json.dumps(cfg_json))
        ops_json = self.client.get("/staff/ops?format=json").get_json()
        self.assertNotIn("abcdefghijklmnop", json.dumps(ops_json))
        self.assertNotIn("tanimoto@ibjapan.jp", json.dumps(ops_json))

        # Header injection attempt rejected
        bad_inj = inquiry_assistant.send_email_message(
            "tanimoto@ibjapan.jp\r\nBcc: attacker@evil.example",
            "件名",
            "本文テストです。十分な長さのメッセージです。",
        )
        self.assertFalse(bad_inj["ok"])
        bad_subj = inquiry_assistant.send_email_message(
            "tanimoto@ibjapan.jp",
            "件名\nBcc: attacker@evil.example",
            "本文テストです。十分な長さのメッセージです。",
        )
        self.assertFalse(bad_subj["ok"])

        # Archive noise inquiries resolves ONLY RIKKA M&A, leaving IBJ unread!
        r_arch = self.client.post("/api/ops/governance", json={"action": "archive_noise_inquiries"}, headers=hdr)
        self.assertEqual(r_arch.status_code, 200)
        self.assertEqual(r_arch.get_json()["archived_count"], 1)
        after_arch = {it["name"]: it["resolved"] for it in ops_governance.list_inquiries(allow_blocking=True)}
        self.assertTrue(after_arch["RIKKA M&A"])
        self.assertFalse(after_arch["株式会社IBJ"])

        # 1-Tap SMTP Send to IBJ succeeds, marks resolved, and guards against accidental double-send (409)
        fake_smtp_inst = mock.MagicMock()
        fake_smtp_cm = mock.MagicMock()
        fake_smtp_cm.__enter__.return_value = fake_smtp_inst
        with mock.patch("smtplib.SMTP_SSL", return_value=fake_smtp_cm):
            r_send = self.client.post(
                "/api/ops/governance",
                json={
                    "action": "send_inquiry_reply",
                    "inquiry_id": ibj_id,
                    "subject": "【相席ナビ】「相席寿司」のご掲載・ご紹介につきまして",
                    "body": "株式会社IBJ 谷本様\n\nお問い合わせありがとうございます。詳細をお伺いできれば幸いです。",
                },
                headers=hdr,
            )
        self.assertEqual(r_send.status_code, 200)
        fake_smtp_inst.login.assert_called_once_with("owner@gmail.com", "abcdefghijklmnop")
        fake_smtp_inst.send_message.assert_called_once()
        sent_msg = fake_smtp_inst.send_message.call_args[0][0]
        self.assertEqual(sent_msg["To"], "tanimoto@ibjapan.jp")

        # Duplicate tap without allow_resend=True returns 409 already_replied
        r_dup = self.client.post(
            "/api/ops/governance",
            json={
                "action": "send_inquiry_reply",
                "inquiry_id": ibj_id,
                "subject": "【相席ナビ】再送",
                "body": "株式会社IBJ 谷本様\n\n重複クリック防止テストです。",
            },
            headers=hdr,
        )
        self.assertEqual(r_dup.status_code, 409)
        self.assertTrue(r_dup.get_json()["already_replied"])

        # Also verify Resend API provider path
        self.client.post(
            "/api/ops/governance",
            json={
                "action": "save_mail_sender",
                "provider": "resend",
                "from_name": "相席ナビ編集部",
                "from_email": "info@aiseki-navi.com",
                "resend_api_key": "re_test_1234567890",
            },
            headers=hdr,
        )
        fake_resp = mock.MagicMock(status_code=200)
        fake_resp.json.return_value = {"id": "resend_msg_001"}
        with mock.patch("inquiry_assistant.requests.post", return_value=fake_resp) as m_post:
            r_resend = self.client.post(
                "/api/ops/governance",
                json={
                    "action": "send_inquiry_reply",
                    "inquiry_id": ibj_id,
                    "subject": "【相席ナビ】追伸のご連絡",
                    "body": "株式会社IBJ 谷本様\n\nResend経由での明示再送テストです。",
                    "allow_resend": True,
                },
                headers=hdr,
            )
        self.assertEqual(r_resend.status_code, 200)
        m_post.assert_called_once()


if __name__ == "__main__":
    unittest.main()
