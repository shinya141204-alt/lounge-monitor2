"""3社合意「Apple Pro 社内業務モニター（/staff）」専用テンプレート分離・鮮度パリティ・ウォッチ内シェア・2ペイン操作回帰テスト。"""
import copy
import datetime
import json
import os
import sys
import tempfile
import unittest
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_TMP = tempfile.mkdtemp(prefix='aiseki_staff_pro_')
os.environ.setdefault('DISABLE_SCHEDULER', '1')
os.environ.setdefault('DISABLE_SHEETS', '1')
os.environ.setdefault('LOCAL_DB_PATH', os.path.join(_TMP, 'test.db'))
os.environ.setdefault('JOB_STATE_DIR', os.path.join(_TMP, 'state'))
os.environ.setdefault('APP_LOG_PATH', os.path.join(_TMP, 'app.log'))
os.environ.setdefault('LATEST_STATUS_SNAPSHOT_FILE', os.path.join(_TMP, 'latest_status_cache.json'))
os.environ.setdefault('SECRET_KEY', 'test-secret-key-staff-pro')

import app as app_module  # noqa: E402
import ssr_payload  # noqa: E402


class StaffAppleProMonitorTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()
        with app_module.data_lock:
            self._saved_latest = copy.deepcopy(app_module.latest_data)
        now_jst = datetime.datetime.now(ssr_payload.JST).replace(microsecond=0)
        self.now_jst = now_jst
        self.now_str = now_jst.strftime('%Y-%m-%d %H:%M:%S')
        self.now_ms = int(now_jst.timestamp() * 1000)
        stale_store_dt = now_jst - datetime.timedelta(minutes=10)
        self.sample_stores = [
            {
                'name': 'OLG 渋谷本店',
                'source': 'oriental',
                'region': 'Kanto',
                'women': 48,
                'men': 34,
                'women_diff': 4,
                'men_diff': 3,
                'is_open_now': True,
                'timestamp': self.now_str,
                'forecast_60m': {'pred_60m_women': 50, 'pred_60m_men': 38, 'pred_60m_wpct': 57, 'pred_delta_pt': 1.0},
            },
            {
                'name': 'OLG 恵比寿',
                'source': 'oriental',
                'region': 'Kanto',
                'women': 47,
                'men': 34,
                'women_diff': 2,
                'men_diff': 1,
                'is_open_now': True,
                'timestamp': self.now_str,
                'forecast_60m': {'pred_60m_women': 48, 'pred_60m_men': 37, 'pred_60m_wpct': 56, 'pred_delta_pt': 0.5},
            },
            {
                'name': 'OLG ag渋谷',
                'source': 'ag',
                'region': 'Kanto',
                'women': 46,
                'men': 33,
                'women_diff': 6,
                'men_diff': 2,
                'is_open_now': True,
                'timestamp': self.now_str,
                'forecast_60m': {'pred_60m_women': 52, 'pred_60m_men': 36, 'pred_60m_wpct': 59, 'pred_delta_pt': 4.0},
            },
            {
                'name': 'JIS UMEDA',
                'source': 'jis',
                'region': 'Kinki',
                'women': 44,
                'men': 36,
                'women_diff': 5,
                'men_diff': 4,
                'is_open_now': True,
                'timestamp': self.now_str,
                'pos_telemetry': {'telemetry_type': 'jis_pos', 'men_waiting_groups': 2, 'women_waiting_groups': 0},
            },
            {
                'name': 'YATAKOI UMEDA',
                'source': 'yatakoi',
                'region': 'Kinki',
                'women': 24,
                'men': 20,
                'women_diff': 0,
                'men_diff': 0,
                'is_open_now': True,
                'timestamp': stale_store_dt.strftime('%Y-%m-%d %H:%M:%S'),
                'fetched_at': stale_store_dt.timestamp(),
            },
        ]
        with app_module.data_lock:
            app_module.latest_data['full_data'] = copy.deepcopy(self.sample_stores)
            app_module.latest_data['last_updated'] = self.now_str
            app_module.latest_data['is_seed'] = False
            app_module.latest_data['status'] = 'ok'
        app_module.invalidate_live_caches()
        app_module.clear_fast_http_caches()

    def tearDown(self):
        with app_module.data_lock:
            app_module.latest_data.clear()
            app_module.latest_data.update(self._saved_latest)
        app_module.invalidate_live_caches()
        app_module.clear_fast_http_caches()

    def _attach_router(self, ctx, client):
        def handle(route):
            u = urlparse(route.request.url)
            if u.netloc != 'aiseki.local':
                route.abort()
                return
            path_qs = u.path + (('?' + u.query) if u.query else '')
            headers = {k: v for k, v in route.request.headers.items() if k.lower() not in ('host', 'content-length', 'cookie')}
            resp = client.open(path_qs, method=route.request.method.upper(), headers=headers, data=route.request.post_data_buffer, follow_redirects=True)
            resp_headers = {k: v for k, v in resp.headers.items() if k.lower() not in ('content-encoding', 'transfer-encoding', 'content-length')}
            route.fulfill(status=resp.status_code, headers=resp_headers, body=resp.get_data())
            resp.close()
        ctx.route('**/*', handle)

    def test_dedicated_template_and_no_store_headers_and_role_separation(self):
        """/staff が専用テンプレートで描画され、Cache-Control: private, no-store かつ現場/マスターで監査セグメントがサーバー分離されること"""
        with self.client.session_transaction() as sess:
            sess['is_staff'] = True
            sess['is_master'] = False
            sess['auth_gen'] = app_module._compute_session_auth_gen(False)
        r_staff = self.client.get('/staff')
        self.assertEqual(r_staff.status_code, 200)
        cc = r_staff.headers.get('Cache-Control', '').lower()
        self.assertIn('no-store', cc)
        self.assertNotIn('public', cc)
        html_staff = r_staff.get_data(as_text=True)
        self.assertIn('/static/staff_monitor.css', html_staff)
        self.assertIn('/static/staff_monitor.js', html_staff)
        self.assertNotIn('/static/calm.css', html_staff)
        self.assertNotIn('id="insp-seg-audit"', html_staff)
        self.assertNotIn('master-global-dock', html_staff)

        app_module.clear_fast_http_caches()
        with self.client.session_transaction() as sess:
            sess['is_staff'] = True
            sess['is_master'] = True
            sess['auth_gen'] = app_module._compute_session_auth_gen(True)
        r_master = self.client.get('/staff')
        self.assertEqual(r_master.status_code, 200)
        html_master = r_master.get_data(as_text=True)
        self.assertIn('id="insp-seg-audit"', html_master)
        self.assertIn('master-global-dock', html_master)
        self.assertNotIn('master-launcher-card', html_master)

    def test_freshness_parity_watch_share_and_2pane_chromium_interactions(self):
        """公開側との鮮度ステートパリティ・ウォッチ内シェア分母/停止ガード・PC2ペイン＆スマホ92pxクロームを実機Chromiumで検証"""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest('playwright is not installed')

        with self.client.session_transaction() as sess:
            sess['is_staff'] = True
            sess['is_master'] = False
            sess['auth_gen'] = app_module._compute_session_auth_gen(False)

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                # 1) PC 1440x900 Field Staff: rankTop <= 96px, parity & Watch Share edge cases, Store-ID lock, JIS POS conditional block
                ctx_pc = browser.new_context(viewport={'width': 1440, 'height': 900}, service_workers='block')
                ctx_pc.add_init_script("""
                    localStorage.setItem('aiseki_staff_self_store', 'オリエンタルラウンジ 渋谷本店');
                    localStorage.setItem('olg_pinned_stores', JSON.stringify(['オリエンタルラウンジ 渋谷本店', 'オリエンタルラウンジ 恵比寿', 'ag 渋谷']));
                """)
                self._attach_router(ctx_pc, self.client)
                page = ctx_pc.new_page()
                js_errors = []
                page.on('pageerror', lambda e: js_errors.append(str(e)))
                page.goto('http://aiseki.local/staff', wait_until='domcontentloaded')
                page.wait_for_timeout(150)
                self.assertEqual(js_errors, [])

                live_ts = (self.now_jst - datetime.timedelta(seconds=30)).strftime('%Y-%m-%d %H:%M:%S')
                delayed_ts = (self.now_jst - datetime.timedelta(seconds=360)).strftime('%Y-%m-%d %H:%M:%S')
                halted_ts = (self.now_jst - datetime.timedelta(seconds=750)).strftime('%Y-%m-%d %H:%M:%S')

                pc_metrics = page.evaluate(f"""() => {{
                    const M = window.StaffProMonitor;
                    const baseMs = {self.now_ms};
                    const livePayload = {{ timestamp: {json.dumps(live_ts)}, is_seed: false, ranking: [{{ name: '渋谷本店', women: 48, men: 34, is_open_now: true }}] }};
                    const delayedPayload = {{ timestamp: {json.dumps(delayed_ts)}, is_seed: false, ranking: [{{ name: '渋谷本店', women: 48, men: 34, is_open_now: true }}] }};
                    const haltedPayload = {{ timestamp: {json.dumps(halted_ts)}, is_seed: false, ranking: [{{ name: '渋谷本店', women: 48, men: 34, is_open_now: true }}] }};
                    const daytimeClosed = {{ timestamp: '2026-12-19 12:00:00', is_seed: false, ranking: [{{ name: '渋谷本店', women: 0, men: 0, is_open_now: false }}] }};
                    const noonMs = Date.parse('2026-12-19T12:12:00+09:00'); // 12m age during daytime 10m cadence -> still live (< 1020s)!

                    const watchTop = document.getElementById('pinned-list-container').getBoundingClientRect().top;
                    const shareText = document.getElementById('watch-share-summary').innerText;
                    const watchNames = Array.from(document.querySelectorAll('#pinned-list .store-name')).map(el => el.innerText.trim());
                    const inspHtmlInitial = document.getElementById('insp-panel-store').innerText;

                    // Test small-sample (<10 women), halted, missing-count (null/NaN), zero-woman widthPct, empty ranking, and future timestamp guards
                    const smallShare = M.computeWatchShare(
                        [{{ name: 'オリエンタルラウンジ 渋谷本店', women: 3, men: 2, is_open_now: true }}, {{ name: 'ag 渋谷', women: 4, men: 3, is_open_now: true }}],
                        'オリエンタルラウンジ 渋谷本店',
                        {{ state: 'live', daytime10m: false }},
                        baseMs
                    );
                    const haltedShare = M.computeWatchShare(
                        [{{ name: 'オリエンタルラウンジ 渋谷本店', women: 48, men: 34, is_open_now: true }}, {{ name: 'ヤタコイ 梅田', women: 24, men: 20, age_min: 10 }}],
                        'オリエンタルラウンジ 渋谷本店',
                        {{ state: 'live', daytime10m: false }},
                        baseMs
                    );
                    const missingCountShare = M.computeWatchShare(
                        [{{ name: 'オリエンタルラウンジ 渋谷本店', women: 48, men: 34, is_open_now: true }}, {{ name: 'ag 渋谷', women: null, men: 10, is_open_now: true }}],
                        'オリエンタルラウンジ 渋谷本店',
                        {{ state: 'live', daytime10m: false }},
                        baseMs
                    );
                    const nanStringShare = M.computeWatchShare(
                        [{{ name: 'オリエンタルラウンジ 渋谷本店', women: 48, men: 34, is_open_now: true }}, {{ name: 'ag 渋谷', women: '—', men: 10, is_open_now: true }}],
                        'オリエンタルラウンジ 渋谷本店',
                        {{ state: 'live', daytime10m: false }},
                        baseMs
                    );
                    const zeroRivalShare = M.computeWatchShare(
                        [{{ name: 'オリエンタルラウンジ 渋谷本店', women: 20, men: 12, is_open_now: true }}, {{ name: 'ag 渋谷', women: 0, men: 0, is_open_now: false }}],
                        'オリエンタルラウンジ 渋谷本店',
                        {{ state: 'live', daytime10m: false }},
                        baseMs
                    );
                    const emptyRankingState = M.computeFreshnessState({{ timestamp: {json.dumps(live_ts)}, is_seed: false, ranking: [] }}, baseMs).state;
                    const futureTsState = M.computeFreshnessState({{ timestamp: '2099-12-31 23:59:59', is_seed: false, ranking: [{{ name: '渋谷本店', women: 10, men: 10, is_open_now: true }}] }}, baseMs).state;

                    return {{
                        nullState: M.computeFreshnessState(null, baseMs).state,
                        emptyRankingState,
                        futureTsState,
                        liveState: M.computeFreshnessState(livePayload, baseMs).state,
                        delayedState: M.computeFreshnessState(delayedPayload, baseMs).state,
                        haltedState: M.computeFreshnessState(haltedPayload, baseMs).state,
                        daytime12mState: M.computeFreshnessState(daytimeClosed, noonMs).state,
                        offlineState: M.computeFreshnessState(livePayload, baseMs, true).state,
                        watchTop: Math.round(watchTop),
                        shareText,
                        watchNames,
                        inspHasJisPosInitially: inspHtmlInitial.includes('公式POS実測待ち'),
                        smallShareText: smallShare.text,
                        smallSharePct: smallShare.pct,
                        haltedShareText: haltedShare.text,
                        haltedSharePct: haltedShare.pct,
                        missingSharePct: missingCountShare.pct,
                        nanSharePct: nanStringShare.pct,
                        zeroRivalWidth: zeroRivalShare.segments[1].widthPct,
                    }};
                }}""")

                # Parity with server ssr_payload.build_top_provenance_meta
                srv_live = ssr_payload.build_top_provenance_meta(
                    {'timestamp': live_ts, 'is_seed': False, 'ranking': [{'name': '渋谷本店', 'women': 48, 'men': 34, 'is_open_now': True}]},
                )
                srv_delayed = ssr_payload.build_top_provenance_meta(
                    {'timestamp': delayed_ts, 'is_seed': False, 'ranking': [{'name': '渋谷本店', 'women': 48, 'men': 34, 'is_open_now': True}]},
                )
                srv_halted = ssr_payload.build_top_provenance_meta(
                    {'timestamp': halted_ts, 'is_seed': False, 'ranking': [{'name': '渋谷本店', 'women': 48, 'men': 34, 'is_open_now': True}]},
                )
                self.assertEqual(pc_metrics['nullState'], 'unknown')
                self.assertEqual(pc_metrics['emptyRankingState'], 'unknown')
                self.assertEqual(pc_metrics['futureTsState'], 'unknown')
                self.assertEqual(pc_metrics['liveState'], srv_live['stale_state'])
                self.assertEqual(pc_metrics['delayedState'], srv_delayed['stale_state'])
                self.assertEqual(pc_metrics['haltedState'], srv_halted['stale_state'])
                self.assertEqual(pc_metrics['daytime12mState'], 'live')
                self.assertEqual(pc_metrics['offlineState'], 'offline')
                self.assertIsNone(pc_metrics['missingSharePct'])
                self.assertIsNone(pc_metrics['nanSharePct'])
                self.assertEqual(pc_metrics['zeroRivalWidth'], 0)

                self.assertLessEqual(pc_metrics['watchTop'], 60, f"Field PC Watch Deck top must start immediately below 52px toolbar: {pc_metrics}")
                self.assertIn('ウォッチ内 女性シェア 34%（3店計 女141名・営業中 3/3店）', pc_metrics['shareText'])
                self.assertEqual(pc_metrics['watchNames'], ['オリエンタルラウンジ 渋谷本店', 'オリエンタルラウンジ 恵比寿', 'ag 渋谷'])
                self.assertFalse(pc_metrics['inspHasJisPosInitially'], 'Non-JIS store must omit JIS POS block completely')
                self.assertIsNone(pc_metrics['smallSharePct'])
                self.assertIn('女 3/7名', pc_metrics['smallShareText'])
                self.assertIsNone(pc_metrics['haltedSharePct'])
                self.assertIn('—', pc_metrics['haltedShareText'])

                # Clicking JIS（ジス）梅田 shows JIS POS wait block without opening dimming modal
                page.click('.ranking-item[data-store="JIS（ジス）梅田"]')
                page.wait_for_timeout(60)
                jis_insp = page.evaluate("document.getElementById('insp-panel-store').innerText")
                self.assertIn('JIS（ジス）公式POS実測待ち', jis_insp)
                self.assertIn('男性 2組', jis_insp)
                ctx_pc.close()

                # 2) Mobile 390x844 Field Staff: Top chrome == 92px, Self row >= 72px, Standard row <= 68px, zero overflow
                ctx_sp = browser.new_context(viewport={'width': 390, 'height': 844}, service_workers='block')
                ctx_sp.add_init_script("""
                    localStorage.setItem('aiseki_staff_self_store', 'オリエンタルラウンジ 渋谷本店');
                    localStorage.setItem('olg_pinned_stores', JSON.stringify(['オリエンタルラウンジ 渋谷本店', 'ag 渋谷']));
                """)
                self._attach_router(ctx_sp, self.client)
                sp = ctx_sp.new_page()
                sp.goto('http://aiseki.local/staff', wait_until='domcontentloaded')
                sp.wait_for_timeout(120)
                sp_metrics = sp.evaluate("""() => {
                    const watchDeck = document.getElementById('pinned-list-container');
                    const selfRow = document.querySelector('#pinned-list .ranking-item.is-self-row');
                    const stdRow = document.querySelector('#ranking-list .ranking-item');
                    const pinBtn = stdRow.querySelector('.pin-btn').getBoundingClientRect();
                    return {
                        chromeTop: Math.round(watchDeck.getBoundingClientRect().top),
                        selfRowH: Math.round(selfRow.getBoundingClientRect().height),
                        stdRowH: Math.round(stdRow.getBoundingClientRect().height),
                        pinW: Math.round(pinBtn.width),
                        pinH: Math.round(pinBtn.height),
                        ovX: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                    };
                }""")
                self.assertEqual(sp_metrics['chromeTop'], 92, f"Mobile top chrome must be 92px (48px+44px): {sp_metrics}")
                self.assertGreaterEqual(sp_metrics['selfRowH'], 70)
                self.assertLessEqual(sp_metrics['stdRowH'], 68)
                self.assertGreaterEqual(sp_metrics['pinW'], 44)
                self.assertGreaterEqual(sp_metrics['pinH'], 44)
                self.assertEqual(sp_metrics['ovX'], 0)

                # Mobile Half-Sheet: 1) bottom row scrolls clear above open sheet, 2) re-tapping selected row toggles close,
                # 3) 1:1 touch swipe-down dismisses #staff-mobile-sheet, 4) 1:1 touch swipe-down dismisses modal bottom sheet
                sp.locator('#ranking-list .ranking-item').first.click()
                sp.wait_for_timeout(120)
                sheet_reach = sp.evaluate("""() => {
                    window.scrollTo(0, document.documentElement.scrollHeight);
                    const sheet = document.getElementById('staff-mobile-sheet');
                    const sr = sheet.getBoundingClientRect();
                    const rows = Array.from(document.querySelectorAll('#ranking-list .ranking-item'));
                    const lastRow = rows[rows.length - 1];
                    const lr = lastRow.getBoundingClientRect();
                    const hit = document.elementFromPoint(lr.left + lr.width / 2, lr.top + lr.height / 2);
                    return {
                        sheetOpen: !sheet.classList.contains('hidden'),
                        lastRowAboveSheet: lr.bottom <= sr.top + 2,
                        lastRowTappable: Boolean(hit && lastRow.contains(hit)),
                    };
                }""")
                self.assertTrue(sheet_reach['sheetOpen'])
                self.assertTrue(sheet_reach['lastRowAboveSheet'], f"Bottom row must scroll clear above open half-sheet: {sheet_reach}")
                self.assertTrue(sheet_reach['lastRowTappable'], f"Bottom row must be tappable while half-sheet is open: {sheet_reach}")

                swipe_sheet = sp.evaluate("""async () => {
                    const sheet = document.getElementById('staff-mobile-sheet');
                    const handle = sheet.querySelector('.sp-sheet-handle-btn');
                    const r = handle.getBoundingClientRect();
                    const mk = y => new Touch({ identifier: 1, target: handle, clientX: r.left + r.width / 2, clientY: y, pageX: r.left + r.width / 2, pageY: y });
                    handle.dispatchEvent(new TouchEvent('touchstart', { bubbles: true, cancelable: true, touches: [mk(r.top + 8)] }));
                    handle.dispatchEvent(new TouchEvent('touchmove', { bubbles: true, cancelable: true, touches: [mk(r.top + 28)] }));
                    handle.dispatchEvent(new TouchEvent('touchmove', { bubbles: true, cancelable: true, touches: [mk(r.top + 128)] }));
                    const midTransform = sheet.style.transform;
                    handle.dispatchEvent(new TouchEvent('touchend', { bubbles: true, cancelable: true, touches: [] }));
                    await new Promise(res => setTimeout(res, 250));
                    return { midTransform, closed: sheet.classList.contains('hidden') };
                }""")
                self.assertIn('translate3d', swipe_sheet['midTransform'])
                self.assertTrue(swipe_sheet['closed'], f"Downward swipe must dismiss #staff-mobile-sheet: {swipe_sheet}")

                sp.click('#staff-menu-btn')
                sp.click('[data-staff-action="open-events"]')
                sp.wait_for_timeout(120)
                swipe_modal = sp.evaluate("""async () => {
                    const modal = document.getElementById('events-modal');
                    const mc = modal.querySelector('.modal-content');
                    const head = modal.querySelector('.sp-modal-head');
                    const r = head.getBoundingClientRect();
                    const mk = y => new Touch({ identifier: 2, target: head, clientX: r.left + 30, clientY: y, pageX: r.left + 30, pageY: y });
                    head.dispatchEvent(new TouchEvent('touchstart', { bubbles: true, cancelable: true, touches: [mk(r.top + 8)] }));
                    handleMove: {
                        head.dispatchEvent(new TouchEvent('touchmove', { bubbles: true, cancelable: true, touches: [mk(r.top + 30)] }));
                        head.dispatchEvent(new TouchEvent('touchmove', { bubbles: true, cancelable: true, touches: [mk(r.top + 135)] }));
                    }
                    const midTransform = mc.style.transform;
                    head.dispatchEvent(new TouchEvent('touchend', { bubbles: true, cancelable: true, touches: [] }));
                    await new Promise(res => setTimeout(res, 250));
                    return { midTransform, closed: modal.classList.contains('hidden') };
                }""")
                self.assertIn('translate3d', swipe_modal['midTransform'])
                self.assertTrue(swipe_modal['closed'], f"Downward swipe must dismiss modal sheet on mobile: {swipe_modal}")
                ctx_sp.close()

                # 3) Master 1280x820 & Tablet 820x1180: Zero offscreen/blocked toolbar buttons & full-cell sort toggle
                app_module.clear_fast_http_caches()
                with self.client.session_transaction() as sess:
                    sess['is_staff'] = True
                    sess['is_master'] = True
                    sess['auth_gen'] = app_module._compute_session_auth_gen(True)
                for vw, vh in ((1280, 820), (820, 1180)):
                    ctx_m = browser.new_context(viewport={'width': vw, 'height': vh}, service_workers='block')
                    self._attach_router(ctx_m, self.client)
                    mp = ctx_m.new_page()
                    mp.goto('http://aiseki.local/staff', wait_until='domcontentloaded')
                    mp.wait_for_timeout(120)
                    tb_check = mp.evaluate("""() => {
                        const menuBtn = document.getElementById('staff-menu-btn');
                        const refreshBtn = document.getElementById('staff-refresh-btn');
                        const freshChip = document.getElementById('staff-fresh-chip');
                        const checkHit = el => {
                            const r = el.getBoundingClientRect();
                            if (r.width <= 0 || r.left < 0 || r.right > window.innerWidth) return false;
                            const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
                            return Boolean(hit && (el === hit || el.contains(hit)));
                        };
                        return {
                            ovX: Math.max(0, document.documentElement.scrollWidth - window.innerWidth),
                            menuClickable: checkHit(menuBtn),
                            refreshClickable: checkHit(refreshBtn),
                            freshClickable: checkHit(freshChip),
                        };
                    }""")
                    self.assertEqual(tb_check['ovX'], 0, f"Zero horizontal overflow at {vw}px: {tb_check}")
                    self.assertTrue(tb_check['menuClickable'], f"#staff-menu-btn must be inside viewport and clickable at {vw}px")
                    self.assertTrue(tb_check['refreshClickable'], f"#staff-refresh-btn must be inside viewport and clickable at {vw}px")
                    self.assertTrue(tb_check['freshClickable'], f"#staff-fresh-chip must be clickable at {vw}px")
                    if vw == 1280:
                        # Re-clicking active sort column toggles descending -> ascending, and forecast/usual columns are sortable
                        mp.click('.sp-sort-th[data-sort-col="women"]')
                        self.assertEqual(mp.get_attribute('.sp-sort-th[data-sort-col="women"]', 'aria-sort'), 'ascending')
                        mp.click('.sp-sort-th[data-sort-col="forecast"]')
                        self.assertEqual(mp.get_attribute('.sp-sort-th[data-sort-col="forecast"]', 'aria-sort'), 'descending')
                    ctx_m.close()
            finally:
                browser.close()


if __name__ == '__main__':
    unittest.main()
