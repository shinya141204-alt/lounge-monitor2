# -*- coding: utf-8 -*-
"""
tests/test_ui_audit_regression.py - UI・コントラスト・キャッシュバスティング・ブランド表記 回帰テストスイート

独立監査の9項目に対する自動回帰テスト:
1. Cache-Control: immutable 対応のキャッシュバスティング同期 (calm.css?v=23, portal.css?v=10, app.js?v=20261101_3, affiliate_config.js?v=13, sw.js?v=74, aiseki-navi-v75)
2. ページバンドル単位でのCSSカスタムプロパティ未定義参照ゼロ（フォールバック付き var() 含む） & #comparison-modal 男女人数カラー変数
3. ライトモード .area-tag の枠線・背景なし端正タイポグラフィ統一
4. PC (860px / 1280px) .portal-global-nav の折り返し表示（右端文字切れ・テーマ切替ボタン干渉ゼロ）＆モバイル横スワイプ維持
5. スマホ (390px) .moat-pill の1〜2文字孤立改行防止 ＆ #header-x-btn .beacon-dot 視認性
6. 公開ページ (/stats, /price-comparison, #report-modal, #comparison-modal, #analysis-modal 等) における 'OLG' / 'ORIENTAL' / 単体 'オリエンタル' 露出ゼロ・ブランド名統合
7. 全 /staff/* 管理画面のダーク・ライト両モード WCAG コントラスト (>= 5.5:1 / >= 4.5:1、ステータスバッジ色含む) ＆ 非アクティブ .ai-btn 不透明化
8. #analysis-modal (openModal) の 60分後予測カード・天候チップ・答え合わせ実績・2軒目提案カード展開検証 (Playwright 実ブラウザ検証含む)
"""

import copy
import json
import os
import re
import unittest
from urllib.parse import urlparse
from unittest.mock import patch
from bs4 import BeautifulSoup

import app as app_module
import price_comparison
import store_master

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _parse_hex_or_rgba(val: str):
    """Parse #rgb, #rrggbb, rgb(...), or rgba(...) into (r, g, b, a) with 0..255 channels and 0..1 alpha."""
    s = (val or "").strip()
    if s.startswith("#"):
        h = s[1:]
        if len(h) == 3:
            return (int(h[0] * 2, 16), int(h[1] * 2, 16), int(h[2] * 2, 16), 1.0)
        if len(h) == 6:
            return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 1.0)
    m = re.match(r"rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*([\d.]+))?\s*\)", s)
    if m:
        return (
            float(m.group(1)),
            float(m.group(2)),
            float(m.group(3)),
            float(m.group(4)) if m.group(4) is not None else 1.0,
        )
    raise ValueError(f"Unsupported color token: {val!r}")


def _blend_rgba(fg, bg):
    """Alpha-composite fg (r,g,b,a) over opaque bg (r,g,b,1)."""
    a = fg[3]
    return (
        fg[0] * a + bg[0] * (1.0 - a),
        fg[1] * a + bg[1] * (1.0 - a),
        fg[2] * a + bg[2] * (1.0 - a),
        1.0,
    )


def _rel_luminance(rgb):
    ch = []
    for c in rgb[:3]:
        s = c / 255.0
        ch.append(s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4)
    return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]


def _contrast_ratio(fg_rgb, bg_rgb):
    l1 = _rel_luminance(fg_rgb)
    l2 = _rel_luminance(bg_rgb)
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


def _extract_css_vars_block(css_text: str, selector: str) -> dict:
    pattern = re.compile(re.escape(selector) + r"\s*\{([^}]*)\}", re.S)
    m = pattern.search(css_text)
    if not m:
        return {}
    out = {}
    for k, v in re.findall(r"(--[a-zA-Z0-9_-]+)\s*:\s*([^;]+);", m.group(1)):
        out[k.strip()] = v.strip()
    return out


