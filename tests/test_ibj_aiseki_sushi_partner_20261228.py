"""Regression tests for IBJ '相席寿司 SHARI' official partner feature & Shinjuku 7-page placement (2026-12-28)."""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_TMP = tempfile.mkdtemp(prefix='aiseki_ibj_shari_test_')
os.environ.setdefault('DISABLE_SCHEDULER', '1')
os.environ.setdefault('DISABLE_SHEETS', '1')
os.environ.setdefault('LOCAL_DB_PATH', os.path.join(_TMP, 'test.db'))
os.environ.setdefault('JOB_STATE_DIR', os.path.join(_TMP, 'state'))
os.environ.setdefault('APP_LOG_PATH', os.path.join(_TMP, 'app.log'))
os.environ.setdefault('LATEST_STATUS_SNAPSHOT_FILE', os.path.join(_TMP, 'latest_status_cache.json'))
os.environ.setdefault('SECRET_KEY', 'test-secret-key-ibj-shari')

import analytics  # noqa: E402
import app as app_module  # noqa: E402


SHARI_LINE_URL = 'https://s.lmes.jp/landing-qr/2008165540-jOK0YZND?uLand=5SgVoR'
SHARI_WEB_BASE = 'https://xplace.tokyo/aisekisushi/'


class IbjAisekiSushiPartnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = app_module.app.test_client()

    def test_feature_guide_renders_with_pr_disclosure_and_tracking_urls(self):
        resp = self.client.get('/guide/aiseki-sushi-shari?staff_test=1')
        self.assertEqual(resp.status_code, 200)
        html = resp.data.decode('utf-8')
        self.assertIn('相席寿司 SHARI', html)
        self.assertIn('東急歌舞伎町タワー 5F', html)
        self.assertIn('10,000円（税込）', html)
        self.assertIn('追加指名料', html)
        self.assertIn(SHARI_LINE_URL, html)
        self.assertIn(SHARI_WEB_BASE, html)
        self.assertIn('rel="nofollow sponsored noopener"', html)
        self.assertNotIn('/link/', html)

    def test_top_page_includes_unobtrusive_slim_partner_card_outside_ranking_list(self):
        resp = self.client.get('/?staff_test=1')
        self.assertEqual(resp.status_code, 200)
        html = resp.data.decode('utf-8')
        self.assertIn('id="top-partner-shari-card"', html)
        self.assertIn('partner-shari-card--slim', html)
        self.assertIn(SHARI_LINE_URL, html)
        self.assertIn('PR・新宿公式提携', html)
        # Ensure it sits strictly AFTER #preopen-stores-details (outside #ranking-list) and inside .cm-pc-left-col
        preopen_pos = html.index('id="preopen-stores-details"')
        shari_pos = html.index('id="top-partner-shari-card"')
        inspector_pos = html.index('id="pc-store-inspector"')
        self.assertGreater(shari_pos, preopen_pos)
        self.assertLess(shari_pos, inspector_pos)
        self.assertIn('box-sizing: border-box', html)

        with open(os.path.join(ROOT, 'static', 'calm.css'), encoding='utf-8') as f:
            calm_css = f.read()
        self.assertIn('calc(6px + env(safe-area-inset-top, 0px))', calm_css)

    def test_shinjuku_7_pages_include_partner_card_and_non_shinjuku_excludes_it(self):
        shinjuku_pages = (
            '/area/shinjuku',
            '/price-comparison',
            '/guide/shinjuku',
            '/store/jis-shinjuku',
            '/store/oriental-lounge-shinjuku',
            '/store/jis-nishishinjuku',
            '/store/asobibar-shinjuku',
        )
        for path in shinjuku_pages:
            resp = self.client.get(f'{path}?staff_test=1')
            self.assertEqual(resp.status_code, 200, path)
            html = resp.data.decode('utf-8')
            self.assertIn('partner-shari-card', html, f'Missing SHARI card on {path}')
            self.assertIn(SHARI_LINE_URL, html, f'Missing dedicated LINE URL on {path}')
            self.assertIn('PR・提携特集', html, f'Missing PR badge on {path}')

        # Non-Shinjuku area & store pages must NOT render the Shinjuku-specific SHARI card
        for non_sj in ('/area/osaka', '/store/jis-umeda', '/store/oriental-lounge-shibuya-honten'):
            resp = self.client.get(f'{non_sj}?staff_test=1')
            self.assertEqual(resp.status_code, 200, non_sj)
            html = resp.data.decode('utf-8')
            self.assertNotIn('partner-shari-card', html, f'Unexpected SHARI card on {non_sj}')

    def test_columns_and_sitemap_list_feature_article(self):
        col_html = self.client.get('/columns?staff_test=1').data.decode('utf-8')
        self.assertIn('href="/guide/aiseki-sushi-shari"', col_html)

        with app_module._aux_doc_cache_lock:
            app_module._sitemap_xml_cache['key'] = None
        xml = self.client.get('/sitemap.xml?staff_test=1').data.decode('utf-8')
        self.assertIn('https://aiseki-navi.com/guide/aiseki-sushi-shari<', xml)

    def test_analytics_describes_shari_partner_clicks_and_page_title(self):
        self.assertIn('/guide/aiseki-sushi-shari', analytics._PAGE_TITLES)
        d_imp = analytics.describe_label('partner_impression', 'partner_shari @ /area/shinjuku')
        self.assertIn('相席寿司 SHARI', d_imp['title'])
        d_line = analytics.describe_label('official_click', 'partner_shari_line @ /area/shinjuku')
        self.assertIn('相席寿司 SHARI', d_line['title'])
        self.assertIn('LINE', d_line['title'])
        d_web = analytics.describe_label('official_click', 'partner_shari_web @ /guide/aiseki-sushi-shari')
        self.assertIn('公式ホームページ', d_web['title'])
        d_cush = analytics.describe_label('cushion_click', '/guide/aiseki-sushi-shari @ /store/jis-shinjuku')
        self.assertIn('相席寿司 SHARI', d_cush['title'])

    def test_partner_shari_funnel_tracking_and_staff_analytics_panel(self):
        """Verify SHARI card impressions, cushion transitions, LINE clicks, and dedicated /staff/analytics panel."""
        analytics.reset_for_tests()
        try:
            # 1) Simulate real user beacons & page views (without staff_test=1)
            ua = {'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148'}
            r_pv = self.client.get('/guide/aiseki-sushi-shari', headers=ua)
            self.assertEqual(r_pv.status_code, 200)

            beacons = [
                ('human_pv', '/guide/aiseki-sushi-shari'),
                ('partner_impression', 'partner_shari @ /'),
                ('partner_impression', 'partner_shari @ /area/shinjuku'),
                ('partner_impression', 'partner_shari @ /area/shinjuku'),
                ('cushion_click', '/guide/aiseki-sushi-shari @ /area/shinjuku'),
                ('official_click', 'partner_shari_line @ /area/shinjuku'),
                ('official_click', 'partner_shari_line @ /guide/aiseki-sushi-shari'),
                ('official_click', 'partner_shari_web @ /guide/aiseki-sushi-shari'),
            ]
            for ev, lbl in beacons:
                res = self.client.post('/api/track', json={'event': ev, 'label': lbl}, headers=ua)
                self.assertEqual(res.status_code, 204)

            data = analytics.summary(days=7, allow_blocking=False)
            ps = data.get('partner_shari')
            self.assertIsNotNone(ps)
            self.assertEqual(ps['card_impressions_total'], 3)
            self.assertEqual(ps['feature_raw_pv'], 1)
            self.assertEqual(ps['feature_human_pv'], 1)
            self.assertEqual(ps['feature_pv_display'], 1)
            self.assertEqual(ps['cushion_clicks_total'], 1)
            self.assertEqual(ps['line_clicks_total'], 2)
            self.assertEqual(ps['web_clicks_total'], 1)
            self.assertEqual(ps['outbound_total'], 3)
            # Must NOT pollute ASP affiliate slot impressions or clicks
            self.assertEqual(data['funnel']['aff_impressions_total'], 0)
            self.assertEqual(data['funnel']['aff_total'], 0)

            # 2) Verify /staff/analytics renders the dedicated SHARI trial panel for master session
            with self.client.session_transaction() as sess:
                sess['is_master'] = True
                sess['is_staff'] = True
            staff_res = self.client.get('/staff/analytics?days=7')
            self.assertEqual(staff_res.status_code, 200)
            shtml = staff_res.data.decode('utf-8')
            self.assertIn('id="sec-partner-shari"', shtml)
            self.assertIn('公式提携トライアル計測｜相席寿司 SHARI（株式会社IBJ・2027年1月度）', shtml)
            self.assertIn('専用エルメ計測URLへの遷移', shtml)
        finally:
            with self.client.session_transaction() as sess:
                sess.clear()
            analytics.reset_for_tests()

    def test_shari_cta_buttons_wcag_contrast_dark_and_light(self):
        """Guard against global .article-body a !important rules turning SHARI CTA buttons blank white/black."""
        import re
        import threading
        from werkzeug.serving import make_server
        from playwright.sync_api import sync_playwright

        def _parse_rgb(s):
            m = re.findall(r'[\d.]+', s or '')
            return tuple(float(x) for x in m[:3])

        def _rel_lum(rgb):
            vals = []
            for c in rgb:
                v = c / 255.0
                vals.append(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
            return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]

        def _contrast(fg_str, bg_str):
            l1, l2 = _rel_lum(_parse_rgb(fg_str)), _rel_lum(_parse_rgb(bg_str))
            hi, lo = max(l1, l2), min(l1, l2)
            return (hi + 0.05) / (lo + 0.05)

        srv = make_server('127.0.0.1', 0, app_module.app)
        port = srv.server_port
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                page = browser.new_page(viewport={'width': 390, 'height': 844}, reduced_motion='reduce')
                targets = (
                    ('/guide/aiseki-sushi-shari?staff_test=1', '.shari-btn-main', '.shari-btn-sub'),
                    ('/?staff_test=1', '.partner-shari-btn-line', None),
                    ('/area/shinjuku?staff_test=1', '.partner-shari-btn-line', '.partner-shari-btn-guide'),
                )
                for path, primary_sel, secondary_sel in targets:
                    page.goto(f'http://127.0.0.1:{port}{path}', wait_until='domcontentloaded')
                    for theme in ('dark', 'light'):
                        page.evaluate(
                            """(t) => {
                                document.documentElement.classList.toggle('theme-light', t === 'light');
                                document.body.classList.toggle('theme-light', t === 'light');
                            }""",
                            theme,
                        )
                        for sel, min_ratio in ((primary_sel, 12.0), (secondary_sel, 10.0)):
                            if not sel:
                                continue
                            styles = page.eval_on_selector_all(
                                sel,
                                """(els) => els.map((e) => {
                                    const cs = getComputedStyle(e);
                                    return {
                                        text: (e.innerText || '').trim(),
                                        color: cs.color,
                                        fill: cs.webkitTextFillColor || cs.color,
                                        bg: cs.backgroundColor,
                                        deco: cs.textDecorationLine
                                    };
                                })""",
                            )
                            self.assertGreaterEqual(len(styles), 1, f'No elements for {sel} on {path}')
                            for st in styles:
                                self.assertTrue(st['text'], f'Empty CTA text for {sel} on {path}')
                                self.assertNotEqual(st['color'], st['bg'], f'{theme} {path} {sel}: fg==bg ({st})')
                                self.assertNotEqual(st['fill'], st['bg'], f'{theme} {path} {sel}: fill==bg ({st})')
                                ratio = _contrast(st['color'], st['bg'])
                                self.assertGreaterEqual(
                                    ratio, min_ratio,
                                    f'{theme} {path} {sel}: low contrast {ratio:.2f} ({st})',
                                )
                                self.assertEqual(st['deco'], 'none', f'{theme} {path} {sel}: unwanted underline ({st})')
                browser.close()
        finally:
            srv.shutdown()


if __name__ == '__main__':
    unittest.main()
