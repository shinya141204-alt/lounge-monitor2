# -*- coding: utf-8 -*-
"""
tests/test_skills_and_harness.py - AIハーネス（AGENTS.md・全8スキル・付属スクリプト・store_master冪等性）自動回帰テスト
"""

import importlib.util
import os
import subprocess
import sys
import unittest
import unittest.mock
from pathlib import Path

import store_master

REPO_ROOT = Path(__file__).resolve().parents[1]
GLOBAL_SKILLS_DIR = Path.home() / ".gemini" / "config" / "skills"

EXPECTED_SKILLS = (
    "article",
    "affiliate",
    "editorial-ui-ux",
    "store-audit",
    "claude-review",
    "gpt-review",
    "data-release",
    "growth-pdca",
    "ops-sentinel",
)


def _load_script_module(rel_path: str, mod_name: str):
    full_path = REPO_ROOT / rel_path
    spec = importlib.util.spec_from_file_location(mod_name, str(full_path))
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


class SkillsAndHarnessTests(unittest.TestCase):
    """共通ルール AGENTS.md と全8スキル・スクリプト群の整合性テスト"""

    def test_agents_md_budget_and_claude_symlink(self):
        agents_path = REPO_ROOT / "AGENTS.md"
        claude_path = REPO_ROOT / "CLAUDE.md"
        self.assertTrue(agents_path.is_file(), "AGENTS.md が存在すること")
        raw_bytes = agents_path.read_bytes()
        self.assertLess(len(raw_bytes), 24000, "AGENTS.md は Antigravity 上限 24,000 bytes 未満であること")
        self.assertGreater(len(raw_bytes), 5000, "AGENTS.md に十分な規約密度があること")
        self.assertTrue(claude_path.is_symlink(), "CLAUDE.md は AGENTS.md へのシンボリックリンクであること")
        self.assertEqual(claude_path.resolve(), agents_path.resolve())

        text = raw_bytes.decode("utf-8")
        for sname in EXPECTED_SKILLS:
            self.assertIn(sname, text, f"AGENTS.md §7 にスキル '{sname}' が記載されていること")

    def test_all_eight_skills_exist_and_sync_with_global_wrappers(self):
        for sname in EXPECTED_SKILLS:
            repo_skill = REPO_ROOT / ".agents" / "skills" / sname / "SKILL.md"
            self.assertTrue(repo_skill.is_file(), f"リポジトリ正本 {repo_skill} が存在すること")
            repo_txt = repo_skill.read_text(encoding="utf-8")
            self.assertTrue(repo_txt.startswith("---\n"), f"{sname}/SKILL.md に YAML フロントマターがあること")
            self.assertIn(f"name: {sname}", repo_txt)

            if GLOBAL_SKILLS_DIR.is_dir():
                glob_skill = GLOBAL_SKILLS_DIR / sname / "SKILL.md"
                self.assertTrue(glob_skill.is_file(), f"グローバル薄ラッパー {glob_skill} が2階層同期されていること")
                glob_txt = glob_skill.read_text(encoding="utf-8")
                self.assertIn(f"name: {sname}", glob_txt)
                self.assertIn(f".agents/skills/{sname}/SKILL.md", glob_txt)

    def test_store_master_seo_name_is_idempotent(self):
        samples = [
            ("OLG ag渋谷", "ag（アグ）渋谷"),
            ("OLG 新宿", "オリエンタルラウンジ 新宿"),
            ("JIS SHINJUKU", "JIS（ジス）新宿"),
            ("ASOBIBAR 梅田", "ASOBIBAR（アソビバー）梅田"),
            ("YATAKOI UMEDA", "ヤタコイ 梅田茶屋町"),
        ]
        for raw, expected in samples:
            first = store_master.seo_name(raw)
            second = store_master.seo_name(first)
            self.assertEqual(first, expected)
            self.assertEqual(second, expected, f"seo_name('{first}') が二重変換されないこと: got '{second}'")

    def test_claude_review_inline_bundle_and_mode_promotion_rules(self):
        cr = _load_script_module(".agents/skills/claude-review/scripts/run_claude_review.py", "cr_mod")
        self.assertEqual(cr.resolve_effective_mode("architect", "claude-fable-5-2", True), "architect")
        self.assertEqual(cr.resolve_effective_mode("consult", "claude-fable-5-2", True, no_promote=True), "consult")
        self.assertEqual(cr.resolve_effective_mode("code", "claude-fable-5-2", True), "audit")
        self.assertEqual(cr.resolve_effective_mode("article", "claude-fable-5-2", True), "flagship")
        self.assertEqual(cr.resolve_effective_mode("code", "claude-fable-5-2", True, no_promote=True), "code")

        bundle, omitted = cr._inline_files(["AGENTS.md"], max_total_chars=50000)
        self.assertIn("### FILE: `AGENTS.md`", bundle)
        self.assertEqual(omitted, [])

        # Default read-only command (`--permission-mode plan`)
        cmd_ro = cr.build_claude_command("/usr/local/bin/claude", "claude-fable-5-2", allow_edit=False, fast_no_tools=True, effort_level="high", use_fable=True)
        self.assertIn("plan", cmd_ro)
        self.assertNotIn("acceptEdits", cmd_ro)
        self.assertIn("--tools", cmd_ro)
        self.assertEqual(cmd_ro[cmd_ro.index("--tools") + 1], "")

        # Safe file-edit command (`--allow-edit` -> `acceptEdits`, `Bash`/`.env`/`fly.toml` hard-blocked)
        cmd_ed = cr.build_claude_command("/usr/local/bin/claude", "claude-fable-5-2", allow_edit=True, effort_level="high", use_fable=True, extra_dirs=["/tmp"])
        self.assertEqual(cmd_ed[cmd_ed.index("--permission-mode") + 1], "acceptEdits")
        self.assertEqual(cmd_ed[cmd_ed.index("--permission-prompts") + 1], "none")
        self.assertEqual(cmd_ed[cmd_ed.index("--tools") + 1], "Read,Edit,Write,Glob,Grep")
        disallowed = cmd_ed[cmd_ed.index("--disallowedTools") + 1]
        self.assertIn("Bash", disallowed)
        self.assertIn("Edit(.env)", disallowed)
        self.assertIn("Edit(fly.toml)", disallowed)
        self.assertIn("/tmp", cmd_ed)

        # Prompt switches from read-only ("編集せず") to direct-edit ("Edit / Write") when allow_edit=True
        p_ro = cr.build_prompt("flagship", "テスト", ["templates/index.html"], False, True, inline_files=False, allow_edit=False)
        p_ed = cr.build_prompt("flagship", "テスト", ["templates/index.html"], False, True, inline_files=False, allow_edit=True)
        self.assertIn("ファイルを一切編集せず", p_ro)
        self.assertNotIn("ファイルを一切編集せず", p_ed)
        self.assertIn("`Edit` / `Write`", p_ed)

        # Post-edit git snapshot diff detector
        touched = cr._detect_touched_repo_files(
            {"a.py": (" M", 100.0)},
            {"a.py": (" M", 100.0), "b.html": (" M", 200.0), "new.md": ("??", 300.0)},
        )
        self.assertEqual(touched, ["b.html", "new.md"])

        # Claude v2.1+ unifiedWindows rate-limit extraction
        sample_stream = (
            '{"type":"rate_limit_event","rate_limit_info":{"status":"allowed","resetsAt":1794144600,'
            '"rateLimitType":"five_hour","unifiedWindows":{'
            '"five_hour":{"utilization":0,"resetsAt":1794144600,"status":"allowed"},'
            '"seven_day":{"utilization":0.22,"resetsAt":1794204000,"status":"allowed"}'
            '}}}'
        )
        windows = cr._extract_rate_windows(sample_stream)
        self.assertEqual(windows["five_hour"]["utilization"], 0)
        self.assertEqual(windows["seven_day"]["utilization"], 0.22)
        self.assertEqual(windows["seven_day"]["resetsAt"], 1794204000)

    def test_gpt_review_sandbox_domain_isolation_and_cross_mapping(self):
        gr = _load_script_module(".agents/skills/gpt-review/scripts/run_gpt_review.py", "gr_mod")
        self.assertEqual(gr.resolve_model(None), "gpt-6.3-astra")
        self.assertEqual(gr.resolve_model("astra"), "gpt-6.3-astra")
        self.assertEqual(gr.resolve_effort(None, "audit"), "high")
        self.assertEqual(gr.resolve_effort(None, "quant"), "high")
        self.assertEqual(gr.resolve_effort(None, "code"), "medium")

        # Default read-only OS sandbox (`-s read-only` + `approval_policy="never"`)
        cmd_ro = gr.build_codex_command(
            "/usr/local/bin/codex",
            "gpt-6.3-astra",
            output_file="/tmp/out.md",
            allow_edit=False,
            fast_no_tools=True,
            effort_level="high",
            images=["/tmp/ui.png"],
        )
        self.assertEqual(cmd_ro[cmd_ro.index("-s") + 1], "read-only")
        self.assertIn('approval_policy="never"', cmd_ro)
        self.assertIn("--disable", cmd_ro)
        self.assertEqual(cmd_ro[cmd_ro.index("--disable") + 1], "shell_tool")
        self.assertIn('model_reasoning_effort="high"', cmd_ro)
        self.assertEqual(cmd_ro[cmd_ro.index("-i") + 1], "/tmp/ui.png")
        self.assertEqual(cmd_ro[-1], "-")

        # Explicit `--allow-edit` switches to `workspace-write`
        cmd_ed = gr.build_codex_command(
            "/usr/local/bin/codex",
            "gpt-6.3-astra",
            output_file="/tmp/out.md",
            allow_edit=True,
            effort_level="medium",
            extra_dirs=["/tmp"],
        )
        self.assertEqual(cmd_ed[cmd_ed.index("-s") + 1], "workspace-write")
        self.assertIn("/tmp", cmd_ed)

        # Domain context isolation (`aiseki` vs `lounge` vs `kds`)
        self.assertEqual(gr.detect_domain_context(REPO_ROOT, ["local_db.py"]), "aiseki")
        self.assertEqual(gr.detect_domain_context(Path("/tmp/lounge-scraper"), ["/tmp/lounge_pdca_metrics.json"]), "lounge")
        self.assertEqual(gr.detect_domain_context(Path("/tmp/table-transfer-kds-nagasaki"), ["app.js"]), "kds")

        p_aiseki = gr.build_prompt("audit", "OOM確認", ["AGENTS.md"], workdir=REPO_ROOT, fast_no_tools=True)
        self.assertIn("相席ナビ厳守規約", p_aiseki)
        self.assertIn("ファイルを一切編集せず", p_aiseki)

        p_lounge = gr.build_prompt("quant", "KPI分解", [], workdir=Path("/tmp/lounge-scraper"))
        self.assertIn("社内店舗運営専用", p_lounge)

        p_kds = gr.build_prompt("es5", "ES5確認", [], workdir=Path("/tmp/table-transfer-kds"))
        self.assertIn("完全 ES5", p_kds)

        # Parallel `--cross` mode pairing
        self.assertEqual(gr.CROSS_CLAUDE_MODE_MAP["audit"], "audit")
        self.assertEqual(gr.CROSS_CLAUDE_MODE_MAP["quant"], "strategy")
        self.assertEqual(gr.CROSS_CLAUDE_MODE_MAP["factcheck"], "flagship")

    def test_daily_pv_report_hour_zero_and_browser_minus_server_delta(self):
        dpr = _load_script_module(".agents/skills/growth-pdca/scripts/daily_pv_report.py", "dpr_harness_mod")
        t_day = "2026-12-16"
        fake_daily = [
            [t_day, "page_view", "/store/oriental-lounge-osaka-ekimae", "262"],
            [t_day, "human_pv", "/store/oriental-lounge-osaka-ekimae", "275"],
            [t_day, "affiliate_impression", "dating_bachelor @ /store/*", "10"],
            [t_day, "affiliate_click", "mens_skincare_clinic @ /grooming", "1"],
        ]
        # Integer 0 for hour 00:00 JST must NOT be dropped by falsy `0 or ""` evaluation
        fake_hourly = [
            [t_day, 0, "pv_store", 42],
            [t_day, "21", "pv_store", "18"],
        ]
        with unittest.mock.patch.object(dpr.sheets_store, "read_rows", return_value=fake_daily), \
             unittest.mock.patch.object(dpr.sheets_store, "read_hourly_rows", return_value=fake_hourly):
            rep = dpr.build_daily_report(t_day)
            md = dpr.format_markdown(rep)

        self.assertEqual(rep["hourly"]["day"]["pv_total"], 60)
        self.assertEqual(rep["hourly"]["day"]["peak_pv_hours"][0]["hour"], 0)
        sp0 = rep["top_subpages_7d"][0]
        self.assertEqual(sp0["human_pv_7d"], 275)
        self.assertEqual(sp0["pv_7d"], 262)
        self.assertEqual(sp0["browser_minus_server_7d"], 13)
        self.assertIsNone(rep["current"]["est_occurrence_yen"])
        # Click on `/grooming` without impression on `/grooming` must not inflate measurable CTR numerator
        self.assertEqual(rep["current"]["aff_measurable_click"], 0)
        self.assertIn("+13", md)
        self.assertNotIn("推計収益目安", md)

    def test_store_audit_enforces_staff_test_and_audit_ua(self):
        sa = _load_script_module(".agents/skills/store-audit/scripts/run_full_store_audit.py", "sa_mod")
        safe_u = sa._ensure_staff_test_url("https://aiseki-navi.com/api/status")
        self.assertIn("staff_test=1", safe_u)
        self.assertIn("curl/8.0", sa.AUDIT_UA)
        self.assertNotIn("Mozilla/5.0", sa.AUDIT_UA)

    def test_ops_sentinel_robots_link_checker(self):
        os_mod = _load_script_module(".agents/skills/ops-sentinel/scripts/run_ops_sentinel.py", "ops_mod")
        good_robots = "User-agent: *\nDisallow: /link/\n\nUser-agent: GPTBot\nDisallow: /link/\n"
        ok, missing = os_mod._check_robots_disallow_link(good_robots)
        self.assertTrue(ok)
        self.assertEqual(missing, [])

        bad_robots = "User-agent: *\nDisallow: /link/\n\nUser-agent: BadBot\nDisallow: /staff\n"
        ok2, missing2 = os_mod._check_robots_disallow_link(bad_robots)
        self.assertFalse(ok2)
        self.assertIn("BadBot", missing2)

    def test_static_audits_pass_cleanly(self):
        safe_env = {**os.environ, "DISABLE_SHEETS": "1", "DISABLE_SCHEDULER": "1", "PYTHONPATH": str(REPO_ROOT)}
        for cmd in (
            [sys.executable, ".agents/skills/affiliate/scripts/parse_and_audit_affiliate.py", "--audit"],
            [sys.executable, ".agents/skills/editorial-ui-ux/scripts/audit_anti_ai_ui.py", "--quick"],
            [sys.executable, ".agents/skills/store-audit/scripts/run_full_store_audit.py"],
        ):
            res = subprocess.run(cmd, cwd=str(REPO_ROOT), env=safe_env, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"Audit failed ({cmd}):\n{res.stdout}\n{res.stderr}")


if __name__ == "__main__":
    unittest.main()