class UiAuditRegressionTests(unittest.TestCase):
    """UI・コントラスト・キャッシュバスティング・ブランド表記の包括回帰テスト"""

    def setUp(self):
        app_module.app.config["TESTING"] = True
        self.client = app_module.app.test_client()
        with app_module.data_lock:
            self._saved_latest = copy.deepcopy(app_module.latest_data)

    def tearDown(self):
        with app_module.data_lock:
            app_module.latest_data.clear()
            app_module.latest_data.update(self._saved_latest)
        app_module.clear_fast_http_caches()

    # ------------------------------------------------------------------
    # 1. Cache-busting sync & immutable Cache-Control verification
    # ------------------------------------------------------------------
    def test_cache_busting_sync_across_templates_and_service_worker(self):
        """全テンプレートと static/sw.js のアセットバージョンが完全同期し、immutable ヘッダが正しく付与されること"""
        expected_calm = "/static/calm.css?v=77"
        expected_portal = "/static/portal.css?v=26"
        expected_guide_css = "/static/guide.css?v=4"
        expected_store_detail_css = "/static/store_detail.css?v=8"
        expected_app_js = "/static/app.js?v=20261223_1"
        expected_cta_js = "/static/cta_tracker.js?v=9"
        expected_aff_js = "/static/affiliate_config.js?v=18"
        expected_style = "/static/style.css?v=20261222_2"
        expected_sw_url = "/sw.js?v=150"
        expected_cache_name = "aiseki-navi-v150"

        templates_dir = os.path.join(PROJECT_ROOT, "templates")
        calm_seen = 0
        portal_seen = 0
        guide_css_seen = 0
        store_detail_css_seen = 0
        app_js_seen = 0
        cta_js_seen = 0
        aff_js_seen = 0
        style_seen = 0
        sw_reg_seen = 0

        for fname in sorted(os.listdir(templates_dir)):
            if not fname.endswith(".html"):
                continue
            fpath = os.path.join(templates_dir, fname)
            with open(fpath, "r", encoding="utf-8") as fp:
                raw_txt = fp.read()
            txt = re.sub(r"\{#.*?#\}|<!--.*?-->|/\*.*?\*/", "", raw_txt, flags=re.S)

            for m in re.findall(r"/static/calm\.css(?:\?v=[^\"'\s>]+)?", txt):
                self.assertEqual(m, expected_calm, f"Outdated calm.css ref in {fname}: {m}")
                calm_seen += 1

            for m in re.findall(r"/static/portal\.css(?:\?v=[^\"'\s>]+)?", txt):
                self.assertEqual(m, expected_portal, f"Outdated portal.css ref in {fname}: {m}")
                portal_seen += 1

            for m in re.findall(r"/static/guide\.css(?:\?v=[^\"'\s>]+)?", txt):
                self.assertEqual(m, expected_guide_css, f"Outdated guide.css ref in {fname}: {m}")
                guide_css_seen += 1

            for m in re.findall(r"/static/store_detail\.css(?:\?v=[^\"'\s>]+)?", txt):
                self.assertEqual(m, expected_store_detail_css, f"Outdated store_detail.css ref in {fname}: {m}")
                store_detail_css_seen += 1

            for m in re.findall(r"/static/app\.js(?:\?v=[^\"'\s>]+)?", txt):
                self.assertEqual(m, expected_app_js, f"Outdated app.js ref in {fname}: {m}")
                app_js_seen += 1

            for m in re.findall(r"/static/cta_tracker\.js(?:\?v=[^\"'\s>]+)?", txt):
                self.assertEqual(m, expected_cta_js, f"Outdated cta_tracker.js ref in {fname}: {m}")
                cta_js_seen += 1

            for m in re.findall(r"/static/affiliate_config\.js(?:\?v=[^\"'\s>]+)?", txt):
                self.assertEqual(m, expected_aff_js, f"Outdated affiliate_config.js ref in {fname}: {m}")
                aff_js_seen += 1

            for m in re.findall(r"/static/style\.css(?:\?v=[^\"'\s>]+)?", txt):
                self.assertEqual(m, expected_style, f"Outdated style.css ref in {fname}: {m}")
                style_seen += 1

            for m in re.findall(r"/sw\.js(?:\?v=[^\"'\s>)]+)?", txt):
                self.assertEqual(m, expected_sw_url, f"Outdated sw.js ref in {fname}: {m}")
                sw_reg_seen += 1

        self.assertGreaterEqual(calm_seen, 29)
        self.assertGreaterEqual(portal_seen, 28)
        self.assertGreaterEqual(guide_css_seen, 37)
        self.assertEqual(store_detail_css_seen, 1)
        self.assertEqual(app_js_seen, 2)  # preload + defer script in index.html
        self.assertEqual(cta_js_seen, 2)  # _portal_footer.html + index.html
        self.assertEqual(aff_js_seen, 1)  # defer script in index.html
        self.assertGreaterEqual(style_seen, 2)
        self.assertLessEqual(style_seen, 4, "guide_*.html must remain detached from legacy style.css")
        self.assertEqual(sw_reg_seen, 2)  # _nav_loader.html + store_detail.html

        sw_path = os.path.join(PROJECT_ROOT, "static", "sw.js")
        with open(sw_path, "r", encoding="utf-8") as fp:
            sw_txt = fp.read()
        self.assertIn(f"CACHE_NAME = '{expected_cache_name}'", sw_txt)
        self.assertIn("aiseki-navi-v47", sw_txt)
        self.assertIn(f"'{expected_style}'", sw_txt)
        self.assertIn(f"'{expected_calm}'", sw_txt)
        self.assertIn(f"'{expected_portal}'", sw_txt)
        self.assertIn(f"'{expected_guide_css}'", sw_txt)
        self.assertIn(f"'{expected_store_detail_css}'", sw_txt)
        self.assertIn(f"'{expected_app_js}'", sw_txt)
        self.assertIn(f"'{expected_cta_js}'", sw_txt)
        self.assertIn(f"'{expected_aff_js}'", sw_txt)

        for asset_url in (
            expected_calm,
            expected_portal,
            expected_guide_css,
            expected_store_detail_css,
            expected_app_js,
            expected_cta_js,
            expected_aff_js,
            expected_style,
        ):
            resp = self.client.get(asset_url)
            try:
                self.assertEqual(resp.status_code, 200, f"{asset_url} returned {resp.status_code}")
                cc = resp.headers.get("Cache-Control", "")
                self.assertIn("immutable", cc, f"{asset_url} missing immutable Cache-Control: {cc}")
                self.assertIn("max-age=31536000", cc)
            finally:
                resp.close()

        sw_resp = self.client.get(expected_sw_url)
        try:
            self.assertEqual(sw_resp.status_code, 200)
            self.assertIn("no-cache", sw_resp.headers.get("Cache-Control", ""))
        finally:
            sw_resp.close()

    # ------------------------------------------------------------------
    # 2. Zero undefined CSS custom properties per page bundle & #comparison-modal vars
    # ------------------------------------------------------------------
    def test_zero_undefined_css_variables_across_all_stylesheets_and_templates(self):
        """各ページテンプレートが実際に読み込むCSSバンドル単位で、フォールバック付き var() を含む全 var(--...) が定義済みであること"""
        re_comment = re.compile(r"/\*.*?\*/", re.S)
        re_def = re.compile(r"(--[a-zA-Z0-9_-]+)\s*:")
        re_var_token = re.compile(r"var\(\s*(--[a-zA-Z0-9_-]+)")
        re_js_set = re.compile(r"setProperty\(\s*['\"](--[a-zA-Z0-9_-]+)['\"]")

        static_dir = os.path.join(PROJECT_ROOT, "static")
        templates_dir = os.path.join(PROJECT_ROOT, "templates")

        css_files = {}
        for fname in sorted(os.listdir(static_dir)):
            if fname.endswith(".css"):
                with open(os.path.join(static_dir, fname), "r", encoding="utf-8") as fp:
                    raw = re_comment.sub("", fp.read())
                css_files[fname] = (set(re_def.findall(raw)), set(re_var_token.findall(raw)))

        js_defined = set()
        for fname in sorted(os.listdir(static_dir)):
            if fname.endswith(".js"):
                with open(os.path.join(static_dir, fname), "r", encoding="utf-8") as fp:
                    js_defined.update(re_js_set.findall(fp.read()))

        templates_raw = {}
        for fname in sorted(os.listdir(templates_dir)):
            if fname.endswith(".html"):
                with open(os.path.join(templates_dir, fname), "r", encoding="utf-8") as fp:
                    templates_raw[fname] = fp.read()

        def expand_includes(txt: str, depth: int = 0) -> str:
            if depth > 4:
                return txt
            def repl(m):
                inc = m.group(1)
                return expand_includes(templates_raw.get(inc, ""), depth + 1)
            return re.sub(r"\{%\s*include\s+['\"]([^'\"]+)['\"]\s*%\}", repl, txt)

        bundle_undefined = []
        checked_pages = 0
        for tname, raw_html in sorted(templates_raw.items()):
            if tname.startswith("_"):
                continue
            checked_pages += 1
            expanded = expand_includes(raw_html)
            linked_css = sorted(set(re.findall(r"/static/([a-zA-Z0-9_.-]+\.css)", expanded)))
            loads_app_js = "/static/app.js" in expanded

            clean_html = re_comment.sub("", expanded)
            defined = set(re_def.findall(clean_html))
            used_by_src = [(tname, v) for v in set(re_var_token.findall(clean_html))]

            if loads_app_js:
                defined.update(js_defined)
                with open(os.path.join(static_dir, "app.js"), "r", encoding="utf-8") as fp:
                    app_js_txt = fp.read()
                for v in set(re_var_token.findall(app_js_txt)):
                    used_by_src.append(("static/app.js", v))

            for cfile in linked_css:
                if cfile in css_files:
                    c_defs, c_uses = css_files[cfile]
                    defined.update(c_defs)
                    for v in c_uses:
                        used_by_src.append((f"static/{cfile}", v))

            for src_label, var_name in used_by_src:
                if var_name not in defined:
                    bundle_undefined.append(f"{tname} [{src_label}]: {var_name}")

        self.assertGreaterEqual(checked_pages, 35)
        self.assertEqual(
            sorted(set(bundle_undefined)),
            [],
            f"Undefined CSS custom properties detected in page bundles: {sorted(set(bundle_undefined))}",
        )

        with open(os.path.join(static_dir, "calm.css"), "r", encoding="utf-8") as fp:
            calm_css = fp.read()
        for forbidden_var in ("--calm-female", "--calm-male", "--calm-light-female", "--calm-light-male"):
            self.assertNotIn(forbidden_var, calm_css)
        for required_var in ("var(--calm-women)", "var(--calm-men)", "var(--calm-light-women)", "var(--calm-light-men)"):
            self.assertIn(required_var, calm_css)

    # ------------------------------------------------------------------
    # 3, 4, 5. Editorial UI CSS specs (.area-tag, PC nav wrap, .moat-pill, .beacon-dot)
    # ------------------------------------------------------------------
    def test_editorial_ui_css_rules_for_area_tag_pc_nav_moat_pill_and_beacon_dot(self):
        """ライトモード .area-tag 枠線除去、PCナビ折り返し、スマホ .moat-pill 1文字落ち防止、.beacon-dot 寸法が定義されていること"""
        with open(os.path.join(PROJECT_ROOT, "static", "calm.css"), "r", encoding="utf-8") as fp:
            calm_css = fp.read()
        with open(os.path.join(PROJECT_ROOT, "static", "portal.css"), "r", encoding="utf-8") as fp:
            portal_css = fp.read()

        # Item 3: body.theme-light .area-tag borderless typography
        m_area = re.search(r"body\.theme-light\s+\.area-tag\s*\{([^}]*)\}", calm_css, re.S)
        self.assertIsNotNone(m_area, "Missing body.theme-light .area-tag rule in calm.css")
        area_body = m_area.group(1)
        self.assertIn("background: transparent !important", area_body)
        self.assertIn("border: none !important", area_body)
        self.assertIn("padding: 0 !important", area_body)
        self.assertIn("color: var(--calm-light-sub) !important", area_body)

        # Item 4: Desktop @media (min-width: 860px) .portal-global-nav wrap in both calm.css and portal.css
        self.assertIn("@media (min-width: 860px)", calm_css)
        self.assertIn("flex-wrap: wrap !important", calm_css)
        self.assertIn("@media (min-width: 860px)", portal_css)
        self.assertIn("flex-wrap: wrap !important", portal_css)

        # Item 5a: Mobile @media (max-width: 600px) .moat-pill compact sizing
        self.assertIn("@media (max-width: 600px)", calm_css)
        self.assertIn("letter-spacing: -0.015em !important", calm_css)

        # Item 5b: .beacon-dot explicit non-zero dimensions + light mode accent color
        m_dot = re.search(r"\.beacon-dot\s*\{([^}]*)\}", calm_css, re.S)
        self.assertIsNotNone(m_dot, "Missing .beacon-dot dimensions rule in calm.css")
        self.assertIn("width: 7px", m_dot.group(1))
        self.assertIn("height: 7px", m_dot.group(1))
        self.assertIn("body.theme-light #header-x-btn .beacon-dot", calm_css)

        # Item 7 supplement: .momentum-legend-hint high-contrast override on / and /?staff=1
        self.assertIn("body:not(.theme-light) .momentum-legend-hint", calm_css)
        self.assertIn("body.theme-light .momentum-legend-hint", calm_css)

        # PC vertical scroll guard: html selector in calm.css must NEVER declare overflow/overflow-x/overflow-y
        calm_no_comments = re.sub(r"/\*.*?\*/", "", calm_css, flags=re.S)
        for html_block in re.findall(r"(?<![a-zA-Z0-9_.-])html\s*\{([^}]*)\}", calm_no_comments):
            self.assertIsNone(
                re.search(r"\boverflow(?:-[xy])?\s*:", html_block),
                f"html {{ ... }} must not set overflow (breaks body viewport scroll propagation on PC): {html_block}",
            )

    # ------------------------------------------------------------------
    # 6. Public rendered HTML zero 'OLG' / 'ORIENTAL' / bare 'オリエンタル' exposure & brand alias merge
    # ------------------------------------------------------------------
    def test_rendered_public_pages_and_brand_ja_filter_have_zero_isolated_olg(self):
        """公開ページのレンダリング後HTML可視テキストに 'OLG'・'ORIENTAL'・'YATAKOI'・単体 'オリエンタル' が一切露出せず、重複ブランド集計も統合されること"""
        brand_ja = app_module.app.jinja_env.filters["brand_ja"]
        merge_brand_stats = app_module.app.jinja_env.filters["merge_brand_stats"]

        self.assertEqual(brand_ja("OLG"), "オリエンタルラウンジ")
        self.assertEqual(brand_ja("ORIENTAL"), "オリエンタルラウンジ")
        self.assertEqual(brand_ja("oriental"), "オリエンタルラウンジ")
        self.assertEqual(brand_ja("YATAKOI"), "ヤタコイ")
        self.assertEqual(brand_ja("yatakoi"), "ヤタコイ")
        self.assertEqual(brand_ja("AG"), "ag")
        self.assertEqual(brand_ja("ag"), "ag")
        self.assertEqual(brand_ja("JIS"), "JIS")
        self.assertEqual(brand_ja(""), "")
        self.assertEqual(brand_ja(None), "")

        # Verify merge_brand_stats merges OLG + ORIENTAL without mutating input dict
        raw_by_brand = {
            "ORIENTAL": {"store_count": 20, "total_avg_women": 420.4, "total_avg_men": 280.2},
            "OLG": {"store_count": 9, "total_avg_women": 199.6, "total_avg_men": 129.8},
            "YATAKOI": {"store_count": 2, "total_avg_women": 48.0, "total_avg_men": 42.0},
            "JIS": {"store_count": 10, "total_avg_women": 240.0, "total_avg_men": 180.0},
        }
        snapshot_before = copy.deepcopy(raw_by_brand)
        merged = merge_brand_stats(raw_by_brand)
        self.assertEqual(raw_by_brand, snapshot_before, "merge_brand_stats must not mutate input dict")
        self.assertEqual(list(merged.keys()), ["オリエンタルラウンジ", "ヤタコイ", "JIS"])
        self.assertEqual(merged["オリエンタルラウンジ"]["store_count"], 29)
        self.assertEqual(merged["オリエンタルラウンジ"]["total_avg_women"], 620.0)
        self.assertEqual(merged["オリエンタルラウンジ"]["total_avg_men"], 410.0)

        # Boundary tests for unregistered store names in store_master.seo_name
        self.assertEqual(store_master.seo_name("OLG"), "オリエンタルラウンジ")
        self.assertEqual(store_master.seo_name("ORIENTAL"), "オリエンタルラウンジ")
        self.assertEqual(store_master.seo_name("OLG　未登録新店"), "オリエンタルラウンジ 未登録新店")
        self.assertEqual(store_master.seo_name("olg 未登録新店"), "オリエンタルラウンジ 未登録新店")
        self.assertEqual(store_master.seo_name("ORIENTAL 未登録新店"), "オリエンタルラウンジ 未登録新店")
        self.assertEqual(store_master.seo_name("OLG ag未登録店"), "ag（アグ）未登録店")
        self.assertEqual(store_master.seo_name("YATAKOI 未登録店"), "ヤタコイ 未登録店")

        # Verify internal dict key in BRAND_PRICE_SPECS remains 'OLG'
        self.assertIn("OLG", price_comparison.BRAND_PRICE_SPECS)
        self.assertEqual(price_comparison.BRAND_PRICE_SPECS["OLG"]["brand_code"], "OLG")

        # Real weekly_report schema including production monitor.py 'ORIENTAL' & 'YATAKOI' + edge-case store names
        fake_report = {
            "period": "2026-10-24 ~ 2026-10-30",
            "generated_at": "2026-10-31 21:00:00",
            "total_records_analyzed": 265000,
            "weekly_sample_rows": 12000,
            "by_brand": {
                "ORIENTAL": {"store_count": 20, "total_avg_women": 420.4, "total_avg_men": 280.2},
                "OLG": {"store_count": 9, "total_avg_women": 199.6, "total_avg_men": 129.8},
                "ag": {"store_count": 8, "total_avg_women": 190.0, "total_avg_men": 140.0},
                "JIS": {"store_count": 10, "total_avg_women": 240.0, "total_avg_men": 180.0},
                "YATAKOI": {"store_count": 2, "total_avg_women": 48.0, "total_avg_men": 42.0},
            },
            "stores": [
                {"name": "OLG 新宿", "brand": "ORIENTAL", "avg_women": 52.4, "avg_men": 31.0, "max_women": 68, "avg_wpct": 62.8, "peak_hour": "22:00", "days_with_data": 7},
                {"name": "OLG ag渋谷", "brand": "ORIENTAL", "avg_women": 44.1, "avg_men": 28.5, "max_women": 59, "avg_wpct": 60.7, "peak_hour": "22:00", "days_with_data": 7},
                {"name": "OLG　難波新館", "brand": "OLG", "avg_women": 33.0, "avg_men": 22.0, "max_women": 45, "avg_wpct": 60.0, "peak_hour": "21:00", "days_with_data": 6},
                {"name": "OLG", "brand": "OLG", "avg_women": 25.0, "avg_men": 19.0, "max_women": 32, "avg_wpct": 56.8, "peak_hour": "21:00", "days_with_data": 5},
                {"name": "YATAKOI 梅田", "brand": "YATAKOI", "avg_women": 24.0, "avg_men": 21.0, "max_women": 34, "avg_wpct": 53.3, "peak_hour": "22:00", "days_with_data": 7},
            ],
            "anaba_stores": [
                {"name": "OLG 新宿", "brand": "ORIENTAL", "avg_women": 52.4, "avg_men": 31.0, "max_women": 68, "avg_wpct": 62.8, "peak_hour": "22:00", "days_with_data": 7},
                {"name": "OLG　難波新館", "brand": "OLG", "avg_women": 33.0, "avg_men": 22.0, "max_women": 45, "avg_wpct": 60.0, "peak_hour": "21:00", "days_with_data": 6},
            ],
            "weekday_summary": [
                {"weekday": "金曜日", "avg_women": 52.4, "avg_men": 49.5, "avg_wpct": 51.4, "note": "全国的に来店数が急増"}
            ],
            "timeslot_summary": [
                {"slot": "21:00〜23:00", "avg_women": 46.2, "avg_men": 41.0, "avg_wpct": 53.0, "advice": "最大ピーク帯"}
            ],
        }

        re_olg = re.compile(r"\bOLG\b", re.IGNORECASE)
        re_oriental_en = re.compile(r"\bORIENTAL\b(?!\s*LOUNGE)", re.IGNORECASE)
        re_yatakoi_en = re.compile(r"(?<!ヤタコイ（)\bYATAKOI\b", re.IGNORECASE)
        re_bare_oriental = re.compile(r"オリエンタル(?!ラウンジ)")
        re_oriradi = re.compile(r"オリラジ")

        ssr_edge_stores = [
            {"name": "OLG 新宿", "source": "oriental", "women": 32, "men": 18, "total": 50, "ratio": 1.78, "timestamp": "2026-10-31 21:00:00"},
            {"name": "OLG ag渋谷", "source": "oriental", "women": 24, "men": 16, "total": 40, "ratio": 1.50, "timestamp": "2026-10-31 21:00:00"},
            {"name": "OLG　難波新館", "source": "", "women": 18, "men": 12, "total": 30, "ratio": 1.50, "timestamp": "2026-10-31 21:00:00"},
            {"name": "OLG", "source": "", "women": 12, "men": 10, "total": 22, "ratio": 1.20, "timestamp": "2026-10-31 21:00:00"},
            {"name": "YATAKOI 梅田", "source": "yatakoi", "women": 15, "men": 14, "total": 29, "ratio": 1.07, "timestamp": "2026-10-31 21:00:00"},
        ]
        with app_module.data_lock:
            app_module.latest_data["full_data"] = ssr_edge_stores
            app_module.latest_data["top5"] = ssr_edge_stores[:3]
            app_module.latest_data["last_updated"] = "2026-10-31 21:00:00"
            app_module.latest_data["status"] = "ok"

        public_routes = [
            "/",
            "/stats",
            "/price-comparison",
            "/columns",
            "/areas",
            "/concierge",
            "/for-women",
            "/grooming",
            "/privacy",
            "/oriental-lounge",
            "/ag",
            "/jis",
            "/asobibar",
            "/store/oriental-lounge-shinjuku",
            "/guide/brand-comparison",
            "/guide/crowd-rush-paradox",
            "/guide/brand-waveform-asymmetry",
            "/guide/lounge-vs-screened-date",
            "/guide/dress-code-cleanliness",
        ]

        app_module.clear_fast_http_caches()
        with patch.object(app_module, "trigger_background_fetch_if_needed", lambda *a, **kw: None), \
             patch("weekly_report.generate_weekly_report", return_value=fake_report):
            app_module.clear_fast_http_caches()
            for route in public_routes:
                resp = self.client.get(route)
                try:
                    self.assertEqual(resp.status_code, 200, f"{route} returned {resp.status_code}")
                    html = resp.get_data(as_text=True)
                finally:
                    resp.close()

                soup = BeautifulSoup(html, "html.parser")
                for tag in soup(["script", "style"]):
                    tag.extract()
                visible_text = soup.get_text("\n")

                for pat, label in (
                    (re_olg, "Isolated OLG"),
                    (re_oriental_en, "English ORIENTAL"),
                    (re_yatakoi_en, "English YATAKOI"),
                    (re_bare_oriental, "Bare オリエンタル"),
                    (re_oriradi, "オリラジ"),
                ):
                    m = pat.search(visible_text)
                    self.assertIsNone(
                        m,
                        f"{label} leaked on {route}: {visible_text[max(0, m.start()-30):m.end()+30] if m else ''}",
                    )

                if route == "/stats":
                    self.assertIn("オリエンタルラウンジ", visible_text)
                    self.assertIn("ヤタコイ", visible_text)
                    card_headings = [h.get_text(strip=True) for h in soup.select(".brand-stat-card h3")]
                    olg_cards = [h for h in card_headings if h.startswith("オリエンタルラウンジ（")]
                    self.assertEqual(olg_cards, ["オリエンタルラウンジ（29店舗）"], f"Expected merged OLG+ORIENTAL card, got {card_headings}")
                elif route == "/price-comparison":
                    self.assertIn("オリエンタルラウンジ", visible_text)

    # ------------------------------------------------------------------
    # 7. Staff management screens dark & light mode WCAG contrast audit
    # ------------------------------------------------------------------
    def test_staff_screens_wcag_contrast_palettes_and_inactive_ai_buttons(self):
        """全 staff_*.html のダーク・ライト配色変数（ステータス色含む）と .desk-box / .ai-btn が WCAG AA (5.5:1) を満たすこと"""
        staff_files = [
            "staff_sns_editorial.html",
            "staff_column_editorial.html",
            "staff_analytics.html",
            "staff_pdca.html",
            "staff_sns_kit.html",
            "staff_ops.html",
            "staff_login.html",
        ]
        semantic_fg_tokens = ("--gold", "--green", "--blue", "--rose", "--amber", "--red", "--err-ink", "--purple")

        for fname in staff_files:
            fpath = os.path.join(PROJECT_ROOT, "templates", fname)
            with open(fpath, "r", encoding="utf-8") as fp:
                html = fp.read()

            self.assertNotIn("opacity: 0.65", html, f"{fname} still contains low-contrast opacity: 0.65")
            self.assertNotIn("opacity:0.65", html, f"{fname} still contains low-contrast opacity:0.65")

            dark_vars = _extract_css_vars_block(html, ":root")
            light_vars = _extract_css_vars_block(html, "body.theme-light")
            self.assertTrue(dark_vars, f"Missing :root vars in {fname}")
            self.assertTrue(light_vars, f"Missing body.theme-light vars in {fname}")

            for mode_name, vmap in (("dark", dark_vars), ("light", light_vars)):
                bg = _parse_hex_or_rgba(vmap["--bg"])
                surface = _parse_hex_or_rgba(vmap["--surface"])
                surface2 = _parse_hex_or_rgba(vmap["--surface-2"])
                text_c = _parse_hex_or_rgba(vmap["--text"])
                sub_c = _parse_hex_or_rgba(vmap["--sub"])

                for bg_label, bg_rgba in (("--bg", bg), ("--surface", surface), ("--surface-2", surface2)):
                    cr_text = _contrast_ratio(text_c, bg_rgba)
                    cr_sub = _contrast_ratio(sub_c, bg_rgba)
                    self.assertGreaterEqual(cr_text, 10.0, f"{fname} [{mode_name}] --text on {bg_label} too low: {cr_text:.2f}")
                    self.assertGreaterEqual(cr_sub, 5.5, f"{fname} [{mode_name}] --sub on {bg_label} < 5.5:1: {cr_sub:.2f}")

                    for sem_tok in semantic_fg_tokens:
                        if sem_tok in vmap:
                            sem_rgba = _parse_hex_or_rgba(vmap[sem_tok])
                            cr_sem = _contrast_ratio(sem_rgba, bg_rgba)
                            self.assertGreaterEqual(
                                cr_sem,
                                5.5,
                                f"{fname} [{mode_name}] {sem_tok} ({vmap[sem_tok]}) on {bg_label} < 5.5:1: {cr_sem:.2f}",
                            )

                if "--green-soft" in vmap:
                    green_box_bg = _blend_rgba(_parse_hex_or_rgba(vmap["--green-soft"]), surface)
                    cr_sub_on_green = _contrast_ratio(sub_c, green_box_bg)
                    self.assertGreaterEqual(
                        cr_sub_on_green,
                        5.5,
                        f"{fname} [{mode_name}] --sub on --green-soft box < 5.5:1: {cr_sub_on_green:.2f}",
                    )

        # Specific checks for editorial screens (.desk-box & .ai-btn.is-inactive & .note-intent-btn)
        for ed_file in ("staff_sns_editorial.html", "staff_column_editorial.html"):
            with open(os.path.join(PROJECT_ROOT, "templates", ed_file), "r", encoding="utf-8") as fp:
                ed_html = fp.read()
            self.assertIn(".ai-btn.is-inactive", ed_html)
            self.assertIn("body.theme-light .desk-box", ed_html)
            self.assertGreaterEqual(_contrast_ratio(_parse_hex_or_rgba("#d6d2c9"), (39, 51, 49, 1.0)), 8.0)
            self.assertGreaterEqual(_contrast_ratio(_parse_hex_or_rgba("#3a3630"), _parse_hex_or_rgba("#faf9f6")), 9.0)

        with open(os.path.join(PROJECT_ROOT, "templates", "staff_sns_editorial.html"), "r", encoding="utf-8") as fp:
            sns_ed_html = fp.read()
        self.assertIn("#156b56", sns_ed_html)
        self.assertGreaterEqual(_contrast_ratio((255, 255, 255, 1.0), _parse_hex_or_rgba("#156b56")), 5.5)

        r_login = self.client.get("/staff")
        try:
            self.assertEqual(r_login.status_code, 200)
            self.assertIn("body.theme-light", r_login.get_data(as_text=True))
        finally:
            r_login.close()

        with patch("logger.get_client", return_value=None):
            with self.client.session_transaction() as sess:
                sess["is_staff"] = True
                sess["is_master"] = True
            for sr in ("/?staff=1", "/staff/analytics", "/staff/ops", "/staff/sns-editorial", "/staff/sns-editorial?channel=note", "/staff/column-editorial", "/staff/pdca", "/staff/sns-kit"):
                resp = self.client.get(sr)
                try:
                    self.assertEqual(resp.status_code, 200, f"Staff route {sr} returned {resp.status_code}")
                    body = resp.get_data(as_text=True)
                    self.assertNotIn("opacity:0.65", body)
                    self.assertNotIn("opacity: 0.65", body)
                finally:
                    resp.close()

    # ------------------------------------------------------------------
    # 8. Real-browser Playwright verification (#analysis-modal, #comparison-modal, #report-modal, PC 860/1280px, Mobile 390px, Staff DOM contrast)
    # ------------------------------------------------------------------
    def test_playwright_real_browser_modals_nav_mobile_and_contrast(self):
        """Playwright 実ブラウザで PC 860/1280px ナビ・スマホ 390px ピル・3種モーダル展開・管理画面DOMコントラストをダーク/ライト双方で検証"""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("playwright is not installed in this Python environment")

        sample_stores = [
            {
                "name": "OLG 新宿",
                "source": "oriental",
                "women": 28,
                "men": 18,
                "total": 46,
                "ratio": 1.56,
                "timestamp": "2026-10-31 21:30:00",
                "weather_brief": {"city": "新宿", "condition": "小雨", "temp_c": 16.5, "is_rainy": True},
                "forecast_60m": {
                    "pred_60m_women": 34,
                    "pred_60m_men": 20,
                    "pred_60m_total": 54,
                    "pred_60m_wpct": 63,
                    "pred_delta_pt": 2.4,
                    "flip_risk_pct": 14,
                    "badge_tone": "good",
                    "alert_code": "jackpot_hold",
                    "badge_men": "🔮60分後も好調維持(予測63%)",
                    "badge_women": "🔮60分後も華やか維持",
                    "reason_short": "金曜21時台の98万件遷移パターンでは女性流入が持続しやすい傾向です。",
                    "accuracy": {
                        "resolved_count": 12,
                        "mae_wpct": 5.4,
                        "within_10pt_pct": 83,
                        "latest": {"predicted_hm": "20:30", "pred_wpct": 60, "actual_wpct": 61, "error_pt": 1},
                    },
                },
                "wait_estimate": {
                    "is_measured": False,
                    "is_standing_free": False,
                    "est_wait_men_min": 0,
                    "wait_tone": "good",
                    "wait_badge_men": "🟢 推定:待ち約0分（即相席圏）",
                    "wait_badge_women": "🟢 推定:即案内",
                    "pos_summary_short": "現在女性が男性を上回っており、即相席圏内です。",
                },
            },
            {
                "name": "OLG ag渋谷",
                "source": "oriental",
                "women": 25,
                "men": 20,
                "total": 45,
                "ratio": 1.25,
                "timestamp": "2026-10-31 21:30:00",
                "wait_estimate": {
                    "is_measured": False,
                    "is_standing_free": False,
                    "est_wait_men_min": 0,
                    "wait_tone": "good",
                    "wait_badge_men": "🟢 推定:待ち約0分（即相席圏）",
                    "wait_badge_women": "🟢 推定:即案内",
                },
            },
            {
                "name": "OLG　梅田新館",
                "source": "",
                "women": 19,
                "men": 15,
                "total": 34,
                "ratio": 1.27,
                "timestamp": "2026-10-31 21:30:00",
            },
            {
                "name": "OLG",
                "source": "",
                "women": 14,
                "men": 11,
                "total": 25,
                "ratio": 1.27,
                "timestamp": "2026-10-31 21:30:00",
            },
        ]

        fake_weekly_report = {
            "period": "2026-10-24 ~ 2026-10-30",
            "generated_at": "2026-10-31 21:30:00",
            "total_records_analyzed": 265000,
            "weekly_sample_rows": 12000,
            "by_brand": {
                "ORIENTAL": {"store_count": 20, "total_avg_women": 420.4, "total_avg_men": 280.2},
                "OLG": {"store_count": 9, "total_avg_women": 199.6, "total_avg_men": 129.8},
                "YATAKOI": {"store_count": 2, "total_avg_women": 48.0, "total_avg_men": 42.0},
            },
            "stores": [
                {"name": "OLG 新宿", "brand": "ORIENTAL", "avg_women": 52.4, "avg_men": 31.0, "max_women": 68, "avg_wpct": 62.8, "peak_hour": "22:00", "days_with_data": 7},
                {"name": "OLG ag渋谷", "brand": "ORIENTAL", "avg_women": 44.1, "avg_men": 28.5, "max_women": 59, "avg_wpct": 60.7, "peak_hour": "22:00", "days_with_data": 7},
                {"name": "OLG　梅田新館", "brand": "OLG", "avg_women": 30.0, "avg_men": 21.0, "max_women": 40, "avg_wpct": 58.8, "peak_hour": "21:00", "days_with_data": 6},
                {"name": "OLG", "brand": "OLG", "avg_women": 22.0, "avg_men": 18.0, "max_women": 30, "avg_wpct": 55.0, "peak_hour": "21:00", "days_with_data": 5},
                {"name": "YATAKOI 梅田", "brand": "YATAKOI", "avg_women": 24.0, "avg_men": 21.0, "max_women": 34, "avg_wpct": 53.3, "peak_hour": "22:00", "days_with_data": 7},
            ],
            "anaba_stores": [],
            "weekday_summary": [],
            "timeslot_summary": [],
        }

        import datetime as _dt_jst
        _fresh_now_str = _dt_jst.datetime.now(
            _dt_jst.timezone(_dt_jst.timedelta(hours=9))
        ).strftime("%Y-%m-%d %H:%M:%S")
        with app_module.data_lock:
            app_module.latest_data["full_data"] = sample_stores
            app_module.latest_data["top5"] = sample_stores[:3]
            app_module.latest_data["last_updated"] = _fresh_now_str
            app_module.latest_data["status"] = "ok"
        app_module.clear_fast_http_caches()

        base = "http://aiseki.local"

        def attach_router(ctx, client):
            def handle(route):
                req = route.request
                u = urlparse(req.url)
                if u.netloc != "aiseki.local":
                    route.abort()
                    return
                path_qs = u.path + (("?" + u.query) if u.query else "")
                headers = {k: v for k, v in req.headers.items() if k.lower() not in ("host", "content-length", "cookie")}
                resp = client.open(path_qs, method=req.method.upper(), headers=headers, data=req.post_data_buffer, follow_redirects=True)
                resp_headers = {k: v for k, v in resp.headers.items() if k.lower() not in ("content-encoding", "transfer-encoding", "content-length")}
                route.fulfill(status=resp.status_code, headers=resp_headers, body=resp.get_data())
                resp.close()
            ctx.route("**/*", handle)

        fake_acc_map = {
            "OLG 新宿": {
                "resolved_count": 12,
                "mae_wpct": 5.4,
                "within_10pt_pct": 83,
                "latest": {"predicted_hm": "20:30", "pred_wpct": 60, "actual_wpct": 61, "error_pt": 1},
            }
        }

        fake_weather_map = {
            "tokyo": {
                "city": "東京",
                "is_rainy": True,
                "precip_mm": 2.4,
                "precip_prob": 80,
                "temp_c": 16.5,
                "label": "本降り（2.4mm）",
            }
        }

        with patch.object(app_module, "trigger_background_fetch_if_needed", lambda *a, **kw: None), \
             patch("local_db.get_cached_store_accuracy_map", return_value=fake_acc_map), \
             patch("moat_intelligence.get_city_weather_map", return_value=fake_weather_map), \
             patch("weekly_report.generate_weekly_report", return_value=fake_weekly_report), \
             patch("logger.get_client", return_value=None):
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                try:
                    # 1. Desktop boundary 860px & standard 1280px nav checks
                    for vw in (860, 1280):
                        ctx_nav = browser.new_context(viewport={"width": vw, "height": 900})
                        attach_router(ctx_nav, self.client)
                        npage = ctx_nav.new_page()
                        for nav_route in ("/", "/columns"):
                            npage.goto(base + nav_route, wait_until="domcontentloaded")
                            npage.add_style_tag(content="*, *::before, *::after { transition: none !important; animation: none !important; }")
                            nav_state = npage.evaluate("""() => {
                                const nav = document.querySelector('.portal-global-nav');
                                const nr = nav.getBoundingClientRect();
                                const clipped = Array.from(nav.querySelectorAll('a')).filter(a => a.getBoundingClientRect().right > Math.ceil(nr.right) + 2);
                                const btn = document.querySelector('#theme-toggle-btn, .portal-theme-btn');
                                let overlapsBtn = false;
                                if (btn) {
                                    const br = btn.getBoundingClientRect();
                                    overlapsBtn = Array.from(nav.querySelectorAll('a')).some(a => {
                                        const r = a.getBoundingClientRect();
                                        return !(r.right <= br.left + 1 || r.left >= br.right - 1 || r.bottom <= br.top + 1 || r.top >= br.bottom - 1);
                                    });
                                }
                                return {flexWrap: getComputedStyle(nav).flexWrap, clippedCount: clipped.length, overlapsBtn, scrollWidth: nav.scrollWidth, clientWidth: nav.clientWidth};
                            }""")
                            self.assertEqual(nav_state["flexWrap"], "wrap", f"Nav not wrapping at {vw}px on {nav_route}")
                            self.assertEqual(nav_state["clippedCount"], 0, f"Nav clipped at {vw}px on {nav_route}")
                            self.assertFalse(nav_state["overlapsBtn"], f"Nav overlaps theme button at {vw}px on {nav_route}")
                            self.assertLessEqual(nav_state["scrollWidth"], nav_state["clientWidth"] + 1)
                        ctx_nav.close()

                    # 2. PC 1280x900 modals & brand compliance checks in dark and light modes
                    ctx_pc = browser.new_context(viewport={"width": 1280, "height": 900})
                    attach_router(ctx_pc, self.client)
                    page = ctx_pc.new_page()
                    page.goto(base + "/", wait_until="domcontentloaded")
                    page.add_style_tag(content="*, *::before, *::after { transition: none !important; animation: none !important; }")
                    page.wait_for_timeout(150)

                    # Ranking cards must never expose isolated OLG or ORIENTAL
                    ranking_txt = page.evaluate("document.getElementById('ranking-list').innerText")
                    self.assertNotRegex(ranking_txt, r"\bOLG\b|\bORIENTAL\b(?!\s*LOUNGE)|\bYATAKOI\b")

                    # Clean Minimal Neutral Dark (#111113), 1-tap Light toggle (#f6f6f7), Plan 2 StoreSignalCard (18px tonal surface + VACAN signal + inner HeadcountMeter + 2-col PC grid), and PC Sticky Inspector (#pc-store-inspector)
                    cm_pc_initial = page.evaluate("""() => {
                        const insp = document.getElementById('pc-store-inspector');
                        const modal = document.getElementById('analysis-modal');
                        const rl = document.getElementById('ranking-list');
                        const cards = Array.from(document.querySelectorAll('#ranking-list .ranking-item[data-store]'));
                        const hero = cards[0];
                        const row2 = cards[1];
                        const heroCs = hero ? getComputedStyle(hero) : null;
                        const row2Cs = row2 ? getComputedStyle(row2) : null;
                        const heroRect = hero ? hero.getBoundingClientRect() : null;
                        const row2Rect = row2 ? row2.getBoundingClientRect() : null;
                        return {
                            bodyBg: getComputedStyle(document.body).backgroundColor,
                            inspDisplay: insp ? getComputedStyle(insp).display : 'none',
                            inspPosition: insp ? getComputedStyle(insp).position : '',
                            inspText: insp ? insp.innerText : '',
                            modalHidden: modal ? modal.classList.contains('hidden') : false,
                            gridCols: rl ? getComputedStyle(rl).gridTemplateColumns.trim().split(/\\s+/).length : 0,
                            heroHasCls: hero ? hero.classList.contains('bento-hero-card') : false,
                            heroRadius: heroCs ? heroCs.borderTopLeftRadius : '',
                            heroBg: heroCs ? heroCs.backgroundColor : '',
                            heroKicker: hero ? (hero.querySelector('.bento-kicker-label')?.textContent || '') : '',
                            heroVerdict: hero ? (hero.querySelector('.bento-verdict-pill')?.innerText || '') : '',
                            row2HasCls: row2 ? row2.classList.contains('bento-hero-card') : true,
                            row2Bg: row2Cs ? row2Cs.backgroundColor : '',
                            row2Radius: row2Cs ? row2Cs.borderTopLeftRadius : '',
                            sameRowTop: (heroRect && row2Rect) ? Math.abs(heroRect.top - row2Rect.top) : 999
                        };
                    }""")
                    self.assertEqual(cm_pc_initial["bodyBg"], "rgb(17, 17, 19)")
                    self.assertEqual(cm_pc_initial["inspDisplay"], "flex")
                    self.assertEqual(cm_pc_initial["inspPosition"], "sticky")
                    self.assertIn("オリエンタルラウンジ 新宿", cm_pc_initial["inspText"])
                    self.assertNotRegex(cm_pc_initial["inspText"], r"\bOLG\b|\bORIENTAL\b|\bYATAKOI\b")
                    self.assertTrue(cm_pc_initial["modalHidden"])
                    self.assertEqual(cm_pc_initial["gridCols"], 2)
                    self.assertTrue(cm_pc_initial["heroHasCls"])
                    self.assertEqual(cm_pc_initial["heroRadius"], "18px")
                    self.assertEqual(cm_pc_initial["heroBg"], "rgb(26, 26, 30)")
                    self.assertEqual(cm_pc_initial["heroKicker"], "")
                    self.assertTrue(len(cm_pc_initial["heroVerdict"]) > 0)
                    self.assertFalse(cm_pc_initial["row2HasCls"])
                    self.assertEqual(cm_pc_initial["row2Bg"], "rgb(26, 26, 30)")
                    self.assertEqual(cm_pc_initial["row2Radius"], "18px")
                    self.assertLessEqual(cm_pc_initial["sameRowTop"], 2.0)

                    # Clicking 2nd card on PC updates right inspector without opening #analysis-modal
                    page.click('#ranking-list .ranking-item[data-store="ag（アグ）渋谷"]')
                    page.wait_for_timeout(120)
                    cm_pc_switched = page.evaluate("""() => ({
                        inspTitle: document.querySelector('#pc-store-inspector .cmi-title')?.innerText || '',
                        inspText: document.getElementById('pc-store-inspector')?.innerText || '',
                        selectedStore: document.querySelector('#ranking-list .ranking-item.is-inspector-selected')?.getAttribute('data-store') || '',
                        modalHidden: document.getElementById('analysis-modal').classList.contains('hidden')
                    })""")
                    self.assertEqual(cm_pc_switched["selectedStore"], "ag（アグ）渋谷")
                    self.assertIn("ag", cm_pc_switched["inspTitle"])
                    self.assertIn("渋谷", cm_pc_switched["inspTitle"])
                    self.assertNotRegex(cm_pc_switched["inspText"], r"\bOLG\b|\bORIENTAL\b|\bYATAKOI\b")
                    self.assertTrue(cm_pc_switched["modalHidden"])

                    # Header 1-tap daylight toggle switches between Neutral Dark (#111113) and Clean Light (#f6f6f7)
                    page.click("#quick-daylight-btn")
                    page.wait_for_timeout(60)
                    self.assertEqual(page.evaluate("getComputedStyle(document.body).backgroundColor"), "rgb(246, 246, 247)")
                    page.click("#quick-daylight-btn")
                    page.wait_for_timeout(60)
                    self.assertEqual(page.evaluate("getComputedStyle(document.body).backgroundColor"), "rgb(17, 17, 19)")

                    for is_light in (False, True):
                        page.evaluate(f"document.body.classList.toggle('theme-light', {str(is_light).lower()})")

                        # .beacon-dot & .area-tag & .momentum-legend-hint
                        ui_state = page.evaluate("""() => {
                            const dot = document.querySelector('#header-x-btn .beacon-dot');
                            const dr = dot.getBoundingClientRect();
                            const area = document.querySelector('.area-tag');
                            const acs = area ? getComputedStyle(area) : null;
                            const hint = document.querySelector('.momentum-legend-hint');
                            const hcs = hint ? getComputedStyle(hint) : null;
                            return {
                                dotW: dr.width, dotH: dr.height, dotBg: getComputedStyle(dot).backgroundColor,
                                areaBg: acs ? acs.backgroundColor : 'rgba(0, 0, 0, 0)',
                                areaBorder: acs ? acs.borderTopWidth : '0px',
                                areaPad: acs ? acs.paddingLeft : '0px',
                                hintOpacity: hcs ? parseFloat(hcs.opacity) : 1
                            };
                        }""")
                        self.assertGreaterEqual(ui_state["dotW"], 6)
                        self.assertGreaterEqual(ui_state["dotH"], 6)
                        self.assertNotEqual(ui_state["dotBg"], "rgba(0, 0, 0, 0)")
                        self.assertEqual(ui_state["areaBg"], "rgba(0, 0, 0, 0)")
                        self.assertEqual(ui_state["areaBorder"], "0px")
                        self.assertEqual(ui_state["areaPad"], "0px")
                        self.assertEqual(ui_state["hintOpacity"], 1.0)

                        # #comparison-modal .w-count & .m-count colors + zero OLG/ORIENTAL
                        page.evaluate("openComparisonModal()")
                        comp_state = page.evaluate("""() => {
                            const cm = document.getElementById('comparison-modal');
                            const w = cm.querySelector('.brand-card-counts .w-count');
                            const m = cm.querySelector('.brand-card-counts .m-count');
                            return {w: getComputedStyle(w).color, m: getComputedStyle(m).color, text: cm.innerText};
                        }""")
                        self.assertNotIn(comp_state["w"], ("rgb(0, 0, 0)", "rgb(31, 30, 27)", "rgb(236, 234, 228)"))
                        self.assertNotIn(comp_state["m"], ("rgb(0, 0, 0)", "rgb(31, 30, 27)", "rgb(236, 234, 228)"))
                        self.assertNotEqual(comp_state["w"], comp_state["m"])
                        self.assertNotRegex(comp_state["text"], r"\bOLG\b|\bORIENTAL\b|\bYATAKOI\b")
                        page.evaluate("closeComparisonModal()")

                        # #report-modal merged brand rows + zero OLG/ORIENTAL/YATAKOI
                        page.evaluate("openReportModal()")
                        page.wait_for_function("document.querySelectorAll('#report-content table').length === 2")
                        rep_state = page.evaluate("""() => {
                            const rc = document.getElementById('report-content');
                            const brandRows = Array.from(rc.querySelectorAll('table')[0].querySelectorAll('tr')).slice(1).map(tr => tr.innerText.trim());
                            return {text: rc.innerText, brandRows};
                        }""")
                        self.assertNotRegex(rep_state["text"], r"\bOLG\b|\bORIENTAL\b|\bYATAKOI\b")
                        olg_brand_rows = [r for r in rep_state["brandRows"] if r.startswith("オリエンタルラウンジ")]
                        self.assertEqual(len(olg_brand_rows), 1, f"Expected single merged オリエンタルラウンジ row in #report-modal, got {rep_state['brandRows']}")
                        self.assertIn("29", olg_brand_rows[0])
                        self.assertIn("ヤタコイ", rep_state["text"])
                        page.evaluate("closeReportModal()")

                        # #analysis-modal live expansion (.moat-modal-card, .moat-weather-chip.is-rainy, .moat-acc-track, .second-venue-card)
                        page.evaluate("openModal('オリエンタルラウンジ 新宿')")
                        page.wait_for_timeout(180)
                        modal_state = page.evaluate("""() => {
                            const m = document.getElementById('analysis-modal');
                            const cards = Array.from(m.querySelectorAll('.moat-modal-card'));
                            const chip = m.querySelector('.moat-weather-chip.is-rainy');
                            const acc = m.querySelector('.moat-acc-track');
                            const sv = Array.from(m.querySelectorAll('.second-venue-card'));
                            return {
                                display: getComputedStyle(m).display,
                                cardsVisible: cards.length >= 2 && cards.every(c => c.getBoundingClientRect().height > 20),
                                weatherVisible: !!chip && chip.getBoundingClientRect().height > 12,
                                accVisible: !!acc && acc.getBoundingClientRect().height > 10,
                                secondVenueVisible: sv.length > 0 && sv[0].getBoundingClientRect().height > 20,
                                text: m.innerText
                            };
                        }""")
                        self.assertEqual(modal_state["display"], "flex")
                        self.assertTrue(modal_state["cardsVisible"])
                        self.assertTrue(modal_state["weatherVisible"])
                        self.assertTrue(modal_state["accVisible"])
                        self.assertTrue(modal_state["secondVenueVisible"])
                        self.assertNotRegex(modal_state["text"], r"\bOLG\b|\bORIENTAL\b")
                        page.evaluate("closeModal()")

                        # Boundary bare 'OLG' and full-width space 'OLG　梅田新館' in #analysis-modal
                        for edge_store in ("OLG", "OLG　梅田新館"):
                            page.evaluate(f"openModal({json.dumps(edge_store)})")
                            page.wait_for_timeout(100)
                            edge_txt = page.evaluate("document.getElementById('analysis-modal').innerText")
                            self.assertNotRegex(edge_txt, r"\bOLG\b|\bORIENTAL\b")
                            self.assertNotIn("オリエンタルラウンジ オリエンタルラウンジ", edge_txt)
                            page.evaluate("closeModal()")

                    # 2b. PC wheel/trackpad vertical scroll & modal background scroll lock/restore regression check
                    for scroll_route in ("/", "/store/oriental-lounge-shinjuku", "/columns"):
                        page.goto(base + scroll_route, wait_until="domcontentloaded")
                        page.wait_for_timeout(120)
                        page.mouse.move(640, 450)
                        page.mouse.wheel(0, 500)
                        page.wait_for_timeout(120)
                        sc = page.evaluate("""() => ({
                            scrollY: window.scrollY,
                            maxScroll: document.documentElement.scrollHeight - window.innerHeight,
                            overflowX: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                            htmlOverflowX: getComputedStyle(document.documentElement).overflowX
                        })""")
                        self.assertEqual(sc["htmlOverflowX"], "visible", f"html overflow-x must stay visible on {scroll_route}")
                        self.assertLessEqual(sc["overflowX"], 0, f"Horizontal overflow on {scroll_route}: {sc}")
                        self.assertGreater(sc["maxScroll"], 80, f"Expected scrollable page on {scroll_route}: {sc}")
                        self.assertGreater(sc["scrollY"], 80, f"PC mouse wheel vertical scroll locked on {scroll_route}: {sc}")

                    # Verify openMenuModal() locks background wheel scroll and closeMenuModal() restores PC wheel scroll
                    page.goto(base + "/", wait_until="domcontentloaded")
                    page.wait_for_timeout(120)
                    page.evaluate("window.scrollTo(0, 0); openMenuModal();")
                    page.wait_for_timeout(100)
                    page.mouse.move(80, 80)
                    page.mouse.wheel(0, 400)
                    page.wait_for_timeout(100)
                    self.assertEqual(page.evaluate("window.scrollY"), 0, "Background scrolled while #menu-modal was open")
                    page.evaluate("closeMenuModal()")
                    page.wait_for_timeout(100)
                    page.mouse.move(640, 450)
                    page.mouse.wheel(0, 500)
                    page.wait_for_timeout(120)
                    self.assertGreater(page.evaluate("window.scrollY"), 80, "PC mouse wheel scroll did not recover after closeMenuModal()")

                    # 3. Full-DOM Staff WCAG contrast verification across all staff routes (dark & light)
                    anon_client = app_module.app.test_client()
                    ctx_anon = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
                    attach_router(ctx_anon, anon_client)
                    apage = ctx_anon.new_page()
                    apage.goto(base + "/staff", wait_until="domcontentloaded")
                    apage.add_style_tag(content="*, *::before, *::after { transition: none !important; animation: none !important; }")
                    for is_light in (False, True):
                        apage.evaluate(f"document.body.classList.toggle('theme-light', {str(is_light).lower()})")
                        login_scan = apage.evaluate("""() => {
                            function parseColor(s) {
                                const m = s && s.match(/rgba?\\(([\\d.]+),\\s*([\\d.]+),\\s*([\\d.]+)(?:,\\s*([\\d.]+))?\\)/);
                                return m ? [+m[1], +m[2], +m[3], m[4] !== undefined ? +m[4] : 1] : [0, 0, 0, 0];
                            }
                            function blend(fg, bg) {
                                const a = fg[3] + bg[3] * (1 - fg[3]);
                                if (a === 0) return [0, 0, 0, 0];
                                return [(fg[0]*fg[3] + bg[0]*bg[3]*(1-fg[3]))/a, (fg[1]*fg[3] + bg[1]*bg[3]*(1-fg[3]))/a, (fg[2]*fg[3] + bg[2]*bg[3]*(1-fg[3]))/a, a];
                            }
                            function lum(c) {
                                const f = v => { const s = v/255; return s <= 0.03928 ? s/12.92 : Math.pow((s+0.055)/1.055, 2.4); };
                                return 0.2126*f(c[0]) + 0.7152*f(c[1]) + 0.0722*f(c[2]);
                            }
                            function cr(a, b) {
                                const l1 = lum(a), l2 = lum(b);
                                return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
                            }
                            const isL = document.body.classList.contains('theme-light');
                            const sub45 = [];
                            const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
                            let n;
                            while ((n = w.nextNode())) {
                                const t = (n.nodeValue || '').trim();
                                if (!t) continue;
                                const el = n.parentElement;
                                const cs = getComputedStyle(el);
                                if (cs.display === 'none' || cs.visibility === 'hidden') continue;
                                const r = el.getBoundingClientRect();
                                if (!r.width || !r.height) continue;
                                const chain = [];
                                let cur = el, op = 1;
                                while (cur && cur.nodeType === 1) {
                                    chain.unshift(getComputedStyle(cur));
                                    op *= parseFloat(getComputedStyle(cur).opacity || '1');
                                    cur = cur.parentElement;
                                }
                                let bg = isL ? [246, 245, 241, 1] : [13, 15, 18, 1];
                                for (const lcs of chain) {
                                    const bc = parseColor(lcs.backgroundColor);
                                    if (bc[3] > 0) bg = blend(bc, bg);
                                }
                                const fgRaw = parseColor(cs.color);
                                const fg = blend([fgRaw[0], fgRaw[1], fgRaw[2], fgRaw[3] * op], bg);
                                const ratio = cr(fg, bg);
                                if (ratio < 4.5) sub45.push({txt: t, ratio: +ratio.toFixed(2)});
                            }
                            return sub45;
                        }""")
                        self.assertEqual(login_scan, [], f"/staff login contrast failure (light={is_light}): {login_scan}")
                    ctx_anon.close()

                    with self.client.session_transaction() as sess:
                        sess["is_staff"] = True
                        sess["is_master"] = True

                    staff_routes = [
                        "/staff",
                        "/?staff=1",
                        "/staff/sns-editorial",
                        "/staff/column-editorial",
                        "/staff/analytics",
                        "/staff/ops",
                        "/staff/pdca",
                        "/staff/sns-kit",
                    ]
                    ctx_staff = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
                    attach_router(ctx_staff, self.client)
                    spage = ctx_staff.new_page()
                    for sroute in staff_routes:
                        spage.goto(base + sroute, wait_until="domcontentloaded")
                        spage.add_style_tag(content="*, *::before, *::after { transition: none !important; animation: none !important; }")
                        spage.evaluate("""() => {
                            document.querySelectorAll('details, #platform-token-drawer, #gemini-key-drawer').forEach(el => {
                                if (el.tagName === 'DETAILS') el.open = true;
                                else el.style.display = 'block';
                            });
                        }""")
                        for is_light in (False, True):
                            spage.evaluate(f"""() => {{
                                document.body.classList.toggle('theme-light', {str(is_light).lower()});
                                document.documentElement.setAttribute('data-theme', {json.dumps('light' if is_light else 'dark')});
                            }}""")
                            staff_dom = spage.evaluate("""() => {
                                function parseColor(s) {
                                    const m = s && s.match(/rgba?\\(([\\d.]+),\\s*([\\d.]+),\\s*([\\d.]+)(?:,\\s*([\\d.]+))?\\)/);
                                    return m ? [+m[1], +m[2], +m[3], m[4] !== undefined ? +m[4] : 1] : [0, 0, 0, 0];
                                }
                                function blend(fg, bg) {
                                    const a = fg[3] + bg[3] * (1 - fg[3]);
                                    if (a === 0) return [0, 0, 0, 0];
                                    return [
                                        (fg[0]*fg[3] + bg[0]*bg[3]*(1-fg[3]))/a,
                                        (fg[1]*fg[3] + bg[1]*bg[3]*(1-fg[3]))/a,
                                        (fg[2]*fg[3] + bg[2]*bg[3]*(1-fg[3]))/a,
                                        a
                                    ];
                                }
                                function applyLayer(cs, base) {
                                    const bgc = parseColor(cs.backgroundColor);
                                    let cur = bgc[3] > 0 ? blend(bgc, base) : base;
                                    const img = cs.backgroundImage || '';
                                    if (img.includes('gradient')) {
                                        const ms = [...img.matchAll(/rgba?\\(([\\d.]+),\\s*([\\d.]+),\\s*([\\d.]+)(?:,\\s*([\\d.]+))?\\)/g)];
                                        if (ms.length > 0) {
                                            let r=0, g=0, b=0;
                                            for (const m of ms) {
                                                const st = blend([+m[1], +m[2], +m[3], m[4] !== undefined ? +m[4] : 1], cur);
                                                r += st[0]; g += st[1]; b += st[2];
                                            }
                                            cur = [r/ms.length, g/ms.length, b/ms.length, 1];
                                        }
                                    }
                                    return cur;
                                }
                                function lum(c) {
                                    const f = v => { const s = v/255; return s <= 0.03928 ? s/12.92 : Math.pow((s+0.055)/1.055, 2.4); };
                                    return 0.2126*f(c[0]) + 0.7152*f(c[1]) + 0.0722*f(c[2]);
                                }
                                function cr(a, b) {
                                    const l1 = lum(a), l2 = lum(b);
                                    return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
                                }
                                const isL = document.body.classList.contains('theme-light');
                                const baseInit = isL ? [246, 245, 241, 1] : [13, 15, 18, 1];
                                function checkEl(el) {
                                    const chain = [];
                                    let cur = el, op = 1;
                                    while (cur && cur.nodeType === 1) {
                                        const ccs = getComputedStyle(cur);
                                        chain.unshift(ccs);
                                        op *= parseFloat(ccs.opacity || '1');
                                        cur = cur.parentElement;
                                    }
                                    let bg = baseInit;
                                    for (const lcs of chain) bg = applyLayer(lcs, bg);
                                    const fgRaw = parseColor(getComputedStyle(el).color);
                                    const fg = blend([fgRaw[0], fgRaw[1], fgRaw[2], fgRaw[3] * op], bg);
                                    return cr(fg, bg);
                                }
                                const sub55 = [];
                                const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
                                let n, checked = 0;
                                while ((n = w.nextNode())) {
                                    const t = (n.nodeValue || '').trim();
                                    if (!t) continue;
                                    const el = n.parentElement;
                                    const cs = getComputedStyle(el);
                                    if (cs.display === 'none' || cs.visibility === 'hidden') continue;
                                    const r = el.getBoundingClientRect();
                                    if (!r.width || !r.height) continue;
                                    checked++;
                                    const ratio = checkEl(el);
                                    if (ratio < 5.5) {
                                        sub55.push({cls: String(el.className || '').slice(0, 50), txt: t.slice(0, 30), ratio: +ratio.toFixed(2)});
                                    }
                                }
                                const statusEl = document.getElementById('ai-status-pill');
                                const deskEl = document.querySelector('.desk-box');
                                const inactiveBtn = document.querySelector('.ai-btn.is-inactive');
                                return {
                                    title: document.title,
                                    checked,
                                    sub55,
                                    statusCr: statusEl ? checkEl(statusEl) : 99,
                                    deskCr: deskEl ? checkEl(deskEl) : 99,
                                    inactiveCr: inactiveBtn ? checkEl(inactiveBtn) : 99,
                                    inactiveOpacity: inactiveBtn ? parseFloat(getComputedStyle(inactiveBtn).opacity) : 1
                                };
                            }""")
                            self.assertNotIn("ログイン", staff_dom["title"], f"Expected authenticated staff page on {sroute}")
                            self.assertGreater(staff_dom["checked"], 20)
                            self.assertEqual(
                                staff_dom["sub55"],
                                [],
                                f"{sroute} [light={is_light}] text nodes below 5.5:1 contrast: {staff_dom['sub55']}",
                            )
                            self.assertGreaterEqual(staff_dom["statusCr"], 5.5)
                            self.assertGreaterEqual(staff_dom["deskCr"], 5.5)
                            self.assertGreaterEqual(staff_dom["inactiveCr"], 5.5)
                            self.assertEqual(staff_dom["inactiveOpacity"], 1.0)
                    ctx_staff.close()
                    ctx_pc.close()

                    # 4. Mobile 390x844 Plan 2 SignalBadge (.bento-verdict-pill) single-line check & horizontal swipe nav check
                    ctx_mob = browser.new_context(viewport={"width": 390, "height": 844})
                    attach_router(ctx_mob, self.client)
                    mpage = ctx_mob.new_page()
                    mpage.goto(base + "/", wait_until="domcontentloaded")
                    mpage.add_style_tag(content="*, *::before, *::after { transition: none !important; animation: none !important; }")
                    mpage.wait_for_timeout(120)
                    mob_state = mpage.evaluate("""() => {
                        const pills = Array.from(document.querySelectorAll('#ranking-list .bento-verdict-pill'))
                            .filter(el => el.offsetParent !== null)
                            .map(el => ({
                                text: el.innerText.trim(),
                                rects: el.getClientRects().length,
                                height: el.getBoundingClientRect().height
                            }));
                        const nav = document.querySelector('.portal-global-nav');
                        const ncs = getComputedStyle(nav);
                        return {pills, navWrap: ncs.flexWrap, navOverflowX: ncs.overflowX};
                    }""")
                    self.assertGreaterEqual(len(mob_state["pills"]), 2)
                    for pill in mob_state["pills"]:
                        self.assertEqual(pill["rects"], 1, f"Mobile 390px .bento-verdict-pill wrapped onto multiple lines: {pill}")
                        self.assertLessEqual(pill["height"], 30)
                    self.assertEqual(mob_state["navWrap"], "nowrap")
                    self.assertEqual(mob_state["navOverflowX"], "auto")
                    self.assertEqual(mpage.evaluate("getComputedStyle(document.getElementById('pc-store-inspector')).display"), "none")

                    # Mobile card tap opens #analysis-modal as Clean Minimal bottom sheet (24px top radius)
                    mpage.click('#ranking-list .ranking-item[data-store="オリエンタルラウンジ 新宿"]')
                    mpage.wait_for_timeout(120)
                    sheet_state = mpage.evaluate("""() => {
                        const m = document.getElementById('analysis-modal');
                        const mc = m.querySelector('.modal-content');
                        return {
                            hidden: m.classList.contains('hidden'),
                            alignItems: getComputedStyle(m).alignItems,
                            topLeftRadius: getComputedStyle(mc).borderTopLeftRadius
                        };
                    }""")
                    self.assertFalse(sheet_state["hidden"])
                    self.assertEqual(sheet_state["alignItems"], "flex-end")
                    self.assertEqual(sheet_state["topLeftRadius"], "24px")
                    mpage.evaluate("closeModal()")

                    # 5. Functional UX on Mobile 390px: expandable search toggle, kana search, 1-tap clear, active filter summary, and 0-hit recovery
                    self.assertTrue(mpage.locator("#search-clear-btn").is_hidden())
                    self.assertTrue(mpage.locator("#active-filter-summary").is_hidden())

                    mpage.click("#sp-search-toggle-btn")
                    mpage.fill("#search-input", "しんじゅく")
                    mpage.wait_for_timeout(80)
                    self.assertFalse(mpage.locator("#search-clear-btn").is_hidden())
                    self.assertFalse(mpage.locator("#active-filter-summary").is_hidden())
                    summary_txt = mpage.locator("#active-filter-metrics").inner_text()
                    self.assertIn("店舗", summary_txt)
                    self.assertGreaterEqual(mpage.locator("#ranking-list .ranking-item").count(), 1)

                    mpage.click("#search-clear-btn")
                    mpage.wait_for_timeout(80)
                    self.assertEqual(mpage.input_value("#search-input"), "")
                    self.assertTrue(mpage.locator("#search-clear-btn").is_hidden())
                    self.assertTrue(mpage.locator("#active-filter-summary").is_hidden())

                    # Area filter -> summary strip -> 1-tap reset
                    mpage.click('.filter-btn[data-region="City:shinjuku"]')
                    mpage.wait_for_timeout(80)
                    self.assertFalse(mpage.locator("#active-filter-summary").is_hidden())
                    self.assertIn("新宿", mpage.locator("#active-filter-metrics").inner_text())
                    mpage.click(".afs-reset-btn")
                    mpage.wait_for_timeout(80)
                    self.assertTrue(mpage.locator("#active-filter-summary").is_hidden())

                    # 0-hit recovery button restores full store list
                    mpage.fill("#search-input", "存在しない店舗テスト999")
                    mpage.wait_for_timeout(80)
                    self.assertEqual(mpage.locator(".empty-filter-reset-btn").count(), 1)
                    mpage.click(".empty-filter-reset-btn")
                    mpage.wait_for_timeout(80)
                    self.assertEqual(mpage.input_value("#search-input"), "")
                    self.assertGreaterEqual(mpage.locator("#ranking-list .ranking-item").count(), 2)

                    # 6. Sitewide Option A (Apple Editorial & Weather Bento) verification on Mobile 390px & PC 1280px
                    for sub_route in (
                        "/concierge",
                        "/store/oriental-lounge-shinjuku",
                        "/columns",
                        "/for-women",
                        "/price-comparison",
                        "/guide/brand-waveform-asymmetry",
                        "/guide/lounge-vs-screened-date",
                        "/guide/dress-code-cleanliness",
                    ):
                        mpage.goto(base + sub_route, wait_until="domcontentloaded")
                        mpage.add_style_tag(content="*, *::before, *::after { transition: none !important; animation: none !important; }")
                        mob_sub = mpage.evaluate("""() => {
                            const inactiveNav = document.querySelector('.portal-nav-item:not(.active):not(.portal-theme-toggle-btn)');
                            const hero = document.querySelector('.page-hero, .hero-box, .article-header');
                            const h2 = document.querySelector('.sec-title, .section-title, .section-card h2, h2.sec-h2, .article-body h2');
                            return {
                                overflowX: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                                navBg: inactiveNav ? getComputedStyle(inactiveNav).backgroundColor : '',
                                navBorderColor: inactiveNav ? getComputedStyle(inactiveNav).borderTopColor : '',
                                heroBg: hero ? getComputedStyle(hero).backgroundColor : null,
                                heroBorderTop: hero ? getComputedStyle(hero).borderTopWidth : null,
                                h2BorderLeft: h2 ? getComputedStyle(h2).borderLeftWidth : '0px'
                            };
                        }""")
                        self.assertLessEqual(mob_sub["overflowX"], 0, f"Mobile 390px horizontal overflow on {sub_route}: {mob_sub}")
                        self.assertEqual(mob_sub["navBg"], "rgba(0, 0, 0, 0)", f"Inactive nav must be borderless/transparent on {sub_route}")
                        self.assertEqual(mob_sub["navBorderColor"], "rgba(0, 0, 0, 0)", f"Inactive nav border must be transparent on {sub_route}")
                        if mob_sub["heroBg"] is not None:
                            self.assertEqual(mob_sub["heroBg"], "rgba(0, 0, 0, 0)", f"Open hero must have transparent bg on {sub_route}")
                            self.assertEqual(mob_sub["heroBorderTop"], "0px", f"Open hero must remove box border on {sub_route}")
                        self.assertEqual(mob_sub["h2BorderLeft"], "0px", f"h2 left vertical bar must be removed on {sub_route}")

                    ctx_mob.close()

                    ctx_apple_pc = browser.new_context(viewport={"width": 1280, "height": 900})
                    attach_router(ctx_apple_pc, self.client)
                    ap_page = ctx_apple_pc.new_page()
                    for sub_route, bento_sel in (
                        ("/concierge", ".verdict-card--primary"),
                        ("/store/oriental-lounge-shinjuku", ".live-hero-card"),
                        ("/columns", ".articles-grid > .article-card:first-child"),
                        ("/for-women", ".live-board"),
                        ("/price-comparison", ".apple-compare-col"),
                    ):
                        ap_page.goto(base + sub_route, wait_until="domcontentloaded")
                        ap_page.add_style_tag(content="*, *::before, *::after { transition: none !important; animation: none !important; }")
                        for is_light in (False, True):
                            ap_page.evaluate(f"document.body.classList.toggle('theme-light', {str(is_light).lower()})")
                            bento_state = ap_page.evaluate(f"""() => {{
                                const el = document.querySelector({json.dumps(bento_sel)});
                                const cs = el ? getComputedStyle(el) : null;
                                return {{
                                    exists: !!el,
                                    radius: cs ? cs.borderTopLeftRadius : '',
                                    overflowX: document.documentElement.scrollWidth - document.documentElement.clientWidth
                                }};
                            }}""")
                            self.assertTrue(bento_state["exists"], f"Missing {bento_sel} on {sub_route}")
                            self.assertEqual(bento_state["radius"], "18px", f"Expected 18px Plan 2 card radius for {bento_sel} on {sub_route} (light={is_light})")
                            self.assertLessEqual(bento_state["overflowX"], 0)
                    ctx_apple_pc.close()
                finally:
                    browser.close()

    # ------------------------------------------------------------------
    # 7. Anti-AI Design Guard: zero neon gradients & tabular-nums enforcement
    # ------------------------------------------------------------------
    def test_anti_ai_zero_neon_gradients_and_tabular_nums(self):
        """全公開テンプレートに旧ネオンピンク×紫グラデーションが残存せず、主要数値に tabular-nums が適用されていること"""
        neon_re = re.compile(r"linear-gradient\([^)]*(?:#ec4899|#8b5cf6|#3b82f6|#d946ef|#f43f5e)", re.I)
        templates_dir = os.path.join(PROJECT_ROOT, "templates")
        offenders = []
        for fname in sorted(os.listdir(templates_dir)):
            if not fname.endswith(".html") or fname.startswith("staff_"):
                continue
            with open(os.path.join(templates_dir, fname), "r", encoding="utf-8") as fp:
                txt = fp.read()
            hits = neon_re.findall(txt)
            if hits:
                offenders.append((fname, hits[:2]))
        self.assertEqual(offenders, [], f"Legacy neon gradients found in public templates: {offenders}")

        calm_path = os.path.join(PROJECT_ROOT, "static", "calm.css")
        with open(calm_path, "r", encoding="utf-8") as fp:
            calm_txt = fp.read()
        self.assertIn("font-variant-numeric: tabular-nums", calm_txt)
        self.assertIn(".search-clear-btn", calm_txt)
        self.assertIn(".active-filter-summary", calm_txt)
        self.assertIn(".empty-filter-reset-btn", calm_txt)

        nav_path = os.path.join(templates_dir, "_portal_nav.html")
        with open(nav_path, "r", encoding="utf-8") as fp:
            nav_txt = fp.read()
        for banned_emoji in ("🧭", "💄", "☀️", "🌙"):
            self.assertNotIn(banned_emoji, nav_txt)

    # ------------------------------------------------------------------
    # 9. Price slot pills (/ 10分 display), JIS charge accuracy & CSS subgrid row alignment
    # ------------------------------------------------------------------
    def test_price_slot_pills_and_subgrid_row_alignment(self):
        """全時間帯ピルで10分料金（定額店は定額プラン）が空欄にならず表示され、JIS他店への大宮U30誤表記がなく、並列カードの罫線が水平整列すること"""
        self.assertEqual(price_comparison.BRAND_PRICE_SPECS["JIS"]["charge_str"], "550円（テーブルチャージ）")
        self.assertEqual(price_comparison.STORE_PRICE_TABLE["JIS OMIYA"]["charge_str"], "550円（U30はチャージ0円）")

        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("playwright is not installed in this Python environment")

        osaka_stores = [
            {"name": "OLG 難波", "source": "oriental", "women": 16, "men": 9, "total": 25, "ratio": 1.78, "timestamp": "2026-11-02 21:15:00"},
            {"name": "JIS NAMBA", "source": "jis", "women": 11, "men": 7, "total": 18, "ratio": 1.57, "timestamp": "2026-11-02 21:15:00"},
            {"name": "ASOBIBAR 心斎橋", "source": "asobibar", "women": 14, "men": 12, "total": 26, "ratio": 1.17, "timestamp": "2026-11-02 21:15:00"},
        ]
        with app_module.data_lock:
            app_module.latest_data["full_data"] = osaka_stores
            app_module.latest_data["top5"] = osaka_stores
            app_module.latest_data["last_updated"] = "2026-11-02 21:15:00"
            app_module.latest_data["status"] = "ok"
        app_module.clear_fast_http_caches()

        base = "http://aiseki.local"

        def attach_router(ctx, client):
            def handle(route):
                req = route.request
                u = urlparse(req.url)
                if u.netloc != "aiseki.local":
                    route.abort()
                    return
                path_qs = u.path + (("?" + u.query) if u.query else "")
                headers = {k: v for k, v in req.headers.items() if k.lower() not in ("host", "content-length", "cookie")}
                resp = client.open(path_qs, method=req.method.upper(), headers=headers, data=req.post_data_buffer, follow_redirects=True)
                resp_headers = {k: v for k, v in resp.headers.items() if k.lower() not in ("content-encoding", "transfer-encoding", "content-length")}
                route.fulfill(status=resp.status_code, headers=resp_headers, body=resp.get_data())
                resp.close()
            ctx.route("**/*", handle)

        with patch.object(app_module, "trigger_background_fetch_if_needed", lambda *a, **kw: None):
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                try:
                    for vw, vh in ((1280, 900), (390, 844)):
                        ctx = browser.new_context(viewport={"width": vw, "height": vh}, service_workers="block")
                        attach_router(ctx, self.client)
                        page = ctx.new_page()

                        # A. /price-comparison?area=osaka-minami
                        page.goto(base + "/price-comparison?area=osaka-minami", wait_until="domcontentloaded")
                        page.add_style_tag(content="*, *::before, *::after { transition: none !important; animation: none !important; }")

                        jis_text = page.locator('#cluster-osaka-minami .apple-compare-col[data-slug="jis-namba"]').inner_text()
                        self.assertIn("テーブルチャージ", jis_text)
                        self.assertNotIn("大宮U30", jis_text)

                        for slot_key in ("slot1820", "slot2022", "slot2224", "slot24Last", "auto"):
                            page.click(f'[data-slot-select="{slot_key}"]')
                            state = page.evaluate("""() => {
                                const cards = Array.from(document.querySelectorAll('#cluster-osaka-minami .apple-compare-col'));
                                const cardInfos = cards.map(c => {
                                    const rateEl = c.querySelector('[data-active-slot-rate]');
                                    const unitEl = c.querySelector('[data-slot-unit]');
                                    const labelRowEl = rateEl ? rateEl.closest('.apple-spec-row')?.querySelector('.apple-spec-label') : null;
                                    return {
                                        name: c.dataset.liveStore,
                                        isFlat: c.dataset.isFlat === '1',
                                        rate: rateEl ? (rateEl.textContent || '').trim() : '',
                                        unitHidden: unitEl ? unitEl.style.display === 'none' : true,
                                        label: labelRowEl ? (labelRowEl.textContent || '').trim() : ''
                                    };
                                });
                                const catCards = Array.from(document.querySelectorAll('#catalog-spec-grid .apple-compare-col')).slice(0, 8).map(c => ({
                                    isFlat: c.dataset.isFlat === '1',
                                    rate: (c.querySelector('[data-cat-slot-rate]')?.textContent || '').trim(),
                                    unitHidden: c.querySelector('[data-cat-slot-unit]')?.style.display === 'none'
                                }));
                                const customVals = Array.from(document.querySelectorAll('#apple-custom-compare-stage .apple-compare-col')).map(c => {
                                    const rows = c.querySelectorAll('.apple-spec-row .apple-spec-val-lg');
                                    return rows.length ? (rows[0].textContent || '').trim() : '';
                                });

                                // Check horizontal row alignment between side-by-side cards in #cluster-osaka-minami
                                const misalignments = [];
                                const byTop = [];
                                for (const col of cards) {
                                    const r = col.getBoundingClientRect();
                                    let grp = byTop.find(g => Math.abs(g.top - r.top) <= 6);
                                    if (!grp) { grp = {top: r.top, cols: []}; byTop.push(grp); }
                                    grp.cols.push(col);
                                }
                                for (const grp of byTop) {
                                    if (grp.cols.length < 2) continue;
                                    const rowLists = grp.cols.map(c => Array.from(c.querySelectorAll(':scope > .apple-spec-row')));
                                    const minLen = Math.min(...rowLists.map(l => l.length));
                                    for (let i = 0; i < minLen; i++) {
                                        const tops = rowLists.map(l => l[i].getBoundingClientRect().top);
                                        const diff = Math.max(...tops) - Math.min(...tops);
                                        if (diff > 2) misalignments.push({rowIdx: i, diff: +diff.toFixed(1)});
                                    }
                                }
                                return {cardInfos, catCards, customVals, misalignments};
                            }""")

                            self.assertGreaterEqual(len(state["cardInfos"]), 3)
                            for ci in state["cardInfos"]:
                                self.assertTrue(ci["rate"], f"Empty slot rate for {ci['name']} on {slot_key} ({vw}px)")
                                if ci["isFlat"]:
                                    self.assertTrue(ci["unitHidden"], f"Flat-rate store {ci['name']} should hide / 10分 on {slot_key}")
                                    self.assertIn("定額", ci["label"])
                                else:
                                    self.assertFalse(ci["unitHidden"], f"Metered store {ci['name']} must show / 10分 on {slot_key}")
                                    self.assertIn("相席10分料金", ci["label"])

                            for cc in state["catCards"]:
                                self.assertTrue(cc["rate"], f"Empty catalog slot rate on {slot_key}")
                                self.assertEqual(cc["unitHidden"], cc["isFlat"])

                            for cv in state["customVals"]:
                                self.assertTrue(cv, f"Empty custom compare rate on {slot_key}")

                            self.assertEqual(state["misalignments"], [], f"Subgrid row misalignment at {vw}px ({slot_key}): {state['misalignments']}")

                        # B. /store/oriental-lounge-namba nearby competitor slot pills (switch to 3rd subtab 'rivals')
                        page.goto(base + "/store/oriental-lounge-namba", wait_until="domcontentloaded")
                        page.add_style_tag(content="*, *::before, *::after { transition: none !important; animation: none !important; }")
                        page.click('[data-sd-tab="rivals"]')
                        for slot_key in ("slot1820", "slot2022", "slot2224", "slot24Last", "auto"):
                            page.click(f'[data-nearby-slot-btn="{slot_key}"]')
                            nb_state = page.evaluate("""() => {
                                const cols = Array.from(document.querySelectorAll('[data-nearby-comp-row]'));
                                return cols.map(c => ({
                                    name: c.dataset.nearbyCompRow,
                                    isFlat: c.dataset.isFlat === '1',
                                    rate: (c.querySelector('[data-nearby-slot-rate]')?.textContent || '').trim(),
                                    unitHidden: c.querySelector('[data-nearby-slot-unit]')?.style.display === 'none'
                                }));
                            }""")
                            self.assertGreaterEqual(len(nb_state), 2)
                            for nb in nb_state:
                                self.assertTrue(nb["rate"], f"Empty nearby slot rate for {nb['name']} on {slot_key}")
                                self.assertEqual(nb["unitHidden"], nb["isFlat"])

                        ctx.close()
                finally:
                    browser.close()

    # ------------------------------------------------------------------
    # 10. Hero pill link (.columns-hero-pill-link) & zero unstyled/purple UA links
    # ------------------------------------------------------------------
    def test_columns_hero_pill_link_and_zero_unstyled_ua_links(self):
        """/columns の .columns-hero-pill-link（:visited 含む）および全公開テンプレートのリンククラスが未定義青・紫にならないこと"""
        static_dir = os.path.join(PROJECT_ROOT, "static")
        templates_dir = os.path.join(PROJECT_ROOT, "templates")

        with open(os.path.join(static_dir, "calm.css"), "r", encoding="utf-8") as fp:
            calm_css = fp.read()
        self.assertIn("body:not(.theme-light):not(.staff-mode) .columns-hero-pill-link,", calm_css)
        self.assertIn("body:not(.theme-light):not(.staff-mode) .columns-hero-pill-link:visited", calm_css)
        self.assertIn("body.theme-light:not(.staff-mode) .columns-hero-pill-link,", calm_css)
        self.assertIn("body.theme-light:not(.staff-mode) .columns-hero-pill-link:visited", calm_css)

        # Static audit: every static class-equipped <a> in public templates must have at least one defined CSS class
        css_chunks = []
        for fn in sorted(os.listdir(static_dir)):
            if fn.endswith(".css"):
                with open(os.path.join(static_dir, fn), "r", encoding="utf-8") as fp_css:
                    css_chunks.append(fp_css.read())
        all_css = "\n".join(css_chunks)
        undefined_anchor_classes = []
        for fn in sorted(os.listdir(templates_dir)):
            if not fn.endswith(".html") or fn.startswith("staff"):
                continue
            with open(os.path.join(templates_dir, fn), "r", encoding="utf-8") as fp_tpl:
                raw = fp_tpl.read()
            local_styles = "\n".join(re.findall(r"<style[^>]*>(.*?)</style>", raw, re.S))
            combined_css = all_css + "\n" + local_styles
            for m in re.finditer(r"<a\b([^>]*)>", raw, re.S):
                attrs = m.group(1)
                if "style=" in attrs and "color" in attrs:
                    continue
                cm = re.search(r"class=[\"\']([^\"\']+)[\"\']", attrs)
                if cm and "{{" not in cm.group(1) and "{%" not in cm.group(1):
                    classes = cm.group(1).split()
                    if classes and not any(("." + c) in combined_css for c in classes):
                        undefined_anchor_classes.append(f"{fn}: {classes}")
        self.assertEqual(undefined_anchor_classes, [], f"Undefined <a> classes found: {undefined_anchor_classes}")

        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("playwright is not installed in this Python environment")

        base = "http://aiseki.local"

        def attach_router(ctx, client):
            def handle(route):
                req = route.request
                u = urlparse(req.url)
                if u.netloc != "aiseki.local":
                    route.abort()
                    return
                path_qs = u.path + (("?" + u.query) if u.query else "")
                headers = {k: v for k, v in req.headers.items() if k.lower() not in ("host", "content-length", "cookie")}
                resp = client.open(path_qs, method=req.method.upper(), headers=headers, data=req.post_data_buffer, follow_redirects=True)
                resp_headers = {k: v for k, v in resp.headers.items() if k.lower() not in ("content-encoding", "transfer-encoding", "content-length")}
                route.fulfill(status=resp.status_code, headers=resp_headers, body=resp.get_data())
                resp.close()
            ctx.route("**/*", handle)

        with patch.object(app_module, "trigger_background_fetch_if_needed", lambda *a, **kw: None):
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                try:
                    for vw, vh in ((1280, 900), (390, 844)):
                        ctx = browser.new_context(viewport={"width": vw, "height": vh}, service_workers="block")
                        attach_router(ctx, self.client)
                        page = ctx.new_page()

                        # Visit /guide first so /guide is in visited history (:visited active)
                        page.goto(base + "/guide", wait_until="domcontentloaded")
                        page.goto(base + "/columns", wait_until="domcontentloaded")
                        page.add_style_tag(content="*, *::before, *::after { transition: none !important; animation: none !important; }")

                        for theme_mode, expected_rgb in (("dark", "rgb(244, 244, 245)"), ("light", "rgb(24, 24, 27)")):
                            if theme_mode == "light":
                                page.evaluate("document.body.classList.add('theme-light')")
                            else:
                                page.evaluate("document.body.classList.remove('theme-light')")

                            info = page.evaluate("""() => {
                                const el = document.querySelector('.columns-hero-pill-link');
                                if (!el) return null;
                                const cs = getComputedStyle(el);
                                const rect = el.getBoundingClientRect();
                                const badLinks = [];
                                for (const a of document.querySelectorAll('a[href]')) {
                                    const acs = getComputedStyle(a);
                                    if (acs.color === 'rgb(0, 0, 238)' || acs.color === 'rgb(85, 26, 139)') {
                                        badLinks.push({href: a.getAttribute('href'), cls: a.className, color: acs.color});
                                    }
                                }
                                return {
                                    color: cs.color,
                                    bg: cs.backgroundColor,
                                    textDecorationLine: cs.textDecorationLine,
                                    height: rect.height,
                                    rightOverflow: Math.max(0, Math.round(rect.right - window.innerWidth)),
                                    docOverflowX: Math.max(0, document.documentElement.scrollWidth - window.innerWidth),
                                    badLinks
                                };
                            }""")
                            self.assertIsNotNone(info)
                            self.assertEqual(info["color"], expected_rgb, f"Unexpected color in {theme_mode} ({vw}px): {info}")
                            self.assertNotIn(info["bg"], ("rgba(0, 0, 0, 0)", "transparent"), f"Missing pill surface in {theme_mode}: {info}")
                            self.assertEqual(info["textDecorationLine"], "none")
                            self.assertGreaterEqual(info["height"], 38, f"Tap target too small at {vw}px: {info['height']}")
                            self.assertEqual(info["rightOverflow"], 0, f"Pill overflows viewport at {vw}px: {info}")
                            self.assertEqual(info["docOverflowX"], 0, f"Document horizontal overflow at {vw}px: {info}")
                            self.assertEqual(info["badLinks"], [], f"Unstyled UA blue/purple links on /columns: {info['badLinks']}")

                        ctx.close()
                finally:
                    browser.close()

    # ------------------------------------------------------------------
    # 13. Daily analytics persistence, contiguous calendar & proportional bar heights + Master UI
    # ------------------------------------------------------------------
    def test_analytics_web_flusher_contiguous_days_and_proportional_bars(self):
        """APP_ROLE=web 2段階フラッシュ・連続カレンダー日生成・棒グラフ実ピクセル比例高さ・マスター共通ナビを検証"""
        import datetime
        from urllib.parse import urlsplit
        import analytics
        import sheets_store
        import turbo_store

        analytics.reset_for_tests()
        try:
            # 1) Verify two-tier flush: force_sheets=False writes to Postgres immediately and defers Sheets until force_sheets=True
            pg_batches = []
            sheet_batches = []

            def fake_pg_batch(items):
                pg_batches.append(dict(items))
                return True

            def fake_sheet_append(title, header, rows):
                sheet_batches.append(list(rows))
                return True

            with patch.object(turbo_store, "is_postgres_active", return_value=True), \
                 patch.object(turbo_store, "analytics_add_batch", side_effect=fake_pg_batch), \
                 patch.object(sheets_store, "append_rows", side_effect=fake_sheet_append):
                analytics.track("page_view", "/")
                analytics.track("page_view", "/")
                flushed_pg = analytics.flush(force_sheets=False)
                self.assertEqual(flushed_pg, 1)
                self.assertEqual(len(pg_batches), 1)
                self.assertEqual(len(sheet_batches), 0, "force_sheets=False must not hit Google Sheets API")

                analytics.track("page_view", "/columns")
                app_module._flush_web_analytics_on_exit()
                self.assertEqual(len(pg_batches), 2)
                self.assertEqual(len(sheet_batches), 1, "Exit/10m flush must flush accumulated retry + new items to Sheets")
                total_sheet_count = sum(int(r[3]) for r in sheet_batches[0])
                self.assertEqual(total_sheet_count, 3)

            # 2) Verify contiguous 7-day calendar series & accurate proportional bar heights in real Chromium
            analytics.reset_for_tests()
            jst = datetime.timezone(datetime.timedelta(hours=9))
            today_dt = datetime.datetime.now(jst).date()
            d_6ago = (today_dt - datetime.timedelta(days=6)).strftime("%Y-%m-%d")
            d_3ago = (today_dt - datetime.timedelta(days=3)).strftime("%Y-%m-%d")
            d_today = today_dt.strftime("%Y-%m-%d")

            mock_rows = [
                [d_6ago, "page_view", "/", "100"],
                [d_3ago, "page_view", "/", "50"],
                [d_today, "page_view", "/", "25"],
                [d_today, "affiliate_click", "orbis @ /grooming", "2"],
            ]

            with patch.object(sheets_store, "read_rows", side_effect=lambda *a, **kw: mock_rows):
                s7 = analytics.summary(days=7, allow_blocking=True)
                self.assertEqual(len(s7["daily_series"]), 7, "7-day summary must contain all 7 contiguous calendar days")
                zero_days = [d for d in s7["daily_series"] if d["pv"] == 0]
                self.assertEqual(len(zero_days), 4, "Missing days must be filled with 0 PV entries")
                self.assertEqual(s7["revenue"]["pace_denom_days"], 7, "Monthly pace denominator must span full 7 days since earliest record")

                try:
                    from playwright.sync_api import sync_playwright
                except ImportError:
                    self.skipTest("playwright is not installed")

                base = "http://aiseki.local"

                def attach_master_router(context):
                    def handle_route(route):
                        req = route.request
                        u = urlsplit(req.url)
                        if u.netloc != "aiseki.local":
                            route.abort()
                            return
                        path_qs = u.path + (f"?{u.query}" if u.query else "")
                        with self.client.session_transaction() as sess:
                            sess["is_staff"] = True
                            sess["is_master"] = True
                        resp = self.client.open(path_qs, method=req.method, headers={"User-Agent": "Mozilla/5.0"})
                        headers = {k.lower(): v for k, v in resp.headers.items() if k.lower() not in ("transfer-encoding", "content-encoding", "content-length")}
                        route.fulfill(status=resp.status_code, headers=headers, body=resp.get_data())
                    context.route("**/*", handle_route)

                with patch.object(app_module, "trigger_background_fetch_if_needed", lambda *a, **kw: None):
                    with sync_playwright() as p:
                        browser = p.chromium.launch(headless=True)
                        try:
                            for vw, vh in ((1280, 900), (390, 844)):
                                ctx = browser.new_context(viewport={"width": vw, "height": vh}, service_workers="block")
                                attach_master_router(ctx)
                                page = ctx.new_page()
                                page.goto(base + "/staff/analytics?days=7", wait_until="domcontentloaded")
                                page.add_style_tag(content="*, *::before, *::after { transition: none !important; animation: none !important; }")

                                for theme_mode in ("dark", "light"):
                                    if theme_mode == "light":
                                        page.evaluate("document.body.classList.add('theme-light')")
                                    else:
                                        page.evaluate("document.body.classList.remove('theme-light')")

                                    chart_audit = page.evaluate("""() => {
                                        const dock = document.querySelector('.master-global-dock');
                                        const jumpbar = document.querySelector('.master-section-jumpbar');
                                        const cols = Array.from(document.querySelectorAll('.daily-chart-bars .day-col')).map(c => {
                                            const bar = c.querySelector('.day-col-bar');
                                            return {
                                                date: c.dataset.date,
                                                pv: Number(c.dataset.pv || 0),
                                                barHeight: bar ? bar.getBoundingClientRect().height : 0
                                            };
                                        });
                                        return {
                                            hasDock: !!dock,
                                            hasJumpbar: !!jumpbar,
                                            tabCount: document.querySelectorAll('.master-global-tabs .master-tab-link').length,
                                            docOverflowX: Math.max(0, document.documentElement.scrollWidth - window.innerWidth),
                                            cols
                                        };
                                    }""")
                                    self.assertTrue(chart_audit["hasDock"])
                                    self.assertTrue(chart_audit["hasJumpbar"])
                                    self.assertEqual(chart_audit["tabCount"], 6)
                                    self.assertEqual(chart_audit["docOverflowX"], 0, f"Overflow on /staff/analytics at {vw}px {theme_mode}")
                                    self.assertEqual(len(chart_audit["cols"]), 7)

                                    by_pv = {c["pv"]: c["barHeight"] for c in chart_audit["cols"]}
                                    self.assertAlmostEqual(by_pv[100], 96.0, delta=1.5)
                                    self.assertAlmostEqual(by_pv[50], 48.0, delta=1.5)
                                    self.assertAlmostEqual(by_pv[25], 24.0, delta=1.5)
                                    self.assertAlmostEqual(by_pv[0], 2.0, delta=1.0)
                                    ratio_100_to_50 = by_pv[100] / max(1.0, by_pv[50])
                                    self.assertAlmostEqual(ratio_100_to_50, 2.0, delta=0.06)

                                # Also verify /staff Apple Pro master 6-pillar nav & right-pane audit consolidation (zero duplicate quick-hub launcher)
                                page.goto(base + "/staff", wait_until="domcontentloaded")
                                staff_audit = page.evaluate("""() => {
                                    return {
                                        masterTabs: document.querySelectorAll('.master-tab-link').length,
                                        dupLauncherCards: document.querySelectorAll('.master-launcher-card').length,
                                        auditSeg: Boolean(document.getElementById('insp-seg-audit')),
                                        docOverflowX: Math.max(0, document.documentElement.scrollWidth - window.innerWidth),
                                    };
                                }""")
                                self.assertEqual(staff_audit["masterTabs"], 6)
                                self.assertEqual(staff_audit["dupLauncherCards"], 0)
                                self.assertTrue(staff_audit["auditSeg"])
                                self.assertEqual(staff_audit["docOverflowX"], 0, f"Overflow on /staff at {vw}px")
                                ctx.close()
                        finally:
                            browser.close()
        finally:
            analytics.reset_for_tests()

    def test_hybrid_odometer_and_oneshot_edge_motion_in_chromium(self):
        """人数増加時に変化した桁のみが縦ロールし（横ズレ0px）、左端が0.9秒だけ1回ソフト点灯して消灯すること"""
        from urllib.parse import urlsplit
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("playwright is not installed")

        with app_module.data_lock:
            app_module.latest_data.clear()
            app_module.latest_data.update({
                "last_updated": "2026-11-04 21:00:00",
                "is_seed": False,
                "full_data": [
                    {
                        "name": "渋谷本店",
                        "source": "ORIENTAL",
                        "region": "Kanto",
                        "women": 14,
                        "men": 10,
                        "total": 24,
                        "women_diff": 1,
                        "men_diff": 0,
                    },
                    {
                        "name": "ag渋谷",
                        "source": "AG",
                        "region": "Kanto",
                        "women": 9,
                        "men": 8,
                        "total": 17,
                        "women_diff": 0,
                        "men_diff": 0,
                    },
                ],
            })
        app_module.clear_fast_http_caches()

        base = "http://aiseki.local"

        def attach_public_router(context):
            def handle_route(route):
                req = route.request
                u = urlsplit(req.url)
                if u.netloc != "aiseki.local":
                    route.abort()
                    return
                path_qs = u.path + (f"?{u.query}" if u.query else "")
                resp = self.client.open(path_qs, method=req.method, headers={"User-Agent": "Mozilla/5.0"})
                headers = {k.lower(): v for k, v in resp.headers.items() if k.lower() not in ("transfer-encoding", "content-encoding", "content-length")}
                route.fulfill(status=resp.status_code, headers=headers, body=resp.get_data())
            context.route("**/*", handle_route)

        with patch.object(app_module, "trigger_background_fetch_if_needed", lambda *a, **kw: None):
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                try:
                    ctx = browser.new_context(
                        viewport={"width": 1280, "height": 900},
                        service_workers="block",
                        reduced_motion="no-preference",
                    )
                    attach_public_router(ctx)
                    page = ctx.new_page()
                    page.goto(base + "/", wait_until="domcontentloaded")
                    page.wait_for_selector("#ranking-list .ranking-item")

                    init_state = page.evaluate("""() => {
                        return {
                            odoCount: document.querySelectorAll('.odo-wrap').length,
                            deltaUpCount: document.querySelectorAll('.ranking-item.card-delta-up').length,
                            legacyPillCount: document.querySelectorAll('.live-delta-ticker').length
                        };
                    }""")
                    self.assertEqual(init_state["odoCount"], 0, "Initial load must not bounce numbers")
                    self.assertEqual(init_state["deltaUpCount"], 0)
                    self.assertEqual(init_state["legacyPillCount"], 0)

                    with app_module.data_lock:
                        app_module.latest_data.clear()
                        app_module.latest_data.update({
                            "last_updated": "2026-11-04 21:01:00",
                            "is_seed": False,
                            "full_data": [
                                {
                                    "name": "渋谷本店",
                                    "source": "ORIENTAL",
                                    "region": "Kanto",
                                    "women": 17,
                                    "men": 10,
                                    "total": 27,
                                    "women_diff": 3,
                                    "men_diff": 0,
                                },
                                {
                                    "name": "ag渋谷",
                                    "source": "AG",
                                    "region": "Kanto",
                                    "women": 12,
                                    "men": 8,
                                    "total": 20,
                                    "women_diff": 3,
                                    "men_diff": 0,
                                },
                            ],
                        })
                    app_module.clear_fast_http_caches()

                    live_snap = page.evaluate("""async () => {
                        const beforeTxt = document.querySelector('#ranking-list .ranking-item:not(.pr-card-item) .stat.ladies .count')?.textContent;
                        const beforeTs = window.lastData && window.lastData.timestamp;
                        const fetchOk = await fetchData();
                        await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
                        const storeCards = document.querySelectorAll('#ranking-list .ranking-item:not(.pr-card-item)');
                        const card1 = storeCards[0];
                        const countEl1 = card1.querySelector('.stat.ladies .count');
                        const cols1 = Array.from(countEl1.querySelectorAll('.odo-col'));
                        const card2 = storeCards[1];
                        const cols2 = Array.from(card2.querySelectorAll('.stat.ladies .count .odo-col'));
                        return {
                            beforeTxt,
                            beforeTs,
                            fetchOk,
                            afterTxt: countEl1.textContent,
                            afterTs: window.lastData && window.lastData.timestamp,
                            reduced: _prefersReducedMotion(),
                            hasDeltaUp1: card1.classList.contains('card-delta-up'),
                            hasDeltaUp2: card2.classList.contains('card-delta-up'),
                            legacyPillCount: document.querySelectorAll('.live-delta-ticker').length,
                            col0HasTrack: cols1[0] ? !!cols1[0].querySelector('.odo-track') : null,
                            col0Text: cols1[0] ? cols1[0].textContent : null,
                            col1HasUpTrack: cols1[1] ? !!cols1[1].querySelector('.odo-track.is-up') : null,
                            carryGhostTop: cols2[0] ? !!cols2[0].querySelector('.odo-digit.is-ghost') : null,
                            widthDuring: countEl1.getBoundingClientRect().width,
                            inspectorHasOdo: !!document.querySelector('#pc-store-inspector .cmi-count-val.is-w .odo-wrap')
                        };
                    }""")
                    self.assertTrue(live_snap["hasDeltaUp1"], msg=f"live_snap={live_snap}")
                    self.assertTrue(live_snap["hasDeltaUp2"])
                    self.assertEqual(live_snap["legacyPillCount"], 0)
                    self.assertFalse(live_snap["col0HasTrack"], "Unchanged tens digit '1' must remain completely static")
                    self.assertEqual(live_snap["col0Text"], "1")
                    self.assertTrue(live_snap["col1HasUpTrack"], "Changed ones digit '4 -> 7' must roll up")
                    self.assertTrue(live_snap["carryGhostTop"], "Carry '9 -> 12' must use invisible ghost slot for new tens digit")
                    self.assertTrue(live_snap["inspectorHasOdo"], "PC right inspector must synchronize odometer roll")

                    page.wait_for_timeout(1050)
                    settled = page.evaluate("""() => {
                        const card1 = document.querySelector('#ranking-list .ranking-item');
                        const countEl1 = card1.querySelector('.stat.ladies .count');
                        return {
                            odoCount: document.querySelectorAll('.odo-wrap').length,
                            hasDeltaUp1: card1.classList.contains('card-delta-up'),
                            finalText: countEl1.textContent,
                            widthAfter: countEl1.getBoundingClientRect().width
                        };
                    }""")
                    self.assertEqual(settled["odoCount"], 0, "Odometer DOM must cleanly revert to plain text after roll")
                    self.assertFalse(settled["hasDeltaUp1"], "Left-edge soft glow must extinguish after ~0.9s")
                    self.assertEqual(settled["finalText"], "17")
                    self.assertAlmostEqual(live_snap["widthDuring"], settled["widthAfter"], delta=0.8)
                    ctx.close()
                finally:
                    browser.close()

    def test_playwright_contextual_rank4_infeed_and_new_articles_contrast(self):
        """Playwright 実ブラウザで 4位直下の文脈連動インフィード導線（4パターン出し分け・スタッフ非表示・WCAG AA）と新キラー記事2本のコントラストを検証"""
        from urllib.parse import urlsplit
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("playwright is not installed in this Python environment")

        import datetime as _dt_jst2
        _fresh_now_str2 = _dt_jst2.datetime.now(
            _dt_jst2.timezone(_dt_jst2.timedelta(hours=9))
        ).strftime("%Y-%m-%d %H:%M:%S")
        five_stores = [
            {"name": "OLG 新宿", "source": "oriental", "region": "Kanto", "women": 32, "men": 14, "total": 46, "women_diff": 2, "men_diff": 0},
            {"name": "OLG 渋谷本店", "source": "oriental", "region": "Kanto", "women": 28, "men": 12, "total": 40, "women_diff": 1, "men_diff": 0},
            {"name": "JIS 梅田", "source": "jis", "region": "Kinki", "women": 26, "men": 11, "total": 37, "women_diff": 0, "men_diff": 1},
            {"name": "OLG 恵比寿", "source": "oriental", "region": "Kanto", "women": 22, "men": 10, "total": 32, "women_diff": 0, "men_diff": 0},
            {"name": "OLG ag渋谷", "source": "oriental", "region": "Kanto", "women": 18, "men": 9, "total": 27, "women_diff": 0, "men_diff": 0},
        ]
        with app_module.data_lock:
            app_module.latest_data.clear()
            app_module.latest_data.update({
                "last_updated": _fresh_now_str2,
                "is_seed": False,
                "full_data": copy.deepcopy(five_stores),
            })
        app_module.clear_fast_http_caches()

        base = "http://aiseki.local"

        def attach_public_router(context):
            def handle_route(route):
                u = urlsplit(route.request.url)
                if u.netloc != "aiseki.local":
                    route.abort()
                    return
                path_qs = u.path + (f"?{u.query}" if u.query else "")
                resp = self.client.open(path_qs, method=route.request.method, headers={"User-Agent": "Mozilla/5.0"})
                headers = {k.lower(): v for k, v in resp.headers.items() if k.lower() not in ("transfer-encoding", "content-encoding", "content-length")}
                route.fulfill(status=resp.status_code, headers=headers, body=resp.get_data())
            context.route("**/*", handle_route)

        with patch.object(app_module, "trigger_background_fetch_if_needed", lambda *a, **kw: None):
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                try:
                    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
                    attach_public_router(ctx)
                    page = ctx.new_page()
                    page.goto(base + "/", wait_until="domcontentloaded")
                    page.wait_for_selector("#ranking-list .ranking-item")

                    slot_info = page.evaluate("""() => {
                        const listPrNodes = document.querySelectorAll('#ranking-list .pr-card-item');
                        const prNodes = document.querySelectorAll('#pr-alternatives-section .context-lead-row.pr-card-item');
                        const slot = prNodes[0];
                        const mainLink = slot ? slot.querySelector('.pr-context-main') : null;
                        const subLink = slot ? slot.querySelector('.pr-editorial-sublink') : null;
                        const pill = slot ? slot.querySelector('.pr-disclosure-pill') : null;
                        return {
                            listPrCount: listPrNodes.length,
                            prCount: prNodes.length,
                            hasRankingItemClass: slot ? slot.classList.contains('ranking-item') : true,
                            hasFakeBar: slot ? !!slot.querySelector('.pr-occupancy-bar') : true,
                            pillText: pill ? pill.textContent.trim() : '',
                            relAttr: mainLink ? (mainLink.getAttribute('rel') || '') : '',
                            subHref: subLink ? (subLink.getAttribute('href') || '') : '',
                        };
                    }""")
                    self.assertEqual(slot_info["listPrCount"], 0, "PR cards must be strictly removed from #ranking-list")
                    self.assertEqual(slot_info["prCount"], 2, "Both contextual PR slots must be consolidated in #pr-alternatives-section")
                    self.assertFalse(slot_info["hasRankingItemClass"], "Must not collide with .ranking-item store selectors")
                    self.assertFalse(slot_info["hasFakeBar"], "Must not render legacy fake gender ratio bar")
                    self.assertEqual(slot_info["pillText"], "PR")
                    self.assertIn("sponsored", slot_info["relAttr"])
                    self.assertTrue(slot_info["subHref"].startswith(("/guide/", "/concierge", "/for-women")))

                    # Verify contextual modes via window.resolveInfeedContext + SNS night landing + live DOM switching
                    modes = page.evaluate("""async () => {
                        const cfg = AFFILIATE_MASTER.infeedSlots[0];
                        const origTs = window.lastData && window.lastData.timestamp;
                        const origSns = window.APP_CONFIG && window.APP_CONFIG.hasSnsInflow;
                        if (window.lastData) window.lastData.timestamp = '2026-11-04 20:30:00';
                        if (window.APP_CONFIG) window.APP_CONFIG.hasSnsInflow = false;
                        const evening = window.resolveInfeedContext(cfg, [
                            { women: 30, men: 12 }, { women: 26, men: 10 }, { women: 24, men: 10 }, { women: 20, men: 9 }
                        ]);
                        const crowded = window.resolveInfeedContext(cfg, [
                            { women: 15, men: 28 }, { women: 14, men: 25 }, { women: 20, men: 12 }, { women: 18, men: 10 }
                        ]);
                        if (window.APP_CONFIG) window.APP_CONFIG.hasSnsInflow = true;
                        const snsNight = window.resolveInfeedContext(cfg, [
                            { women: 30, men: 12 }, { women: 26, men: 10 }, { women: 24, men: 10 }, { women: 20, men: 9 }
                        ]);
                        if (window.APP_CONFIG) window.APP_CONFIG.hasSnsInflow = origSns;
                        if (window.lastData) window.lastData.timestamp = '2026-11-04 14:30:00';
                        const daytime = window.resolveInfeedContext(cfg, [
                            { women: 4, men: 2 }, { women: 3, men: 1 }, { women: 2, men: 1 }, { women: 0, men: 0 }
                        ]);
                        if (window.lastData && origTs) window.lastData.timestamp = origTs;
                        setAudienceMode('women');
                        await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
                        const womenDomMode = document.querySelector('#pr-alternatives-section .context-lead-row.pr-card-item')?.getAttribute('data-context-mode');
                        const womenDomHref = document.querySelector('#pr-alternatives-section .context-lead-row.pr-card-item')?.getAttribute('data-context-href');
                        setAudienceMode('men');
                        await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
                        return {
                            eveningMode: evening.mode,
                            eveningHref: evening.item.url,
                            snsNightMode: snsNight.mode,
                            snsNightHref: snsNight.item.url,
                            crowdedMode: crowded.mode,
                            crowdedHref: crowded.item.url,
                            daytimeMode: daytime.mode,
                            daytimeHref: daytime.item.url,
                            womenDomMode,
                            womenDomHref,
                        };
                    }""")
                    self.assertEqual(modes["eveningMode"], "evening_1on1")
                    self.assertEqual(modes["eveningHref"], "/link/dating_bachelor")
                    self.assertEqual(modes["snsNightMode"], "sns_night_venue")
                    self.assertEqual(modes["snsNightHref"], "/link/second_venue_reservation")
                    self.assertEqual(modes["crowdedMode"], "crowded_wait")
                    self.assertEqual(modes["crowdedHref"], "/link/dating_instant")
                    self.assertEqual(modes["daytimeMode"], "daytime_prep")
                    self.assertEqual(modes["daytimeHref"], "/link/mens_hair_removal")
                    self.assertIn(modes["womenDomMode"], ("women_0th_cafe", "women_late_care"))
                    self.assertIn(modes["womenDomHref"], ("/link/women_second_venue", "/link/women_cosme_salon"))

                    # Contrast check on contextual card (dark & light) + staff-mode hide check
                    for is_light in (False, True):
                        page.evaluate(f"document.body.classList.toggle('theme-light', {str(is_light).lower()})")
                        colors = page.evaluate("""() => {
                            const slot = document.querySelector('#pr-alternatives-section .context-lead-row.pr-card-item');
                            const slotBg = getComputedStyle(slot).backgroundColor;
                            const cta = slot.querySelector('.pr-context-cta');
                            const ctaBg = getComputedStyle(cta).backgroundColor;
                            return {
                                slotBg,
                                titleFg: getComputedStyle(slot.querySelector('.pr-context-title')).color,
                                kickerFg: getComputedStyle(slot.querySelector('.pr-context-kicker')).color,
                                subFg: getComputedStyle(slot.querySelector('.pr-context-sub')).color,
                                subLinkFg: getComputedStyle(slot.querySelector('.pr-editorial-sublink')).color,
                                ctaBg,
                                ctaFg: getComputedStyle(cta).color,
                            };
                        }""")
                        bg_rgb = _parse_hex_or_rgba(colors["slotBg"])
                        for key in ("titleFg", "kickerFg", "subFg", "subLinkFg"):
                            cr = _contrast_ratio(_parse_hex_or_rgba(colors[key]), bg_rgb)
                            self.assertGreaterEqual(cr, 5.5, f"Contextual card {key} contrast {cr:.2f} < 5.5 (light={is_light})")
                        cta_cr = _contrast_ratio(_parse_hex_or_rgba(colors["ctaFg"]), _parse_hex_or_rgba(colors["ctaBg"]))
                        self.assertGreaterEqual(cta_cr, 5.5, f"Contextual CTA contrast {cta_cr:.2f} < 5.5 (light={is_light})")

                    staff_disp = page.evaluate("""() => {
                        document.body.classList.add('staff-mode');
                        const secDisp = getComputedStyle(document.getElementById('pr-alternatives-section')).display;
                        const cardDisp = getComputedStyle(document.querySelector('#pr-alternatives-section .context-lead-row.pr-card-item')).display;
                        document.body.classList.remove('staff-mode');
                        return {secDisp, cardDisp};
                    }""")
                    self.assertEqual(staff_disp["secDisp"], "none", "#pr-alternatives-section must hide in staff-mode")
                    self.assertEqual(staff_disp["cardDisp"], "none", "Contextual promo row must hide in staff-mode")

                    # Verify second hybrid slot (rank10_context) inside #pr-alternatives-section + all 6 time/audience modes
                    twelve_stores = five_stores + [
                        {"name": "OLG 町田", "source": "oriental", "region": "Kanto", "women": 17, "men": 8, "total": 25, "women_diff": 0, "men_diff": 0},
                        {"name": "OLG 横浜", "source": "oriental", "region": "Kanto", "women": 16, "men": 8, "total": 24, "women_diff": 0, "men_diff": 0},
                        {"name": "JIS 新宿", "source": "jis", "region": "Kanto", "women": 15, "men": 7, "total": 22, "women_diff": 0, "men_diff": 0},
                        {"name": "OLG 上野", "source": "oriental", "region": "Kanto", "women": 14, "men": 7, "total": 21, "women_diff": 0, "men_diff": 0},
                        {"name": "JIS 大宮", "source": "jis", "region": "Kanto", "women": 13, "men": 6, "total": 19, "women_diff": 0, "men_diff": 0},
                        {"name": "OLG 名古屋栄", "source": "oriental", "region": "Chubu", "women": 12, "men": 6, "total": 18, "women_diff": 0, "men_diff": 0},
                        {"name": "OLG 福岡", "source": "oriental", "region": "Kyushu", "women": 11, "men": 5, "total": 16, "women_diff": 0, "men_diff": 0},
                    ]
                    with app_module.data_lock:
                        app_module.latest_data.clear()
                        app_module.latest_data.update({
                            "last_updated": _fresh_now_str2,
                            "is_seed": False,
                            "full_data": copy.deepcopy(twelve_stores),
                        })
                    app_module.clear_fast_http_caches()

                    page.goto(base + "/", wait_until="domcontentloaded")
                    page.wait_for_selector('#pr-alternatives-section [data-context-slot="rank10_context"]')
                    second_slot_info = page.evaluate("""async () => {
                        const listPrCount = document.querySelectorAll('#ranking-list .pr-card-item').length;
                        const prNodes = Array.from(document.querySelectorAll('#pr-alternatives-section .context-lead-row.pr-card-item'));
                        const slot1 = prNodes[0];
                        const slot2 = prNodes[1];
                        const cfg2 = AFFILIATE_MASTER.infeedSlots[1];
                        const sample = [{ women: 20, men: 10 }, { women: 18, men: 9 }];
                        const origTs = window.lastData && window.lastData.timestamp;

                        if (window.lastData) window.lastData.timestamp = '2026-11-04 21:15:00';
                        const mNight = window.resolveInfeedContext(cfg2, sample);
                        if (window.lastData) window.lastData.timestamp = '2026-11-04 19:20:00';
                        const mToast = window.resolveInfeedContext(cfg2, sample);
                        if (window.lastData) window.lastData.timestamp = '2026-11-04 18:10:00';
                        const mSkin = window.resolveInfeedContext(cfg2, sample);
                        if (window.lastData) window.lastData.timestamp = '2026-11-04 14:00:00';
                        const mDay = window.resolveInfeedContext(cfg2, sample);

                        setAudienceMode('women');
                        await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
                        if (window.lastData) window.lastData.timestamp = '2026-11-04 20:30:00';
                        const wVenue = window.resolveInfeedContext(cfg2, sample);
                        if (window.lastData) window.lastData.timestamp = '2026-11-04 23:30:00';
                        const wLate = window.resolveInfeedContext(cfg2, sample);

                        setAudienceMode('men');
                        if (window.lastData && origTs) window.lastData.timestamp = origTs;
                        await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));

                        return {
                            listPrCount,
                            prCount: prNodes.length,
                            slot1Key: slot1 ? slot1.getAttribute('data-context-slot') : '',
                            slot2Key: slot2 ? slot2.getAttribute('data-context-slot') : '',
                            mNight: [mNight.mode, mNight.item.url],
                            mToast: [mToast.mode, mToast.item.url],
                            mSkin: [mSkin.mode, mSkin.item.url],
                            mDay: [mDay.mode, mDay.item.url],
                            wVenue: [wVenue.mode, wVenue.item.url],
                            wLate: [wLate.mode, wLate.item.url],
                        };
                    }""")
                    self.assertEqual(second_slot_info["listPrCount"], 0)
                    self.assertEqual(second_slot_info["prCount"], 2)
                    self.assertEqual(second_slot_info["slot1Key"], "rank4_context")
                    self.assertEqual(second_slot_info["slot2Key"], "rank10_context")
                    self.assertEqual(second_slot_info["mNight"], ["night_second_venue", "/link/second_venue_reservation"])
                    self.assertEqual(second_slot_info["mToast"], ["evening_toast_care", "/link/night_care_supplement"])
                    self.assertEqual(second_slot_info["mSkin"], ["evening_skincare", "/link/mens_skincare_clinic"])
                    self.assertEqual(second_slot_info["mDay"], ["daytime_styleup", "/link/spu_styleup"])
                    self.assertEqual(second_slot_info["wVenue"], ["women_venue_reserve", "/link/women_second_venue"])
                    self.assertEqual(second_slot_info["wLate"], ["women_late_care", "/link/women_cosme_salon"])

                    for is_light in (False, True):
                        page.evaluate(f"document.body.classList.toggle('theme-light', {str(is_light).lower()})")
                        colors2 = page.evaluate("""() => {
                            const slot = document.querySelector('#pr-alternatives-section [data-context-slot="rank10_context"]');
                            const slotBg = getComputedStyle(slot).backgroundColor;
                            const cta = slot.querySelector('.pr-context-cta');
                            return {
                                slotBg,
                                titleFg: getComputedStyle(slot.querySelector('.pr-context-title')).color,
                                kickerFg: getComputedStyle(slot.querySelector('.pr-context-kicker')).color,
                                subFg: getComputedStyle(slot.querySelector('.pr-context-sub')).color,
                                subLinkFg: getComputedStyle(slot.querySelector('.pr-editorial-sublink')).color,
                                ctaBg: getComputedStyle(cta).backgroundColor,
                                ctaFg: getComputedStyle(cta).color,
                            };
                        }""")
                        bg2 = _parse_hex_or_rgba(colors2["slotBg"])
                        for key in ("titleFg", "kickerFg", "subFg", "subLinkFg"):
                            cr2 = _contrast_ratio(_parse_hex_or_rgba(colors2[key]), bg2)
                            self.assertGreaterEqual(cr2, 5.5, f"rank10_context {key} contrast {cr2:.2f} < 5.5 (light={is_light})")
                        cta_cr2 = _contrast_ratio(_parse_hex_or_rgba(colors2["ctaFg"]), _parse_hex_or_rgba(colors2["ctaBg"]))
                        self.assertGreaterEqual(cta_cr2, 5.5, f"rank10_context CTA contrast {cta_cr2:.2f} < 5.5 (light={is_light})")

                    # Verify both new killer articles in dark & light mode
                    for art_route in ("/guide/lounge-vs-screened-date", "/guide/dress-code-cleanliness"):
                        page.goto(base + art_route, wait_until="domcontentloaded")
                        for is_light in (False, True):
                            page.evaluate(f"document.body.classList.toggle('theme-light', {str(is_light).lower()})")
                            art_colors = page.evaluate("""() => {
                                const bodyBg = getComputedStyle(document.body).backgroundColor;
                                const h1Fg = getComputedStyle(document.querySelector('.article-title')).color;
                                const pFg = getComputedStyle(document.querySelector('.article-body p')).color;
                                const faqCard = document.querySelector('.faq-card');
                                const faqBg = faqCard ? getComputedStyle(faqCard).backgroundColor : bodyBg;
                                const faqQFg = getComputedStyle(document.querySelector('.faq-q')).color;
                                const faqAFg = getComputedStyle(document.querySelector('.faq-a')).color;
                                return {
                                    overflowX: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                                    bodyBg, h1Fg, pFg, faqBg, faqQFg, faqAFg
                                };
                            }""")
                            self.assertLessEqual(art_colors["overflowX"], 0, f"Overflow on {art_route}")
                            b_rgb = _parse_hex_or_rgba(art_colors["bodyBg"])
                            self.assertGreaterEqual(_contrast_ratio(_parse_hex_or_rgba(art_colors["h1Fg"]), b_rgb), 7.0)
                            self.assertGreaterEqual(_contrast_ratio(_parse_hex_or_rgba(art_colors["pFg"]), b_rgb), 5.5)
                            f_rgb = _parse_hex_or_rgba(art_colors["faqBg"])
                            if len(f_rgb) == 4 and f_rgb[3] < 0.99:
                                alpha = f_rgb[3]
                                f_rgb = tuple(int(round(f_rgb[i] * alpha + b_rgb[i] * (1 - alpha))) for i in range(3)) + (1.0,)
                            self.assertGreaterEqual(_contrast_ratio(_parse_hex_or_rgba(art_colors["faqQFg"]), f_rgb), 7.0)
                            self.assertGreaterEqual(_contrast_ratio(_parse_hex_or_rgba(art_colors["faqAFg"]), f_rgb), 5.5)

                    ctx.close()
                finally:
                    browser.close()

    def test_design_bugfixes_grid_span_nth_child_women_light_and_cta_tap(self):
        """デザイン監査5項目（PRカード全幅・ゼブラ縞nth-child(of)・for_womenライト配色・640px折返し・タップ高40px）の回帰テスト"""
        calm_path = os.path.join(PROJECT_ROOT, "static", "calm.css")
        with open(calm_path, "r", encoding="utf-8") as fp:
            calm_txt = fp.read()

        # 1) Zebra stripe ignores <aside> PR cards via :nth-child(even of .ranking-item) with @supports fallback for legacy WebViews
        self.assertIn(":nth-child(even of .ranking-item)", calm_txt)
        self.assertIn("@supports not selector(:nth-child(1 of .ranking-item))", calm_txt)
        outside_supports = re.sub(
            r"@supports\s+not\s+selector\(:nth-child\(1\s+of\s+\.ranking-item\)\)\s*\{(?:[^{}]|\{[^{}]*\})*\}",
            "",
            calm_txt,
            flags=re.S,
        )
        self.assertNotIn("#ranking-list > .ranking-item:nth-child(even) {", outside_supports)

        # 2) Context PR card spans full 2-column grid even in PC list/compact mode
        self.assertIn("body:not(.staff-mode) #ranking-list > .context-lead-row {\n    grid-column: 1 / -1 !important;", calm_txt)

        # 3) /for-women light mode uses Plan 2 neutral canvas (#f6f6f7) + deep rose accent (#9f1239) with WCAG AAA contrast
        self.assertIn("body.theme-light.audience-women:not(.staff-mode)", calm_txt)
        self.assertIn("--bg-page: #f6f6f7;", calm_txt)
        self.assertGreaterEqual(_contrast_ratio(_parse_hex_or_rgba("#18181b"), _parse_hex_or_rgba("#f6f6f7")), 15.0)
        self.assertGreaterEqual(_contrast_ratio(_parse_hex_or_rgba("#52525b"), _parse_hex_or_rgba("#f6f6f7")), 6.5)
        self.assertGreaterEqual(_contrast_ratio(_parse_hex_or_rgba("#9f1239"), _parse_hex_or_rgba("#f2f2f5")), 7.0)

        # 4 & 5) 640px responsive stacking and >=40px sublink tap target
        self.assertIn("@media (max-width: 640px)", calm_txt)
        self.assertIn(".context-lead-row .pr-editorial-sublink {\n        min-height: 40px;", calm_txt)

        sd_path = os.path.join(PROJECT_ROOT, "templates", "store_detail.html")
        sd_css_path = os.path.join(PROJECT_ROOT, "static", "store_detail.css")
        with open(sd_path, "r", encoding="utf-8") as fp:
            sd_txt = fp.read()
        with open(sd_css_path, "r", encoding="utf-8") as fp:
            sd_css_txt = fp.read()
        combined_sd = sd_txt + "\n" + sd_css_txt
        self.assertIn("@media (max-width: 640px)", combined_sd)
        self.assertIn("#store-smart-cta-card .pr-context-foot { flex-direction: column;", combined_sd)

    def test_plan_a_badge_emoji_free_svg_and_flat_dot(self):
        """Plan A: 店舗カードの絵文字（↗️・🟢・🟡・🔴・🔮・⚡等）を完全撤廃し、単色11px SVGと6pxステータスドットに統一"""
        import moat_intelligence
        import ladies_guide

        forbidden_emojis = ("🟢", "🟡", "🔴", "👑", "🥂", "🔮", "⚡", "🚃", "🛡️", "🌅", "💄", "⏳", "⚠️", "✨", "☕")

        # 1) moat_intelligence wait & 60m forecast badges must never emit OS emojis or redundant '推定:' prefix
        for store_case in (
            ("オリエンタルラウンジ 大分", 22, 16, 4),
            ("オリエンタルラウンジ 新宿", 14, 38, 0),
            ("ASOBIBAR 梅田", 18, 20, 2),
            ("JIS 新宿", 24, 24, 3),
        ):
            name, w, m, w_diff = store_case
            wait_info = moat_intelligence.estimate_store_wait_and_pos(name, w, m)
            fc_info = moat_intelligence.predict_store_60m_dynamics(name, w, m, women_diff=w_diff, men_diff=1)
            for txt in (
                wait_info.get("wait_badge_men", ""),
                wait_info.get("wait_badge_women", ""),
                fc_info.get("badge_men", ""),
                fc_info.get("badge_women", ""),
            ):
                for em in forbidden_emojis:
                    self.assertNotIn(em, txt, f"OS emoji {em!r} leaked in badge: {txt!r}")
                self.assertNotIn("推定:", txt, f"Redundant '推定:' leaked in badge: {txt!r}")

        # 2) ladies_guide UI store evaluation badges must be emoji-free
        for w, m in ((0, 0), (5, 16), (12, 12), (2, 2), (24, 10)):
            ev = ladies_guide.evaluate_ladies_store_status(w, m, has_event=True)
            for em in forbidden_emojis:
                self.assertNotIn(em, ev["badge"], f"OS emoji {em!r} leaked in ladies badge: {ev['badge']!r}")

        # 3) CSS & JS & SSR HTML render monochrome SVG (.ui-svg-ne / .moat-svg) and 6px .moat-dot without raw '↗' in cards
        with open(os.path.join(PROJECT_ROOT, "static", "calm.css"), "r", encoding="utf-8") as fp:
            calm_txt = fp.read()
        self.assertIn("font-variant-emoji: text;", calm_txt)
        self.assertIn(".ui-svg-ne", calm_txt)
        self.assertIn(".moat-dot", calm_txt)
        self.assertIn(".moat-svg", calm_txt)

        with open(os.path.join(PROJECT_ROOT, "static", "app.js"), "r", encoding="utf-8") as fp:
            js_txt = fp.read()
        self.assertIn("UI_SVG_ARROW_NE", js_txt)
        self.assertIn("UI_SVG_TREND_UP", js_txt)
        self.assertIn("stripBadgeEmojiPrefix", js_txt)
        self.assertNotIn("↗ +", js_txt)

        mock_stores = [
            {
                "name": "オリエンタルラウンジ 大分",
                "source": "oriental",
                "women": 24,
                "men": 16,
                "total": 40,
                "women_diff": 2,
                "men_diff": 0,
                "region": "Kyushu",
                "is_open_now": True,
                "timestamp": "2026-11-08 21:00:00",
            }
        ]
        with app_module.data_lock:
            app_module.latest_data["status"] = "success"
            app_module.latest_data["full_data"] = mock_stores
            app_module.latest_data["top5"] = mock_stores
            app_module.latest_data["_is_cold_start_seed"] = False
        app_module.clear_fast_http_caches()
        home_html = self.client.get("/").data.decode("utf-8")
        self.assertIn('class="ui-svg-ne"', home_html)
        forw_html = self.client.get("/for-women").data.decode("utf-8")
        self.assertIn('class="moat-dot"', forw_html)
        self.assertNotIn("↗ +", home_html)
        for em in ("🟢", "🔮"):
            self.assertNotIn(em, home_html)

    def test_pwa_install_banner_hidden_in_standalone_and_dismissable(self):
        """PWA（ホーム画面追加アプリ）起動時および閉じた状態で #pwa-install-banner が確実に display:none となること"""
        home_html = self.client.get("/").data.decode("utf-8")
        self.assertIn(
            '<aside id="pwa-install-banner" class="pwa-install-banner hidden" hidden',
            home_html,
        )
        self.assertIn("is-pwa-standalone", home_html)
        self.assertIn("aiseki_pwa_session", home_html)

        with open(os.path.join(PROJECT_ROOT, "static", "style.css"), "r", encoding="utf-8") as fp:
            style_txt = fp.read()
        self.assertIn(".pwa-install-banner.hidden", style_txt)
        self.assertIn(".pwa-install-banner[hidden]", style_txt)
        self.assertIn("(display-mode: standalone)", style_txt)
        self.assertNotIn("animation: fadeInBanner", style_txt)

        with open(os.path.join(PROJECT_ROOT, "static", "calm.css"), "r", encoding="utf-8") as fp:
            calm_txt = fp.read()
        self.assertIn("html.is-pwa-standalone #pwa-install-banner", calm_txt)
        self.assertIn("(display-mode: standalone)", calm_txt)

        with open(os.path.join(PROJECT_ROOT, "static", "app.js"), "r", encoding="utf-8") as fp:
            js_txt = fp.read()
        self.assertIn("appinstalled", js_txt)
        self.assertIn("pwa_installed", js_txt)
        self.assertNotIn("setTimeout(checkPwaBannerVisibility, 2000)", js_txt)

    def test_site_evaluation_trust_ux_and_stale_guards(self):
        """外部サイト評価システムの改善要件（出典・鮮度・5分/10分停止検知・定型文撤廃・<10名参考値・営業前折りたたみ・昼間ピーク順・PR完全分離・2回目PWA固定表示・LINE専用OGP）を包括検証"""
        import datetime as _dt
        import time as _time
        from urllib.parse import urlsplit
        import ssr_payload

        jst = _dt.timezone(_dt.timedelta(hours=9))
        # Pin evaluation clock to a deterministic 60s-cadence night timestamp (21:30 JST)
        # so the 17:00-17:14 JST daytime 600s grace-period rule never flakes this test.
        fixed_now_jst = _dt.datetime(2026, 11, 19, 21, 30, 0, tzinfo=jst)
        fixed_now_str = fixed_now_jst.strftime("%Y-%m-%d %H:%M:%S")
        fixed_now_ep = fixed_now_jst.timestamp()

        class _FixedDateTime(_dt.datetime):
            @classmethod
            def now(cls, tz=None):
                if tz is None:
                    return fixed_now_jst.replace(tzinfo=None)
                return fixed_now_jst.astimezone(tz)

        class _FakeDatetimeModule:
            def __getattr__(self, name):
                if name == "datetime":
                    return _FixedDateTime
                return getattr(_dt, name)

        class _FakeTimeModule:
            def __getattr__(self, name):
                if name == "time":
                    return lambda: fixed_now_ep
                return getattr(_time, name)

        def _make_eval_stores(base_ep):
            return [
                {
                    "name": "JIS NISHISHINJUKU",
                    "source": "jis",
                    "region": "Kanto",
                    "women": 19,
                    "men": 18,
                    "total": 37,
                    "women_diff": 2,
                    "men_diff": 0,
                    "is_open_now": True,
                    "fetched_at": base_ep - 125.0,
                    "pos_telemetry": {
                        "telemetry_type": "jis_pos",
                        "men_waiting_groups": 0,
                        "women_waiting_groups": 0,
                    },
                },
                {
                    "name": "OLG 新宿",
                    "source": "oriental",
                    "region": "Kanto",
                    "women": 7,
                    "men": 0,
                    "total": 7,
                    "women_diff": 0,
                    "men_diff": 0,
                    "is_open_now": True,
                    "fetched_at": base_ep - 245.0,
                },
                {
                    "name": "OLG ag渋谷",
                    "source": "ag",
                    "region": "Kanto",
                    "women": 0,
                    "men": 9,
                    "total": 9,
                    "women_diff": 0,
                    "men_diff": 1,
                    "is_open_now": True,
                    "fetched_at": base_ep - 180.0,
                },
                {
                    "name": "OLG 梅田茶屋町",
                    "source": "oriental",
                    "region": "Kinki",
                    "women": 0,
                    "men": 0,
                    "total": 0,
                    "women_diff": 0,
                    "men_diff": 0,
                    "is_open_now": False,
                    "fetched_at": base_ep - 120.0,
                },
            ]

        eval_stores = _make_eval_stores(fixed_now_ep)

        def _mock_hours(sname, total_guests=0, **kw):
            is_open = int(total_guests or 0) > 0
            return {
                "is_open_now": is_open,
                "scheduled_open": is_open,
                "hours_label": "18:00〜翌5:00",
                "today_hours_label": "18:00〜翌5:00",
                "schedule_spec": {"mt": [18, 29], "fs": [18, 29], "sh": [18, 29], "cw": [], "label": "18:00〜翌5:00"},
                "opening_hours_specification": [],
            }

        with patch.object(ssr_payload, "datetime", _FakeDatetimeModule()), \
             patch.object(ssr_payload, "time", _FakeTimeModule()), \
             patch("store_hours.get_business_hours_status", side_effect=_mock_hours):
            with app_module.data_lock:
                app_module.latest_data.clear()
                app_module.latest_data.update({
                    "last_updated": fixed_now_str,
                    "is_seed": False,
                    "status": "ok",
                    "full_data": copy.deepcopy(eval_stores),
                })
            app_module.clear_fast_http_caches()

            # 1. Live mode SSR check: provenance, freshness, spec row, conditional human copy, zero canned copy, zero '女子向け裏ガイド'
            home_html = self.client.get("/").data.decode("utf-8")
            m_init = re.search(r"window\.INITIAL_STATUS_DATA\s*=\s*(\{.*?\});\s*\n", home_html)
            self.assertIsNotNone(m_init)
            init_json_text = json.dumps(json.loads(m_init.group(1)), ensure_ascii=False)
            self.assertNotIn("男女バランスが良く、待ち時間なしで案内中です", home_html)
            self.assertNotIn("女子向け裏ガイド", home_html)
            self.assertIn("初めての女性向け安心ガイド", home_html)
            self.assertIn("JIS公式POS実測・2分前", init_json_text)
            self.assertIn("公式サイト表示値・4分前", init_json_text)
            self.assertIn("男女ほぼ同数", init_json_text)
            self.assertIn("女性7名が待機中", init_json_text)
            self.assertIn("いま女性0名（男性9名）。男性は待ちの可能性大", init_json_text)
            self.assertIn("少人数のため参考値", home_html)
            self.assertIn("客層データ収集中", init_json_text)
            self.assertIn('id="fv-trust-bar"', home_html)
            self.assertIn('id="area-quick-chips"', home_html)
            self.assertIn('id="preopen-stores-details"', home_html)
            self.assertIn('id="ranking-neutrality-note"', home_html)
            self.assertIn('id="pr-alternatives-section"', home_html)
            self.assertIn('class="ranking-item is-inspector-selected bento-hero-card rank-1"', home_html)

            # 2. Delayed (>= 5 min) & Halted (>= 10 min) stale-data guards
            delayed_str = (fixed_now_jst - _dt.timedelta(minutes=6)).strftime("%Y-%m-%d %H:%M:%S")
            with app_module.data_lock:
                app_module.latest_data["last_updated"] = delayed_str
            app_module.clear_fast_http_caches()
            delayed_html = self.client.get("/").data.decode("utf-8")
            self.assertIn("時点のデータ（更新停止中）", delayed_html)
            self.assertNotIn("全国63店の男女人数を1分更新</h1>", delayed_html)

            halted_str = (fixed_now_jst - _dt.timedelta(minutes=12)).strftime("%Y-%m-%d %H:%M:%S")
            with app_module.data_lock:
                app_module.latest_data["last_updated"] = halted_str
            app_module.clear_fast_http_caches()
            halted_html = self.client.get("/").data.decode("utf-8")
            self.assertIn("現在データ更新が止まっています（最後の取得", halted_html)
            self.assertNotIn('id="stale-halt-banner" class="stale-halt-banner hidden"', halted_html)
            self.assertNotIn(" bento-hero-card", halted_html)

        # 3. All-closed daytime forecast mode
        closed_stores = [
            {"name": "OLG 新宿", "source": "oriental", "region": "Kanto", "women": 0, "men": 0, "total": 0, "is_open_now": False},
            {"name": "OLG 渋谷本店", "source": "oriental", "region": "Kanto", "women": 0, "men": 0, "total": 0, "is_open_now": False},
        ]
        with patch.object(ssr_payload, "datetime", _FakeDatetimeModule()), \
             patch.object(ssr_payload, "time", _FakeTimeModule()), \
             patch("store_hours.get_business_hours_status", side_effect=_mock_hours):
            with app_module.data_lock:
                app_module.latest_data["last_updated"] = fixed_now_str
                app_module.latest_data["full_data"] = copy.deepcopy(closed_stores)
            app_module.clear_fast_http_caches()
            daytime_html = self.client.get("/").data.decode("utf-8")
            self.assertNotIn('id="daytime-forecast-banner" class="daytime-forecast-banner hidden"', daytime_html)
            self.assertIn("ピーク人数順", daytime_html)

        # 4. /stats#data-provenance & /ogp/top3.png clean share card
        real_now_str = _dt.datetime.now(jst).strftime("%Y-%m-%d %H:%M:%S")
        real_now_ep = _time.time()
        with app_module.data_lock:
            app_module.latest_data["last_updated"] = real_now_str
            app_module.latest_data["full_data"] = _make_eval_stores(real_now_ep)
        app_module.clear_fast_http_caches()

        stats_resp = self.client.get("/stats")
        self.assertEqual(stats_resp.status_code, 200)
        stats_html = stats_resp.data.decode("utf-8")
        self.assertIn('id="data-provenance"', stats_html)
        self.assertIn("JIS（ジス）", stats_html)
        self.assertIn("相席ナビ編集部", stats_html)

        ogp_resp = self.client.get("/ogp/top3.png")
        self.assertEqual(ogp_resp.status_code, 200)
        self.assertEqual(ogp_resp.mimetype, "image/png")
        self.assertTrue(ogp_resp.data.startswith(b"\x89PNG\r\n\x1a\n"))

        share_top_html = self.client.get("/?share=top3&area=City:shinjuku").data.decode("utf-8")
        self.assertIn("/ogp/top3.png", share_top_html)

        # 5. Playwright mobile check: PWA banner hidden on 1st visit, fixed bottom on 2nd visit with zero layout shift
        try:
            from playwright.sync_api import sync_playwright
            from urllib.parse import urlsplit
        except ImportError:
            return

        base = "http://aiseki.local"

        def attach_mob_router(context):
            def handle_route(route):
                u = urlsplit(route.request.url)
                if u.netloc != "aiseki.local":
                    route.abort()
                    return
                path_qs = u.path + (f"?{u.query}" if u.query else "")
                resp = self.client.open(path_qs, method=route.request.method, headers={"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"})
                headers = {k.lower(): v for k, v in resp.headers.items() if k.lower() not in ("transfer-encoding", "content-encoding", "content-length")}
                route.fulfill(status=resp.status_code, headers=headers, body=resp.get_data())
            context.route("**/*", handle_route)

        attach_mob_router_fn = attach_mob_router
        with patch.object(app_module, "trigger_background_fetch_if_needed", lambda *a, **kw: None), \
             patch("store_hours.get_business_hours_status", side_effect=_mock_hours):
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                try:
                    ctx_m = browser.new_context(
                        viewport={"width": 390, "height": 844},
                        user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
                        has_touch=True,
                        is_mobile=True,
                        service_workers="block",
                    )
                    attach_mob_router_fn(ctx_m)
                    mpage = ctx_m.new_page()
                    mpage.goto(base + "/", wait_until="domcontentloaded")
                    first_visit = mpage.evaluate("""() => {
                        const b = document.getElementById('pwa-install-banner');
                        const pre = document.getElementById('preopen-stores-details');
                        return {
                            bannerDisplay: getComputedStyle(b).display,
                            visitCount: localStorage.getItem('aiseki_visit_count'),
                            preopenHidden: pre.classList.contains('hidden'),
                            preopenOpen: pre.open,
                            mainCardsCount: document.querySelectorAll('#ranking-list .ranking-item').length,
                            preopenCardsCount: document.querySelectorAll('#preopen-ranking-list .ranking-item').length,
                        };
                    }""")
                    self.assertEqual(first_visit["bannerDisplay"], "none", "PWA banner must NOT appear on 1st mobile visit")
                    self.assertEqual(first_visit["visitCount"], "1")
                    self.assertFalse(first_visit["preopenHidden"], "Pre-open disclosure must be visible when pre-open stores exist")
                    self.assertFalse(first_visit["preopenOpen"], "Pre-open disclosure must start collapsed")
                    self.assertEqual(first_visit["mainCardsCount"], 3, "Only the 3 open stores render in main #ranking-list")
                    self.assertEqual(first_visit["preopenCardsCount"], 1, "Closed 0:0 store moves into #preopen-ranking-list")

                    # Simulate 2nd session visit (clear sessionStorage flag while preserving localStorage visit_count=1)
                    mpage.evaluate("sessionStorage.removeItem('aiseki_visit_counted')")
                    mpage.reload(wait_until="domcontentloaded")
                    second_visit = mpage.evaluate("""() => {
                        const b = document.getElementById('pwa-install-banner');
                        const headerTopBefore = document.querySelector('header').getBoundingClientRect().top;
                        const cs = getComputedStyle(b);
                        const pos = cs.position;
                        const disp = cs.display;
                        dismissPwaBanner();
                        const headerTopAfter = document.querySelector('header').getBoundingClientRect().top;
                        return {
                            disp,
                            pos,
                            visitCount: localStorage.getItem('aiseki_visit_count'),
                            headerShift: Math.abs(headerTopAfter - headerTopBefore),
                        };
                    }""")
                    self.assertNotEqual(second_visit["disp"], "none", "PWA banner must appear on 2nd mobile visit")
                    self.assertEqual(second_visit["pos"], "fixed", "PWA banner must be position:fixed so closing causes zero layout shift")
                    self.assertEqual(second_visit["visitCount"], "2")
                    self.assertEqual(second_visit["headerShift"], 0, "Dismissing PWA banner must cause zero layout shift")
                    ctx_m.close()
                finally:
                    browser.close()

    def test_playwright_r1_popover_r2_hero_sub_and_r3_sitewide_layout_and_contrast(self):
        """R1(#metrics-legend-popover開閉), R2(#main-hero-sub中央・モバイル全文), R3(モバイル幅/カード/信頼バー/統計横溢れ/コラムWCAG)をPlaywright実ブラウザで検証"""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("playwright is not installed in this Python environment")

        import datetime as _dt

        now_jst = _dt.datetime.now(_dt.timezone(_dt.timedelta(hours=9)))
        now_str = now_jst.strftime("%Y-%m-%d %H:%M:%S")
        sample_stores = [
            {
                "name": "OLG 新宿",
                "source": "oriental",
                "region": "Kanto",
                "women": 28,
                "men": 18,
                "total": 46,
                "ratio": 1.56,
                "timestamp": now_str,
                "is_open_now": True,
                "wait_estimate": {"is_measured": False, "is_standing_free": False, "est_wait_men_min": 0, "wait_tone": "good", "wait_badge_men": "推定:待ち0分圏"},
                "forecast_60m": {"pred_60m_women": 34, "pred_60m_men": 20, "pred_60m_total": 54, "pred_60m_wpct": 63, "pred_delta_pt": 2.4, "badge_tone": "good", "badge_men": "60分後 予測63%"},
            },
            {
                "name": "OLG 宇都宮",
                "source": "oriental",
                "region": "Kanto",
                "women": 25,
                "men": 20,
                "total": 45,
                "ratio": 1.25,
                "timestamp": now_str,
                "is_open_now": True,
                "wait_estimate": {"is_measured": False, "is_standing_free": False, "est_wait_men_min": 0, "wait_tone": "good", "wait_badge_men": "推定:待ち約0分（即相席圏）"},
                "forecast_60m": {"pred_60m_women": 27, "pred_60m_men": 21, "pred_60m_total": 48, "pred_60m_wpct": 56, "pred_delta_pt": 1.2, "badge_tone": "good", "badge_men": "60分後も好調維持(予測56%)"},
            },
            {
                "name": "OLG ag渋谷",
                "source": "oriental",
                "region": "Kanto",
                "women": 19,
                "men": 15,
                "total": 34,
                "ratio": 1.27,
                "timestamp": now_str,
                "is_open_now": True,
            },
        ]

        with app_module.data_lock:
            app_module.latest_data["full_data"] = copy.deepcopy(sample_stores)
            app_module.latest_data["top5"] = copy.deepcopy(sample_stores)
            app_module.latest_data["last_updated"] = now_str
            app_module.latest_data["status"] = "ok"
        app_module.clear_fast_http_caches()

        def attach_router(ctx):
            def handle(route):
                u = urlparse(route.request.url)
                if u.netloc != "aiseki.local":
                    route.abort()
                    return
                path_qs = u.path + (("?" + u.query) if u.query else "")
                headers = {k: v for k, v in route.request.headers.items() if k.lower() not in ("host", "content-length", "cookie")}
                resp = self.client.open(path_qs, method=route.request.method.upper(), headers=headers, data=route.request.post_data_buffer, follow_redirects=True)
                resp_headers = {k: v for k, v in resp.headers.items() if k.lower() not in ("content-encoding", "transfer-encoding", "content-length")}
                route.fulfill(status=resp.status_code, headers=resp_headers, body=resp.get_data())
                resp.close()
            ctx.route("**/*", handle)

        js_contrast_audit = """() => {
            function parseColor(s) {
                const m = s.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)(?:,\\s*([\\d.]+))?\\)/);
                if (!m) return null;
                return [parseInt(m[1]), parseInt(m[2]), parseInt(m[3]), m[4] !== undefined ? parseFloat(m[4]) : 1];
            }
            function blend(fg, bg) {
                const a = fg[3];
                return [fg[0]*a + bg[0]*(1-a), fg[1]*a + bg[1]*(1-a), fg[2]*a + bg[2]*(1-a), 1];
            }
            function lum(rgb) {
                return [0,1,2].map(i => {
                    const v = rgb[i]/255;
                    return v <= 0.03928 ? v/12.92 : Math.pow((v+0.055)/1.055, 2.4);
                }).reduce((acc, v, i) => acc + v * [0.2126, 0.7152, 0.0722][i], 0);
            }
            function ratio(c1, c2) {
                const l1 = lum(c1), l2 = lum(c2);
                return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
            }
            function effectiveBg(el) {
                let stack = [];
                let cur = el;
                while (cur && cur.nodeType === 1) {
                    const bg = parseColor(getComputedStyle(cur).backgroundColor);
                    if (bg && bg[3] > 0) stack.unshift(bg);
                    cur = cur.parentElement;
                }
                let c = document.body.classList.contains('theme-light') ? [246, 246, 247, 1] : [17, 17, 19, 1];
                for (const layer of stack) c = blend(layer, c);
                return c;
            }
            const fails = [];
            const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
            let n;
            const checked = new Set();
            while ((n = walker.nextNode())) {
                if (!n.nodeValue.trim()) continue;
                const el = n.parentElement;
                if (!el || checked.has(el)) continue;
                checked.add(el);
                const cs = getComputedStyle(el);
                if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) continue;
                const r = el.getBoundingClientRect();
                if (r.width === 0 || r.height === 0) continue;
                const fg = parseColor(cs.color);
                if (!fg) continue;
                const bg = effectiveBg(el);
                const fgB = fg[3] < 1 ? blend(fg, bg) : fg;
                const cr = ratio(fgB, bg);
                const fs = parseFloat(cs.fontSize);
                const fw = parseInt(cs.fontWeight) || 400;
                const minReq = (fs >= 24 || (fs >= 18.66 && fw >= 700)) ? 3.0 : 4.5;
                if (cr < minReq) {
                    fails.push({tag: el.tagName, cls: String(el.className), text: n.nodeValue.trim().slice(0, 24), cr: +cr.toFixed(2)});
                }
            }
            return {ov: document.documentElement.scrollWidth - document.documentElement.clientWidth, fails};
        }"""

        with patch.object(app_module, "trigger_background_fetch_if_needed", lambda *a, **kw: None):
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                try:
                    # 1. PC 1280x900: R1 popover, R2 hero subtitle centering, R3 trust bar & stats overflow
                    ctx_pc = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
                    attach_router(ctx_pc)
                    page = ctx_pc.new_page()
                    page.goto("http://aiseki.local/", wait_until="domcontentloaded")
                    page.add_style_tag(content="*, *::before, *::after { transition: none !important; animation: none !important; }")
                    page.wait_for_timeout(120)

                    for is_light in (False, True):
                        page.evaluate(f"document.body.classList.toggle('theme-light', {str(is_light).lower()}); document.documentElement.classList.toggle('theme-light', {str(is_light).lower()});")
                        init_pop = page.evaluate("""() => {
                            const pop = document.getElementById('metrics-legend-popover');
                            const r = pop.getBoundingClientRect();
                            return {disp: getComputedStyle(pop).display, open: pop.matches(':popover-open'), h: r.height};
                        }""")
                        self.assertEqual(init_pop["disp"], "none", f"R1 popover must start hidden (light={is_light})")
                        self.assertFalse(init_pop["open"])
                        self.assertEqual(init_pop["h"], 0)

                        page.click("#legend-help-btn")
                        open_pop = page.evaluate("""() => {
                            const pop = document.getElementById('metrics-legend-popover');
                            const item = pop.querySelector('.momentum-legend-item');
                            return {
                                disp: getComputedStyle(pop).display,
                                open: pop.matches(':popover-open'),
                                align: item ? getComputedStyle(item).textAlign : '',
                                itemW: item ? item.getBoundingClientRect().width : 0,
                            };
                        }""")
                        self.assertEqual(open_pop["disp"], "flex")
                        self.assertTrue(open_pop["open"])
                        self.assertEqual(open_pop["align"], "left")
                        self.assertGreater(open_pop["itemW"], 200)

                        # Close via inline button
                        page.click("#metrics-legend-popover .popover-close-inline")
                        self.assertEqual(page.evaluate("getComputedStyle(document.getElementById('metrics-legend-popover')).display"), "none")

                        # Close via Escape
                        page.click("#legend-help-btn")
                        page.keyboard.press("Escape")
                        self.assertEqual(page.evaluate("getComputedStyle(document.getElementById('metrics-legend-popover')).display"), "none")

                        # Close via light dismiss (outside click)
                        page.click("#legend-help-btn")
                        page.mouse.click(10, 10)
                        self.assertEqual(page.evaluate("getComputedStyle(document.getElementById('metrics-legend-popover')).display"), "none")

                    # R2 & R3 compact top bar + trust bar below cards on PC (default & theme-list)
                    for use_list in (False, True):
                        page.evaluate(f"document.body.classList.toggle('theme-list', {str(use_list).lower()})")
                        hero_geom = page.evaluate("""() => {
                            const brand = document.querySelector('.compact-brand-name').getBoundingClientRect();
                            const rlTop = Math.round(document.getElementById('ranking-list').getBoundingClientRect().top);
                            const tb = document.getElementById('fv-trust-bar');
                            return {
                                brandW: Math.round(brand.width),
                                rlTop,
                                tbAlign: getComputedStyle(tb).textAlign,
                                docOV: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                            };
                        }""")
                        self.assertGreaterEqual(hero_geom["brandW"], 50, f"Compact brand lockup missing (list={use_list}): {hero_geom}")
                        self.assertLessEqual(hero_geom["rlTop"], 245, f"PC ranking list should start high in FV (list={use_list}): {hero_geom}")
                        self.assertEqual(hero_geom["tbAlign"], "left")
                        self.assertLessEqual(hero_geom["docOV"], 0)

                    # R3 guide contrast & /stats/weekend-index + /stats PC zero overflow
                    for rt in (
                        "/guide/free-food-reality",
                        "/guide/weekday-strategy",
                        "/guide/brand-comparison",
                        "/guide/price-event-comparison",
                        "/guide/sunday-lounge-strategy",
                        "/stats/weekend-index",
                        "/stats",
                    ):
                        for is_light in (False, True):
                            page.goto("http://aiseki.local" + rt, wait_until="domcontentloaded")
                            page.add_style_tag(content="*, *::before, *::after { transition: none !important; animation: none !important; }")
                            page.evaluate(f"document.body.classList.toggle('theme-light', {str(is_light).lower()}); document.documentElement.classList.toggle('theme-light', {str(is_light).lower()});")
                            page.wait_for_timeout(40)
                            res = page.evaluate(js_contrast_audit)
                            self.assertLessEqual(res["ov"], 0, f"PC horizontal overflow on {rt} light={is_light}: {res['ov']}")
                            self.assertEqual(res["fails"], [], f"WCAG contrast failures on {rt} light={is_light}: {res['fails']}")
                    ctx_pc.close()

                    # 2. Mobile 390x844: R1/R2/R3 checks
                    ctx_mob = browser.new_context(viewport={"width": 390, "height": 844}, service_workers="block")
                    attach_router(ctx_mob)
                    mp = ctx_mob.new_page()
                    mp.goto("http://aiseki.local/", wait_until="domcontentloaded")
                    mp.add_style_tag(content="*, *::before, *::after { transition: none !important; animation: none !important; }")
                    mp.wait_for_timeout(120)

                    # R1 closed initially + open width <= 390
                    self.assertEqual(mp.evaluate("getComputedStyle(document.getElementById('metrics-legend-popover')).display"), "none")
                    mp.click("#legend-help-btn")
                    leg_w = mp.evaluate("document.getElementById('metrics-legend-popover').getBoundingClientRect().width")
                    self.assertLessEqual(leg_w, 390)
                    mp.click("#metrics-legend-popover .popover-close-inline")
                    self.assertEqual(mp.evaluate("getComputedStyle(document.getElementById('metrics-legend-popover')).display"), "none")

                    mp.click("#more-areas-btn")
                    area_w = mp.evaluate("document.getElementById('more-areas-popover').getBoundingClientRect().width")
                    self.assertLessEqual(area_w, 390)
                    mp.keyboard.press("Escape")

                    mob_metrics = mp.evaluate("""() => {
                        const rl = document.getElementById('ranking-list');
                        const tb = document.getElementById('fv-trust-bar');
                        const bnav = document.getElementById('mobile-bottom-tabbar');
                        const cards = document.querySelectorAll('#ranking-list .ranking-item');
                        const c1 = cards[0];
                        const c2 = cards[1];
                        const c1r = c1.getBoundingClientRect();
                        const c2r = c2.getBoundingClientRect();
                        const si = c2.querySelector('.store-info').getBoundingClientRect();
                        const mr = c2.querySelector('.store-meta-row');
                        const visBtns = Array.from(document.querySelectorAll('.sns-compact-pill, .share-pill-btn, .guide-open-btn'))
                            .filter(el => el.offsetParent !== null)
                            .map(el => Math.round(el.getBoundingClientRect().height));
                        return {
                            docOV: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                            rankingTop: Math.round(rl.getBoundingClientRect().top),
                            tbCollapsedH: Math.round(tb.getBoundingClientRect().height),
                            bnavTabs: bnav ? bnav.querySelectorAll('.mbt-item').length : 0,
                            bnavDisp: bnav ? getComputedStyle(bnav).display : 'none',
                            c1H: Math.round(c1r.height),
                            c2H: Math.round(c2r.height),
                            c2InfoW: Math.round(si.width),
                            mrSW: mr ? mr.scrollWidth : 0,
                            mrCW: mr ? mr.clientWidth : 0,
                            minVisBtnH: visBtns.length ? Math.min(...visBtns) : 38,
                        };
                    }""")
                    self.assertLessEqual(mob_metrics["docOV"], 0)
                    self.assertLessEqual(mob_metrics["rankingTop"], 195)
                    self.assertLessEqual(mob_metrics["tbCollapsedH"], 44)
                    self.assertEqual(mob_metrics["bnavTabs"], 4)
                    self.assertEqual(mob_metrics["bnavDisp"], "grid")
                    self.assertGreaterEqual(mob_metrics["c2InfoW"], 180)
                    self.assertLessEqual(mob_metrics["c1H"], 250)
                    self.assertLessEqual(mob_metrics["c2H"], 250)
                    self.assertLessEqual(mob_metrics["mrSW"], mob_metrics["mrCW"] + 1)
                    self.assertGreaterEqual(mob_metrics["minVisBtnH"], 38)

                    # Trust bar expandable on mobile + mobile sort popover + card tap modal quick spec bar
                    mp.click(".fv-trust-toggle-btn")
                    tb_exp_h = mp.evaluate("Math.round(document.getElementById('fv-trust-bar').getBoundingClientRect().height)")
                    self.assertGreater(tb_exp_h, mob_metrics["tbCollapsedH"])
                    mp.click(".fv-trust-toggle-btn")

                    mp.click("#mobile-sort-btn")
                    sort_pop_w = mp.evaluate("document.getElementById('mobile-sort-popover').getBoundingClientRect().width")
                    self.assertLessEqual(sort_pop_w, 390)
                    mp.keyboard.press("Escape")

                    mp.locator("#ranking-list .ranking-item").nth(1).click()
                    mp.wait_for_timeout(80)
                    mqs_vis = mp.evaluate("""() => {
                        const q = document.getElementById('modal-quick-spec-bar');
                        return Boolean(q && !q.classList.contains('hidden') && q.offsetParent !== null && q.textContent.trim().length > 0);
                    }""")
                    self.assertTrue(mqs_vis)
                    mp.click("#analysis-modal .close-btn-pill")

                    for rt in ("/stats", "/stats/weekend-index"):
                        mp.goto("http://aiseki.local" + rt, wait_until="domcontentloaded")
                        mp.wait_for_timeout(40)
                        ov = mp.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                        self.assertLessEqual(ov, 0, f"Mobile 390px horizontal overflow on {rt}: {ov}")
                    ctx_mob.close()
                finally:
                    browser.close()

    def test_daytime_stale_thresholds_and_redundant_area_helper(self):
        import datetime as _dt
        import ssr_payload
        jst = _dt.timezone(_dt.timedelta(hours=9))
        self.assertEqual(ssr_payload.stale_thresholds_sec(60), (300, 600))
        self.assertEqual(ssr_payload.stale_thresholds_sec(600), (1020, 1620))
        self.assertEqual(ssr_payload.stale_thresholds_sec("invalid"), (300, 600))
        self.assertEqual(ssr_payload.stale_thresholds_sec(999999), (1500, 2400))

        # 16:52 daytime snapshot evaluated at 17:01 JST (even if 1 store opened at 17:00) keeps 600s grace cadence
        snap_1652 = _dt.datetime(2026, 11, 18, 16, 52, 0, tzinfo=jst).timestamp()
        now_1701 = _dt.datetime(2026, 11, 18, 17, 1, 0, tzinfo=jst)
        self.assertEqual(
            ssr_payload.infer_effective_fetch_interval_sec(
                snap_epoch=snap_1652, now_jst=now_1701, dom_total=60, open_dom_cnt=1
            ),
            600,
        )
        # Once 17:01 night snapshot lands, cadence switches immediately to 60s
        snap_1701 = _dt.datetime(2026, 11, 18, 17, 1, 0, tzinfo=jst).timestamp()
        self.assertEqual(
            ssr_payload.infer_effective_fetch_interval_sec(
                snap_epoch=snap_1701, now_jst=now_1701, dom_total=60, open_dom_cnt=1
            ),
            60,
        )

        self.assertTrue(ssr_payload.is_area_redundant_with_branch("長崎", "長崎"))
        self.assertTrue(ssr_payload.is_area_redundant_with_branch("東京・新宿", "新宿"))
        self.assertFalse(ssr_payload.is_area_redundant_with_branch("京都・河原町", "東京都庁前"))
        self.assertFalse(ssr_payload.is_area_redundant_with_branch("大阪・キタ", "梅田"))

    def test_full_site_craft_overhaul_primitives_and_zero_overflow(self):
        """Verify Fable 5.2 Primitives A-D, 2-col PC theme-list, 0px embed/about mobile overflow, aria-current, and honest 0-ratio bars."""
        import copy
        # 1. Static SSR checks: aria-current="page", deduplicated PR heading, honest empty ratio bars, ARIA responsive table
        with patch.object(app_module, "trigger_background_fetch_if_needed", lambda *a, **kw: None):
            with app_module.data_lock:
                app_module.latest_data["full_data"] = []
                app_module.latest_data["top5"] = []
                app_module.latest_data["last_updated"] = "2026-11-18 12:00:00"
                app_module.latest_data["status"] = "ok"
            app_module.clear_fast_http_caches()

            home_html = self.client.get("/?staff_test=1").get_data(as_text=True)
            self.assertIn('class="portal-nav-link active" aria-current="page"', home_html)
            self.assertNotIn('<span class="pr-alternatives-title">PR｜', home_html)
            self.assertIn('<span class="pr-alternatives-title">相席以外の選択肢', home_html)
            self.assertNotIn("💡 ベストタイミング", home_html)
            self.assertNotIn("💄 女性限定・LIVE連動", home_html)

            grooming_html = self.client.get("/grooming?staff_test=1").get_data(as_text=True)
            self.assertIn('aria-current="page">服装・事前準備</a>', grooming_html)

            about_html = self.client.get("/about?staff_test=1").get_data(as_text=True)
            self.assertIn('role="rowheader"', about_html)
            self.assertIn('role="cell"', about_html)

            # Closed store (0:0, is_open_now=False) must render .is-empty 0% bar (never fake 50%) and preserve hours
            closed_stores = [
                {
                    "name": "OLG 新宿",
                    "source": "oriental",
                    "region": "Kanto",
                    "women": 0,
                    "men": 0,
                    "total": 0,
                    "ratio": 0.0,
                    "timestamp": "2026-11-18 12:00:00",
                    "is_open_now": False,
                }
            ]
            with app_module.data_lock:
                app_module.latest_data["full_data"] = copy.deepcopy(closed_stores)
                app_module.latest_data["top5"] = copy.deepcopy(closed_stores)
                app_module.latest_data["last_updated"] = "2026-11-18 12:00:00"
                app_module.latest_data["status"] = "ok"
            app_module.clear_fast_http_caches()

            sd_closed = self.client.get("/store/oriental-lounge-shinjuku?staff_test=1").get_data(as_text=True)
            self.assertIn('class="ratio-bar-lg is-empty"', sd_closed)
            self.assertIn('id="hero-ratio-fill" style="width: 0%;"', sd_closed)
            brand_closed = self.client.get("/oriental-lounge?staff_test=1").get_data(as_text=True)
            self.assertIn('class="ratio-bar is-empty"', brand_closed)
            self.assertNotIn('class="ratio-fill-w" style="width: 50%;"', brand_closed)

            # 2. Real Chromium layout & Dark/Light/Audience contrast checks
            try:
                from playwright.sync_api import sync_playwright
            except Exception:
                self.skipTest("playwright not available")

            sample_stores = [
                {
                    "name": "OLG 新宿",
                    "source": "oriental",
                    "region": "Kanto",
                    "women": 28,
                    "men": 18,
                    "total": 46,
                    "ratio": 1.55,
                    "timestamp": "2026-11-18 21:15:00",
                    "is_open_now": True,
                },
                {
                    "name": "JIS 札幌",
                    "source": "jis",
                    "region": "Hokkaido",
                    "women": 22,
                    "men": 15,
                    "total": 37,
                    "ratio": 1.46,
                    "timestamp": "2026-11-18 21:15:00",
                    "is_open_now": True,
                },
            ]
            with app_module.data_lock:
                app_module.latest_data["full_data"] = copy.deepcopy(sample_stores)
                app_module.latest_data["top5"] = copy.deepcopy(sample_stores)
                app_module.latest_data["last_updated"] = "2026-11-18 21:15:00"
                app_module.latest_data["status"] = "ok"
            app_module.clear_fast_http_caches()

            with sync_playwright() as p:
                browser = p.chromium.launch()
                try:
                    def bind_client(ctx):
                        def _route(route):
                            url = route.request.url
                            if not url.startswith("http://aiseki.local"):
                                return route.abort()
                            path = url.replace("http://aiseki.local", "") or "/"
                            if path.startswith("/api/events"):
                                return route.fulfill(
                                    status=200,
                                    body=json.dumps({"events": [{"store_name": "オリエンタルラウンジ 宇都宮", "brand": "ORIENTAL_LOUNGE", "title": "U24イベント", "category": "DISCOUNT", "url": "https://oriental-lounge.com/"}]}),
                                    headers={"Content-Type": "application/json"},
                                )
                            sep = "&" if "?" in path else "?"
                            if "staff_test=" not in path and not path.startswith("/static/") and not path.startswith("/sw.js"):
                                path = f"{path}{sep}staff_test=1"
                            resp = self.client.get(path, follow_redirects=True)
                            route.fulfill(
                                status=resp.status_code,
                                body=resp.data,
                                headers={"Content-Type": resp.headers.get("Content-Type", "text/html")},
                            )
                        ctx.route("**/*", _route)

                    ctx_sp = browser.new_context(viewport={"width": 390, "height": 844}, service_workers="block")
                    bind_client(ctx_sp)
                    sp = ctx_sp.new_page()
                    for rt in ("/embed/heatmap?theme=dark", "/embed/heatmap?theme=light", "/about", "/grooming", "/guide/shinjuku", "/oriental-lounge"):
                        sp.goto("http://aiseki.local" + rt, wait_until="domcontentloaded")
                        sp.wait_for_timeout(40)
                        ov = sp.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                        self.assertLessEqual(ov, 0, f"Mobile 390px overflow on {rt}: {ov}")

                    # H-2: Inverted CTA pills maintain distinct fg/bg in both Dark and Light modes
                    for rt, sel in (("/grooming", ".audience-switch-bar a"), ("/oriental-lounge", ".brand-tab.active"), ("/store/oriental-lounge-shinjuku", ".btn-primary")):
                        sp.goto("http://aiseki.local" + rt, wait_until="domcontentloaded")
                        for is_light in (False, True):
                            sp.evaluate(f"document.documentElement.classList.toggle('theme-light', {str(is_light).lower()}); document.body.classList.toggle('theme-light', {str(is_light).lower()});")
                            pair = sp.evaluate(f"""() => {{
                                const el = document.querySelector({json.dumps(sel)});
                                const cs = getComputedStyle(el);
                                return {{fg: cs.color, bg: cs.backgroundColor}};
                            }}""")
                            self.assertNotEqual(pair["fg"], pair["bg"], f"Inverted CTA invisible on {rt} light={is_light}: {pair}")

                    # Mobile menu & events modal open/close + single 2px focus ring (transparent border + 2px outline) + audience-women unified header
                    sp.goto("http://aiseki.local/", wait_until="domcontentloaded")
                    sp.wait_for_timeout(80)
                    sp.evaluate("openMenuModal()")
                    sp.wait_for_timeout(40)
                    menu_check = sp.evaluate("""() => {
                        const bar = document.querySelector('#menu-modal .menu-theme-bar');
                        const closeBtn = document.querySelector('#menu-modal .close-btn-pill');
                        const cs = getComputedStyle(closeBtn);
                        return {
                            barDisplay: getComputedStyle(bar).display,
                            barH: Math.round(bar.getBoundingClientRect().height),
                            outlineWidth: parseFloat(cs.outlineWidth || '0'),
                            borderTopColor: cs.borderTopColor,
                        };
                    }""")
                    self.assertIn(menu_check["barDisplay"], ("grid", "flex"))
                    self.assertGreaterEqual(menu_check["barH"], 38)
                    self.assertEqual(menu_check["outlineWidth"], 2.0)
                    self.assertIn(menu_check["borderTopColor"], ("rgba(0, 0, 0, 0)", "transparent"))
                    sp.evaluate("closeMenuModal(); openEventsModal();")
                    sp.wait_for_timeout(80)
                    ev_bg = sp.evaluate("getComputedStyle(document.querySelector('#events-modal .modal-content')).backgroundColor")
                    self.assertEqual(ev_bg, "rgb(26, 26, 30)")
                    sp.evaluate("document.body.classList.add('theme-light', 'audience-women')")
                    women_hdr = sp.evaluate("""() => ({
                        mc: getComputedStyle(document.querySelector('#events-modal .modal-content')).backgroundColor,
                        mh: getComputedStyle(document.querySelector('#events-modal .modal-header')).backgroundColor,
                    })""")
                    self.assertEqual(women_hdr["mc"], "rgb(255, 255, 255)")
                    self.assertEqual(women_hdr["mh"], "rgb(255, 255, 255)")
                    sp.evaluate("closeEventsModal()")
                    self.assertTrue(sp.evaluate("document.getElementById('events-modal').classList.contains('hidden')"))
                    ctx_sp.close()

                    # PC 1280px & 640px tablet about-table + theme-list store name unclipped
                    ctx_pc = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
                    bind_client(ctx_pc)
                    pc = ctx_pc.new_page()
                    pc.goto("http://aiseki.local/", wait_until="domcontentloaded")
                    pc.wait_for_timeout(80)
                    pc.evaluate("setViewTheme('list', false)")
                    pc.wait_for_timeout(60)
                    list_check = pc.evaluate("""() => {
                        const sn = document.querySelector('#ranking-list .ranking-item .store-name');
                        const kr = document.querySelector('#ranking-list .ranking-item .bento-kicker-row');
                        return {
                            text: sn ? sn.innerText.trim() : '',
                            storeNameW: sn ? Math.round(sn.getBoundingClientRect().width) : 0,
                            clipped: sn ? (sn.scrollWidth > sn.clientWidth + 1) : true,
                            kickerDisplay: kr ? getComputedStyle(kr).display : 'none',
                        };
                    }""")
                    self.assertIn("新宿", list_check["text"])
                    self.assertGreaterEqual(list_check["storeNameW"], 40)
                    self.assertFalse(list_check["clipped"])
                    self.assertEqual(list_check["kickerDisplay"], "none")
                    pc.set_viewport_size({"width": 620, "height": 800})
                    pc.goto("http://aiseki.local/about", wait_until="domcontentloaded")
                    self.assertLessEqual(pc.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth"), 0)
                    ctx_pc.close()
                finally:
                    browser.close()

    def test_pc_plan1_sp_plan_a_1col_and_staff_monitor_fix(self):
        """PC案1（1列お気に入り・店名横★・右端「女性/男性＋比率バー」）・スマホ確定（案A・1列維持）・PC社内業務モニター縦割れ根絶をPlaywright実ブラウザで検証"""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("playwright is not installed in this Python environment")

        import datetime as _dt
        now_str = _dt.datetime.now(_dt.timezone(_dt.timedelta(hours=9))).strftime("%Y-%m-%d %H:%M:%S")
        stores = [
            {"name": "JIS 新宿", "source": "jis", "region": "Kanto", "women": 56, "men": 3, "total": 59, "women_diff": 11, "men_diff": 0, "is_open_now": True, "timestamp": now_str},
            {"name": "OLG 新宿", "source": "oriental", "region": "Kanto", "women": 49, "men": 6, "total": 55, "women_diff": 6, "men_diff": 0, "is_open_now": True, "timestamp": now_str},
            {"name": "相席ラウンジALFA 広島", "source": "alfa", "region": "Chugoku", "women": 24, "men": 6, "total": 30, "women_diff": 2, "men_diff": 2, "is_open_now": True, "timestamp": now_str},
            {"name": "相席CLOVERS 広島", "source": "clovers", "region": "Chugoku", "women": 15, "men": 7, "total": 22, "women_diff": 2, "men_diff": 0, "is_open_now": True, "timestamp": now_str},
            {"name": "OLG 宮崎", "source": "oriental", "region": "Kyushu", "women": 6, "men": 2, "total": 8, "women_diff": 0, "men_diff": 0, "is_open_now": True, "timestamp": now_str},
        ]
        with app_module.data_lock:
            app_module.latest_data["full_data"] = copy.deepcopy(stores)
            app_module.latest_data["top5"] = copy.deepcopy(stores[:3])
            app_module.latest_data["last_updated"] = now_str
            app_module.latest_data["status"] = "ok"
        app_module.clear_fast_http_caches()

        base = "http://aiseki.local"

        def attach_router(ctx, client):
            def handle(route):
                u = urlparse(route.request.url)
                if u.netloc != "aiseki.local":
                    route.abort()
                    return
                path_qs = u.path + (("?" + u.query) if u.query else "")
                headers = {k: v for k, v in route.request.headers.items() if k.lower() not in ("host", "content-length", "cookie")}
                resp = client.open(path_qs, method=route.request.method.upper(), headers=headers, data=route.request.post_data_buffer, follow_redirects=True)
                resp_headers = {k: v for k, v in resp.headers.items() if k.lower() not in ("content-encoding", "transfer-encoding", "content-length")}
                route.fulfill(status=resp.status_code, headers=resp_headers, body=resp.get_data())
                resp.close()
            ctx.route("**/*", handle)

        with patch.object(app_module, "trigger_background_fetch_if_needed", lambda *a, **kw: None), \
             patch("logger.get_client", return_value=None):
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                try:
                    # 1) PC Public (1280x900) - Plan 2 (TableCheck / VACAN StoreSignalCard 2-col grid + UnifiedOmnibar + Figma SVG assets)
                    ctx_pc = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
                    attach_router(ctx_pc, self.client)
                    pc = ctx_pc.new_page()
                    pc.goto(base + "/", wait_until="domcontentloaded")
                    pc.add_style_tag(content="*, *::before, *::after { transition: none !important; animation: none !important; }")
                    pc.wait_for_timeout(120)

                    # Click 36x36 circle favorite button on ALFA Hiroshima + Miyazaki to verify 2-col pinned grid & SVG slot geometry
                    alfa_pin = pc.locator('#ranking-list .ranking-item[data-store*="ALFA"] .store-title-row .pin-btn')
                    self.assertEqual(alfa_pin.get_attribute("aria-pressed"), "false")
                    alfa_pin.click()
                    pc.locator('#ranking-list .ranking-item[data-store="オリエンタルラウンジ 宮崎"] .store-title-row .pin-btn').click()
                    pc.wait_for_timeout(80)

                    pc_fav_state = pc.evaluate("""() => {
                        const pinCards = Array.from(document.querySelectorAll('#pinned-list .ranking-item.pinned-item'));
                        if (pinCards.length < 2) return null;
                        const pinCard = pinCards[0];
                        const pinCard2 = pinCards[1];
                        const cr = pinCard.getBoundingClientRect();
                        const cr2 = pinCard2.getBoundingClientRect();
                        const pb = pinCard.querySelector('.store-title-row .pin-btn');
                        const pbRect = pb ? pb.getBoundingClientRect() : null;
                        const starRect = pb ? pb.querySelector('.star-icon')?.getBoundingClientRect() : null;
                        const chev = pinCard.querySelector('.plan2-chevron-icon');
                        const chevRect = chev ? chev.getBoundingClientRect() : null;
                        const pinIcon = document.querySelector('.plan2-pin-icon');
                        const pinIconRect = pinIcon ? pinIcon.getBoundingClientRect() : null;
                        const searchIcon = document.querySelector('.plan2-search-icon');
                        const searchIconRect = searchIcon ? searchIcon.getBoundingClientRect() : null;
                        const wLbl = pinCard.querySelector('.stat.ladies .label')?.innerText.trim();
                        const mLbl = pinCard.querySelector('.stat.men .label')?.innerText.trim();
                        const barH = pinCard.querySelector('.occupancy-bar').getBoundingClientRect().height;
                        const meterBg = getComputedStyle(pinCard.querySelector('.stats-group')).backgroundColor;
                        const priceLnkEl = pinCard.querySelector('.plan2-footer-price-link');
                        const priceLnkDisp = priceLnkEl ? getComputedStyle(priceLnkEl).display : 'none';
                        const gapEl = pinCard.querySelector('.slim-gap-chip');
                        const gapVisible = Boolean(gapEl && getComputedStyle(gapEl).display !== 'none' && gapEl.textContent.trim().length > 0);
                        const miyazakiTitle = Array.from(pinCard2.querySelectorAll('.store-name > :not(.event-tag-badge)')).map(el => el.textContent).join('').trim() || '';
                        return {
                            cardW: Math.round(cr.width),
                            sameRowTop: Math.abs(cr.top - cr2.top),
                            pressed: pb ? pb.getAttribute('aria-pressed') : '',
                            pinBtnW: pbRect ? Math.round(pbRect.width) : 0,
                            pinBtnH: pbRect ? Math.round(pbRect.height) : 0,
                            starW: starRect ? Math.round(starRect.width) : 0,
                            starH: starRect ? Math.round(starRect.height) : 0,
                            chevW: chevRect ? Math.round(chevRect.width) : 0,
                            chevH: chevRect ? Math.round(chevRect.height) : 0,
                            chevLoaded: Boolean(chev && chev.complete && chev.naturalWidth === 14),
                            pinIconW: pinIconRect ? Math.round(pinIconRect.width) : 0,
                            pinIconLoaded: Boolean(pinIcon && pinIcon.complete && pinIcon.naturalWidth === 13),
                            searchIconW: searchIconRect ? Math.round(searchIconRect.width) : 0,
                            searchIconLoaded: Boolean(searchIcon && searchIcon.complete && searchIcon.naturalWidth === 13),
                            wLbl,
                            mLbl,
                            barH: Math.round(barH),
                            meterBg,
                            priceLnkDisp,
                            gapVisible,
                            miyazakiTitle,
                        };
                    }""")
                    self.assertIsNotNone(pc_fav_state)
                    self.assertGreaterEqual(pc_fav_state["cardW"], 340, f"Plan 2 PC 2-column card width check: {pc_fav_state}")
                    self.assertLessEqual(pc_fav_state["cardW"], 440, f"Plan 2 PC 2-column card width check: {pc_fav_state}")
                    self.assertLessEqual(pc_fav_state["sameRowTop"], 2.0, f"2 pinned cards must sit side-by-side on PC: {pc_fav_state}")
                    self.assertEqual(pc_fav_state["pressed"], "true")
                    self.assertEqual(pc_fav_state["pinBtnW"], 36)
                    self.assertEqual(pc_fav_state["pinBtnH"], 36)
                    self.assertEqual(pc_fav_state["starW"], 18)
                    self.assertEqual(pc_fav_state["starH"], 18)
                    self.assertEqual(pc_fav_state["chevW"], 14)
                    self.assertEqual(pc_fav_state["chevH"], 14)
                    self.assertTrue(pc_fav_state["chevLoaded"])
                    self.assertEqual(pc_fav_state["pinIconW"], 13)
                    self.assertTrue(pc_fav_state["pinIconLoaded"])
                    self.assertEqual(pc_fav_state["searchIconW"], 13)
                    self.assertTrue(pc_fav_state["searchIconLoaded"])
                    self.assertEqual(pc_fav_state["wLbl"], "女性")
                    self.assertEqual(pc_fav_state["mLbl"], "男性")
                    self.assertEqual(pc_fav_state["barH"], 3)
                    self.assertEqual(pc_fav_state["meterBg"], "rgba(0, 0, 0, 0)")
                    self.assertEqual(pc_fav_state["priceLnkDisp"], "none")
                    self.assertTrue(pc_fav_state["gapVisible"])
                    self.assertEqual(pc_fav_state["miyazakiTitle"], "オリエンタルラウンジ 宮崎")
                    ctx_pc.close()

                    # 2) Mobile Public (390x844) - Mobile Slim1 Card + Apple Stocks List (案B)
                    ctx_sp = browser.new_context(viewport={"width": 390, "height": 844}, service_workers="block")
                    attach_router(ctx_sp, self.client)
                    sp = ctx_sp.new_page()
                    sp.goto(base + "/", wait_until="domcontentloaded")
                    sp.add_style_tag(content="*, *::before, *::after { transition: none !important; animation: none !important; }")
                    sp.wait_for_timeout(120)
                    sp.locator('#ranking-list .ranking-item[data-store="オリエンタルラウンジ 宮崎"] .store-title-row .pin-btn').click()
                    sp.wait_for_timeout(80)

                    sp_fav_state = sp.evaluate("""() => {
                        const pinCard = document.querySelector('#pinned-list .ranking-item.pinned-item');
                        const cr = pinCard.getBoundingClientRect();
                        const sn = pinCard.querySelector('.store-name');
                        const caEl = pinCard.querySelector('.card-actions');
                        const caDisp = caEl ? getComputedStyle(caEl).display : 'none';
                        const rank1Card = document.querySelector('#ranking-list .ranking-item');
                        const r1H = rank1Card ? Math.round(rank1Card.getBoundingClientRect().height) : 999;
                        const r1PriceEl = rank1Card ? rank1Card.querySelector('.plan2-footer-price-link') : null;
                        const r1PriceDisp = r1PriceEl ? getComputedStyle(r1PriceEl).display : 'none';
                        return {
                            cardW: Math.round(cr.width),
                            cardH: Math.round(cr.height),
                            snH: Math.round(sn.getBoundingClientRect().height),
                            caDisp,
                            r1H,
                            r1PriceDisp,
                            docOV: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                        };
                    }""")
                    self.assertGreaterEqual(sp_fav_state["cardW"], 340, f"Mobile Favorites must stay 1-column full width: {sp_fav_state}")
                    self.assertLessEqual(sp_fav_state["cardH"], 145, f"Slim1 mobile pinned card height must stay <= 145px: {sp_fav_state}")
                    self.assertLessEqual(sp_fav_state["r1H"], 145, f"Slim1 mobile ranking card height must stay <= 145px: {sp_fav_state}")
                    self.assertEqual(sp_fav_state["r1PriceDisp"], "none", "Card footer price pill must stay hidden on Slim1 card surface")
                    self.assertLessEqual(sp_fav_state["snH"], 28, f"オリエンタルラウンジ 宮崎 must fit on 1 line on 390px: {sp_fav_state}")
                    self.assertEqual(sp_fav_state["caDisp"], "none")
                    self.assertLessEqual(sp_fav_state["docOV"], 0)

                    sp.evaluate("setViewTheme('list', false)")
                    sp.wait_for_timeout(80)
                    sp_stocks_state = sp.evaluate("""() => {
                        const row = document.querySelector('#ranking-list .ranking-item');
                        const gap = row ? row.querySelector('.slim-gap-chip') : null;
                        const bar = row ? row.querySelector('.occupancy-bar') : null;
                        return {
                            rowH: row ? Math.round(row.getBoundingClientRect().height) : 999,
                            gapVisible: Boolean(gap && getComputedStyle(gap).display !== 'none' && gap.textContent.trim().length > 0),
                            barH: bar ? Math.round(bar.getBoundingClientRect().height) : 0,
                            docOV: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                        };
                    }""")
                    self.assertLessEqual(sp_stocks_state["rowH"], 76, f"Stocks list row must stay compact on 390px: {sp_stocks_state}")
                    self.assertTrue(sp_stocks_state["gapVisible"], f"Stocks list row must render gap pill: {sp_stocks_state}")
                    self.assertEqual(sp_stocks_state["barH"], 3, f"Stocks list row must render 3px ratio bar: {sp_stocks_state}")
                    self.assertLessEqual(sp_stocks_state["docOV"], 0)
                    ctx_sp.close()

                    # 3) PC Staff Monitor (1280x900, /staff) - Apple Pro 2-Pane Telemetry Table + Live Inspector + Opaque Analysis Modal
                    app_module.clear_fast_http_caches()
                    with self.client.session_transaction() as sess:
                        sess["is_staff"] = True
                        sess["is_master"] = True
                    ctx_st = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
                    attach_router(ctx_st, self.client)
                    st = ctx_st.new_page()
                    st.goto(base + "/staff", wait_until="domcontentloaded")
                    st.add_style_tag(content="*, *::before, *::after { transition: none !important; animation: none !important; }")
                    st.wait_for_timeout(120)

                    staff_state = st.evaluate("""() => {
                        const hdrThemeBar = document.querySelector('header .theme-switcher-bar');
                        const firstRow = document.querySelector('#pinned-list .ranking-item, #ranking-list .ranking-item');
                        const clovers = Array.from(document.querySelectorAll('#pinned-list .ranking-item, #ranking-list .ranking-item'))
                            .find(el => (el.getAttribute('data-store') || '').includes('CLOVERS')) || firstRow;
                        const cr = clovers.getBoundingClientRect();
                        const sn = clovers.querySelector('.store-name').getBoundingClientRect();
                        const specEl = clovers.querySelector('.store-spec-row');
                        const specDisp = specEl ? getComputedStyle(specEl).display : 'none';
                        const subTxt = clovers.querySelector('.plan2-card-sub')?.innerText.trim() || '';
                        const pbRect = clovers.querySelector('.pin-btn').getBoundingClientRect();
                        const chip = clovers.querySelector('.slim-gap-chip');
                        const chipVisible = Boolean(chip && getComputedStyle(chip).display !== 'none' && chip.getBoundingClientRect().width > 0);
                        const wRect = clovers.querySelector('.stat.ladies .count').getBoundingClientRect();
                        const mRect = clovers.querySelector('.stat.men .count').getBoundingClientRect();
                        const inspector = document.getElementById('staff-live-inspector');
                        const freshChip = document.getElementById('staff-fresh-chip');
                        return {
                            hdrThemeBarDisp: hdrThemeBar ? getComputedStyle(hdrThemeBar).display : 'none',
                            rankTop: firstRow ? Math.round(firstRow.getBoundingClientRect().top) : 999,
                            rowH: Math.round(cr.height),
                            specDisp,
                            subTxt,
                            pinBtnW: Math.round(pbRect.width),
                            chipVisible,
                            snW: Math.round(sn.width),
                            snH: Math.round(sn.height),
                            countsInsideCard: (wRect.left >= cr.left - 1) && (mRect.right <= cr.right + 1) && (wRect.width > 0) && (mRect.width > 0),
                            inspectorVisible: Boolean(inspector && getComputedStyle(inspector).display !== 'none' && inspector.getBoundingClientRect().width >= 320),
                            freshChipVisible: Boolean(freshChip && freshChip.getBoundingClientRect().width > 0),
                            docOV: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                        };
                    }""")
                    self.assertEqual(staff_state["hdrThemeBarDisp"], "none", "Duplicate theme bar must not exist in staff header")
                    self.assertLessEqual(staff_state["rankTop"], 168, f"Master PC rankTop must stay compact (<=168px including empty-watch hint): {staff_state}")
                    self.assertLessEqual(staff_state["rowH"], 58, f"Staff PC row must be compact telemetry row: {staff_state}")
                    self.assertEqual(staff_state["specDisp"], "none", "Consumer .store-spec-row must not exist in staff monitor")
                    self.assertNotIn("¥", staff_state["subTxt"], f"Consumer pricing must not leak into staff subtitle: {staff_state}")
                    self.assertGreaterEqual(staff_state["pinBtnW"], 32)
                    self.assertTrue(staff_state["chipVisible"], f"Staff telemetry row must render gap readout: {staff_state}")
                    self.assertGreaterEqual(staff_state["snW"], 80, f"CLOVERS store name must not be crushed: {staff_state}")
                    self.assertLessEqual(staff_state["snH"], 28, f"CLOVERS store name must stay 1 line: {staff_state}")
                    self.assertTrue(staff_state["countsInsideCard"], f"Staff row counts clipped outside row: {staff_state}")
                    self.assertTrue(staff_state["inspectorVisible"], f"PC Right-Pane Live Inspector must be permanently visible: {staff_state}")
                    self.assertTrue(staff_state["freshChipVisible"], f"Staff freshness sensor chip must be visible: {staff_state}")
                    self.assertLessEqual(staff_state["docOV"], 0)

                    # Clicking a row on PC updates Right-Pane Live Inspector WITHOUT opening a dimming modal; deep modal opens explicitly
                    st.click('#ranking-list .ranking-item')
                    st.wait_for_timeout(80)
                    self.assertTrue(st.evaluate("document.getElementById('analysis-modal').classList.contains('hidden')"))
                    st.click('[data-open-deep-modal]')
                    st.wait_for_timeout(120)
                    staff_modal_state = st.evaluate("""() => {
                        const mc = document.querySelector('#analysis-modal .modal-content');
                        const detLink = document.getElementById('modal-store-detail-link');
                        const voteBox = document.getElementById('modal-crowd-vote-box');
                        return {
                            modalHidden: document.getElementById('analysis-modal').classList.contains('hidden'),
                            modalBg: mc ? getComputedStyle(mc).backgroundColor : '',
                            detDisp: detLink ? getComputedStyle(detLink).display : 'none',
                            voteDisp: voteBox ? getComputedStyle(voteBox).display : 'none',
                        };
                    }""")
                    self.assertFalse(staff_modal_state["modalHidden"])
                    self.assertEqual(staff_modal_state["modalBg"], "rgb(26, 26, 30)", f"Staff modal must be opaque #1a1a1e: {staff_modal_state}")
                    self.assertEqual(staff_modal_state["detDisp"], "none", "Consumer store page banner must not exist in staff modal")
                    self.assertEqual(staff_modal_state["voteDisp"], "none", "Consumer crowd vote box must not exist in staff modal")
                    ctx_st.close()
                finally:
                    browser.close()

    def test_site_wide_plan2_unification_and_wcag_all_routes(self):
        """P0〜P3 サイト全体（全主要ページ・ガイド・統計・共通モーダル・404互換ルート）の案2統一・WCAG・レスポンシブ回帰検証"""
        import datetime as dt
        from urllib.parse import urlparse

        # 1) P3 Compatibility 301 Redirects (/price -> /price-comparison, /brand/<slug> -> /<slug>)
        r_price = self.client.get("/price?staff_test=1", follow_redirects=False)
        self.assertEqual(r_price.status_code, 301)
        self.assertTrue(r_price.headers["Location"].endswith("/price-comparison?staff_test=1"))

        r_brand = self.client.get("/brand/oriental-lounge?staff_test=1", follow_redirects=False)
        self.assertEqual(r_brand.status_code, 301)
        self.assertTrue(r_brand.headers["Location"].endswith("/oriental-lounge?staff_test=1"))

        r_brand_404 = self.client.get("/brand/unknown-brand-xyz", follow_redirects=False)
        self.assertEqual(r_brand_404.status_code, 404)

        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("playwright is not installed")

        now_str = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime("%Y-%m-%d %H:%M:%S")
        sample_stores = [
            {"name": "JIS 新宿", "source": "jis", "region": "Kanto", "women": 48, "men": 8, "total": 56, "women_diff": 6, "men_diff": 0, "is_open_now": True, "timestamp": now_str, "pos_telemetry": {"telemetry_type": "jis_pos", "men_waiting_groups": 0, "women_waiting_groups": 0}},
            {"name": "OLG 新宿", "source": "oriental", "region": "Kanto", "women": 38, "men": 12, "total": 50, "women_diff": 4, "men_diff": 0, "is_open_now": True, "timestamp": now_str},
            {"name": "OLG ag新宿", "source": "ag", "region": "Kanto", "women": 24, "men": 10, "total": 34, "women_diff": 2, "men_diff": 0, "is_open_now": True, "timestamp": now_str},
            {"name": "ASOBIBAR 新宿", "source": "asobibar", "region": "Kanto", "women": 0, "men": 0, "total": 0, "women_diff": 0, "men_diff": 0, "is_open_now": False, "timestamp": now_str},
        ]
        with app_module.data_lock:
            app_module.latest_data["full_data"] = copy.deepcopy(sample_stores)
            app_module.latest_data["top5"] = copy.deepcopy(sample_stores[:3])
            app_module.latest_data["last_updated"] = now_str
            app_module.latest_data["status"] = "ok"
        app_module.clear_fast_http_caches()

        base = "http://aiseki.local"

        def attach_router(ctx, client):
            def handle(route):
                u = urlparse(route.request.url)
                if u.netloc != "aiseki.local":
                    route.abort()
                    return
                path_qs = u.path + (("?" + u.query) if u.query else "")
                headers = {k: v for k, v in route.request.headers.items() if k.lower() not in ("host", "content-length", "cookie")}
                resp = client.open(path_qs, method=route.request.method.upper(), headers=headers, data=route.request.post_data_buffer, follow_redirects=True)
                resp_headers = {k: v for k, v in resp.headers.items() if k.lower() not in ("content-encoding", "transfer-encoding", "content-length")}
                route.fulfill(status=resp.status_code, headers=resp_headers, body=resp.get_data())
                resp.close()
            ctx.route("**/*", handle)

        audit_routes = [
            "/store/oriental-lounge-shinjuku",
            "/areas",
            "/area/shinjuku",
            "/oriental-lounge",
            "/for-women",
            "/price-comparison",
            "/concierge",
            "/columns",
            "/stats",
            "/stats/weekend-index",
            "/guide/app-fatigue-vs-lounge",
            "/guide/dome-live-after-surge",
            "/guide/free-food-reality",
        ]

        with patch.object(app_module, "trigger_background_fetch_if_needed", lambda *a, **kw: None), \
             patch("logger.get_client", return_value=None):
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                try:
                    ctx_pc = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
                    ctx_sp = browser.new_context(viewport={"width": 375, "height": 812}, service_workers="block")
                    attach_router(ctx_pc, self.client)
                    attach_router(ctx_sp, self.client)
                    pc = ctx_pc.new_page()
                    sp = ctx_sp.new_page()

                    # Check SP #menu-modal bottom sheet r:24px + drag handle
                    sp.goto(base + "/", wait_until="domcontentloaded")
                    sp.add_style_tag(content="*, *::before, *::after { transition: none !important; animation: none !important; }")
                    sp.evaluate("openMenuModal()")
                    sp.wait_for_timeout(60)
                    sheet_info = sp.evaluate("""() => {
                        const mc = document.querySelector('#menu-modal .modal-content');
                        const dh = document.querySelector('#menu-modal .sheet-drag-handle');
                        return {
                            topRadius: mc ? getComputedStyle(mc).borderTopLeftRadius : '',
                            bottomRadius: mc ? getComputedStyle(mc).borderBottomLeftRadius : '',
                            hasHandle: Boolean(dh),
                        };
                    }""")
                    self.assertEqual(sheet_info["topRadius"], "24px", f"SP #menu-modal must be 24px bottom sheet: {sheet_info}")
                    self.assertEqual(sheet_info["bottomRadius"], "0px", f"SP #menu-modal bottom corners must be 0px: {sheet_info}")
                    self.assertTrue(sheet_info["hasHandle"])

                    for route_path in audit_routes:
                        # PC Dark + Light
                        pc.goto(base + route_path, wait_until="domcontentloaded")
                        pc.add_style_tag(content="*, *::before, *::after { transition: none !important; animation: none !important; }")
                        pc.evaluate("document.documentElement.classList.remove('theme-light'); document.body.classList.remove('theme-light');")
                        pc.wait_for_timeout(40)
                        pc_dark = pc.evaluate("""() => ({
                            ov: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                            conciergeCols: document.querySelector('.concierge-split-layout') ? getComputedStyle(document.querySelector('.concierge-split-layout')).gridTemplateColumns.trim().split(/\\s+/).length : 0,
                            storeCols: document.querySelector('.store-detail-layout') ? getComputedStyle(document.querySelector('.store-detail-layout')).gridTemplateColumns.trim().split(/\\s+/).length : 0,
                            leftBorders: Array.from(document.querySelectorAll('main > h2, .sec-title, .article-body h3, .article-content h3')).filter(el => parseFloat(getComputedStyle(el).borderLeftWidth || '0') >= 2).length,
                        })""")
                        self.assertLessEqual(pc_dark["ov"], 1, f"PC Dark overflow on {route_path}: {pc_dark}")
                        self.assertEqual(pc_dark["leftBorders"], 0, f"Residual 3px border-left on {route_path}: {pc_dark}")
                        if route_path == "/concierge":
                            self.assertEqual(pc_dark["conciergeCols"], 2, f"PC /concierge must be 2-pane: {pc_dark}")
                        if route_path == "/store/oriental-lounge-shinjuku":
                            self.assertEqual(pc_dark["storeCols"], 2, f"PC /store/<slug> must be 2-pane: {pc_dark}")

                        pc.evaluate("document.documentElement.classList.add('theme-light'); document.body.classList.add('theme-light');")
                        pc.wait_for_timeout(40)
                        pc_light = pc.evaluate("""() => {
                            const hb = document.querySelector('.hero-box');
                            const hbStyle = hb ? getComputedStyle(hb) : null;
                            const sct = document.querySelector('.stat-card-title');
                            const navBtn = document.querySelector('.portal-nav-item');
                            return {
                                ov: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                                heroBorderTop: hbStyle ? parseFloat(hbStyle.borderTopWidth || '0') : 0,
                                heroBg: hbStyle ? hbStyle.backgroundColor : 'rgba(0, 0, 0, 0)',
                                statTitleColor: sct ? getComputedStyle(sct).color : null,
                                navBtnH: navBtn ? Math.round(navBtn.getBoundingClientRect().height) : 40,
                            };
                        }""")
                        self.assertLessEqual(pc_light["ov"], 1, f"PC Light overflow on {route_path}: {pc_light}")
                        self.assertEqual(pc_light["heroBorderTop"], 0.0, f"Light .hero-box white-border regression on {route_path}: {pc_light}")
                        self.assertIn(pc_light["heroBg"], ("rgba(0, 0, 0, 0)", "transparent"), f"Light .hero-box bg must be transparent on {route_path}: {pc_light}")
                        self.assertGreaterEqual(pc_light["navBtnH"], 38, f"Nav tap target < 38px on {route_path}: {pc_light}")
                        if pc_light["statTitleColor"]:
                            fg = _parse_hex_or_rgba(pc_light["statTitleColor"])
                            self.assertGreaterEqual(_contrast_ratio(fg, (255, 255, 255)), 5.5, f"Low contrast .stat-card-title on {route_path}: {pc_light['statTitleColor']}")

                        # SP 375px checks (overflow, compare-col width >= 220px, area h1Top <= 280px)
                        sp.goto(base + route_path, wait_until="domcontentloaded")
                        sp.add_style_tag(content="*, *::before, *::after { transition: none !important; animation: none !important; }")
                        sp.wait_for_timeout(40)
                        sp_metrics = sp.evaluate("""() => {
                            const cols = Array.from(document.querySelectorAll('.apple-compare-col')).filter(el => el.offsetParent !== null);
                            const minColW = cols.length ? Math.min(...cols.map(el => Math.round(el.getBoundingClientRect().width))) : 999;
                            const h1 = document.querySelector('h1');
                            return {
                                ov: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                                minColW,
                                h1Top: h1 ? Math.round(h1.getBoundingClientRect().top) : 0,
                            };
                        }""")
                        self.assertLessEqual(sp_metrics["ov"], 1, f"SP 375px overflow on {route_path}: {sp_metrics}")
                        self.assertGreaterEqual(sp_metrics["minColW"], 220, f"SP 375px .apple-compare-col squeezed into narrow 2-col on {route_path}: {sp_metrics}")
                        if route_path in ("/areas", "/area/shinjuku"):
                            self.assertLessEqual(sp_metrics["h1Top"], 280, f"SP area page h1 pushed too far down on {route_path}: {sp_metrics}")

                    ctx_pc.close()
                    ctx_sp.close()
                finally:
                    browser.close()

    def test_v63_orthogonal_state_dom_budget_and_safety_guards(self):
        """v63 4軸独立ステート（Light×List共存・?mode=women強制白化廃止）・女性0名安全ガード・カードDOM予算・エリアエイリアス回帰検証"""
        import ladies_guide
        from urllib.parse import urlsplit

        # 1. Women's safety guard: w=0, m=8 MUST NEVER get zero_wait_vip
        st_zero_w = ladies_guide.evaluate_ladies_store_status(0, 8)
        self.assertEqual(st_zero_w["tier"], "male_only_first_group")
        self.assertNotEqual(st_zero_w["tier"], "zero_wait_vip")

        st_skewed = ladies_guide.evaluate_ladies_store_status(2, 18)
        self.assertEqual(st_skewed["tier"], "small_or_skewed")
        self.assertNotEqual(st_skewed["tier"], "zero_wait_vip")

        st_safe_vip = ladies_guide.evaluate_ladies_store_status(6, 12)
        self.assertEqual(st_safe_vip["tier"], "zero_wait_vip")
        self.assertGreater(st_safe_vip["score"], st_zero_w["score"])
        self.assertGreater(st_safe_vip["score"], st_skewed["score"])

        # 2. Cross-page city aliases on /price-comparison
        r_umeda = self.client.get("/price-comparison?area=umeda")
        self.assertEqual(r_umeda.status_code, 200)
        html_umeda = r_umeda.data.decode("utf-8")
        self.assertRegex(html_umeda, r'class="area-tab-btn active"[^>]*data-cluster="osaka-kita"')

        r_namba = self.client.get("/price-comparison?area=namba")
        self.assertEqual(r_namba.status_code, 200)
        html_namba = r_namba.data.decode("utf-8")
        self.assertRegex(html_namba, r'class="area-tab-btn active"[^>]*data-cluster="osaka-minami"')

        # 3. phrase_wbr atomic compound protection
        wbr_out = str(app_module._jinja_phrase_wbr("相席ラウンジと1対1デートの比較｜20〜22時・54.2%"))
        self.assertIn('<span class="u-nowrap">1対1デート</span>', wbr_out)
        self.assertIn('<span class="u-nowrap">20〜22時</span>', wbr_out)
        self.assertIn("｜<wbr>", wbr_out)

        # 4. Zero .sr-only buttons in <header> & Card DOM budget + Light×List orthogonal state
        try:
            from playwright.sync_api import sync_playwright
            from urllib.parse import urlsplit
        except ImportError:
            return

        base = "http://aiseki.local"

        def attach_router(context):
            def handle_route(route):
                u = urlsplit(route.request.url)
                if u.netloc != "aiseki.local":
                    route.abort()
                    return
                path_qs = u.path + (("?" + u.query) if u.query else "")
                resp = self.client.open(path_qs, method=route.request.method)
                try:
                    headers = {k: v for k, v in resp.headers.items() if k.lower() not in ("transfer-encoding", "content-encoding", "content-length")}
                    route.fulfill(status=resp.status_code, headers=headers, body=resp.get_data())
                finally:
                    resp.close()
            context.route("**/*", handle_route)

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                ctx = browser.new_context(viewport={"width": 390, "height": 844}, service_workers="block")
                attach_router(ctx)
                pg = ctx.new_page()
                pg.goto(base + "/", wait_until="domcontentloaded")
                pg.wait_for_timeout(100)

                dom_check = pg.evaluate("""() => {
                    const ghostHdrBtns = document.querySelectorAll('header button.sr-only').length;
                    const firstCard = document.querySelector('#ranking-list .ranking-item:not(.pr-card-item)');
                    const cardDescendants = firstCard ? firstCard.querySelectorAll('*').length : 999;
                    return { ghostHdrBtns, cardDescendants };
                }""")
                self.assertEqual(dom_check["ghostHdrBtns"], 0, "Ghost .sr-only buttons must not exist in <header>")
                self.assertLessEqual(dom_check["cardDescendants"], 42, f"Card DOM budget exceeded: {dom_check}")

                # Light -> List MUST keep theme-light active!
                pg.click("#quick-daylight-btn")
                pg.click("#compact-btn")
                light_list_state = pg.evaluate("""() => ({
                    bodyLight: document.body.classList.contains('theme-light'),
                    bodyList: document.body.classList.contains('theme-list'),
                    htmlScheme: document.documentElement.getAttribute('data-scheme'),
                    htmlDensity: document.documentElement.getAttribute('data-density'),
                })""")
                self.assertTrue(light_list_state["bodyLight"], f"Toggling List stripped theme-light: {light_list_state}")
                self.assertTrue(light_list_state["bodyList"], f"Toggling List failed to set theme-list: {light_list_state}")
                self.assertEqual(light_list_state["htmlScheme"], "light")
                self.assertEqual(light_list_state["htmlDensity"], "list")

                # Fresh dark context opening /?mode=women MUST NOT force theme-light!
                ctx_w = browser.new_context(viewport={"width": 390, "height": 844}, service_workers="block")
                attach_router(ctx_w)
                pw = ctx_w.new_page()
                pw.goto(base + "/?mode=women", wait_until="domcontentloaded")
                pw.wait_for_timeout(100)
                w_state = pw.evaluate("""() => ({
                    bodyLight: document.body.classList.contains('theme-light'),
                    bodyWomen: document.body.classList.contains('audience-women'),
                })""")
                self.assertFalse(w_state["bodyLight"], f"/?mode=women must not force theme-light over dark scheme: {w_state}")
                self.assertTrue(w_state["bodyWomen"], f"/?mode=women must activate audience-women: {w_state}")
                ctx_w.close()
                ctx.close()
            finally:
                browser.close()

    def test_v69_functional_ui_micro_interactions_and_playwright_behaviors(self):
        """v69 機能的UIアニメーション6種（スワイプ閉じ・カード滑走・追従ピル・連続遷移・他店切替・端フェード＆折りたたみ）の実装・Playwright動作検証"""
        from urllib.parse import urlsplit

        with open(os.path.join(PROJECT_ROOT, "static", "calm.css"), "r", encoding="utf-8") as fp:
            calm_css = fp.read()
        with open(os.path.join(PROJECT_ROOT, "static", "store_detail.css"), "r", encoding="utf-8") as fp:
            sd_css = fp.read()
        with open(os.path.join(PROJECT_ROOT, "static", "app.js"), "r", encoding="utf-8") as fp:
            app_js = fp.read()

        for token in (
            "@view-transition",
            "navigation: auto;",
            "#analysis-modal.is-sheet-closing",
            "#analysis-modal.is-sheet-dragging .modal-content",
            ".an-pill-glide-ghost",
            "anInspectorContentSwap",
            "@supports ((animation-timeline: scroll()) and (animation-range: 0% 100%))",
            "interpolate-size: allow-keywords;",
        ):
            self.assertIn(token, calm_css, f"Missing v69 CSS token in calm.css: {token}")

        self.assertIn("view-transition-name: an-store-hero;", sd_css)
        for js_token in (
            "_animatePillGlide",
            "_captureListFlipPositions",
            "_playListFlipAnimation",
            "bindBottomSheetSwipe",
            "an-store-hero",
        ):
            self.assertIn(js_token, app_js, f"Missing v69 JS token in app.js: {js_token}")

        try:
            from playwright.sync_api import sync_playwright
            from urllib.parse import urlsplit
        except ImportError:
            return

        with app_module.data_lock:
            app_module.latest_data["timestamp"] = "2026-12-16 21:30:00"
            app_module.latest_data["stores"] = [
                {"name": "JIS UMEDA", "women": 42, "men": 31, "total": 73, "source": "jis"},
                {"name": "OLG 梅田", "women": 36, "men": 34, "total": 70, "source": "oriental"},
                {"name": "OLG ag梅田", "women": 28, "men": 22, "total": 50, "source": "oriental"},
            ]
        app_module.clear_fast_http_caches()

        base = "http://aiseki.local"

        def attach_router(context):
            def handle_route(route):
                u = urlsplit(route.request.url)
                if u.netloc != "aiseki.local":
                    route.abort()
                    return
                path_qs = u.path + (("?" + u.query) if u.query else "")
                resp = self.client.open(path_qs, method=route.request.method)
                try:
                    headers = {k: v for k, v in resp.headers.items() if k.lower() not in ("transfer-encoding", "content-encoding", "content-length")}
                    route.fulfill(status=resp.status_code, headers=headers, body=resp.get_data())
                finally:
                    resp.close()
            context.route("**/*", handle_route)

        with patch.object(app_module, "trigger_background_fetch_if_needed", lambda *a, **kw: None):
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                try:
                    ctx = browser.new_context(viewport={"width": 390, "height": 844}, service_workers="block")
                    attach_router(ctx)
                    pg = ctx.new_page()
                    pg.goto(base + "/", wait_until="domcontentloaded")
                    pg.wait_for_timeout(150)

                    # 1) Sliding pill switches audience cleanly and leaves zero residual ghost/receiving classes at rest
                    pg.click('.audience-pill-btn[data-audience="women"]')
                    pg.wait_for_timeout(240)
                    pill_rest = pg.evaluate("""() => ({
                        ghosts: document.querySelectorAll('.an-pill-glide-ghost').length,
                        receiving: document.querySelectorAll('.is-pill-receiving').length,
                        womenActive: document.querySelector('.audience-pill-btn[data-audience="women"]').classList.contains('active')
                    })""")
                    self.assertTrue(pill_rest["womenActive"])
                    self.assertEqual(pill_rest["ghosts"], 0)
                    self.assertEqual(pill_rest["receiving"], 0)

                    # 2) Pinning a rendered card triggers FLIP reorder cleanly into #pinned-list
                    target_store = pg.evaluate("""() => {
                        const c = document.querySelector('#ranking-list > .ranking-item[data-store]');
                        return c ? c.getAttribute('data-store') : '';
                    }""")
                    self.assertTrue(bool(target_store), "Expected at least one rendered .ranking-item[data-store]")
                    pg.evaluate(f"togglePin({json.dumps(target_store)})")
                    pg.wait_for_timeout(240)
                    pinned_has_target = pg.evaluate(f"""() => {{
                        return Array.from(document.querySelectorAll('#pinned-list > .ranking-item[data-store]'))
                            .some(el => el.getAttribute('data-store') === {json.dumps(target_store)});
                    }}""")
                    self.assertTrue(pinned_has_target)

                    # 3) Mobile bottom-sheet slide-out close sets pointer-events: none synchronously and hides cleanly
                    pg.evaluate(f"openModal({json.dumps(target_store)})")
                    pg.wait_for_timeout(100)
                    close_frame0 = pg.evaluate("""() => {
                        closeModal();
                        const m = document.getElementById('analysis-modal');
                        return {
                            closingClass: m.classList.contains('is-sheet-closing'),
                            pointerEvents: getComputedStyle(m).pointerEvents
                        };
                    }""")
                    self.assertTrue(close_frame0["closingClass"])
                    self.assertEqual(close_frame0["pointerEvents"], "none")
                    pg.wait_for_timeout(220)
                    self.assertTrue(pg.evaluate("document.getElementById('analysis-modal').classList.contains('hidden')"))

                    # 4) Dragging .sheet-drag-handle downward dismisses #analysis-modal
                    pg.evaluate(f"openModal({json.dumps(target_store)})")
                    pg.wait_for_timeout(100)
                    box = pg.locator("#analysis-modal .sheet-drag-handle").bounding_box()
                    self.assertIsNotNone(box)
                    cx = box["x"] + box["width"] / 2
                    cy = box["y"] + box["height"] / 2
                    pg.mouse.move(cx, cy)
                    pg.mouse.down()
                    pg.mouse.move(cx, cy + 120, steps=6)
                    pg.mouse.up()
                    pg.wait_for_timeout(220)
                    self.assertTrue(pg.evaluate("document.getElementById('analysis-modal').classList.contains('hidden')"))

                    ctx.close()
                finally:
                    browser.close()

    def test_v70_nano_banana3_visual_assets_and_playwright_layout(self):
        """v70: Nano Banana 3 ショート動画2.5D視差・ハイブリッド背景・女性4ステップSVG・透過会話アイコン回帰監査"""
        import reel_generator

        for asset_url in (
            "/static/reels_bg/nb3_rainy_shibuya_9x16.jpg",
            "/static/reels_bg/nb3_dome_afterglow_9x16.jpg",
            "/static/reels_bg/nb3_city_crossroads_9x16.jpg",
            "/static/reels_bg/nb3_ladies_warm_lounge_9x16.jpg",
            "/static/eyecatch_bg/rain_window.jpg",
            "/static/eyecatch_bg/last_train.jpg",
            "/static/eyecatch_bg/dome_night.jpg",
            "/static/eyecatch_bg/weekend_lounge.jpg",
            "/static/eyecatch_bg/urban_avenue.jpg",
            "/static/icons/avatars/avatar-kuwamon.webp",
            "/static/icons/avatars/avatar-kuwamon.png",
            "/static/icons/avatars/avatar-woman.webp",
            "/static/icons/avatars/avatar-man.webp",
            "/static/icons/avatars/avatar-pair.webp",
            "/static/eyecatch-rain-payday.webp?v=4",
            "/static/eyecatch-dome-live-after-surge.jpg?v=4",
        ):
            r_asset = self.client.get(asset_url)
            try:
                self.assertEqual(r_asset.status_code, 200, f"Missing v70 asset: {asset_url}")
                self.assertGreater(len(r_asset.data), 1000, f"Unexpectedly empty v70 asset: {asset_url}")
            finally:
                r_asset.close()

        # Verify 2.5D depth parallax compositing renders valid 720x1280 frames with Nano Banana background selection
        from PIL import Image
        import io as _io
        sample_stores = [
            {"name": "JIS UMEDA", "women": 45, "men": 31, "total": 76, "source": "jis"},
            {"name": "OLG 梅田", "women": 38, "men": 30, "total": 68, "source": "oriental"},
        ]
        bg_info = reel_generator.list_available_backgrounds(reel_type="live_top5")
        self.assertTrue(any("nb3_" in m.get("filename", "") for m in bg_info.get("images", [])))
        jpegs = reel_generator.render_reel_preview_frames_jpeg(sample_stores, reel_type="live_top5", secs=(0.8, 5.2))
        self.assertEqual(len(jpegs), 2)
        im0 = Image.open(_io.BytesIO(jpegs[0]))
        im1 = Image.open(_io.BytesIO(jpegs[1]))
        self.assertEqual(im0.size, (720, 1280))
        self.assertEqual(im1.size, (720, 1280))
        self.assertNotEqual(jpegs[0], jpegs[1])

        try:
            from playwright.sync_api import sync_playwright
            from urllib.parse import urlsplit
        except ImportError:
            return

        base = "http://aiseki.local"

        def attach_router(context):
            def handle_route(route):
                u = urlsplit(route.request.url)
                if u.netloc != "aiseki.local":
                    route.abort()
                    return
                path_qs = u.path + (("?" + u.query) if u.query else "")
                resp = self.client.open(path_qs, method=route.request.method)
                try:
                    headers = {k: v for k, v in resp.headers.items() if k.lower() not in ("transfer-encoding", "content-encoding", "content-length")}
                    route.fulfill(status=resp.status_code, headers=headers, body=resp.get_data())
                finally:
                    resp.close()
            context.route("**/*", handle_route)

        with patch.object(app_module, "trigger_background_fetch_if_needed", lambda *a, **kw: None):
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                try:
                    ctx = browser.new_context(viewport={"width": 390, "height": 844}, service_workers="block")
                    attach_router(ctx)
                    pg = ctx.new_page()

                    # 1) /for-women 4-step vector onboarding flow
                    pg.goto(base + "/for-women", wait_until="domcontentloaded")
                    pg.wait_for_timeout(120)
                    fw_check = pg.evaluate("""() => {
                        const sec = document.querySelector('.women-step-flow');
                        const svgs = sec ? sec.querySelectorAll('svg.women-step-svg').length : 0;
                        const cards = sec ? sec.querySelectorAll('.women-step-card').length : 0;
                        const overflowX = document.documentElement.scrollWidth - document.documentElement.clientWidth;
                        return { exists: !!sec, svgs, cards, overflowX };
                    }""")
                    self.assertTrue(fw_check["exists"])
                    self.assertEqual(fw_check["cards"], 4)
                    self.assertEqual(fw_check["svgs"], 4)
                    self.assertLessEqual(fw_check["overflowX"], 0)

                    # 2) /about editor-in-chief avatar card
                    pg.goto(base + "/about", wait_until="networkidle")
                    about_check = pg.evaluate("""() => {
                        const card = document.querySelector('.about-editor-card');
                        const img = card ? card.querySelector('img') : null;
                        return {
                            exists: !!card,
                            naturalWidth: img ? img.naturalWidth : 0,
                            text: card ? card.innerText : '',
                            overflowX: document.documentElement.scrollWidth - document.documentElement.clientWidth
                        };
                    }""")
                    self.assertTrue(about_check["exists"])
                    self.assertGreater(about_check["naturalWidth"], 0)
                    self.assertIn("くわもん", about_check["text"])
                    self.assertIn("相席ナビ編集長", about_check["text"])
                    self.assertLessEqual(about_check["overflowX"], 0)

                    # 3) /guide/rain-payday dialogue-box avatar badge & inline flow preservation (dark + light)
                    pg.goto(base + "/guide/rain-payday", wait_until="domcontentloaded")
                    pg.wait_for_timeout(120)
                    for is_light in (False, True):
                        pg.evaluate(f"document.body.classList.toggle('theme-light', {str(is_light).lower()}); document.documentElement.classList.toggle('theme-light', {str(is_light).lower()});")
                        dlg_check = pg.evaluate("""() => {
                            const box = document.querySelector('.dialogue-box[data-speaker]');
                            if (!box) return { exists: false };
                            const cs = getComputedStyle(box);
                            const beforeCs = getComputedStyle(box, '::before');
                            const authorLink = document.querySelector('.article-header a[href="/about"]');
                            const authorBefore = authorLink ? getComputedStyle(authorLink, '::before').backgroundImage : '';
                            return {
                                exists: true,
                                display: cs.display,
                                paddingLeft: parseFloat(cs.paddingLeft),
                                beforeBg: beforeCs.backgroundImage,
                                beforeWidth: parseFloat(beforeCs.width),
                                authorBefore,
                                overflowX: document.documentElement.scrollWidth - document.documentElement.clientWidth
                            };
                        }""")
                        self.assertTrue(dlg_check["exists"])
                        self.assertEqual(dlg_check["display"], "block")
                        self.assertGreaterEqual(dlg_check["paddingLeft"], 60.0)
                        self.assertIn("avatar-", dlg_check["beforeBg"])
                        self.assertGreaterEqual(dlg_check["beforeWidth"], 36.0)
                        self.assertIn("avatar-kuwamon.webp", dlg_check["authorBefore"])
                        self.assertLessEqual(dlg_check["overflowX"], 0)

                    ctx.close()
                finally:
                    browser.close()

    def test_v72_apple_hig_redesign_and_p0_guards(self):
        """v72: Apple HIG UI/UX redesign (monochrome numbers + 2-color bars, mobile flat rows, 2-layer glass, P0 data/baseline/CTA fixes)."""
        app_js_path = os.path.join(PROJECT_ROOT, "static", "app.js")
        with open(app_js_path, "r", encoding="utf-8") as f:
            app_js_src = f.read()
        self.assertNotIn("[0, 0, 0, 0]", app_js_src)
        self.assertNotIn('preserveAspectRatio="none"', app_js_src)

        import store_hours
        for raw_nm, expected_spec in store_hours.STORE_BUSINESS_HOURS.items():
            seo_nm = store_master.seo_name(raw_nm)
            seo_kana_nm = store_master.seo_name_with_kana(raw_nm)
            self.assertEqual(store_hours.get_store_schedule_spec(seo_nm), expected_spec, f"SEO name hours mismatch for {raw_nm} -> {seo_nm}")
            self.assertEqual(store_hours.get_store_schedule_spec(seo_kana_nm), expected_spec, f"SEO kana name hours mismatch for {raw_nm} -> {seo_kana_nm}")

        try:
            from playwright.sync_api import sync_playwright
            from urllib.parse import urlsplit
        except ImportError:
            return

        base = "http://aiseki.local"

        def attach_router(context):
            def handle_route(route):
                u = urlsplit(route.request.url)
                if u.netloc != "aiseki.local":
                    route.abort()
                    return
                path_qs = u.path + (("?" + u.query) if u.query else "")
                if u.path.startswith("/api/analysis/"):
                    import json as _json
                    empty_analysis = {
                        "hourly": {str(h): 0 for h in range(24)},
                        "hourly_men": {str(h): 0 for h in range(24)},
                        "hourly_by_weekday": {d: {str(h): 0 for h in range(24)} for d in ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")},
                        "hourly_men_by_weekday": {d: {str(h): 0 for h in range(24)} for d in ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")},
                        "weekday": {},
                        "weekday_men": {},
                        "recent_trend": [],
                    }
                    route.fulfill(status=200, headers={"Content-Type": "application/json"}, body=_json.dumps(empty_analysis))
                    return
                resp = self.client.open(path_qs, method=route.request.method)
                try:
                    headers = {k: v for k, v in resp.headers.items() if k.lower() not in ("transfer-encoding", "content-encoding", "content-length")}
                    route.fulfill(status=resp.status_code, headers=headers, body=resp.get_data())
                finally:
                    resp.close()
            context.route("**/*", handle_route)

        import datetime as _dt
        now_str = _dt.datetime.now(_dt.timezone(_dt.timedelta(hours=9))).strftime("%Y-%m-%d %H:%M:%S")
        jis_raw = store_master.store_by_slug("jis-shinjuku") or "JIS SHINJUKU"
        aso_raw = store_master.store_by_slug("asobibar-shinjuku") or "ASOBIBAR 新宿"
        stores = [
            {"name": jis_raw, "source": "jis", "region": "Kanto", "women": 50, "men": 4, "total": 54, "women_diff": 8, "men_diff": -3, "is_open_now": True, "timestamp": now_str},
            {"name": aso_raw, "source": "asobibar", "region": "Kanto", "women": 18, "men": 12, "total": 30, "women_diff": 0, "men_diff": 0, "is_open_now": True, "timestamp": now_str},
            {"name": "OLG 新宿", "source": "oriental", "region": "Kanto", "women": 24, "men": 10, "total": 34, "women_diff": 2, "men_diff": 0, "is_open_now": True, "timestamp": now_str},
        ]
        with app_module.data_lock:
            app_module.latest_data["full_data"] = copy.deepcopy(stores)
            app_module.latest_data["top5"] = copy.deepcopy(stores)
            app_module.latest_data["last_updated"] = now_str
            app_module.latest_data["status"] = "ok"
        app_module.clear_fast_http_caches()

        with patch.object(app_module, "trigger_background_fetch_if_needed", lambda *a, **kw: None), \
             patch("logger.get_client", return_value=None):
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                try:
                    # 1) Mobile 375x812: Apple Stocks flat row + monochrome counts + 2-layer glass + modal hierarchy & zero (0名)比
                    ctx_m = browser.new_context(viewport={"width": 375, "height": 812}, service_workers="block")
                    attach_router(ctx_m)
                    mp = ctx_m.new_page()
                    cdp = ctx_m.new_cdp_session(mp)
                    cdp.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-reduced-transparency", "value": "no-preference"}]})
                    mp.goto(base + "/", wait_until="domcontentloaded")
                    mp.add_style_tag(content="*, *::before, *::after { transition: none !important; animation: none !important; }")
                    mp.wait_for_timeout(150)

                    mob_state = mp.evaluate("""() => {
                        const row = document.querySelector('#ranking-list .ranking-item:not(.pr-card-item)');
                        const wCount = row ? row.querySelector('.stat.ladies .count') : null;
                        const mCount = row ? row.querySelector('.stat.men .count') : null;
                        const hdr = document.querySelector('.container > header');
                        const bnav = document.getElementById('mobile-bottom-tabbar');
                        const hdrBf = hdr ? (getComputedStyle(hdr).backdropFilter || getComputedStyle(hdr).webkitBackdropFilter || '') : '';
                        const bnavBf = bnav ? (getComputedStyle(bnav).backdropFilter || getComputedStyle(bnav).webkitBackdropFilter || '') : '';
                        return {
                            rowRadius: row ? getComputedStyle(row).borderTopLeftRadius : '',
                            rowBg: row ? getComputedStyle(row).backgroundColor : '',
                            wColor: wCount ? getComputedStyle(wCount).color : '',
                            mColor: mCount ? getComputedStyle(mCount).color : '',
                            hdrBf,
                            bnavBf,
                        };
                    }""")
                    self.assertEqual(mob_state["rowRadius"], "0px")
                    self.assertEqual(mob_state["rowBg"], "rgba(0, 0, 0, 0)")
                    self.assertEqual(mob_state["wColor"], mob_state["mColor"])
                    self.assertIn("blur", mob_state["hdrBf"])
                    self.assertIn("blur", mob_state["bnavBf"])

                    mp.locator("#ranking-list .ranking-item:not(.pr-card-item)").first.click()
                    mp.wait_for_timeout(180)
                    sheet_state = mp.evaluate("""() => {
                        const mc = document.querySelector('#analysis-modal .modal-content');
                        const banner = document.getElementById('live-comparison-banner');
                        const qspec = document.getElementById('modal-quick-spec-bar');
                        const mcBf = mc ? (getComputedStyle(mc).backdropFilter || getComputedStyle(mc).webkitBackdropFilter || 'none') : '';
                        return {
                            mcBf,
                            bannerTop: banner ? banner.getBoundingClientRect().top : 9999,
                            qspecTop: qspec ? qspec.getBoundingClientRect().top : 0,
                            bannerText: banner ? banner.innerText : '',
                        };
                    }""")
                    self.assertEqual(sheet_state["mcBf"], "none")
                    self.assertLess(sheet_state["bannerTop"], sheet_state["qspecTop"])
                    self.assertNotIn("(0名)比", sheet_state["bannerText"])

                    # 2) Store detail /store/jis-shinjuku on 375x812: symmetrical Women/Men digit baseline & zero nearby `...` ellipsis
                    mp.goto(base + "/store/jis-shinjuku", wait_until="domcontentloaded")
                    mp.wait_for_timeout(150)
                    detail_state = mp.evaluate("""() => {
                        const wp = document.querySelector('#hero-women-num .count-num-primary');
                        const mpEl = document.querySelector('#hero-men-num .count-num-primary');
                        const hni = document.querySelector('.hero-nearby-item .hni-name');
                        return {
                            hasPrimary: Boolean(wp && mpEl),
                            topDelta: (wp && mpEl) ? Math.abs(wp.getBoundingClientRect().top - mpEl.getBoundingClientRect().top) : 99,
                            wColor: wp ? getComputedStyle(wp).color : '',
                            mColor: mpEl ? getComputedStyle(mpEl).color : '',
                            hniWhiteSpace: hni ? getComputedStyle(hni).whiteSpace : 'normal',
                            overflowX: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                        };
                    }""")
                    self.assertTrue(detail_state["hasPrimary"])
                    self.assertLessEqual(detail_state["topDelta"], 1.5)
                    self.assertEqual(detail_state["wColor"], detail_state["mColor"])
                    self.assertEqual(detail_state["hniWhiteSpace"], "normal")
                    self.assertLessEqual(detail_state["overflowX"], 0)
                    hero_text = mp.evaluate("document.querySelector('.live-hero-card')?.innerText || ''")
                    self.assertNotIn("±0名", hero_text, "Negative or non-positive 15m delta must never be mislabeled as ±0名")
                    ctx_m.close()

                    # 3) PC 1280x900: Right Inspector 1-line full-width primary CTA & zero empty `- - - -` bar chart
                    ctx_pc = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
                    attach_router(ctx_pc)
                    pp = ctx_pc.new_page()
                    pp.goto(base + "/", wait_until="domcontentloaded")
                    pp.wait_for_timeout(180)
                    pc_state = pp.evaluate("""() => {
                        const cta = document.querySelector('#pc-store-inspector .is-apple-primary-cta');
                        const emptyBars = document.querySelector('#pc-store-inspector .cmi-embedded-chart');
                        return {
                            hasCta: !!cta,
                            ctaH: cta ? Math.round(cta.getBoundingClientRect().height) : 999,
                            ctaWhiteSpace: cta ? getComputedStyle(cta).whiteSpace : '',
                            hasEmptyBarChart: !!emptyBars,
                        };
                    }""")
                    self.assertTrue(pc_state["hasCta"])
                    self.assertLessEqual(pc_state["ctaH"], 52)
                    self.assertEqual(pc_state["ctaWhiteSpace"], "nowrap")
                    self.assertFalse(pc_state["hasEmptyBarChart"])
                    ctx_pc.close()
                finally:
                    browser.close()

    def test_pc_and_mobile_favorite_and_interactive_flows_regression(self):
        """PC/スマホのお気に入り登録・クリック切替・再クリック詳細モーダル・60秒更新維持・営業前クリック・単発発火（2重送信ゼロ）を保証"""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("playwright is not installed in this Python environment")

        import datetime as _dt
        import json as _json
        from urllib.parse import urlsplit

        now_str = _dt.datetime.now(_dt.timezone(_dt.timedelta(hours=9))).strftime("%Y-%m-%d %H:%M:%S")
        next_str = (_dt.datetime.now(_dt.timezone(_dt.timedelta(hours=9))) + _dt.timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M:%S")

        # Build 24 stores so deferred pool (>20 SSR limit) + pre-open 0:0 store are both exercised
        all_pairs = list(store_master.STORE_SLUGS.items())[:24]
        stores = []
        for idx, (raw_nm, sl) in enumerate(all_pairs):
            is_preopen = (idx == 23)
            w = 0 if is_preopen else max(4, 48 - idx)
            m = 0 if is_preopen else max(3, 35 - idx)
            stores.append({
                "name": raw_nm,
                "source": "jis" if "jis-" in sl else ("asobibar" if "asobibar-" in sl else "oriental"),
                "region": "Kanto",
                "women": w,
                "men": m,
                "total": w + m,
                "women_diff": 2 if idx < 3 else 0,
                "men_diff": 0,
                "is_open_now": not is_preopen,
                "timestamp": now_str,
            })

        with app_module.data_lock:
            app_module.latest_data["full_data"] = copy.deepcopy(stores)
            app_module.latest_data["top5"] = copy.deepcopy(stores[:5])
            app_module.latest_data["last_updated"] = now_str
            app_module.latest_data["status"] = "ok"
        app_module.clear_fast_http_caches()

        track_events = []
        base = "http://aiseki.local"

        def attach_router(context):
            def handle_route(route):
                u = urlsplit(route.request.url)
                if u.netloc != "aiseki.local":
                    route.abort()
                    return
                if u.path == "/api/track":
                    try:
                        body = _json.loads(route.request.post_data or "{}")
                    except Exception:
                        body = {}
                    track_events.append(body)
                    route.fulfill(status=204, body=b"")
                    return
                if u.path.startswith("/api/analysis/"):
                    empty_analysis = {
                        "hourly": {str(h): 12 for h in range(24)},
                        "hourly_men": {str(h): 10 for h in range(24)},
                        "hourly_by_weekday": {d: {str(h): 12 for h in range(24)} for d in ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")},
                        "hourly_men_by_weekday": {d: {str(h): 10 for h in range(24)} for d in ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")},
                        "weekday": {},
                        "weekday_men": {},
                        "recent_trend": [],
                    }
                    route.fulfill(status=200, headers={"Content-Type": "application/json"}, body=_json.dumps(empty_analysis))
                    return
                path_qs = u.path + (("?" + u.query) if u.query else "")
                resp = self.client.open(path_qs, method=route.request.method)
                try:
                    headers = {k: v for k, v in resp.headers.items() if k.lower() not in ("transfer-encoding", "content-encoding", "content-length")}
                    route.fulfill(status=resp.status_code, headers=headers, body=resp.get_data())
                finally:
                    resp.close()
            context.route("**/*", handle_route)

        with patch.object(app_module, "trigger_background_fetch_if_needed", lambda *a, **kw: None), \
             patch("logger.get_client", return_value=None):
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                try:
                    # --- A. PC 1440x900 interactive favorite & inspector flows ---
                    ctx_pc = browser.new_context(viewport={"width": 1440, "height": 900}, service_workers="block")
                    attach_router(ctx_pc)
                    page = ctx_pc.new_page()
                    page_errors = []
                    page.on("pageerror", lambda err: page_errors.append(str(err)))
                    page.goto(base + "/", wait_until="domcontentloaded")
                    page.add_style_tag(content="*, *::before, *::after { transition: none !important; animation: none !important; }")
                    page.wait_for_timeout(180)

                    cards = page.locator("#ranking-list .ranking-item[data-store]")
                    s0 = cards.nth(0).get_attribute("data-store")
                    s1 = cards.nth(1).get_attribute("data-store")
                    s2 = cards.nth(2).get_attribute("data-store")
                    s_deferred = page.evaluate("window.lastData.ranking[21].name")
                    s_preopen = page.evaluate("window.lastData.ranking[window.lastData.ranking.length - 1].name")

                    # 1. Pin s1 and s2 on PC -> pinned-list has 2 cards & inspector immediately shows newly pinned store
                    page.locator(f'#ranking-list .ranking-item[data-store="{s1}"] .pin-btn').click()
                    page.locator(f'#ranking-list .ranking-item[data-store="{s2}"] .pin-btn').click()
                    self.assertEqual(page.locator("#pinned-list .ranking-item[data-store]").count(), 2)
                    self.assertTrue(
                        page.locator(f'#pinned-list .ranking-item[data-store="{s2}"]').evaluate("el => el.classList.contains('is-inspector-selected')"),
                        "Newly pinned store on PC should become selected in right inspector"
                    )

                    # 2. Click pinned store s1 -> inspector switches to s1 & store_open fires EXACTLY ONCE (no double-fire)
                    track_events.clear()
                    page.wait_for_timeout(60)
                    page.locator(f'#pinned-list .ranking-item[data-store="{s1}"]').click()
                    page.wait_for_timeout(80)
                    sel_s1 = page.locator(f'#pinned-list .ranking-item[data-store="{s1}"]').evaluate("el => el.classList.contains('is-inspector-selected')")
                    sel_s2 = page.locator(f'#pinned-list .ranking-item[data-store="{s2}"]').evaluate("el => el.classList.contains('is-inspector-selected')")
                    self.assertTrue(sel_s1, "Clicking pinned store s1 on PC must select s1 in right inspector")
                    self.assertFalse(sel_s2)
                    store_open_hits = [ev for ev in track_events if ev.get("event") == "store_open"]
                    self.assertEqual(len(store_open_hits), 1, f"Expected single store_open per click, got {store_open_hits}")

                    # 3. Simulate 60s poll with updated timestamp -> pinned store s1 MUST stay selected (never revert to s0)
                    page.evaluate(f"""() => {{
                        const nextData = JSON.parse(JSON.stringify(window.lastData));
                        nextData.timestamp = {json.dumps(next_str)};
                        window.lastData = nextData;
                        updateUI(nextData);
                    }}""")
                    self.assertTrue(
                        page.locator(f'#pinned-list .ranking-item[data-store="{s1}"]').evaluate("el => el.classList.contains('is-inspector-selected')"),
                        "Pinned store selection must survive 60s polling updateUI()"
                    )

                    # 4. Click ALREADY-SELECTED pinned store s1 again -> opens #analysis-modal (never a dead click!)
                    page.wait_for_timeout(60)
                    page.locator(f'#pinned-list .ranking-item[data-store="{s1}"]').click()
                    page.wait_for_timeout(80)
                    modal_hidden = page.locator("#analysis-modal").evaluate("el => el.classList.contains('hidden')")
                    self.assertFalse(modal_hidden, "Clicking an already-selected card on PC must open #analysis-modal")
                    page.locator("#analysis-modal .close-btn-pill").click()
                    page.wait_for_timeout(80)
                    self.assertTrue(page.locator("#analysis-modal").evaluate("el => el.classList.contains('hidden')"))

                    # 5. Click pre-open store inside <details id="preopen-stores-details"> on PC -> inspector selects it
                    preopen_details = page.locator("#preopen-stores-details")
                    if preopen_details.count() > 0 and not preopen_details.evaluate("el => el.classList.contains('hidden')"):
                        preopen_details.locator("summary").click()
                        page.wait_for_timeout(60)
                        pre_card = page.locator(f'#preopen-ranking-list .ranking-item[data-store="{s_preopen}"]')
                        if pre_card.count() > 0:
                            pre_card.click()
                            page.wait_for_timeout(60)
                            self.assertTrue(
                                pre_card.evaluate("el => el.classList.contains('is-inspector-selected')"),
                                "Clicking a pre-open store on PC must select it in right inspector"
                            )

                    # 6. Audience segmented toggle (CSP-clean data-ui-click="setAudienceMode")
                    page.locator('.audience-pill-btn[data-audience="women"]').click()
                    self.assertTrue(page.evaluate("document.body.classList.contains('audience-women')"))
                    page.locator('.audience-pill-btn[data-audience="men"]').click()
                    self.assertFalse(page.evaluate("document.body.classList.contains('audience-women')"))

                    # 7. Reload with deferred pinned store (>rank 20) in localStorage -> SSR hydration + click works once
                    page.evaluate(f"localStorage.setItem('olg_pinned_stores', JSON.stringify([{json.dumps(s1)}, {json.dumps(s_deferred)}]))")
                    page.reload(wait_until="domcontentloaded")
                    page.wait_for_timeout(180)
                    self.assertEqual(page.locator("#pinned-list .ranking-item[data-store]").count(), 2)
                    track_events.clear()
                    page.locator(f'#pinned-list .ranking-item[data-store="{s_deferred}"]').click()
                    page.wait_for_timeout(80)
                    self.assertTrue(
                        page.locator(f'#pinned-list .ranking-item[data-store="{s_deferred}"]').evaluate("el => el.classList.contains('is-inspector-selected')"),
                        "Deferred SSR-hydrated pinned store must select cleanly on PC"
                    )
                    self.assertEqual(len([ev for ev in track_events if ev.get("event") == "store_open"]), 1)

                    # 8. PC List mode (#compact-btn) -> inspector hides, stale selection border cleared, pinned click opens modal
                    page.locator("#compact-btn").click()
                    page.wait_for_timeout(80)
                    self.assertEqual(page.locator(".ranking-item.is-inspector-selected").count(), 0)
                    page.locator(f'#pinned-list .ranking-item[data-store="{s1}"]').click()
                    page.wait_for_timeout(80)
                    self.assertFalse(page.locator("#analysis-modal").evaluate("el => el.classList.contains('hidden')"))
                    self.assertEqual(page_errors, [], f"Unexpected JS page errors on PC: {page_errors}")
                    ctx_pc.close()

                    # --- B. Mobile 390x844 favorite tap flow ---
                    ctx_mob = browser.new_context(viewport={"width": 390, "height": 844}, service_workers="block")
                    attach_router(ctx_mob)
                    mp = ctx_mob.new_page()
                    mp.goto(base + "/", wait_until="domcontentloaded")
                    mp.add_style_tag(content="*, *::before, *::after { transition: none !important; animation: none !important; }")
                    mp.wait_for_timeout(150)
                    ms1 = mp.locator("#ranking-list .ranking-item[data-store]").nth(1).get_attribute("data-store")
                    mp.locator(f'#ranking-list .ranking-item[data-store="{ms1}"] .pin-btn').click()
                    mp.wait_for_timeout(60)
                    mp.locator(f'#pinned-list .ranking-item[data-store="{ms1}"]').click()
                    mp.wait_for_timeout(100)
                    self.assertFalse(mp.locator("#analysis-modal").evaluate("el => el.classList.contains('hidden')"))
                    ctx_mob.close()
                finally:
                    browser.close()

    def test_apple_single_instrument_step_b_and_gsc_protection(self):
        """3社合意 Step B：公開DOM浄化・3軸鮮度統一・差分文法・順位ホールド・料金2時計＆ピン留め・診断1行バー・女性テーマ維持・GSC実験保護の回帰テスト"""
        import ssr_payload

        # 1) Unified 3-axis sensor state & fixed-grammar quiet subtitle
        fresh_sensor = ssr_payload.compute_global_sensor_state(
            [{"name": "ag梅田", "women": 34, "men": 22, "is_open_now": True}],
            "2026-12-20 21:30:00",
            now_ep=ssr_payload.parse_jst_epoch("2026-12-20 21:30:30"),
        )
        self.assertEqual(fresh_sensor["freshness"], "fresh")
        self.assertFalse(fresh_sensor["is_stale"])
        self.assertEqual(fresh_sensor["header_badge_text"], "21:30 観測")

        stale_sensor = ssr_payload.compute_global_sensor_state(
            [{"name": "ag梅田", "women": 34, "men": 22, "is_open_now": True}],
            "2026-12-20 21:30:00",
            now_ep=ssr_payload.parse_jst_epoch("2026-12-20 22:00:00"),
        )
        self.assertEqual(stale_sensor["freshness"], "halted")
        self.assertTrue(stale_sensor["is_stale"])
        self.assertEqual(stale_sensor["header_badge_text"], "21:30取得 · 更新停止中")

        sample_item = {
            "name": "OLG 大阪駅前",
            "ssr_title": "オリエンタルラウンジ 大阪駅前",
            "ssr_area": "梅田",
            "women": 55,
            "men": 49,
            "women_diff": 4,
            "is_open_now": True,
            "wait_estimate": {"est_wait_men_min": 0, "est_men_wait_groups": 0},
        }
        ssr_payload.attach_card_ux_metadata(sample_item, is_stale=False, last_hm="21:30")
        self.assertIn("is-quiet", sample_item["plan2_signal_cls"])
        self.assertEqual(sample_item["plan2_signal_text"], "梅田 · 15分で女性 +4名")
        self.assertNotIn("すぐ相席目安・待ちほぼ0分", sample_item["plan2_signal_text"])

        stale_item = dict(sample_item)
        ssr_payload.attach_card_ux_metadata(stale_item, is_stale=True, last_hm="21:30")
        self.assertIn("is-quiet", stale_item["plan2_signal_cls"])
        self.assertEqual(stale_item["plan2_signal_text"], "梅田 · 21:30時点")

        redundant_area_item = {
            "name": "OLG 渋谷本店",
            "ssr_title": "オリエンタルラウンジ 渋谷本店",
            "ssr_area": "渋谷",
            "women": 52,
            "men": 34,
            "women_diff": 4,
            "is_open_now": True,
            "wait_estimate": {"est_wait_men_min": 0, "est_men_wait_groups": 0},
        }
        ssr_payload.attach_card_ux_metadata(redundant_area_item, is_stale=False, last_hm="21:30")
        self.assertEqual(redundant_area_item["plan2_signal_text"], "15分で女性 +4名")

        # 2) Public `/` DOM purification: zero English placeholder `Store Name`, zero staff `#sns-modal`
        home_html = self.client.get("/").data.decode("utf-8")
        self.assertNotIn(">Store Name<", home_html)
        self.assertNotIn('id="sns-modal"', home_html)
        self.assertNotIn("(Brand Comparison)", home_html)
        self.assertNotIn("(Weekly Report)", home_html)
        self.assertIn('id="pending-reorder-pill"', home_html)
        self.assertIn('id="ranking-common-status-note"', home_html)

        # 3) `/for-women` respects user Dark/Light theme continuity (never forces `<body class="theme-light ...">`)
        fw_html = self.client.get("/for-women").data.decode("utf-8")
        self.assertIn('<body class="audience-women">', fw_html)
        self.assertNotIn('<body class="theme-light audience-women">', fw_html)

        # 4) `/price-comparison` Two-Clock strip & Quick Hairline Pin Board + zero false `毎分自動同期`
        pc_html = self.client.get("/price-comparison?area=osaka-kita").data.decode("utf-8")
        self.assertNotIn("毎分自動同期", pc_html)
        self.assertIn('id="price-two-clock-strip"', pc_html)
        self.assertIn('data-pin-price-slug="ag-umeda"', pc_html)

        # 5) `/concierge` 1-line mobile summary bar + bottom sheet trigger + zero `/100` black-box score
        conc_html = self.client.get("/concierge?area=umeda").data.decode("utf-8")
        self.assertIn('id="concierge-mobile-summary-bar"', conc_html)
        self.assertIn('id="concierge-open-sheet-btn"', conc_html)
        self.assertIn('<span class="u-nowrap">本命店</span>', conc_html)
        self.assertNotIn("/100</span>", conc_html)

    def test_3ai_bug_speed_and_apple_motion_round2_consensus(self):
        """Verify 3-company Round 2 fixes: O(1) slug reverse index, price-comparison live sync & query preservation, held-order live rank badges, digit-decrease odometer guard, and backdrop pointerdown guard."""
        import copy
        import cProfile
        import pstats
        import store_master

        # 1) O(1) store_by_slug & to_internal_store_name exact equivalence across all 63 stores + slug_of call bound on GET /
        master = store_master.load()
        self.assertGreaterEqual(len(master), 60)
        for sname in master.keys():
            sl = store_master.slug_of(sname)
            self.assertEqual(store_master.store_by_slug(sl), sname)
            self.assertEqual(store_master.to_internal_store_name(sl), sname)
            seo_n = store_master.seo_name(sname)
            self.assertEqual(store_master.to_internal_store_name(seo_n), sname)
        for non_store_kw in ("新宿", "渋谷", "全国", "関西", "unknown-nonexistent-slug"):
            self.assertIsNone(store_master.store_by_slug(non_store_kw))

        # Prime reverse cache once, then profile uncached GET / -> slug_of must be <= 250 calls (down from 403,327!)
        self.client.get("/?staff_test=1")
        app_module.clear_fast_http_caches()
        pr = cProfile.Profile()
        pr.enable()
        r_idx = self.client.get("/?staff_test=1")
        pr.disable()
        self.assertEqual(r_idx.status_code, 200)
        slug_calls = sum(
            stat[0]
            for (fname, _line, func_name), stat in pstats.Stats(pr).stats.items()
            if fname.endswith("store_master.py") and func_name == "slug_of"
        )
        self.assertLessEqual(slug_calls, 250, f"Expected <= 250 slug_of calls on GET /, got {slug_calls}")

        # 2) SW must bypass `?staff_test=1` and scope matches to activeCache
        import pathlib
        sw_src = (pathlib.Path(__file__).resolve().parents[1] / "static" / "sw.js").read_text(encoding="utf-8")
        self.assertIn("reqUrl.searchParams.get('staff_test') === '1'", sw_src)
        self.assertIn("activeCache.match(", sw_src)

        # 3) Real Chromium browser verification of P0-1..P0-4 & P1-1..P1-3
        try:
            from playwright.sync_api import sync_playwright
        except Exception:
            self.skipTest("playwright not available")

        sample_stores = [
            {
                "name": "OLG 新宿",
                "source": "oriental",
                "region": "Kanto",
                "women": 26,
                "men": 16,
                "total": 42,
                "ratio": 1.62,
                "timestamp": "2026-12-20 21:15:00",
                "is_open_now": True,
            },
            {
                "name": "JIS SHINJUKU",
                "source": "jis",
                "region": "Kanto",
                "women": 18,
                "men": 14,
                "total": 32,
                "ratio": 1.28,
                "timestamp": "2026-12-20 21:15:00",
                "is_open_now": True,
            },
            {
                "name": "OLG 福岡",
                "source": "oriental",
                "region": "Kyushu",
                "women": 12,
                "men": 10,
                "total": 22,
                "ratio": 1.20,
                "timestamp": "2026-12-20 21:15:00",
                "is_open_now": True,
            },
        ]
        with patch.object(app_module, "trigger_background_fetch_if_needed", lambda *a, **kw: None):
            with app_module.data_lock:
                app_module.latest_data["full_data"] = copy.deepcopy(sample_stores)
                app_module.latest_data["top5"] = copy.deepcopy(sample_stores)
                app_module.latest_data["last_updated"] = "2026-12-20 21:15:00"
                app_module.latest_data["status"] = "ok"
            app_module.clear_fast_http_caches()

            with sync_playwright() as p:
                browser = p.chromium.launch()
                try:
                    ctx = browser.new_context(viewport={"width": 390, "height": 844}, service_workers="block")

                    def _route(route):
                        url = route.request.url
                        if not url.startswith("http://aiseki.local"):
                            return route.abort()
                        path = url.replace("http://aiseki.local", "") or "/"
                        if path.startswith("/api/track"):
                            return route.fulfill(status=204, body=b"")
                        resp = self.client.get(path, follow_redirects=True)
                        route.fulfill(
                            status=resp.status_code,
                            body=resp.data,
                            headers={"Content-Type": resp.headers.get("Content-Type", "text/html")},
                        )

                    ctx.route("**/*", _route)
                    page = ctx.new_page()

                    # A. /price-comparison: P0-1 query param preservation + P0-2 quick board & clock sync + P0-3 lazy template fresh mount
                    page.goto("http://aiseki.local/price-comparison?area=shinjuku&staff_test=1&utm_source=x_test#top", wait_until="domcontentloaded")
                    pc_check = page.evaluate("""() => {
                        window.__latestPriceStatusPayload = {
                            timestamp: '2026-12-21 22:45:00',
                            ranking: [
                                { name: 'オリエンタルラウンジ 新宿', slug: 'oriental-lounge-shinjuku', women: 44, men: 19, is_open_now: true },
                                { name: 'オリエンタルラウンジ 福岡', slug: 'oriental-lounge-fukuoka', women: 37, men: 15, is_open_now: true }
                            ]
                        };
                        window.__applyPriceLiveSnapshot(window.__latestPriceStatusPayload, null);
                        const shinjukuQuick = document.querySelector('#cluster-shinjuku [data-pq-row="oriental-lounge-shinjuku"] [data-pq-live-val]').textContent.trim();
                        const clockObs = document.getElementById('price-clock-obs').textContent.trim();
                        switchClusterTab('fukuoka');
                        const fukuokaQuick = document.querySelector('#cluster-fukuoka [data-pq-row="oriental-lounge-fukuoka"] [data-pq-live-val]').textContent.trim();
                        return {
                            href: window.location.pathname + window.location.search + window.location.hash,
                            shinjukuQuick,
                            clockObs,
                            fukuokaQuick
                        };
                    }""")
                    self.assertIn("area=fukuoka", pc_check["href"])
                    self.assertIn("staff_test=1", pc_check["href"])
                    self.assertIn("utm_source=x_test", pc_check["href"])
                    self.assertTrue(pc_check["href"].endswith("#top"))
                    self.assertEqual(pc_check["shinjukuQuick"], "44/19")
                    self.assertIn("22:45 観測", pc_check["clockObs"])
                    self.assertEqual(pc_check["fukuokaQuick"], "37/15")

                    # B. /: P1-1 held-order live rank badge, P1-2 digit-count change odometer guard, P1-3 backdrop pointerdown guard
                    page.evaluate("() => { try { localStorage.removeItem('aiseki_active_city'); } catch (e) {} }")
                    page.goto("http://aiseki.local/?staff_test=1", wait_until="domcontentloaded")
                    page.wait_for_timeout(120)
                    top_check = page.evaluate("""async () => {
                        // Simulate user scrolled down & active so background poll holds row order
                        Object.defineProperty(window, 'scrollY', { value: 240, configurable: true });
                        window._lastRankingUserActivityAt = Date.now();
                        const nextData = JSON.parse(JSON.stringify(window.lastData));
                        nextData.timestamp = '2026-12-20 21:16:00';
                        // Make 2nd store overtake 1st store
                        nextData.ranking.forEach(s => {
                            if (s.slug === 'oriental-lounge-shinjuku') { s.women = 14; s.men = 16; }
                            if (s.slug === 'jis-shinjuku') { s.women = 39; s.men = 12; }
                        });
                        window.lastData = nextData;
                        updateUI(nextData);
                        await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
                        const rowsBefore = Array.from(document.querySelectorAll('#ranking-list > .ranking-item')).map(el => ({
                            store: el.getAttribute('data-store'),
                            badge: el.querySelector('.rank-badge').textContent.trim(),
                            drifted: el.querySelector('.rank-badge').classList.contains('is-rank-drifted')
                        }));
                        const barVisible = !document.getElementById('pending-reorder-bar').classList.contains('hidden');
                        applyPendingReorder();
                        const rowsAfter = Array.from(document.querySelectorAll('#ranking-list > .ranking-item')).map(el => ({
                            store: el.getAttribute('data-store'),
                            badge: el.querySelector('.rank-badge').textContent.trim(),
                            drifted: el.querySelector('.rank-badge').classList.contains('is-rank-drifted')
                        }));

                        // P1-2: digit-count decrease 10 -> 9 must immediately set '9' without upper-digit slice
                        const dummy = document.createElement('span');
                        dummy.textContent = '10';
                        window._animateOdometerCount(dummy, 10, 9);
                        const odoNine = dummy.textContent.trim();

                        // P1-3: drag starting inside modal content and clicking backdrop must NOT close modal
                        window.openModal(rowsAfter[0].store);
                        const mdl = document.getElementById('analysis-modal');
                        const inner = mdl.querySelector('.modal-content');
                        inner.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }));
                        mdl.dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1 }));
                        const openAfterInnerDrag = !mdl.classList.contains('hidden');
                        mdl.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }));
                        mdl.dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 1 }));
                        return {
                            rowsBefore,
                            barVisible,
                            rowsAfter,
                            odoNine,
                            openAfterInnerDrag
                        };
                    }""")
                    self.assertTrue(top_check["barVisible"])
                    self.assertEqual(top_check["rowsBefore"][0]["store"], "オリエンタルラウンジ 新宿")
                    self.assertEqual(top_check["rowsBefore"][0]["badge"], "02")
                    self.assertTrue(top_check["rowsBefore"][0]["drifted"])
                    self.assertEqual(top_check["rowsBefore"][1]["store"], "JIS（ジス）新宿")
                    self.assertEqual(top_check["rowsBefore"][1]["badge"], "01")
                    self.assertTrue(top_check["rowsBefore"][1]["drifted"])
                    self.assertEqual(top_check["rowsAfter"][0]["store"], "JIS（ジス）新宿")
                    self.assertEqual(top_check["rowsAfter"][0]["badge"], "01")
                    self.assertFalse(top_check["rowsAfter"][0]["drifted"])
                    self.assertEqual(top_check["odoNine"], "9")
                    self.assertTrue(top_check["openAfterInnerDrag"])
                finally:
                    browser.close()

    def test_v72_ui_qa_3ai_light_mode_flip_rank_uniqueness_and_hit_targets(self):
        """
        Regression guard for 3-company /ui-qa findings (2026-12-22):
          1. Rapid audience toggle -> theme-light switch leaves 0 stale .an-pill-glide-ghost and 0 overlapping ranking cards.
          2. Pinning stores #2 and #3 preserves unique nationwide rank badges across #pinned-list + #ranking-list (01, 02, 03, 04...).
          3. Clicking an earlier pinned store syncs #pin-watch-prompt banner text to match the right-hand inspector store.
          4. Footer .sitemap-text-btn effective hit target height >= 36px (pseudo-element ::after expansion).
        """
        try:
            from playwright.sync_api import sync_playwright
            from urllib.parse import urlsplit
        except ImportError:
            return

        import store_master

        pairs = list(store_master.STORE_SLUGS.items())[:10]
        stores = []
        for idx, (raw_nm, sl) in enumerate(pairs):
            w, m = 52 - idx, 38 - idx
            src = "jis" if "jis-" in sl else ("asobibar" if "asobibar-" in sl else "oriental")
            stores.append(
                {
                    "name": raw_nm,
                    "source": src,
                    "region": "Kanto",
                    "women": w,
                    "men": m,
                    "total": w + m,
                    "is_open_now": True,
                    "timestamp": "2026-12-22 03:00:00",
                }
            )
        with app_module.data_lock:
            app_module.latest_data["stores"] = stores
            app_module.latest_data["timestamp"] = "2026-12-22 03:00:00"
        app_module.clear_fast_http_caches()

        with patch.object(app_module, "trigger_background_fetch_if_needed", lambda *a, **kw: None):
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                try:
                    ctx = browser.new_context(viewport={"width": 1440, "height": 900}, service_workers="block")

                    def handle(route):
                        u = urlsplit(route.request.url)
                        if u.netloc != "aiseki.local":
                            return route.abort()
                        pq = u.path + (("?" + u.query) if u.query else "")
                        resp = self.client.open(pq, method=route.request.method)
                        try:
                            hdr = {
                                k: v
                                for k, v in resp.headers.items()
                                if k.lower() not in ("transfer-encoding", "content-encoding", "content-length")
                            }
                            route.fulfill(status=resp.status_code, headers=hdr, body=resp.get_data())
                        finally:
                            resp.close()

                    ctx.route("**/*", handle)
                    page = ctx.new_page()
                    page.goto("http://aiseki.local/?staff_test=1", wait_until="domcontentloaded")
                    page.wait_for_timeout(150)

                    cards = page.locator("#ranking-list .ranking-item[data-store]")
                    s1 = cards.nth(1).get_attribute("data-store")
                    s2 = cards.nth(2).get_attribute("data-store")
                    page.locator(f'#ranking-list .ranking-item[data-store="{s1}"] .pin-btn').click()
                    page.locator(f'#ranking-list .ranking-item[data-store="{s2}"] .pin-btn').click()

                    # Select s1 in #pinned-list -> #pin-watch-prompt must update from s2 to s1
                    page.locator(f'#pinned-list .ranking-item[data-store="{s1}"]').click()
                    page.wait_for_timeout(60)

                    # Rapid audience men -> women -> men + immediate theme-light toggle
                    page.locator('.audience-pill-btn[data-audience="women"]').click()
                    page.locator('.audience-pill-btn[data-audience="men"]').click()
                    page.locator("#quick-daylight-btn").click()

                    res = page.evaluate("""() => {
                        const ghosts = document.querySelectorAll('.an-pill-glide-ghost').length;
                        const receiving = document.querySelectorAll('.is-pill-receiving').length;
                        const promptTxt = (document.getElementById('pin-watch-prompt-text') || {}).textContent || '';
                        const inspTitle = (document.querySelector('#clean-minimal-inspector .cmi-title') || {}).textContent || '';
                        const cards = Array.from(document.querySelectorAll('#pinned-list > .ranking-item[data-store], #ranking-list > .ranking-item[data-store]'));
                        const badges = cards.map(el => (el.querySelector('.rank-badge') || {}).textContent.trim()).filter(b => /^\\d+$/.test(b));
                        const sitemapBtns = Array.from(document.querySelectorAll('.sitemap-text-btn')).map(el => {
                            const r = el.getBoundingClientRect();
                            const af = getComputedStyle(el, '::after');
                            const effH = r.height + Math.abs(parseFloat(af.top) || 0) + Math.abs(parseFloat(af.bottom) || 0);
                            return effH;
                        });
                        return { ghosts, receiving, promptTxt, inspTitle, badges, sitemapBtns };
                    }""")
                    self.assertEqual(res["ghosts"], 0)
                    self.assertEqual(res["receiving"], 0)
                    self.assertIn(res["inspTitle"].strip(), res["promptTxt"])
                    self.assertEqual(len(res["badges"]), len(set(res["badges"])), f"Duplicate rank badges: {res['badges']}")
                    for h in res["sitemapBtns"]:
                        self.assertGreaterEqual(h, 36.0)
                finally:
                    browser.close()

    def test_v72_apple_craft_concentric_radii_safari_backdrop_and_kicker_dedup(self):
        """v72 (/apple-craft): 全CSSの -webkit-backdrop-filter 併記・transition:all ゼロ・AI紫グラデ排除・同心円角丸・重複+N名抑制を検証"""
        import pathlib
        css_files = [
            "calm.css",
            "style.css",
            "portal.css",
            "guide.css",
            "staff_monitor.css",
            "staff_workspace.css",
            "store_detail.css",
        ]
        for fname in css_files:
            txt = (pathlib.Path(PROJECT_ROOT) / "static" / fname).read_text(encoding="utf-8")
            self.assertIsNone(
                re.search(r"transition\s*:\s*all\b", txt),
                f"{fname} contains forbidden transition: all",
            )
            self.assertIsNone(
                re.search(r"linear-gradient\([^)]*(#8b5cf6|#6366f1|#ec4899|#d946ef)", txt, re.IGNORECASE),
                f"{fname} contains forbidden AI-slop purple/pink gradient",
            )
            if re.search(r"(?<![-\w])backdrop-filter\s*:", txt):
                self.assertIn("-webkit-backdrop-filter", txt, f"{fname} missing Safari -webkit-backdrop-filter")

        calm_txt = (pathlib.Path(PROJECT_ROOT) / "static" / "calm.css").read_text(encoding="utf-8")
        self.assertIn("--ac-ease-out: cubic-bezier(0.23, 1, 0.32, 1)", calm_txt)
        self.assertIn("--ac-ease-sheet: cubic-bezier(0.32, 0.72, 0, 1)", calm_txt)
        self.assertIn('content: "表示中 · ";', calm_txt)
        self.assertIn("transform: scale(0.97);", calm_txt)

        app_js = (pathlib.Path(PROJECT_ROOT) / "static" / "app.js").read_text(encoding="utf-8")
        self.assertIn("hideDupOnBento", app_js)


if __name__ == "__main__":
    unittest.main()
