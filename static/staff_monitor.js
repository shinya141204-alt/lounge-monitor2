/* ==========================================================================
   staff_monitor.js — 相席ナビ Apple Pro 社内業務モニター専用コントローラ
   3社合意仕様：
   1. 2時計鮮度ステートマシン（live / delayed / halted / offline / unknown、!data で live 偽装禁止）
   2. 上段ウォッチデッキ（自店先頭固定＋競合固定順＋分母併記ウォッチ内女性シェア＋自店比 女±N）
   3. 下段テレメトリ表（0ms 数値更新＋変化主数値のみ 800ms 無彩色チント＋操作中1.5sホールド＆220ms WAAPI FLIP）
   4. PC右ペイン常駐インスペクタ（店舗ID固定ロック・↑↓/Esc/スラッシュ操作・[店舗詳細｜異常｜監査]・JIS POS条件表示）
   ========================================================================== */
(function () {
    'use strict';

    const IS_MASTER = Boolean(window.APP_CONFIG && window.APP_CONFIG.isMaster === true);
    const JST_OFFSET_MS = 9 * 3600 * 1000;
    const FUTURE_CLOCK_TOLERANCE_MS = 120 * 1000;
    const INTERACTION_HOLD_MS = 1500;
    const POLL_INTERVAL_MS = 60000;
    const CLOCK_TICK_MS = 15000;

    function parseObservedCount(val) {
        if (typeof val === 'number') {
            return (Number.isFinite(val) && val >= 0) ? Math.round(val) : null;
        }
        if (typeof val === 'string') {
            const trimmed = val.trim();
            if (!/^\d+$/.test(trimmed)) return null;
            const n = Number(trimmed);
            return (Number.isSafeInteger(n) && n >= 0) ? n : null;
        }
        return null;
    }

    function parseSignedNumber(val) {
        if (val === null || val === undefined || val === '' || typeof val === 'boolean') return null;
        const n = Number(val);
        return Number.isFinite(n) ? Math.round(n) : null;
    }

    const KOREA_KEYWORDS = ['カンナム', 'ホンデ', 'ソウル', 'GANGNAM', 'HONGDAE', 'SEOUL'];
    const CITY_KEYWORDS = {
        'City:shibuya': ['渋谷', '恵比寿'],
        'City:shinjuku': ['新宿', '歌舞伎町'],
        'City:nagoya': ['名古屋', '錦', '栄']
    };

    function escapeHtml(val) {
        return String(val == null ? '' : val)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    // Strict AGENTS.md §1 Canonical Brand Normalizer (Zero OLG / YATAKOI / bare オリエンタル)
    function normalizeBrandName(rawBrand, rawStoreName) {
        const b = String(rawBrand || '').trim().toUpperCase();
        const n = String(rawStoreName || '').trim().toUpperCase();
        if (b === 'AG' || /\bAG\b/.test(n) || n.indexOf('OLG AG') !== -1 || n.indexOf('AG ') === 0 || n.indexOf('AG渋谷') !== -1 || n.indexOf('AG新宿') !== -1 || n.indexOf('AG上野') !== -1 || n.indexOf('AG梅田') !== -1) {
            return 'ag';
        }
        if (b === 'OLG' || b === 'ORIENTAL' || b === 'オリエンタルラウンジ' || b === 'オリエンタル' || n.indexOf('OLG') !== -1 || n.indexOf('オリエンタル') !== -1) {
            return 'オリエンタルラウンジ';
        }
        if (b === 'JIS' || n.indexOf('JIS') !== -1) return 'JIS';
        if (b === 'ASOBIBAR' || n.indexOf('ASOBIBAR') !== -1 || n.indexOf('アソビバー') !== -1) return 'ASOBIBAR';
        if (b === 'YATAKOI' || b === 'ヤタコイ' || n.indexOf('YATAKOI') !== -1 || n.indexOf('ヤタコイ') !== -1) return 'ヤタコイ';
        if (b === 'CLOVERS' || n.indexOf('CLOVERS') !== -1) return 'CLOVERS';
        if (b === 'ALFA' || n.indexOf('ALFA') !== -1) return 'ALFA';
        if (b === 'XIX' || n.indexOf('XIX') !== -1) return 'XIX';
        if (b === 'THE SINGLE' || b === 'SINGLE' || n.indexOf('THE SINGLE') !== -1) return 'THE SINGLE';
        return String(rawBrand || '').trim() || '相席ラウンジ';
    }

    let _cachedMetaRef = null;
    let _metaLookupMap = null;

    function getMetaLookupMap() {
        const metaObj = window.STAFF_STORE_META || null;
        if (metaObj === _cachedMetaRef && _metaLookupMap) return _metaLookupMap;
        _cachedMetaRef = metaObj;
        const map = new Map();
        if (metaObj && typeof metaObj === 'object') {
            for (const [k, meta] of Object.entries(metaObj)) {
                if (!meta || typeof meta !== 'object') continue;
                for (const alias of [k, meta.rawName, meta.seoName, meta.fullTitle]) {
                    if (typeof alias === 'string') {
                        const norm = alias.trim();
                        if (norm && !map.has(norm)) map.set(norm, meta);
                    }
                }
            }
        }
        _metaLookupMap = map;
        return map;
    }

    function resolveStoreDisplay(store) {
        const rawLookup = String(store && (store.seo_name || store.name) || '').trim();
        const meta = getMetaLookupMap().get(rawLookup) || null;
        const brand = (meta && meta.brand) ? normalizeBrandName(meta.brand, rawLookup) : normalizeBrandName(store && store.source, rawLookup);
        let branch = (meta && meta.branch) ? String(meta.branch).trim() : rawLookup;
        branch = branch
            .replace(/^OLG\s+ag(?:（[^）]+）)?\s*/i, '')
            .replace(/^OLG\s+/i, '')
            .replace(/^オリエンタルラウンジ\s+/i, '')
            .replace(/^ag(?:（[^）]+）)?\s*/i, '')
            .replace(/^JIS(?:（[^）]+）)?\s*/i, '')
            .replace(/^ASOBIBAR(?:（[^）]+）)?\s*/i, '')
            .replace(/^XIX(?:（[^）]+）)?\s*/i, '')
            .replace(/^YATAKOI\s+/i, '')
            .replace(/^ヤタコイ\s+/i, '')
            .trim() || rawLookup;
        const fullTitle = (brand && !branch.toUpperCase().startsWith(brand.toUpperCase()))
            ? `${brand} ${branch}`
            : branch;
        const key = String(
            (meta && meta.seoName) ||
            (store && store.seo_name) ||
            (store && store.name) ||
            fullTitle
        ).trim();
        const area = String((meta && meta.area) || (store && store.ssr_area) || '').replace(/エリア$/, '').trim();
        const hours = String((meta && meta.hours) || (store && (store.spec_hours_short || store.today_hours_label)) || '').trim();
        const rawName = (meta && meta.rawName) || (store && store.name) || rawLookup;
        return { key, rawName, brand, branch, fullTitle, area, hours, region: (store && store.region) || (meta && meta.region) || '' };
    }

    function isKoreaStore(store) {
        if (!store) return false;
        if (store.region === 'Korea') return true;
        const u = String((store.name || '') + ' ' + (store.seo_name || '')).toUpperCase();
        return KOREA_KEYWORDS.some(k => u.includes(k));
    }

    function parseJstTimestampMs(tsStr) {
        if (!tsStr || typeof tsStr !== 'string') return NaN;
        const iso = tsStr.trim().replace(' ', 'T');
        if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?$/i.test(iso)) {
            return NaN;
        }
        const withTz = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(iso) ? iso : (iso + '+09:00');
        const ms = Date.parse(withTz);
        return Number.isFinite(ms) ? ms : NaN;
    }

    function extractHm(tsStr) {
        const ms = parseJstTimestampMs(tsStr);
        if (Number.isFinite(ms)) {
            return new Date(ms + JST_OFFSET_MS).toISOString().slice(11, 16);
        }
        const s = String(tsStr || '').trim();
        if (!s || s === '--:--') return '--:--';
        const part = s.includes(' ') ? s.split(' ')[1] : (s.includes('T') ? s.split('T')[1] : s);
        return (part && /^\d{2}:\d{2}/.test(part)) ? part.slice(0, 5) : '--:--';
    }

    function isAllDomesticClosed(data) {
        if (!data || !Array.isArray(data.ranking) || data.ranking.length === 0) return false;
        const dom = data.ranking.filter(s => s && typeof s === 'object' && !isKoreaStore(s));
        if (dom.length === 0) return false;
        return dom.every(s => {
            const w = parseObservedCount(s.women);
            const m = parseObservedCount(s.men);
            return w === 0 && m === 0 && s.is_open_now === false;
        });
    }

    function isDaytime10MinCadence(data, nowMs) {
        const curMs = Number.isFinite(nowMs) ? nowMs : Date.now();
        const nowJst = new Date(curMs + JST_OFFSET_MS);
        const hr = nowJst.getUTCHours();
        const min = nowJst.getUTCMinutes();
        if (hr >= 7 && hr < 17) {
            return isAllDomesticClosed(data);
        }
        if (hr === 17 && min < 15 && data && data.timestamp && isAllDomesticClosed(data)) {
            const snapMs = parseJstTimestampMs(data.timestamp);
            if (Number.isFinite(snapMs)) {
                const snapJst = new Date(snapMs + JST_OFFSET_MS);
                const sameDate = snapJst.getUTCFullYear() === nowJst.getUTCFullYear()
                    && snapJst.getUTCMonth() === nowJst.getUTCMonth()
                    && snapJst.getUTCDate() === nowJst.getUTCDate();
                if (sameDate && snapJst.getUTCHours() >= 7 && snapJst.getUTCHours() < 17) {
                    return true;
                }
            }
        }
        return false;
    }

    // Two-Clock Freshness State Machine (Parity-tested with public ssr_payload.py, never returns 'live' on !data / [] / future)
    function computeFreshnessState(data, nowMs, networkOffline) {
        const curMs = Number.isFinite(nowMs) ? nowMs : Date.now();
        if (networkOffline) {
            const lastHm = data && data.timestamp ? extractHm(data.timestamp) : '--:--';
            return { state: 'offline', ageSec: null, ageMin: null, hm: lastHm, daytime10m: false };
        }
        if (
            !data ||
            typeof data !== 'object' ||
            !Array.isArray(data.ranking) ||
            data.ranking.length === 0 ||
            data.ranking.some(s => !s || typeof s !== 'object' || Array.isArray(s))
        ) {
            return { state: 'unknown', ageSec: null, ageMin: null, hm: '--:--', daytime10m: false };
        }
        if (data.is_seed) {
            return { state: 'unknown', ageSec: null, ageMin: null, hm: extractHm(data.timestamp), daytime10m: false };
        }
        const snapMs = parseJstTimestampMs(data.timestamp);
        if (!Number.isFinite(snapMs) || (snapMs - curMs) > FUTURE_CLOCK_TOLERANCE_MS) {
            return { state: 'unknown', ageSec: null, ageMin: null, hm: '--:--', daytime10m: false };
        }
        const hm = extractHm(data.timestamp);
        const ageSec = Math.max(0, (curMs - snapMs) / 1000);
        const ageMin = Math.floor(ageSec / 60);
        const daytime10m = isDaytime10MinCadence(data, curMs);
        const delayedSec = daytime10m ? 1020 : 300;
        const haltedSec = daytime10m ? 1620 : 600;
        if (ageSec >= haltedSec) {
            return { state: 'halted', ageSec, ageMin, hm, daytime10m };
        }
        if (ageSec >= delayedSec) {
            return { state: 'delayed', ageSec, ageMin, hm, daytime10m };
        }
        return { state: 'live', ageSec, ageMin, hm, daytime10m };
    }

    function isStoreIndividuallyStale(store, freshInfo, nowMs) {
        if (!store || typeof store !== 'object') return true;
        if (parseObservedCount(store.women) === null || parseObservedCount(store.men) === null) {
            return true;
        }
        if (!freshInfo || freshInfo.state === 'halted' || freshInfo.state === 'unknown' || freshInfo.state === 'offline') {
            return true;
        }
        const curMs = Number.isFinite(nowMs) ? nowMs : Date.now();
        if (store.fetched_at != null && store.fetched_at !== '') {
            const fMs = typeof store.fetched_at === 'number'
                ? (store.fetched_at > 1e12 ? store.fetched_at : store.fetched_at * 1000)
                : parseJstTimestampMs(String(store.fetched_at));
            if (!Number.isFinite(fMs) || (fMs - curMs) > FUTURE_CLOCK_TOLERANCE_MS) {
                return true;
            }
            if (!freshInfo.daytime10m && (curMs - fMs) / 1000 >= 480) {
                return true;
            }
        }
        if (!freshInfo.daytime10m && store.age_min != null && store.age_min !== '') {
            const ageM = Number(store.age_min);
            if (!Number.isFinite(ageM) || ageM >= 8) return true;
        }
        return false;
    }

    function matchesStoreIdentity(store, candidateKey) {
        if (!store || !candidateKey) return false;
        const d = resolveStoreDisplay(store);
        return d.key === candidateKey || d.rawName === candidateKey || d.fullTitle === candidateKey || store.name === candidateKey;
    }

    // Round 2 Ruling 3: Watch-Group Female Share with mandatory denominator & strict missing/stale guard
    function computeWatchShare(watchStores, selfStoreKey, freshInfo, nowMs) {
        if (!Array.isArray(watchStores) || watchStores.length === 0) {
            return { pct: null, totalW: null, openCount: null, totalCount: 0, text: 'ウォッチ固定なし', segments: [] };
        }
        const selfStore = watchStores.find(s => matchesStoreIdentity(s, selfStoreKey)) || null;
        if (!selfStore) {
            return {
                pct: null,
                totalW: null,
                openCount: null,
                totalCount: watchStores.length,
                text: '右ペインまたはシートから「自店」を設定するとシェアを算出します',
                segments: []
            };
        }
        if (watchStores.length < 2) {
            return {
                pct: null,
                totalW: parseObservedCount(selfStore.women),
                openCount: null,
                totalCount: 1,
                text: '比較する近隣競合をピン固定してください',
                segments: []
            };
        }
        const rows = watchStores.map(s => ({
            store: s,
            disp: resolveStoreDisplay(s),
            women: parseObservedCount(s && s.women),
            men: parseObservedCount(s && s.men)
        }));
        if (rows.some(r => r.women === null || r.men === null)) {
            return {
                pct: null,
                totalW: null,
                openCount: null,
                totalCount: watchStores.length,
                text: 'ウォッチ内 女性シェア —（人数データ欠損のため算出停止）',
                segments: []
            };
        }
        const anyStale = !freshInfo
            || freshInfo.state === 'halted'
            || freshInfo.state === 'unknown'
            || freshInfo.state === 'offline'
            || watchStores.some(s => isStoreIndividuallyStale(s, freshInfo, nowMs));
        if (anyStale) {
            return {
                pct: null,
                totalW: null,
                openCount: null,
                totalCount: watchStores.length,
                text: 'ウォッチ内 女性シェア —（取得停止・遅延店を含むため算出停止）',
                segments: []
            };
        }

        let totalW = 0;
        let openCount = 0;
        rows.forEach(r => {
            totalW += r.women;
            if (r.store.is_open_now || (r.women + r.men) > 0) openCount++;
        });
        const selfRow = rows.find(r => r.store === selfStore);
        const selfW = selfRow ? selfRow.women : 0;
        if (!Number.isSafeInteger(totalW) || totalW === 0) {
            return {
                pct: null,
                totalW: 0,
                openCount,
                totalCount: watchStores.length,
                text: `ウォッチ内 女性シェア —（${watchStores.length}店計 女0名・営業中 ${openCount}/${watchStores.length}店）`,
                segments: []
            };
        }
        // True proportional widthPct (0-woman store gets 0% width; sum never exceeds 100%)
        const segments = rows.map(r => ({
            key: r.disp.key,
            isSelf: r.store === selfStore,
            widthPct: (r.women / totalW) * 100
        }));
        if (totalW < 10) {
            return {
                pct: null,
                totalW,
                openCount,
                totalCount: watchStores.length,
                text: `ウォッチ内 女 ${selfW}/${totalW}名（${watchStores.length}店計・営業中 ${openCount}/${watchStores.length}店）`,
                segments
            };
        }
        const pct = Math.round((selfW / totalW) * 100);
        return {
            pct,
            totalW,
            openCount,
            totalCount: watchStores.length,
            text: `ウォッチ内 女性シェア ${pct}%（${watchStores.length}店計 女${totalW}名・営業中 ${openCount}/${watchStores.length}店）`,
            segments
        };
    }

    // =======================================================================
    // Live Controller State
    // =======================================================================
    const state = {
        data: window.INITIAL_STATUS_DATA || null,
        networkOffline: false,
        fetchGen: 0,
        areaFilter: 'All',
        sortBy: 'women', // 'women' | 'men' | 'gap' | 'momentum' | 'usual' | 'forecast'
        sortDir: 'desc', // 'desc' | 'asc'
        search: '',
        viewMode: 'table', // 'table' | 'cards'
        showEvents: false, // Positive logic, default false in staff mode
        selfStoreKey: '',
        pinnedKeys: [],
        selectedStoreKey: '',
        inspectorTab: 'store', // 'store' | 'alerts' | 'audit'
        inspectorWeekday: '',
        analysisCache: Object.create(null),
        analysisInFlight: Object.create(null),
        eventsList: null,
        prevCountsByKey: Object.create(null),
        changedCellsByKey: Object.create(null),
        heldLowerOrderKeys: null,
        hasPendingOrderDrift: false,
        lastInteractionAt: 0,
        pointerDownActive: false,
        pointerDownRowKey: ''
    };

    function loadSavedPreferences() {
        try {
            state.selfStoreKey = String(localStorage.getItem('aiseki_staff_self_store') || '').trim();
            const rawPins = localStorage.getItem('olg_pinned_stores');
            const parsed = rawPins ? JSON.parse(rawPins) : [];
            if (Array.isArray(parsed)) {
                state.pinnedKeys = Array.from(new Set(parsed.map(v => String(v || '').trim()).filter(Boolean)));
            }
            state.viewMode = localStorage.getItem('aiseki_staff_view_mode') === 'cards' ? 'cards' : 'table';
            state.showEvents = localStorage.getItem('aiseki_staff_show_events') === '1';
            const savedArea = localStorage.getItem('aiseki_staff_region');
            if (savedArea) state.areaFilter = savedArea;
        } catch (e) {}
    }

    function savePins() {
        try {
            localStorage.setItem('olg_pinned_stores', JSON.stringify(state.pinnedKeys));
        } catch (e) {}
    }

    function isInteractionHoldActive() {
        if (state.pointerDownActive) return true;
        const dd = document.getElementById('staff-dropdown-menu');
        if (dd && !dd.classList.contains('hidden')) return true;
        if (document.activeElement && document.activeElement.tagName === 'INPUT') return true;
        return (Date.now() - state.lastInteractionAt) < INTERACTION_HOLD_MS;
    }

    function matchesAreaFilter(store, filterVal) {
        if (!filterVal || filterVal === 'All') return true;
        const disp = resolveStoreDisplay(store);
        const reg = disp.region || '';
        const text = `${disp.fullTitle} ${disp.area} ${store.name || ''}`;
        if (filterVal === 'Korea') return isKoreaStore(store);
        if (isKoreaStore(store)) return false;
        if (CITY_KEYWORDS[filterVal]) {
            return CITY_KEYWORDS[filterVal].some(kw => text.includes(kw));
        }
        if (filterVal === 'Kanto' || filterVal === 'Kinki' || filterVal === 'Kyushu') {
            return reg === filterVal;
        }
        if (filterVal === 'OtherDomestic') {
            return ['Hokkaido', 'Tohoku', 'Chubu', 'Chugoku', 'Shikoku'].includes(reg);
        }
        return reg === filterVal;
    }

    function computeSortedAllStores(stores) {
        const list = Array.isArray(stores) ? [...stores] : [];
        const dirMul = state.sortDir === 'asc' ? -1 : 1;
        const forecastVal = s => {
            const fc = s && s.forecast_60m;
            return (fc && fc.pred_60m_wpct != null && Number.isFinite(Number(fc.pred_60m_wpct)))
                ? Number(fc.pred_60m_wpct)
                : -9999;
        };
        const usualVal = s => {
            const u = parseSignedNumber(s && s.usual_w_diff);
            return u === null ? -9999 : u;
        };
        list.sort((a, b) => {
            const aw = Math.max(0, Number(a.women || 0));
            const am = Math.max(0, Number(a.men || 0));
            const bw = Math.max(0, Number(b.women || 0));
            const bm = Math.max(0, Number(b.men || 0));
            let cmp = 0;
            if (state.sortBy === 'men') cmp = (bm - am) || (bw - aw);
            else if (state.sortBy === 'gap') cmp = ((bw - bm) - (aw - am)) || (bw - aw);
            else if (state.sortBy === 'momentum') {
                const ad = Number(a.women_diff || 0);
                const bd = Number(b.women_diff || 0);
                cmp = (bd - ad) || (bw - aw);
            } else if (state.sortBy === 'usual') {
                const au = usualVal(a);
                const bu = usualVal(b);
                if (au === -9999 && bu !== -9999) return 1;
                if (bu === -9999 && au !== -9999) return -1;
                cmp = (bu - au) || (bw - aw);
            } else if (state.sortBy === 'forecast') {
                const af = forecastVal(a);
                const bf = forecastVal(b);
                if (af === -9999 && bf !== -9999) return 1;
                if (bf === -9999 && af !== -9999) return -1;
                cmp = (bf - af) || (bw - aw);
            } else {
                cmp = (bw - aw) || (bm - am);
            }
            return cmp * dirMul;
        });
        const rankMap = Object.create(null);
        list.forEach((s, idx) => {
            rankMap[resolveStoreDisplay(s).key] = idx + 1;
        });
        return { sorted: list, rankMap };
    }

    function formatSigned(val, suffix) {
        if (val == null || val === '' || !Number.isFinite(Number(val))) return '—';
        const n = Math.round(Number(val));
        const unit = suffix || '';
        if (n > 0) return `+${n}${unit}`;
        if (n < 0) return `${n}${unit}`;
        return `±0${unit}`;
    }

    function formatForecastShort(store, stale) {
        if (stale || !store) return '—';
        const fc = store.forecast_60m;
        if (fc && fc.pred_60m_wpct != null && Number.isFinite(Number(fc.pred_60m_wpct))) {
            const pct = Math.round(Number(fc.pred_60m_wpct));
            const delta = Number(fc.pred_delta_pt || 0);
            const trend = delta >= 3 ? ' ↗' : (delta <= -3 ? ' ↘' : ' 安定');
            return `女${pct}%${trend}`;
        }
        return '—';
    }

    function buildRowElement(store, rankNum, isWatchRow, selfStore, freshInfo, nowMs, isRankDrifted) {
        const disp = resolveStoreDisplay(store);
        const isSelf = matchesStoreIdentity(store, state.selfStoreKey);
        const isPinned = isSelf || state.pinnedKeys.some(k => matchesStoreIdentity(store, k));
        const isSelected = matchesStoreIdentity(store, state.selectedStoreKey);
        const stale = isStoreIndividuallyStale(store, freshInfo, nowMs);

        const wObs = parseObservedCount(store.women);
        const mObs = parseObservedCount(store.men);
        const hasCounts = wObs !== null && mObs !== null;
        const w = hasCounts ? wObs : 0;
        const m = hasCounts ? mObs : 0;
        const tot = hasCounts ? (w + m) : 0;
        const gap = hasCounts ? (w - m) : 0;
        const wPct = (hasCounts && tot > 0) ? Math.round((w / tot) * 100) : 0;
        const mPct = (hasCounts && tot > 0) ? (100 - wPct) : 0;

        const wDiffNum = parseSignedNumber(store.women_diff);
        const mDiffNum = parseSignedNumber(store.men_diff);
        const usualNum = parseSignedNumber(store.usual_w_diff);
        const wDiffTxt = (stale || !hasCounts || wDiffNum === null) ? '—' : formatSigned(wDiffNum);
        const mDiffTxt = (stale || !hasCounts || mDiffNum === null) ? '—' : formatSigned(mDiffNum);
        const usualTxt = (stale || !hasCounts || tot === 0 || usualNum === null) ? '—' : formatSigned(usualNum, '名');
        const forecastTxt = formatForecastShort(store, stale || !hasCounts);
        const gapTxt = !hasCounts
            ? '—'
            : ((tot === 0 && !store.is_open_now)
                ? '時間外'
                : (gap > 0 ? `女+${gap}` : (gap < 0 ? `男+${Math.abs(gap)}` : '同数')));

        let rivalChipHtml = '';
        const selfWObs = selfStore ? parseObservedCount(selfStore.women) : null;
        if (isWatchRow && !isSelf && selfStore && hasCounts && selfWObs !== null && !stale && !isStoreIndividuallyStale(selfStore, freshInfo, nowMs)) {
            rivalChipHtml = `<span class="sp-inline-chip sp-pc-chip">自店比 女${formatSigned(w - selfWObs)}</span>`;
        }

        const selfTagHtml = isSelf ? '<span class="sp-self-tag">自店</span>' : '';
        const jisPosHtml = (!stale && store.source_kind === 'jis_pos' && store.jis_wait_m_grp != null)
            ? `<span class="sp-inline-chip sp-pc-chip">POS男待 ${Math.max(0, Number(store.jis_wait_m_grp))}組</span>`
            : '';
        const staleChipHtml = (stale && freshInfo.state !== 'halted')
            ? `<span class="sp-inline-chip is-stale-chip sp-pc-chip">${escapeHtml(store.freshness_short || '取得遅延')}</span>`
            : '';
        const eventChipHtml = (state.showEvents && store.ssr_event_badge)
            ? `<span class="sp-inline-chip sp-pc-chip" title="${escapeHtml(store.ssr_event_title || '')}">${escapeHtml(store.ssr_event_badge)}</span>`
            : '';

        const chg = (!stale && state.changedCellsByKey[disp.key]) || {};
        const showAreaSub = disp.area && !disp.branch.includes(disp.area);

        // Mobile 2nd line (strictly 3 aligned columns, zero mid-brand truncation)
        const mSubLeft = isWatchRow
            ? `${disp.brand}${usualTxt !== '—' ? ' · 普段' + usualTxt : ''}`
            : `${disp.brand}${(state.areaFilter === 'All' && disp.area) ? ' · ' + disp.area : (usualTxt !== '—' ? ' · 普段' + usualTxt : '')}`;
        const mSubMid = stale ? '15分 —' : `15分 ${wDiffTxt}/${mDiffTxt}`;
        let mSubRight = forecastTxt;
        if (isWatchRow && !isSelf && selfStore && !stale && !isStoreIndividuallyStale(selfStore, freshInfo, nowMs)) {
            mSubRight = `自店比 女${formatSigned(w - Math.max(0, Number(selfStore.women || 0)))}`;
        }

        const row = document.createElement('div');
        row.className = 'ranking-item'
            + (isWatchRow ? ' pinned-item' : '')
            + (isSelf ? ' is-self-row' : '')
            + (isSelected ? ' is-inspector-selected' : '')
            + (stale ? ' is-store-stale' : '')
            + (isRankDrifted ? ' is-rank-drifted' : '');
        row.setAttribute('data-store', disp.key);
        row.setAttribute('data-raw-name', disp.rawName);
        row.setAttribute('data-region', disp.region);
        row.setAttribute('data-area', disp.area);
        row.setAttribute('tabindex', '0');

        row.innerHTML = `
            <div class="sp-pin-cell">
                <button type="button" class="pin-btn${isPinned ? ' active' : ''}" data-pin-store="${escapeHtml(disp.key)}" aria-label="ウォッチ固定（${escapeHtml(disp.fullTitle)}）" aria-pressed="${isPinned ? 'true' : 'false'}" title="ウォッチデッキに固定">
                    <svg class="star-icon" width="16" height="16" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                        <polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"></polygon>
                    </svg>
                </button>
            </div>
            <div class="rank-badge">${String(rankNum || 0).padStart(2, '0')}</div>
            <div class="store-info">
                <div class="store-title-row">
                    ${selfTagHtml}
                    <h3 class="store-name">${escapeHtml(disp.fullTitle)}</h3>
                </div>
                <p class="plan2-card-sub">${showAreaSub ? escapeHtml(disp.area) : ''}</p>
                ${rivalChipHtml}
                ${jisPosHtml}
                ${staleChipHtml}
                ${eventChipHtml}
            </div>
            <div class="stats-group${(!hasCounts || tot === 0) ? ' is-zero-total' : ''}">
                <div class="stat ladies${chg.w ? ' is-cell-tinted' : ''}">
                    <span class="label">女性</span>
                    <span class="count">${wObs !== null ? wObs : '—'}</span>
                    <span class="stat-diff">${escapeHtml(wDiffTxt)}</span>
                </div>
                <div class="stat men${chg.m ? ' is-cell-tinted' : ''}">
                    <span class="label">男性</span>
                    <span class="count">${mObs !== null ? mObs : '—'}</span>
                    <span class="stat-diff">${escapeHtml(mDiffTxt)}</span>
                </div>
                <span class="slim-gap-chip">${escapeHtml(gapTxt)}</span>
            </div>
            <div class="sp-col-usual">${escapeHtml(usualTxt)}</div>
            <div class="sp-col-forecast">${escapeHtml(forecastTxt)}</div>
            <div class="occupancy-bar${tot === 0 ? ' is-empty' : ''}">
                <div class="bar-fill-ladies" style="width:${wPct}%"></div>
                <div class="bar-fill-men" style="width:${mPct}%"></div>
            </div>
            <div class="sp-mobile-subline">
                <span class="sp-msub-left">${escapeHtml(mSubLeft)}</span>
                <span class="sp-msub-mid">${escapeHtml(mSubMid)}</span>
                <span class="sp-msub-right">${escapeHtml(mSubRight)}</span>
            </div>
        `;
        return row;
    }

    function syncFreshnessUI(freshInfo) {
        const chip = document.getElementById('staff-fresh-chip');
        const dot = document.getElementById('staff-fresh-dot');
        const txt = document.getElementById('staff-fresh-text');
        const haltBanner = document.getElementById('staff-halt-banner');
        const haltText = document.getElementById('staff-halt-text');
        const isHaltedOrBad = freshInfo.state === 'halted' || freshInfo.state === 'offline' || freshInfo.state === 'unknown';

        document.body.classList.toggle('is-global-halted', isHaltedOrBad);

        if (chip && txt) {
            chip.setAttribute('data-stale', freshInfo.state);
            if (freshInfo.state === 'live') {
                chip.classList.remove('is-stale');
                if (dot) dot.classList.toggle('hidden', freshInfo.daytime10m);
                txt.textContent = freshInfo.daytime10m
                    ? `営業前 · ${freshInfo.hm} 観測`
                    : `${freshInfo.hm} 観測`;
            } else if (freshInfo.state === 'delayed') {
                chip.classList.add('is-stale');
                if (dot) dot.classList.remove('hidden');
                txt.textContent = freshInfo.ageMin != null
                    ? `観測 ${freshInfo.ageMin}分前（遅延）`
                    : `${freshInfo.hm} 遅延`;
            } else if (freshInfo.state === 'offline') {
                chip.classList.add('is-stale');
                if (dot) dot.classList.remove('hidden');
                txt.textContent = `通信断 · 最終 ${freshInfo.hm}`;
            } else if (freshInfo.state === 'unknown') {
                chip.classList.add('is-stale');
                if (dot) dot.classList.add('hidden');
                txt.textContent = '鮮度不明';
            } else {
                chip.classList.add('is-stale');
                if (dot) dot.classList.remove('hidden');
                txt.textContent = `${freshInfo.hm} 停止中`;
            }
        }

        if (haltBanner) {
            const showBanner = freshInfo.state === 'halted' || freshInfo.state === 'offline';
            haltBanner.classList.toggle('hidden', !showBanner);
            if (showBanner && haltText) {
                haltText.textContent = freshInfo.state === 'offline'
                    ? `通信が途切れています（最終観測 ${freshInfo.hm}）。再接続まで派生予測・シェア算出を停止しています。`
                    : `データ取得が10分以上停止しています（最終観測 ${freshInfo.hm}）。誤判断防止のため、15分純増減・60分予測・シェア算出を停止しています。`;
            }
        }
    }

    function renderWorkspace(options) {
        const opts = options || {};
        const allowFlip = Boolean(opts.allowFlip);
        const nowMs = Date.now();
        const freshInfo = computeFreshnessState(state.data, nowMs, state.networkOffline);
        syncFreshnessUI(freshInfo);

        const stores = (state.data && Array.isArray(state.data.ranking)) ? state.data.ranking : [];
        const { sorted, rankMap } = computeSortedAllStores(stores);

        const byKey = Object.create(null);
        stores.forEach(s => {
            const disp = resolveStoreDisplay(s);
            byKey[disp.key] = s;
            byKey[disp.rawName] = s;
            byKey[disp.fullTitle] = s;
        });

        // Initial selection rule (Round 2 Ruling 4): Self store if valid, else initial #1 store, locked by Store ID!
        if (!state.selectedStoreKey || !byKey[state.selectedStoreKey]) {
            if (state.selfStoreKey && byKey[state.selfStoreKey]) {
                state.selectedStoreKey = resolveStoreDisplay(byKey[state.selfStoreKey]).key;
            } else if (sorted.length > 0) {
                state.selectedStoreKey = resolveStoreDisplay(sorted[0]).key;
            }
        }

        // Build Watch Deck in fixed user order (Self store ALWAYS first)
        const watchOrderKeys = [];
        if (state.selfStoreKey && byKey[state.selfStoreKey]) {
            watchOrderKeys.push(resolveStoreDisplay(byKey[state.selfStoreKey]).key);
        }
        state.pinnedKeys.forEach(k => {
            const st = byKey[k];
            if (st) {
                const ck = resolveStoreDisplay(st).key;
                if (!watchOrderKeys.includes(ck)) watchOrderKeys.push(ck);
            }
        });
        const watchStores = watchOrderKeys.map(k => byKey[k]).filter(Boolean);
        const watchKeySet = new Set(watchOrderKeys);
        const selfStore = (state.selfStoreKey && byKey[state.selfStoreKey]) || null;

        // Render Watch Deck
        const pinContainer = document.getElementById('pinned-list-container');
        const pinListEl = document.getElementById('pinned-list');
        const emptyGuide = document.getElementById('watch-empty-guide');
        const shareEl = document.getElementById('watch-share-summary');
        const shareBarEl = document.getElementById('watch-share-bar');

        if (pinContainer && pinListEl) {
            if (watchStores.length > 0) {
                pinContainer.classList.remove('hidden');
                if (emptyGuide) emptyGuide.classList.add('hidden');
                const share = computeWatchShare(watchStores, state.selfStoreKey, freshInfo, nowMs);
                if (shareEl) shareEl.textContent = share.text;
                if (shareBarEl) {
                    shareBarEl.innerHTML = share.segments.length > 0
                        ? share.segments.map(seg => `<div class="sp-watch-seg${seg.isSelf ? ' is-self' : ''}" style="width:${seg.widthPct}%"></div>`).join('')
                        : '';
                }
                const fragP = document.createDocumentFragment();
                watchStores.forEach(s => {
                    const ck = resolveStoreDisplay(s).key;
                    fragP.appendChild(buildRowElement(s, rankMap[ck] || 0, true, selfStore, freshInfo, nowMs, false));
                });
                pinListEl.replaceChildren(fragP);
            } else {
                pinContainer.classList.add('hidden');
                pinListEl.replaceChildren();
                if (emptyGuide) emptyGuide.classList.remove('hidden');
            }
        }

        // Filter lower list (excludes watchStores to avoid duplicate rows)
        const q = state.search.trim().toLowerCase();
        let lowerStores = sorted.filter(s => {
            const disp = resolveStoreDisplay(s);
            if (watchKeySet.has(disp.key)) return false;
            if (!matchesAreaFilter(s, state.areaFilter)) return false;
            if (q) {
                const hay = `${disp.fullTitle} ${disp.area} ${s.name || ''}`.toLowerCase();
                if (!hay.includes(q)) return false;
            }
            return true;
        });

        const idealOrderKeys = lowerStores.map(s => resolveStoreDisplay(s).key);
        let driftedSet = new Set();

        // Interaction Hold check on background 60s poll
        if (opts.fromBackgroundPoll && isInteractionHoldActive() && state.heldLowerOrderKeys && state.heldLowerOrderKeys.length > 0) {
            const orderChanged = idealOrderKeys.length === state.heldLowerOrderKeys.length
                && idealOrderKeys.some((k, idx) => k !== state.heldLowerOrderKeys[idx]);
            if (orderChanged) {
                state.hasPendingOrderDrift = true;
                const posMap = new Map(state.heldLowerOrderKeys.map((k, idx) => [k, idx]));
                lowerStores.sort((a, b) => {
                    const ka = resolveStoreDisplay(a).key;
                    const kb = resolveStoreDisplay(b).key;
                    const pa = posMap.has(ka) ? posMap.get(ka) : 9999;
                    const pb = posMap.has(kb) ? posMap.get(kb) : 9999;
                    return pa - pb;
                });
                lowerStores.forEach((s, idx) => {
                    const ck = resolveStoreDisplay(s).key;
                    if (idealOrderKeys[idx] !== ck) driftedSet.add(ck);
                });
            } else {
                state.heldLowerOrderKeys = idealOrderKeys;
                state.hasPendingOrderDrift = false;
            }
        } else {
            state.heldLowerOrderKeys = idealOrderKeys;
            state.hasPendingOrderDrift = false;
        }

        const holdBar = document.getElementById('staff-hold-bar');
        if (holdBar) holdBar.classList.toggle('hidden', !state.hasPendingOrderDrift);

        // Read old row tops for 220ms WAAPI FLIP (only on lower list when idle & reduced-motion off)
        const rListEl = document.getElementById('ranking-list');
        const oldTops = new Map();
        const canFlip = allowFlip
            && !state.hasPendingOrderDrift
            && state.viewMode === 'table'
            && document.visibilityState === 'visible'
            && !(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);

        if (canFlip && rListEl) {
            const vh = window.innerHeight || 900;
            rListEl.querySelectorAll('.ranking-item').forEach(el => {
                const rect = el.getBoundingClientRect();
                if (rect.bottom >= -80 && rect.top <= vh + 120) {
                    oldTops.set(el.getAttribute('data-store'), rect.top);
                }
            });
        }

        if (rListEl) {
            const fragR = document.createDocumentFragment();
            if (lowerStores.length === 0) {
                const emptyDiv = document.createElement('div');
                emptyDiv.style.padding = '24px 16px';
                emptyDiv.style.textAlign = 'center';
                emptyDiv.style.color = 'var(--sub)';
                emptyDiv.textContent = '条件に一致する店舗がありません';
                fragR.appendChild(emptyDiv);
            } else {
                lowerStores.forEach(s => {
                    const ck = resolveStoreDisplay(s).key;
                    fragR.appendChild(buildRowElement(s, rankMap[ck] || 0, false, selfStore, freshInfo, nowMs, driftedSet.has(ck)));
                });
            }
            rListEl.replaceChildren(fragR);

            if (canFlip && oldTops.size > 0) {
                const vh = window.innerHeight || 900;
                const moves = [];
                rListEl.querySelectorAll('.ranking-item').forEach(el => {
                    const ck = el.getAttribute('data-store');
                    if (!oldTops.has(ck)) return;
                    const rect = el.getBoundingClientRect();
                    if (rect.bottom < -80 || rect.top > vh + 120) return;
                    const dy = oldTops.get(ck) - rect.top;
                    if (Math.abs(dy) > 1 && typeof el.animate === 'function') {
                        moves.push({ el, dy });
                    }
                });
                moves.forEach(({ el, dy }) => {
                    el.animate(
                        [{ transform: `translateY(${dy}px)` }, { transform: 'translateY(0)' }],
                        { duration: 220, easing: 'cubic-bezier(0.32, 0.72, 0, 1)' }
                    );
                });
            }
        }

        // Heading & Activity Monitor Summary Footer
        const lowerHeading = document.getElementById('lower-list-heading');
        if (lowerHeading) {
            lowerHeading.textContent = state.areaFilter === 'All'
                ? `全国一覧 (${lowerStores.length}店)`
                : `絞り込み一覧 (${lowerStores.length}店)`;
        }

        const visibleStores = [...watchStores, ...lowerStores];
        const sumW = visibleStores.reduce((acc, s) => acc + Math.max(0, Number(s.women || 0)), 0);
        const sumM = visibleStores.reduce((acc, s) => acc + Math.max(0, Number(s.men || 0)), 0);
        const sumPct = (sumW + sumM) > 0 ? Math.round((sumW / (sumW + sumM)) * 100) : 0;
        const cntEl = document.getElementById('summary-store-count');
        const totEl = document.getElementById('summary-headcount-totals');
        if (cntEl) cntEl.textContent = `表示 ${visibleStores.length}店舗（ウォッチ ${watchStores.length}店 ＋ 一覧 ${lowerStores.length}店）`;
        if (totEl) totEl.textContent = `合計 女 ${sumW}名 : 男 ${sumM}名（女性比 ${sumPct}%）`;

        renderRightInspector(stores, freshInfo, nowMs);
        refreshOpenMobileSheetIfVisible();
    }

    // =======================================================================
    // Right-Pane Live Inspector (Store Telemetry + Anomaly Feed + Master Audit)
    // =======================================================================
    function getJstWeekdayKey() {
        const jst = new Date(Date.now() + JST_OFFSET_MS);
        let d = jst.getUTCDay();
        if (jst.getUTCHours() < 7) d = (d + 6) % 7;
        return ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'][d];
    }

    function ensureStoreAnalysisLoaded(rawName, storeKey) {
        if (!rawName) return;
        const cached = state.analysisCache[rawName];
        if (cached && (Date.now() - cached.ts) < 180000) return;
        if (state.analysisInFlight[rawName]) return;
        state.analysisInFlight[rawName] = true;
        fetch('/api/analysis/' + encodeURIComponent(rawName), { cache: 'no-store' })
            .then(r => r.ok ? r.json() : null)
            .then(d => {
                delete state.analysisInFlight[rawName];
                if (d && !d.error) {
                    state.analysisCache[rawName] = { data: d, ts: Date.now() };
                    if (state.selectedStoreKey === storeKey) {
                        const freshInfo = computeFreshnessState(state.data, Date.now(), state.networkOffline);
                        renderRightInspector((state.data && state.data.ranking) || [], freshInfo, Date.now());
                        refreshOpenMobileSheetIfVisible();
                    }
                }
            })
            .catch(() => {
                delete state.analysisInFlight[rawName];
            });
    }

    function buildHourlyWaveformSvg(analysisData, activeDayKey, liveW, liveM, stale) {
        if (!analysisData || (!analysisData.hourly_by_weekday && !analysisData.hourly)) {
            return '<p class="sp-insp-meta" style="margin:8px 0 2px;">時間帯別実測ログを読み込み中...</p>';
        }
        const wMap = (analysisData.hourly_by_weekday && analysisData.hourly_by_weekday[activeDayKey]) || analysisData.hourly || {};
        const mMap = (analysisData.hourly_men_by_weekday && analysisData.hourly_men_by_weekday[activeDayKey]) || analysisData.hourly_men || {};
        const hours = [18, 19, 20, 21, 22, 23, 0, 1, 2, 3];
        const wSeries = hours.map(h => Math.max(0, Number(wMap[h] || 0)));
        const mSeries = hours.map(h => Math.max(0, Number(mMap[h] || 0)));
        if (!wSeries.some(v => v > 0) && !mSeries.some(v => v > 0)) {
            return '<p class="sp-insp-meta" style="margin:8px 0 2px;">この曜日の時間帯ログを蓄積中です</p>';
        }

        const maxVal = Math.max(25, ...wSeries, ...mSeries);
        const svgW = 320, svgH = 122, padL = 22, padR = 38, padT = 12, padB = 22;
        const plotW = svgW - padL - padR;
        const plotH = svgH - padT - padB;
        const xAt = i => padL + (i / (hours.length - 1)) * plotW;
        const yAt = v => padT + plotH - (v / maxVal) * plotH;

        const ptsW = wSeries.map((v, i) => `${xAt(i).toFixed(1)},${yAt(v).toFixed(1)}`).join(' ');
        const ptsM = mSeries.map((v, i) => `${xAt(i).toFixed(1)},${yAt(v).toFixed(1)}`).join(' ');
        const strokeW = stale ? 'var(--sub)' : 'var(--rose)';
        const strokeM = stale ? 'var(--sub)' : 'var(--blue)';
        const lastX = xAt(hours.length - 1);
        const lastYW = yAt(wSeries[hours.length - 1]);
        const lastYM = yAt(mSeries[hours.length - 1]);

        const xLabels = [0, 2, 4, 6, 9].map(idx =>
            `<text x="${xAt(idx).toFixed(1)}" y="${svgH - 4}" text-anchor="middle" font-size="12" fill="var(--sub)">${hours[idx]}時</text>`
        ).join('');

        return `
            <svg viewBox="0 0 ${svgW} ${svgH}" style="width:100%;height:auto;display:block;margin-top:6px;" role="img" aria-label="時間帯別男女平均推移">
                <line x1="${padL}" y1="${padT + plotH}" x2="${padL + plotW}" y2="${padT + plotH}" stroke="var(--sp-hairline)" stroke-width="1" />
                <line x1="${padL}" y1="${(padT + plotH / 2).toFixed(1)}" x2="${padL + plotW}" y2="${(padT + plotH / 2).toFixed(1)}" stroke="var(--sp-hairline)" stroke-dasharray="3 3" stroke-width="1" />
                <polyline fill="none" stroke="${strokeM}" stroke-dasharray="5 2" stroke-width="2" points="${ptsM}" />
                <polyline fill="none" stroke="${strokeW}" stroke-width="2.4" points="${ptsW}" />
                <circle cx="${lastX.toFixed(1)}" cy="${lastYW.toFixed(1)}" r="3" fill="${strokeW}" />
                <circle cx="${lastX.toFixed(1)}" cy="${lastYM.toFixed(1)}" r="2.8" fill="${strokeM}" />
                <text x="${(lastX + 5).toFixed(1)}" y="${Math.min(lastYW + 4, lastYM - 6).toFixed(1)}" font-size="12" font-weight="700" fill="${strokeW}">女</text>
                <text x="${(lastX + 5).toFixed(1)}" y="${Math.max(lastYM + 4, lastYW + 13).toFixed(1)}" font-size="12" font-weight="700" fill="${strokeM}">男</text>
                ${xLabels}
            </svg>
        `;
    }

    function buildStoreDetailCardHtml(store, allStores, freshInfo, nowMs, isMobileSheet) {
        const disp = resolveStoreDisplay(store);
        const stale = isStoreIndividuallyStale(store, freshInfo, nowMs);
        const isSelf = matchesStoreIdentity(store, state.selfStoreKey);
        const wObs = parseObservedCount(store.women);
        const mObs = parseObservedCount(store.men);
        const hasCounts = wObs !== null && mObs !== null;
        const w = hasCounts ? wObs : 0;
        const m = hasCounts ? mObs : 0;
        const tot = hasCounts ? (w + m) : 0;
        const wPct = (hasCounts && tot > 0) ? Math.round((w / tot) * 100) : 0;
        const mPct = (hasCounts && tot > 0) ? (100 - wPct) : 0;
        const gap = hasCounts ? (w - m) : 0;
        const gapTxt = !hasCounts ? '—' : (gap > 0 ? `女+${gap}` : (gap < 0 ? `男+${Math.abs(gap)}` : '同数'));

        // Same-area objective female share (separated from Watch Deck share per Ruling 3)
        const sameArea = disp.area
            ? allStores.filter(s => resolveStoreDisplay(s).area === disp.area)
            : [];
        let areaShareTxt = '—';
        if (hasCounts && sameArea.length >= 2 && !stale && !sameArea.some(s => isStoreIndividuallyStale(s, freshInfo, nowMs))) {
            const areaW = sameArea.reduce((acc, s) => acc + (parseObservedCount(s.women) || 0), 0);
            if (areaW >= 10) {
                areaShareTxt = `${Math.round((w / areaW) * 100)}%（${disp.area} ${sameArea.length}店計 女${areaW}名）`;
            } else if (areaW > 0) {
                areaShareTxt = `女 ${w}/${areaW}名（${disp.area} ${sameArea.length}店計）`;
            }
        }

        // Ruling 4 Condition 6: JIS POS wait block shown ONLY for JIS POS stores
        const jisPosHtml = (store.source_kind === 'jis_pos' && store.jis_wait_m_grp != null) ? `
            <div class="sp-insp-card" style="margin-top:10px;">
                <div class="sp-kv-row">
                    <strong>JIS（ジス）公式POS実測待ち</strong>
                    <span class="tabular" style="font-weight:800;">${stale ? '—' : `男性 ${Math.max(0, Number(store.jis_wait_m_grp))}組${store.jis_wait_w_grp != null ? ' / 女性 ' + Math.max(0, Number(store.jis_wait_w_grp)) + '組' : ''}`}</span>
                </div>
            </div>
        ` : '';

        const activeDay = state.inspectorWeekday || getJstWeekdayKey();
        const dayDefs = [['Mon', '月'], ['Tue', '火'], ['Wed', '水'], ['Thu', '木'], ['Fri', '金'], ['Sat', '土'], ['Sun', '日']];
        const dayBtns = dayDefs.map(([dk, dl]) =>
            `<button type="button" class="sp-day-btn${activeDay === dk ? ' active' : ''}" data-insp-day="${dk}">${dl}</button>`
        ).join('');
        const cachedAna = state.analysisCache[disp.rawName] && state.analysisCache[disp.rawName].data;

        return `
            <div class="sp-insp-head">
                <div>
                    <div class="sp-insp-meta">${escapeHtml(disp.area || '国内')}${disp.hours ? ' · 営業 ' + escapeHtml(disp.hours) : ''}</div>
                    <h3 class="sp-insp-title">${escapeHtml(disp.fullTitle)}</h3>
                </div>
                <div style="display:flex;gap:6px;align-items:center;">
                    <button type="button" class="sp-self-set-btn${isSelf ? ' is-active' : ''}" data-set-self="${escapeHtml(disp.key)}">
                        ${isSelf ? '✓ 自店' : '自店に設定'}
                    </button>
                    ${isMobileSheet ? '<button type="button" class="close-btn-pill" data-close-mobile-sheet="1">閉じる</button>' : ''}
                </div>
            </div>

            <div class="sp-insp-card tabular" style="margin-top:10px;">
                <div class="sp-insp-counts">
                    <div>
                        <div class="sp-insp-lbl">女性実測 (15分)</div>
                        <div style="display:flex;align-items:baseline;gap:6px;">
                            <span class="sp-insp-big is-w${stale ? ' is-stale-num' : ''}">${wObs !== null ? wObs : '—'}</span>
                            <span class="sp-insp-meta">${(stale || !hasCounts) ? '—' : escapeHtml(formatSigned(parseSignedNumber(store.women_diff)))}</span>
                        </div>
                    </div>
                    <div>
                        <div class="sp-insp-lbl">男性実測 (15分)</div>
                        <div style="display:flex;align-items:baseline;gap:6px;">
                            <span class="sp-insp-big is-m${stale ? ' is-stale-num' : ''}">${mObs !== null ? mObs : '—'}</span>
                            <span class="sp-insp-meta">${(stale || !hasCounts) ? '—' : escapeHtml(formatSigned(parseSignedNumber(store.men_diff)))}</span>
                        </div>
                    </div>
                    <div style="text-align:right;">
                        <div class="sp-insp-lbl">男女差・比率</div>
                        <div style="font-size:14px;font-weight:800;">${escapeHtml(gapTxt)}${(hasCounts && tot > 0) ? ` (${wPct}%)` : ''}</div>
                    </div>
                </div>
                <div class="sp-insp-bar">
                    <div style="width:${tot > 0 ? wPct : 0}%;background:${stale ? 'var(--sub)' : 'var(--rose)'};"></div>
                    <div style="width:${tot > 0 ? mPct : 0}%;background:${stale ? 'var(--sub)' : 'var(--blue)'};"></div>
                </div>
            </div>

            <div class="sp-insp-card" style="margin-top:10px;">
                <strong style="font-size:12px;display:block;">曜日・時間帯平均推移</strong>
                <div class="sp-day-strip">${dayBtns}</div>
                ${buildHourlyWaveformSvg(cachedAna, activeDay, w, m, stale)}
            </div>

            <div class="sp-insp-card tabular" style="margin-top:10px;">
                <div class="sp-kv-row">
                    <span class="sp-insp-meta">同曜日普段比</span>
                    <strong>${(stale || tot === 0 || store.usual_w_diff == null) ? '—' : ('女 ' + escapeHtml(formatSigned(store.usual_w_diff, '名')))}</strong>
                </div>
                <div class="sp-kv-row">
                    <span class="sp-insp-meta">60分後予測</span>
                    <strong>${escapeHtml(formatForecastShort(store, stale))}</strong>
                </div>
                <div class="sp-kv-row">
                    <span class="sp-insp-meta">同エリア内女性シェア</span>
                    <strong>${escapeHtml(areaShareTxt)}</strong>
                </div>
            </div>

            ${jisPosHtml}

            <div style="display:flex;flex-direction:column;gap:8px;margin-top:10px;">
                <button type="button" class="sp-primary-cta" data-open-deep-modal="${escapeHtml(disp.key)}">曜日・日別詳細ログを開く ›</button>
                ${IS_MASTER ? '<button type="button" class="sp-secondary-cta" data-staff-action="open-sns">SNS速報テキスト作成（マスター専用）</button>' : ''}
            </div>
        `;
    }

    function renderRightInspector(allStores, freshInfo, nowMs) {
        // Compute live anomaly items (per-store delays + top positive/negative 15-min surges)
        const staleStores = allStores.filter(s => !freshInfo.daytime10m && s.age_min != null && Number(s.age_min) >= 8);
        const surgeStores = [...allStores]
            .filter(s => !isStoreIndividuallyStale(s, freshInfo, nowMs) && Math.abs(Number(s.women_diff || 0)) >= 4)
            .sort((a, b) => Math.abs(Number(b.women_diff || 0)) - Math.abs(Number(a.women_diff || 0)))
            .slice(0, 5);

        const alertCount = (freshInfo.state !== 'live' ? 1 : 0) + staleStores.length + surgeStores.length;
        const alertCntEl = document.getElementById('insp-alert-count');
        if (alertCntEl) alertCntEl.textContent = String(alertCount);

        ['store', 'alerts', 'audit'].forEach(tab => {
            const btn = document.getElementById(`insp-seg-${tab}`);
            const panel = document.getElementById(`insp-panel-${tab}`);
            const active = state.inspectorTab === tab;
            if (btn) {
                btn.classList.toggle('active', active);
                btn.setAttribute('aria-selected', active ? 'true' : 'false');
            }
            if (panel) {
                panel.classList.remove('hidden');
                if (active) {
                    panel.removeAttribute('hidden');
                } else {
                    panel.setAttribute('hidden', 'until-found');
                }
            }
        });

        const alertsPanel = document.getElementById('insp-panel-alerts');
        if (alertsPanel) {
            const items = [];
            if (freshInfo.state !== 'live') {
                items.push(`<div class="sp-feed-item is-warn" style="cursor:default;"><strong>全体鮮度異常（${escapeHtml(freshInfo.state)}）</strong><div>最終観測 ${escapeHtml(freshInfo.hm)}</div></div>`);
            }
            staleStores.forEach(s => {
                const d = resolveStoreDisplay(s);
                items.push(`<button type="button" class="sp-feed-item is-warn" data-jump-store="${escapeHtml(d.key)}"><strong>個店取得遅延：${escapeHtml(d.fullTitle)}</strong><div>${escapeHtml(s.freshness_label || '8分以上更新なし')}（クリックで詳細へ）</div></button>`);
            });
            surgeStores.forEach(s => {
                const d = resolveStoreDisplay(s);
                const wd = Number(s.women_diff || 0);
                items.push(`<button type="button" class="sp-feed-item tabular" data-jump-store="${escapeHtml(d.key)}"><strong>15分変動：${escapeHtml(d.fullTitle)}</strong><div class="sp-insp-meta">女 ${escapeHtml(formatSigned(wd, '名'))} / 男 ${escapeHtml(formatSigned(s.men_diff, '名'))}（現在 女${Math.max(0, Number(s.women || 0))} : 男${Math.max(0, Number(s.men || 0))}）</div></button>`);
            });
            alertsPanel.innerHTML = items.length > 0
                ? items.join('')
                : '<div class="sp-insp-card"><p class="sp-insp-meta" style="margin:0;">現在、取得遅延や急激な人数変動はありません。</p></div>';
        }

        const storePanel = document.getElementById('insp-panel-store');
        if (!storePanel) return;
        const target = allStores.find(s => {
            const d = resolveStoreDisplay(s);
            return d.key === state.selectedStoreKey || d.rawName === state.selectedStoreKey;
        }) || allStores[0];

        if (!target) {
            storePanel.innerHTML = '<div class="sp-insp-card"><p class="sp-insp-meta" style="margin:0;">店舗データを取得中です...</p></div>';
            return;
        }
        const disp = resolveStoreDisplay(target);
        ensureStoreAnalysisLoaded(disp.rawName, disp.key);
        storePanel.innerHTML = buildStoreDetailCardHtml(target, allStores, freshInfo, nowMs, false);
    }

    // =======================================================================
    // Polling & Manual Refresh (`no-store`, generation ID guard, 800ms neutral tint)
    // =======================================================================
    async function fetchLiveStatus(options) {
        const opts = options || {};
        const myGen = ++state.fetchGen;
        try {
            const res = await fetch('/api/status', { cache: 'no-store', credentials: 'same-origin' });
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            const nextData = await res.json();
            if (myGen !== state.fetchGen) return;

            state.networkOffline = false;
            const freshInfo = computeFreshnessState(nextData, Date.now(), false);
            const changed = Object.create(null);

            if (freshInfo.state !== 'halted' && freshInfo.state !== 'unknown' && Array.isArray(nextData.ranking)) {
                nextData.ranking.forEach(s => {
                    const ck = resolveStoreDisplay(s).key;
                    const w = Math.max(0, Number(s.women || 0));
                    const m = Math.max(0, Number(s.men || 0));
                    const prev = state.prevCountsByKey[ck];
                    if (prev && (prev.w !== w || prev.m !== m) && !isStoreIndividuallyStale(s, freshInfo, Date.now())) {
                        changed[ck] = { w: prev.w !== w, m: prev.m !== m };
                    }
                    state.prevCountsByKey[ck] = { w, m };
                });
            }

            state.data = nextData;
            state.changedCellsByKey = opts.silentTint ? Object.create(null) : changed;
            renderWorkspace({
                allowFlip: Boolean(opts.allowFlip),
                fromBackgroundPoll: Boolean(opts.fromBackgroundPoll)
            });

            if (Object.keys(changed).length > 0) {
                setTimeout(() => { state.changedCellsByKey = Object.create(null); }, 850);
            }
            if (opts.showToast) showToast('最新データを反映しました');
        } catch (err) {
            if (myGen !== state.fetchGen) return;
            state.networkOffline = true;
            syncFreshnessUI(computeFreshnessState(state.data, Date.now(), true));
            if (opts.showToast) showToast('通信に失敗しました。接続を確認してください');
        }
    }

    // =======================================================================
    // Modals: Deep Store Analysis, Weekly Report, Brand Comparison, Events, SNS
    // =======================================================================
    let _chartJsPromise = null;
    let _hourlyChart = null;
    let _weekdayChart = null;
    let _compChart = null;

    function loadChartJs() {
        if (window.Chart) return Promise.resolve(window.Chart);
        if (!_chartJsPromise) {
            _chartJsPromise = new Promise((resolve, reject) => {
                const s = document.createElement('script');
                s.src = '/static/chart.min.js?v=20261021';
                s.async = true;
                s.onload = () => resolve(window.Chart);
                s.onerror = err => { _chartJsPromise = null; reject(err); };
                document.head.appendChild(s);
            });
        }
        return _chartJsPromise;
    }

    function prefersReducedMotion() {
        return Boolean(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
    }

    const _closeTimers = Object.create(null);

    function openModalEl(id) {
        const el = document.getElementById(id);
        if (!el) return;
        if (_closeTimers[id]) {
            clearTimeout(_closeTimers[id]);
            delete _closeTimers[id];
        }
        el.classList.remove('is-sheet-closing', 'is-sheet-dragging', 'hidden');
        el.style.backgroundColor = '';
        const mc = el.querySelector('.modal-content');
        if (mc) {
            mc.style.transform = '';
            mc.style.transition = '';
            mc.scrollTop = 0;
        }
    }

    function closeModalEl(id, opts) {
        const el = document.getElementById(id);
        if (!el || el.classList.contains('hidden')) return;
        const mc = el.querySelector('.modal-content');
        const animateSheet = ((window.innerWidth || 1280) <= 1100)
            && !prefersReducedMotion()
            && !(opts && opts.immediate)
            && !el.classList.contains('is-sheet-closing');
        if (animateSheet) {
            el.classList.remove('is-sheet-dragging');
            el.style.backgroundColor = '';
            if (mc) mc.style.transition = '';
            el.classList.add('is-sheet-closing');
            if (_closeTimers[id]) clearTimeout(_closeTimers[id]);
            _closeTimers[id] = setTimeout(() => {
                delete _closeTimers[id];
                el.classList.add('hidden');
                el.classList.remove('is-sheet-closing');
                if (mc) mc.style.transform = '';
            }, 215);
            return;
        }
        if (_closeTimers[id]) {
            clearTimeout(_closeTimers[id]);
            delete _closeTimers[id];
        }
        el.classList.remove('is-sheet-closing', 'is-sheet-dragging');
        el.style.backgroundColor = '';
        if (mc) {
            mc.style.transform = '';
            mc.style.transition = '';
        }
        el.classList.add('hidden');
    }

    function bindSafeBackdropClose(id) {
        const el = document.getElementById(id);
        if (!el) return;
        let downOnBackdrop = false;
        el.addEventListener('pointerdown', e => { downOnBackdrop = (e.target === el); }, { passive: true });
        el.addEventListener('pointercancel', () => { downOnBackdrop = false; }, { passive: true });
        el.addEventListener('click', e => {
            const ok = (e.target === el) && (downOnBackdrop || e.detail === 0);
            downOnBackdrop = false;
            if (ok) closeModalEl(id);
        });
    }

    async function openDeepAnalysisModal(storeKey) {
        const stores = (state.data && state.data.ranking) || [];
        const store = stores.find(s => {
            const d = resolveStoreDisplay(s);
            return d.key === storeKey || d.rawName === storeKey;
        });
        if (!store) return;
        const disp = resolveStoreDisplay(store);

        document.getElementById('analysis-modal-title').textContent = disp.fullTitle;
        document.getElementById('analysis-modal-sub').textContent = `${disp.area || '国内'}${disp.hours ? ' · 営業 ' + disp.hours : ''}`;
        document.getElementById('analysis-modal-live-strip').innerHTML =
            `<div class="tabular" style="display:flex;justify-content:space-between;gap:12px;">
                <span>現在実測：<strong style="color:var(--rose);">女性 ${Math.max(0, Number(store.women || 0))}名</strong> ／ <strong style="color:var(--blue);">男性 ${Math.max(0, Number(store.men || 0))}名</strong></span>
                <span class="sp-insp-meta">15分純増減 女${escapeHtml(formatSigned(store.women_diff))} / 男${escapeHtml(formatSigned(store.men_diff))}</span>
            </div>`;
        openModalEl('analysis-modal');

        try {
            let ana = state.analysisCache[disp.rawName] && state.analysisCache[disp.rawName].data;
            if (!ana) {
                const res = await fetch('/api/analysis/' + encodeURIComponent(disp.rawName), { cache: 'no-store' });
                if (res.ok) {
                    ana = await res.json();
                    state.analysisCache[disp.rawName] = { data: ana, ts: Date.now() };
                }
            }
            if (!ana) return;
            renderDailyLogsInModal(ana);
            await loadChartJs();
            renderModalCharts(ana, getJstWeekdayKey());
        } catch (e) {}
    }

    function renderModalCharts(ana, dayKey) {
        if (!window.Chart || !ana) return;
        const isLight = document.body.classList.contains('theme-light');
        const txtCol = isLight ? '#18181b' : '#f4f4f5';
        const gridCol = isLight ? 'rgba(24,24,27,0.09)' : 'rgba(255,255,255,0.09)';
        const wCol = isLight ? '#9f1239' : '#f79bb8';
        const mCol = isLight ? '#004ea3' : '#7cc0ff';

        const dayDefs = [['Mon', '月'], ['Tue', '火'], ['Wed', '水'], ['Thu', '木'], ['Fri', '金'], ['Sat', '土'], ['Sun', '日']];
        const strip = document.getElementById('modal-weekday-strip');
        if (strip) {
            strip.innerHTML = dayDefs.map(([dk, dl]) =>
                `<button type="button" class="sp-day-btn${dk === dayKey ? ' active' : ''}" data-modal-day="${dk}">${dl}</button>`
            ).join('');
            strip.querySelectorAll('[data-modal-day]').forEach(btn => {
                btn.onclick = () => renderModalCharts(ana, btn.getAttribute('data-modal-day'));
            });
        }

        const hours = [18, 19, 20, 21, 22, 23, 0, 1, 2, 3, 4, 5];
        const wMap = (ana.hourly_by_weekday && ana.hourly_by_weekday[dayKey]) || ana.hourly || {};
        const mMap = (ana.hourly_men_by_weekday && ana.hourly_men_by_weekday[dayKey]) || ana.hourly_men || {};

        if (_hourlyChart) _hourlyChart.destroy();
        _hourlyChart = new window.Chart(document.getElementById('hourlyWeekdayChart').getContext('2d'), {
            type: 'line',
            data: {
                labels: hours.map(h => `${h}時`),
                datasets: [
                    { label: '女性平均', data: hours.map(h => Number(wMap[h] || 0)), borderColor: wCol, borderWidth: 2.2, tension: 0.25 },
                    { label: '男性平均', data: hours.map(h => Number(mMap[h] || 0)), borderColor: mCol, borderWidth: 2, tension: 0.25 }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    x: { ticks: { color: txtCol }, grid: { display: false } },
                    y: { beginAtZero: true, ticks: { color: txtCol }, grid: { color: gridCol } }
                },
                plugins: { legend: { labels: { color: txtCol } } }
            }
        });

        if (_weekdayChart) _weekdayChart.destroy();
        const wdKeys = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
        _weekdayChart = new window.Chart(document.getElementById('weekdayChart').getContext('2d'), {
            type: 'bar',
            data: {
                labels: ['月', '火', '水', '木', '金', '土', '日'],
                datasets: [
                    { label: '女性ピーク平均', data: wdKeys.map(d => Number((ana.weekday && ana.weekday[d]) || 0)), backgroundColor: wCol },
                    { label: '男性ピーク平均', data: wdKeys.map(d => Number((ana.weekday_men && ana.weekday_men[d]) || 0)), backgroundColor: mCol }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    x: { ticks: { color: txtCol }, grid: { display: false } },
                    y: { beginAtZero: true, ticks: { color: txtCol }, grid: { color: gridCol } }
                },
                plugins: { legend: { labels: { color: txtCol } } }
            }
        });
    }

    function renderDailyLogsInModal(ana) {
        const dateWrap = document.getElementById('date-buttons');
        const tableWrap = document.getElementById('daily-log-table-wrap');
        if (!dateWrap || !tableWrap) return;
        const trend = Array.isArray(ana.recent_trend) ? ana.recent_trend : [];
        const trendMen = Array.isArray(ana.recent_trend_men) ? ana.recent_trend_men : [];
        const dates = Array.from(new Set(trend.map(p => (p && typeof p.x === 'string') ? p.x.split(' ')[0] : '').filter(d => /^\d{4}-\d{2}-\d{2}$/.test(d)))).sort().reverse();
        if (dates.length === 0) {
            dateWrap.innerHTML = '<span class="sp-insp-meta">日別詳細ログはまだ蓄積されていません</span>';
            tableWrap.innerHTML = '';
            return;
        }
        const renderDate = (targetDate) => {
            dateWrap.querySelectorAll('button').forEach(b => b.classList.toggle('active', b.getAttribute('data-d') === targetDate));
            const mByTs = Object.create(null);
            trendMen.forEach(p => { if (p && p.x) mByTs[p.x] = Number(p.y || 0); });
            const rows = trend.filter(p => p && typeof p.x === 'string' && p.x.startsWith(targetDate)).slice(-36).reverse();
            tableWrap.innerHTML = `
                <table class="report-table">
                    <tr><th>観測時刻</th><th>女性</th><th>男性</th><th>男女差</th></tr>
                    ${rows.map(r => {
                        const w = Math.max(0, Number(r.y || 0));
                        const m = Math.max(0, Number(mByTs[r.x] || 0));
                        const diff = w - m;
                        return `<tr>
                            <td>${escapeHtml(r.x.slice(11, 16))}</td>
                            <td class="rep-val-women">${w}名</td>
                            <td class="rep-val-men">${m}名</td>
                            <td>${diff > 0 ? '女+' + diff : (diff < 0 ? '男+' + Math.abs(diff) : '同数')}</td>
                        </tr>`;
                    }).join('')}
                </table>
            `;
        };
        dateWrap.innerHTML = dates.slice(0, 10).map(d =>
            `<button type="button" class="sp-day-btn" data-d="${escapeHtml(d)}">${escapeHtml(d.slice(5).replace('-', '/'))}</button>`
        ).join('');
        dateWrap.querySelectorAll('button').forEach(b => {
            b.onclick = () => renderDate(b.getAttribute('data-d'));
        });
        renderDate(dates[0]);
    }

    async function openReportModal() {
        openModalEl('report-modal');
        const content = document.getElementById('report-content');
        const period = document.getElementById('report-period');
        content.innerHTML = '<p class="sp-insp-meta">集計データを読み込んでいます...</p>';
        try {
            const res = await fetch('/api/weekly-report', { cache: 'no-store' });
            const json = await res.json();
            if (!res.ok || json.status !== 'success') throw new Error(json.error || 'failed');
            const rep = json.data || {};
            if (period) period.textContent = rep.period ? `集計期間: ${rep.period}` : '';

            const byBrand = Object.create(null);
            Object.entries(rep.by_brand || {}).forEach(([rawB, st]) => {
                const cb = normalizeBrandName(rawB, '');
                if (!byBrand[cb]) byBrand[cb] = { count: 0, w: 0, m: 0 };
                byBrand[cb].count += Number(st.store_count || 0);
                byBrand[cb].w += Number(st.total_avg_women || 0);
                byBrand[cb].m += Number(st.total_avg_men || 0);
            });

            content.innerHTML = `
                <h3 style="font-size:13px;margin:0 0 8px;">ブランド別サマリー（日別ピーク平均合計）</h3>
                <table class="report-table" style="margin-bottom:16px;">
                    <tr><th>ブランド</th><th>店舗数</th><th>平均 女性</th><th>平均 男性</th></tr>
                    ${Object.entries(byBrand).map(([b, st]) => `
                        <tr>
                            <td><strong>${escapeHtml(b)}</strong></td>
                            <td>${st.count}店</td>
                            <td class="rep-val-women">${Math.round(st.w * 10) / 10}名</td>
                            <td class="rep-val-men">${Math.round(st.m * 10) / 10}名</td>
                        </tr>
                    `).join('')}
                </table>
                <h3 style="font-size:13px;margin:0 0 8px;">店舗別ピークランキング</h3>
                <table class="report-table">
                    <tr><th>店舗名</th><th>平均 女性</th><th>平均 男性</th><th>最高 女性</th><th>ピーク時間</th></tr>
                    ${(rep.stores || []).map(st => {
                        const disp = resolveStoreDisplay({ name: st.name, source: st.brand });
                        return `<tr>
                            <td><strong>${escapeHtml(disp.fullTitle)}</strong></td>
                            <td class="rep-val-women">${Number(st.avg_women || 0)}名</td>
                            <td class="rep-val-men">${Number(st.total_avg_men !== undefined ? st.total_avg_men : (st.avg_men || 0))}名</td>
                            <td>${Number(st.max_women || 0)}名</td>
                            <td>${escapeHtml(st.peak_hour || '-')}</td>
                        </tr>`;
                    }).join('')}
                </table>
            `;
        } catch (e) {
            content.innerHTML = '<p class="sp-insp-meta">週間レポートの取得に失敗しました。</p>';
        }
    }

    async function openComparisonModal() {
        openModalEl('comparison-modal');
        const box = document.getElementById('comparison-brand-summary');
        const stores = ((state.data && state.data.ranking) || []).filter(s => matchesAreaFilter(s, state.areaFilter));
        const totals = Object.create(null);
        stores.forEach(s => {
            const disp = resolveStoreDisplay(s);
            if (!totals[disp.brand]) totals[disp.brand] = { count: 0, w: 0, m: 0 };
            totals[disp.brand].count += 1;
            totals[disp.brand].w += Math.max(0, Number(s.women || 0));
            totals[disp.brand].m += Math.max(0, Number(s.men || 0));
        });
        const brands = Object.keys(totals).sort((a, b) => totals[b].w - totals[a].w);
        box.innerHTML = brands.map(b => {
            const t = totals[b];
            const sum = t.w + t.m;
            const pct = sum > 0 ? Math.round((t.w / sum) * 100) : 0;
            return `<div class="sp-brand-card tabular">
                <div style="display:flex;justify-content:space-between;font-weight:800;"><span>${escapeHtml(b)}</span><span class="sp-insp-meta">${t.count}店</span></div>
                <div style="display:flex;gap:12px;font-size:18px;font-weight:800;margin-top:6px;">
                    <span style="color:var(--rose);">女 ${t.w}</span>
                    <span style="color:var(--blue);">男 ${t.m}</span>
                </div>
                <div class="sp-insp-meta" style="margin-top:4px;">女性比率 ${pct}% ｜ 合計 ${sum}名</div>
            </div>`;
        }).join('');

        try {
            await loadChartJs();
            if (_compChart) _compChart.destroy();
            const isLight = document.body.classList.contains('theme-light');
            const txtCol = isLight ? '#18181b' : '#f4f4f5';
            _compChart = new window.Chart(document.getElementById('comparisonChart').getContext('2d'), {
                type: 'bar',
                data: {
                    labels: brands,
                    datasets: [
                        { label: '女性合計', data: brands.map(b => totals[b].w), backgroundColor: isLight ? '#9f1239' : '#f79bb8' },
                        { label: '男性合計', data: brands.map(b => totals[b].m), backgroundColor: isLight ? '#004ea3' : '#7cc0ff' }
                    ]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    scales: { x: { ticks: { color: txtCol } }, y: { beginAtZero: true, ticks: { color: txtCol } } },
                    plugins: { legend: { labels: { color: txtCol } } }
                }
            });
        } catch (e) {}
    }

    async function openEventsModal() {
        openModalEl('events-modal');
        const box = document.getElementById('all-events-container');
        if (!state.eventsList) {
            box.innerHTML = '<p class="sp-insp-meta">公式イベント情報を読み込み中...</p>';
            try {
                const res = await fetch('/api/events', { cache: 'no-store' });
                const d = await res.json();
                state.eventsList = Array.isArray(d.events) ? d.events : [];
            } catch (e) {
                state.eventsList = [];
            }
        }
        if (state.eventsList.length === 0) {
            box.innerHTML = '<p class="sp-insp-meta">現在登録されている公式イベント情報はありません。</p>';
            return;
        }
        box.innerHTML = state.eventsList.slice(0, 30).map(ev => `
            <div class="sp-insp-card" style="margin-bottom:8px;">
                <div style="display:flex;justify-content:space-between;gap:8px;">
                    <strong>${escapeHtml(ev.title || '公式イベント')}</strong>
                    <span class="sp-insp-meta">${escapeHtml(normalizeBrandName(ev.brand || ev.source || '', ev.store || ''))}</span>
                </div>
                ${ev.period || ev.date ? `<div class="sp-insp-meta" style="margin-top:4px;">${escapeHtml(ev.period || ev.date)}</div>` : ''}
            </div>
        `).join('');
    }

    function openSnsModal() {
        if (!IS_MASTER) return;
        const ta = document.getElementById('sns-preview-textarea');
        if (!ta) return;
        const freshInfo = computeFreshnessState(state.data, Date.now(), state.networkOffline);
        const topStores = computeSortedAllStores((state.data && state.data.ranking) || []).sorted
            .filter(s => !isKoreaStore(s) && !isStoreIndividuallyStale(s, freshInfo, Date.now()))
            .slice(0, 5);
        const lines = topStores.map((s, i) => {
            const d = resolveStoreDisplay(s);
            return `${i + 1}. ${d.fullTitle}（女性${Math.max(0, Number(s.women || 0))}名 / 男性${Math.max(0, Number(s.men || 0))}名）`;
        });
        ta.value = `【全国相席ラウンジ リアルタイム人数速報（${freshInfo.hm}時点）】\n`
            + lines.join('\n')
            + '\n\n最新の全店比較：https://aiseki-navi.com';
        openModalEl('sns-modal');
    }

    // =======================================================================
    // Theme, Actions & Event Delegation
    // =======================================================================
    function syncMenuLabels() {
        const isLight = document.body.classList.contains('theme-light');
        const vmEl = document.getElementById('menu-view-mode-val');
        const evEl = document.getElementById('menu-events-val');
        const thEl = document.getElementById('menu-theme-val');
        if (vmEl) vmEl.textContent = state.viewMode === 'cards' ? 'カード' : 'テーブル';
        if (evEl) evEl.textContent = state.showEvents ? 'オン' : 'オフ';
        if (thEl) thEl.textContent = isLight ? 'ライト' : 'ダーク';
    }

    function toggleStaffTheme() {
        const isLight = !document.body.classList.contains('theme-light');
        document.body.classList.toggle('theme-light', isLight);
        document.documentElement.classList.toggle('theme-light', isLight);
        document.documentElement.setAttribute('data-theme', isLight ? 'light' : 'dark');
        const mt = document.getElementById('meta-theme-color');
        if (mt) mt.setAttribute('content', isLight ? '#f6f6f7' : '#111113');
        try {
            localStorage.setItem('aiseki_color_scheme', isLight ? 'light' : 'dark');
            localStorage.setItem('olg_view_theme', isLight ? 'light' : 'default');
        } catch (e) {}
        syncMenuLabels();
    }
    window.toggleStaffTheme = toggleStaffTheme;

    let _toastTimer = null;
    function showToast(msg) {
        const el = document.getElementById('staff-bottom-toast');
        if (!el) return;
        el.textContent = msg;
        el.classList.remove('hidden');
        clearTimeout(_toastTimer);
        _toastTimer = setTimeout(() => el.classList.add('hidden'), 2300);
    }

    function togglePinStore(storeKey) {
        if (!storeKey) return;
        if (storeKey === state.selfStoreKey) {
            showToast('自店はウォッチデッキ先頭に固定されています');
            return;
        }
        const idx = state.pinnedKeys.indexOf(storeKey);
        if (idx >= 0) {
            state.pinnedKeys.splice(idx, 1);
            showToast('ウォッチデッキから解除しました');
        } else {
            state.pinnedKeys.push(storeKey);
            showToast('ウォッチデッキに追加しました');
        }
        savePins();
        renderWorkspace({ allowFlip: true });
    }
    window.togglePin = togglePinStore;

    function setSelfStore(storeKey) {
        if (!storeKey) return;
        if (state.selfStoreKey === storeKey) {
            state.selfStoreKey = '';
            try { localStorage.removeItem('aiseki_staff_self_store'); } catch (e) {}
            showToast('自店の指定を解除しました');
        } else {
            state.selfStoreKey = storeKey;
            if (!state.pinnedKeys.includes(storeKey)) {
                state.pinnedKeys.unshift(storeKey);
                savePins();
            }
            try { localStorage.setItem('aiseki_staff_self_store', storeKey); } catch (e) {}
            showToast(`「${storeKey}」を自店に設定しました`);
        }
        renderWorkspace({ allowFlip: false });
        if (!document.getElementById('staff-mobile-sheet').classList.contains('hidden')) {
            openMobileSheet(storeKey);
        }
    }

    let _sheetResizeObserver = null;

    function syncMobileSheetPadding() {
        const sheet = document.getElementById('staff-mobile-sheet');
        const isOpen = Boolean(sheet && !sheet.classList.contains('hidden') && !sheet.classList.contains('is-sheet-closing'));
        document.body.classList.toggle('has-mobile-sheet-open', isOpen);
        if (isOpen && sheet) {
            const h = Math.max(220, Math.ceil(sheet.getBoundingClientRect().height || 0));
            document.documentElement.style.setProperty('--sp-open-sheet-h', `${h + 24}px`);
        } else {
            document.documentElement.style.removeProperty('--sp-open-sheet-h');
        }
    }

    function refreshOpenMobileSheetIfVisible() {
        const sheet = document.getElementById('staff-mobile-sheet');
        const body = document.getElementById('staff-mobile-sheet-body');
        if (!sheet || !body || sheet.classList.contains('hidden') || sheet.classList.contains('is-sheet-closing')) return;
        const stores = (state.data && state.data.ranking) || [];
        const target = stores.find(s => matchesStoreIdentity(s, state.selectedStoreKey));
        if (!target) return;
        const freshInfo = computeFreshnessState(state.data, Date.now(), state.networkOffline);
        body.innerHTML = buildStoreDetailCardHtml(target, stores, freshInfo, Date.now(), true);
        syncMobileSheetPadding();
    }

    function openMobileSheet(storeKey) {
        const stores = (state.data && state.data.ranking) || [];
        const target = stores.find(s => matchesStoreIdentity(s, storeKey));
        const sheet = document.getElementById('staff-mobile-sheet');
        const body = document.getElementById('staff-mobile-sheet-body');
        if (!target || !sheet || !body) return;
        if (_closeTimers['staff-mobile-sheet']) {
            clearTimeout(_closeTimers['staff-mobile-sheet']);
            delete _closeTimers['staff-mobile-sheet'];
        }
        sheet.classList.remove('is-sheet-closing', 'is-sheet-dragging');
        sheet.style.transform = '';
        sheet.style.transition = '';
        const disp = resolveStoreDisplay(target);
        const freshInfo = computeFreshnessState(state.data, Date.now(), state.networkOffline);
        ensureStoreAnalysisLoaded(disp.rawName, disp.key);
        body.innerHTML = buildStoreDetailCardHtml(target, stores, freshInfo, Date.now(), true);
        sheet.classList.remove('hidden');
        syncMobileSheetPadding();

        if (!_sheetResizeObserver && typeof window.ResizeObserver === 'function') {
            _sheetResizeObserver = new window.ResizeObserver(() => syncMobileSheetPadding());
            _sheetResizeObserver.observe(sheet);
        }

        // Ensure the tapped row is scrolled above the half-sheet so it never disappears behind the sheet
        requestAnimationFrame(() => {
            syncMobileSheetPadding();
            if (!window.CSS || typeof window.CSS.escape !== 'function') return;
            const rowEl = document.querySelector(`.ranking-item[data-store="${window.CSS.escape(disp.key)}"]`);
            if (!rowEl || sheet.classList.contains('hidden')) return;
            const rr = rowEl.getBoundingClientRect();
            const sr = sheet.getBoundingClientRect();
            if (sr.height > 0 && rr.bottom > sr.top - 8) {
                const delta = rr.bottom - (sr.top - 16);
                window.scrollBy({ top: delta, behavior: prefersReducedMotion() ? 'auto' : 'smooth' });
            }
        });
    }

    function closeMobileSheet(opts) {
        const sheet = document.getElementById('staff-mobile-sheet');
        if (!sheet || sheet.classList.contains('hidden')) return;
        const animate = !prefersReducedMotion()
            && !(opts && opts.immediate)
            && !sheet.classList.contains('is-sheet-closing');
        document.body.classList.remove('has-mobile-sheet-open');
        document.documentElement.style.removeProperty('--sp-open-sheet-h');
        if (animate) {
            sheet.classList.remove('is-sheet-dragging');
            sheet.style.transition = '';
            sheet.classList.add('is-sheet-closing');
            if (_closeTimers['staff-mobile-sheet']) clearTimeout(_closeTimers['staff-mobile-sheet']);
            _closeTimers['staff-mobile-sheet'] = setTimeout(() => {
                delete _closeTimers['staff-mobile-sheet'];
                sheet.classList.add('hidden');
                sheet.classList.remove('is-sheet-closing');
                sheet.style.transform = '';
            }, 215);
            return;
        }
        if (_closeTimers['staff-mobile-sheet']) {
            clearTimeout(_closeTimers['staff-mobile-sheet']);
            delete _closeTimers['staff-mobile-sheet'];
        }
        sheet.classList.remove('is-sheet-closing', 'is-sheet-dragging');
        sheet.style.transform = '';
        sheet.style.transition = '';
        sheet.classList.add('hidden');
    }

    function selectStoreRow(storeKey, opts) {
        if (!storeKey) return;
        const isCompact = (window.innerWidth || 1280) <= 1100;
        const sheet = document.getElementById('staff-mobile-sheet');
        const sheetAlreadyOpen = Boolean(sheet && !sheet.classList.contains('hidden') && !sheet.classList.contains('is-sheet-closing'));
        // On Mobile/Tablet, tapping the already-selected row while its detail sheet is open toggles the sheet closed
        if (isCompact && sheetAlreadyOpen && !(opts && opts.forceOpen) && state.selectedStoreKey === storeKey) {
            closeMobileSheet();
            return;
        }
        state.selectedStoreKey = storeKey;
        state.inspectorTab = 'store';
        renderWorkspace({ allowFlip: false });
        if (isCompact) {
            openMobileSheet(storeKey);
        }
    }

    // Unified 1:1 Apple Sheet Swipe-to-Close + Pointer Handle Drag-to-Close
    function bindSwipeDismissSurface(containerId, closeFn, isModalBackdrop) {
        const host = document.getElementById(containerId);
        if (!host) return;
        const movable = isModalBackdrop ? host.querySelector('.modal-content') : host;
        if (!movable) return;

        let tracking = false;
        let dragging = false;
        let startedOnHandleOrHeader = false;
        let startX = 0;
        let startY = 0;
        let startTime = 0;
        let dragDy = 0;

        function isOpen() {
            return !host.classList.contains('hidden') && !host.classList.contains('is-sheet-closing');
        }

        function canStartTouch(rawTarget) {
            if (!isOpen()) return false;
            if (isModalBackdrop && (window.innerWidth || 1280) > 1100) return false;
            const target = (rawTarget && rawTarget.nodeType === 3) ? rawTarget.parentElement : rawTarget;
            if (!target || !target.closest) return false;
            const onHandle = Boolean(target.closest('.sp-sheet-handle-btn, .sp-sheet-handle'));
            if (onHandle) {
                startedOnHandleOrHeader = true;
                return true;
            }
            if (target.closest('input, select, textarea, canvas, a, button')) return false;
            const onHeader = Boolean(target.closest('.sp-insp-head, .sp-modal-head'));
            startedOnHandleOrHeader = onHeader;
            if (onHeader) return true;
            return movable.scrollTop <= 2;
        }

        function snapBack() {
            host.classList.remove('is-sheet-dragging');
            if (isModalBackdrop) host.style.backgroundColor = '';
            if (prefersReducedMotion()) {
                movable.style.transform = '';
                return;
            }
            movable.style.transition = 'transform 180ms cubic-bezier(0.32, 0.72, 0, 1)';
            movable.style.transform = 'translate3d(0, 0, 0)';
            setTimeout(() => {
                if (!host.classList.contains('is-sheet-dragging')) {
                    movable.style.transition = '';
                    movable.style.transform = '';
                }
            }, 190);
        }

        movable.addEventListener('touchstart', e => {
            if (!e.touches || e.touches.length !== 1 || !canStartTouch(e.target)) {
                tracking = false;
                dragging = false;
                return;
            }
            startX = e.touches[0].clientX;
            startY = e.touches[0].clientY;
            startTime = performance.now();
            dragDy = 0;
            tracking = true;
            dragging = false;
        }, { passive: true });

        movable.addEventListener('touchmove', e => {
            if (!tracking || !e.touches || e.touches.length !== 1) return;
            const curX = e.touches[0].clientX;
            const curY = e.touches[0].clientY;
            const dx = Math.abs(curX - startX);
            const dy = curY - startY;

            if (!dragging) {
                if (dy < 0 || (dx > 16 && dx > dy * 0.9)) {
                    tracking = false;
                    return;
                }
                if (!startedOnHandleOrHeader && movable.scrollTop > 2) {
                    tracking = false;
                    return;
                }
                if (dy > 8 && dy > dx * 1.2) {
                    dragging = true;
                    movable.style.transition = '';
                    host.classList.add('is-sheet-dragging');
                } else {
                    return;
                }
            }

            if (e.cancelable) e.preventDefault();
            dragDy = Math.max(0, dy);
            movable.style.transform = `translate3d(0, ${dragDy}px, 0)`;
            if (isModalBackdrop) {
                const isLight = document.body.classList.contains('theme-light');
                const baseAlpha = isLight ? 0.42 : 0.56;
                const nextAlpha = Math.max(0.06, baseAlpha * (1 - Math.min(0.86, dragDy / 260)));
                host.style.backgroundColor = `rgba(0, 0, 0, ${nextAlpha.toFixed(3)})`;
            }
        }, { passive: false });

        function endTouch() {
            if (!tracking) return;
            const wasDragging = dragging;
            const elapsed = Math.max(1, performance.now() - startTime);
            const vy = dragDy / elapsed;
            tracking = false;
            dragging = false;
            if (!wasDragging) return;
            host.classList.remove('is-sheet-dragging');
            if (dragDy > 72 || (dragDy > 26 && vy > 0.50)) {
                closeFn();
            } else {
                snapBack();
            }
        }

        movable.addEventListener('touchend', endTouch, { passive: true });
        movable.addEventListener('touchcancel', endTouch, { passive: true });

        // Pointer drag + single-tap dismiss on .sp-sheet-handle-btn (works with mouse, trackpad, pen, & touch)
        const handleBtn = movable.querySelector('.sp-sheet-handle-btn');
        if (handleBtn) {
            let pDown = false;
            let pMoved = false;
            let pStartY = 0;
            let pStartTime = 0;
            let pDy = 0;

            handleBtn.addEventListener('pointerdown', e => {
                if (e.pointerType === 'touch' || e.button !== 0) return;
                if (!isOpen() || (isModalBackdrop && (window.innerWidth || 1280) > 1100)) return;
                pDown = true;
                pMoved = false;
                pStartY = e.clientY;
                pStartTime = performance.now();
                pDy = 0;
                try { handleBtn.setPointerCapture(e.pointerId); } catch (err) {}
            });

            handleBtn.addEventListener('pointermove', e => {
                if (!pDown) return;
                const dy = e.clientY - pStartY;
                if (!pMoved && Math.abs(dy) > 4) {
                    pMoved = true;
                    movable.style.transition = '';
                    host.classList.add('is-sheet-dragging');
                }
                if (!pMoved) return;
                pDy = Math.max(0, dy);
                movable.style.transform = `translate3d(0, ${pDy}px, 0)`;
            });

            const finishPointer = () => {
                if (!pDown) return;
                const didDrag = pMoved;
                pDown = false;
                pMoved = false;
                if (!didDrag) return;
                handleBtn._suppressNextClick = true;
                setTimeout(() => { handleBtn._suppressNextClick = false; }, 80);
                host.classList.remove('is-sheet-dragging');
                const vy = pDy / Math.max(1, performance.now() - pStartTime);
                if (pDy > 64 || (pDy > 24 && vy > 0.45)) {
                    closeFn();
                } else {
                    snapBack();
                }
            };

            handleBtn.addEventListener('pointerup', finishPointer);
            handleBtn.addEventListener('pointercancel', finishPointer);
        }
    }

    function bindEvents() {
        // Track user activity for 1.5s interaction hold
        ['wheel', 'touchmove', 'keydown'].forEach(evt => {
            window.addEventListener(evt, () => { state.lastInteractionAt = Date.now(); }, { passive: true });
        });
        window.addEventListener('pointerdown', e => {
            state.pointerDownActive = true;
            state.lastInteractionAt = Date.now();
            const pt = (e.target && e.target.nodeType === 3) ? e.target.parentElement : e.target;
            const row = pt && pt.closest ? pt.closest('.ranking-item[data-store]') : null;
            state.pointerDownRowKey = row ? (row.getAttribute('data-store') || '') : '';
            const dd = document.getElementById('staff-dropdown-menu');
            if (dd && !dd.classList.contains('hidden') && pt && pt.closest && !pt.closest('.sp-menu-anchor')) {
                dd.classList.add('hidden');
                const mb = document.getElementById('staff-menu-btn');
                if (mb) mb.setAttribute('aria-expanded', 'false');
            }
        }, { passive: true });
        const clearPointer = () => {
            state.pointerDownActive = false;
            state.lastInteractionAt = Date.now();
        };
        window.addEventListener('pointerup', clearPointer, { passive: true });
        window.addEventListener('pointercancel', clearPointer, { passive: true });

        // Area filter buttons & mobile select
        document.querySelectorAll('[data-area-filter]').forEach(btn => {
            btn.addEventListener('click', () => {
                state.areaFilter = btn.getAttribute('data-area-filter') || 'All';
                document.querySelectorAll('[data-area-filter]').forEach(b =>
                    b.classList.toggle('active', b.getAttribute('data-area-filter') === state.areaFilter)
                );
                const spSel = document.getElementById('sp-mobile-area-select');
                if (spSel) spSel.value = state.areaFilter;
                try { localStorage.setItem('aiseki_staff_region', state.areaFilter); } catch (e) {}
                state.heldLowerOrderKeys = null;
                renderWorkspace({ allowFlip: false });
            });
        });

        const spAreaSel = document.getElementById('sp-mobile-area-select');
        if (spAreaSel) {
            spAreaSel.addEventListener('change', () => {
                state.areaFilter = spAreaSel.value || 'All';
                document.querySelectorAll('[data-area-filter]').forEach(b =>
                    b.classList.toggle('active', b.getAttribute('data-area-filter') === state.areaFilter)
                );
                try { localStorage.setItem('aiseki_staff_region', state.areaFilter); } catch (e) {}
                state.heldLowerOrderKeys = null;
                renderWorkspace({ allowFlip: false });
            });
        }

        // Column header sort (click active column again to toggle desc/asc) & mobile sort
        const applySort = (sortKey, fromSelect) => {
            const nextKey = sortKey || 'women';
            if (!fromSelect && state.sortBy === nextKey) {
                state.sortDir = state.sortDir === 'desc' ? 'asc' : 'desc';
            } else {
                state.sortBy = nextKey;
                state.sortDir = 'desc';
            }
            const arrowChar = state.sortDir === 'asc' ? '▴' : '▾';
            const ariaSortVal = state.sortDir === 'asc' ? 'ascending' : 'descending';
            document.querySelectorAll('[data-sort-col]').forEach(th => {
                const active = th.getAttribute('data-sort-col') === state.sortBy;
                th.classList.toggle('active', active);
                th.setAttribute('aria-sort', active ? ariaSortVal : 'none');
                const arr = th.querySelector('.sp-sort-arrow');
                if (arr) arr.textContent = active ? arrowChar : '';
            });
            const spSort = document.getElementById('sp-mobile-sort-select');
            if (spSort && spSort.value !== state.sortBy) spSort.value = state.sortBy;
            state.heldLowerOrderKeys = null;
            renderWorkspace({ allowFlip: true });
        };

        document.querySelectorAll('[data-sort-col]').forEach(th => {
            th.addEventListener('click', () => applySort(th.getAttribute('data-sort-col'), false));
        });
        const spSortSel = document.getElementById('sp-mobile-sort-select');
        if (spSortSel) {
            spSortSel.addEventListener('change', () => applySort(spSortSel.value, true));
        }

        // Search inputs (PC & Mobile)
        const pcSearch = document.getElementById('staff-search-input');
        const pcClear = document.getElementById('staff-search-clear');
        const spSearch = document.getElementById('sp-mobile-search-input');
        const syncSearch = (val) => {
            state.search = String(val || '');
            if (pcSearch && pcSearch.value !== state.search) pcSearch.value = state.search;
            if (spSearch && spSearch.value !== state.search) spSearch.value = state.search;
            if (pcClear) pcClear.classList.toggle('hidden', state.search.length === 0);
            state.heldLowerOrderKeys = null;
            renderWorkspace({ allowFlip: false });
        };
        if (pcSearch) pcSearch.addEventListener('input', () => syncSearch(pcSearch.value));
        if (spSearch) spSearch.addEventListener('input', () => syncSearch(spSearch.value));
        if (pcClear) pcClear.addEventListener('click', () => syncSearch(''));

        const spSearchBtn = document.getElementById('sp-mobile-search-btn');
        if (spSearchBtn) {
            spSearchBtn.addEventListener('click', () => {
                const bar = document.getElementById('sp-mobile-search-bar');
                if (!bar) return;
                const open = bar.classList.toggle('is-open');
                if (open && spSearch) spSearch.focus();
            });
        }

        // Refresh, Freshness Chip & Retry buttons
        const refreshBtn = document.getElementById('staff-refresh-btn');
        if (refreshBtn) refreshBtn.addEventListener('click', () => fetchLiveStatus({ allowFlip: true, showToast: true }));
        const freshChipBtn = document.getElementById('staff-fresh-chip');
        if (freshChipBtn) freshChipBtn.addEventListener('click', () => fetchLiveStatus({ allowFlip: true, showToast: true }));
        const retryBtn = document.getElementById('staff-halt-retry-btn');
        if (retryBtn) retryBtn.addEventListener('click', () => fetchLiveStatus({ allowFlip: false, showToast: true }));

        // Hold bar manual apply
        const holdApply = document.getElementById('staff-hold-apply-btn');
        if (holdApply) {
            holdApply.addEventListener('click', () => {
                state.heldLowerOrderKeys = null;
                state.hasPendingOrderDrift = false;
                state.lastInteractionAt = 0;
                renderWorkspace({ allowFlip: true });
            });
        }

        // Dropdown menu toggle
        const menuBtn = document.getElementById('staff-menu-btn');
        const menuEl = document.getElementById('staff-dropdown-menu');
        const closeDropdown = () => {
            if (menuEl) menuEl.classList.add('hidden');
            if (menuBtn) menuBtn.setAttribute('aria-expanded', 'false');
        };
        if (menuBtn && menuEl) {
            menuBtn.addEventListener('click', e => {
                e.stopPropagation();
                const hidden = menuEl.classList.toggle('hidden');
                menuBtn.setAttribute('aria-expanded', hidden ? 'false' : 'true');
            });
        }

        // Inspector segment tabs + Cmd+F beforematch auto-activation
        document.querySelectorAll('[data-insp-tab]').forEach(btn => {
            btn.addEventListener('click', () => {
                state.inspectorTab = btn.getAttribute('data-insp-tab') || 'store';
                renderRightInspector(
                    (state.data && state.data.ranking) || [],
                    computeFreshnessState(state.data, Date.now(), state.networkOffline),
                    Date.now()
                );
            });
        });
        ['store', 'alerts', 'audit'].forEach(tab => {
            const panel = document.getElementById(`insp-panel-${tab}`);
            if (panel) {
                panel.addEventListener('beforematch', () => {
                    state.inspectorTab = tab;
                    renderRightInspector(
                        (state.data && state.data.ranking) || [],
                        computeFreshnessState(state.data, Date.now(), state.networkOffline),
                        Date.now()
                    );
                });
            }
        });

        // SNS Copy Button
        const snsCopy = document.getElementById('sns-copy-btn');
        if (snsCopy) {
            snsCopy.addEventListener('click', async () => {
                const ta = document.getElementById('sns-preview-textarea');
                if (!ta) return;
                try {
                    await navigator.clipboard.writeText(ta.value);
                    showToast('SNS速報テキストをコピーしました');
                } catch (e) {
                    ta.select();
                    showToast('テキストを選択しました');
                }
            });
        }

        // Global delegated click handler (with pointerdown Store-ID mis-tap guard!)
        document.addEventListener('click', e => {
            const t = (e.target && e.target.nodeType === 3) ? e.target.parentElement : e.target;
            if (!t || !t.closest) return;

            if (menuEl && !menuEl.classList.contains('hidden') && !t.closest('.sp-menu-anchor')) {
                closeDropdown();
            }

            const dismissHandle = t.closest('[data-sheet-dismiss]');
            if (dismissHandle) {
                if (dismissHandle._suppressNextClick) return;
                const targetId = dismissHandle.getAttribute('data-sheet-dismiss');
                if (targetId === 'staff-mobile-sheet') closeMobileSheet();
                else if (targetId) closeModalEl(targetId);
                return;
            }

            const closeModalBtn = t.closest('[data-close-modal]');
            if (closeModalBtn) {
                closeModalEl(closeModalBtn.getAttribute('data-close-modal'));
                return;
            }
            if (t.closest('[data-close-mobile-sheet]')) {
                closeMobileSheet();
                return;
            }

            const actionBtn = t.closest('[data-staff-action]');
            if (actionBtn) {
                const act = actionBtn.getAttribute('data-staff-action');
                closeDropdown();
                if (act === 'open-report') openReportModal();
                else if (act === 'open-comparison') openComparisonModal();
                else if (act === 'open-events') openEventsModal();
                else if (act === 'open-sns') openSnsModal();
                else if (act === 'toggle-theme') toggleStaffTheme();
                else if (act === 'toggle-view-mode') {
                    state.viewMode = state.viewMode === 'cards' ? 'table' : 'cards';
                    document.body.classList.toggle('staff-view-cards', state.viewMode === 'cards');
                    try { localStorage.setItem('aiseki_staff_view_mode', state.viewMode); } catch (err) {}
                    syncMenuLabels();
                    renderWorkspace({ allowFlip: false });
                } else if (act === 'toggle-events') {
                    state.showEvents = !state.showEvents;
                    try { localStorage.setItem('aiseki_staff_show_events', state.showEvents ? '1' : '0'); } catch (err) {}
                    syncMenuLabels();
                    renderWorkspace({ allowFlip: false });
                    showToast(state.showEvents ? 'イベント表示をオンにしました' : 'イベント表示をオフにしました');
                }
                return;
            }

            const setSelfBtn = t.closest('[data-set-self]');
            if (setSelfBtn) {
                setSelfStore(setSelfBtn.getAttribute('data-set-self'));
                return;
            }

            const dayBtn = t.closest('[data-insp-day]');
            if (dayBtn) {
                state.inspectorWeekday = dayBtn.getAttribute('data-insp-day') || '';
                renderRightInspector(
                    (state.data && state.data.ranking) || [],
                    computeFreshnessState(state.data, Date.now(), state.networkOffline),
                    Date.now()
                );
                if (!document.getElementById('staff-mobile-sheet').classList.contains('hidden')) {
                    openMobileSheet(state.selectedStoreKey);
                }
                return;
            }

            const deepBtn = t.closest('[data-open-deep-modal]');
            if (deepBtn) {
                openDeepAnalysisModal(deepBtn.getAttribute('data-open-deep-modal'));
                return;
            }

            const jumpBtn = t.closest('[data-jump-store]');
            if (jumpBtn) {
                selectStoreRow(jumpBtn.getAttribute('data-jump-store'), { forceOpen: true });
                return;
            }

            const pinBtn = t.closest('.pin-btn, .sp-pin-cell');
            if (pinBtn) {
                e.stopPropagation();
                const row = pinBtn.closest('.ranking-item[data-store]');
                const btnEl = pinBtn.classList.contains('pin-btn') ? pinBtn : pinBtn.querySelector('.pin-btn');
                const key = (row && row.getAttribute('data-store')) || (btnEl && btnEl.getAttribute('data-pin-store')) || '';
                togglePinStore(key);
                return;
            }

            if (t.closest('a, button, input, select, textarea, label')) return;

            const rowEl = t.closest('.ranking-item[data-store]');
            if (rowEl) {
                const rowKey = rowEl.getAttribute('data-store') || '';
                // Mis-tap guard: if row moved under finger between pointerdown and click, cancel selection
                if (e.detail > 0 && state.pointerDownRowKey && state.pointerDownRowKey !== rowKey) {
                    return;
                }
                selectStoreRow(rowKey);
                return;
            }

            // On Mobile/Tablet, tapping empty non-interactive header/background outside #staff-mobile-sheet dismisses the open sheet
            const mobSheet = document.getElementById('staff-mobile-sheet');
            if (mobSheet && !mobSheet.classList.contains('hidden') && !t.closest('#staff-mobile-sheet, .modal')) {
                closeMobileSheet();
            }
        });

        // Keyboard Navigation: ↑ / ↓ across rows, Enter for deep modal, Esc to return to Self Store or close modals, `/` for search
        document.addEventListener('keydown', e => {
            const anyOpenModal = ['analysis-modal', 'report-modal', 'comparison-modal', 'events-modal', 'sns-modal']
                .some(id => {
                    const m = document.getElementById(id);
                    return m && !m.classList.contains('hidden');
                });
            if (e.key === 'Escape') {
                if (anyOpenModal) {
                    ['analysis-modal', 'report-modal', 'comparison-modal', 'events-modal', 'sns-modal'].forEach(closeModalEl);
                    return;
                }
                const mobSheet = document.getElementById('staff-mobile-sheet');
                if (mobSheet && !mobSheet.classList.contains('hidden')) {
                    closeMobileSheet();
                    return;
                }
                if (menuEl && !menuEl.classList.contains('hidden')) {
                    closeDropdown();
                    return;
                }
                if (state.selfStoreKey) {
                    selectStoreRow(state.selfStoreKey, { forceOpen: true });
                }
                return;
            }
            if (anyOpenModal) return;
            const activeTag = document.activeElement ? document.activeElement.tagName : '';
            if (e.key === '/' && activeTag !== 'INPUT' && activeTag !== 'TEXTAREA') {
                if (pcSearch && (window.innerWidth || 1280) > 768) {
                    e.preventDefault();
                    pcSearch.focus();
                }
                return;
            }
            if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && activeTag !== 'INPUT' && activeTag !== 'SELECT' && activeTag !== 'TEXTAREA') {
                const allRows = Array.from(document.querySelectorAll('#pinned-list .ranking-item[data-store], #ranking-list .ranking-item[data-store]'));
                if (allRows.length === 0) return;
                const curIdx = allRows.findIndex(r => r.getAttribute('data-store') === state.selectedStoreKey);
                const nextIdx = e.key === 'ArrowDown'
                    ? Math.min(allRows.length - 1, curIdx + 1)
                    : Math.max(0, curIdx <= 0 ? 0 : curIdx - 1);
                if (nextIdx >= 0 && allRows[nextIdx]) {
                    e.preventDefault();
                    const nextKey = allRows[nextIdx].getAttribute('data-store');
                    selectStoreRow(nextKey);
                    const updatedRow = document.querySelector(`.ranking-item[data-store="${CSS.escape(nextKey)}"]`);
                    if (updatedRow) updatedRow.scrollIntoView({ block: 'nearest' });
                }
            } else if (e.key === 'Enter' && document.activeElement && document.activeElement.classList.contains('ranking-item')) {
                e.preventDefault();
                const rk = document.activeElement.getAttribute('data-store');
                if (rk) selectStoreRow(rk);
            }
        });

        ['analysis-modal', 'report-modal', 'comparison-modal', 'events-modal', 'sns-modal'].forEach(id => {
            bindSafeBackdropClose(id);
            bindSwipeDismissSurface(id, () => closeModalEl(id), true);
        });
        bindSwipeDismissSurface('staff-mobile-sheet', () => closeMobileSheet(), false);

        // Sleep/wake & tab return instant freshness check + status refresh
        document.addEventListener('visibilitychange', () => {
            if (document.visibilityState === 'visible') {
                const freshInfo = computeFreshnessState(state.data, Date.now(), state.networkOffline);
                syncFreshnessUI(freshInfo);
                if (!freshInfo.ageSec || freshInfo.ageSec >= 45) {
                    fetchLiveStatus({ allowFlip: false, silentTint: true });
                }
            }
        });
    }

    function init() {
        loadSavedPreferences();
        document.body.classList.toggle('staff-view-cards', state.viewMode === 'cards');

        // Seed prevCountsByKey from SSR initial payload so initial render does not flash tints
        if (state.data && Array.isArray(state.data.ranking)) {
            state.data.ranking.forEach(s => {
                const ck = resolveStoreDisplay(s).key;
                state.prevCountsByKey[ck] = {
                    w: Math.max(0, Number(s.women || 0)),
                    m: Math.max(0, Number(s.men || 0))
                };
            });
        }

        // Sync saved area filter UI
        document.querySelectorAll('[data-area-filter]').forEach(b =>
            b.classList.toggle('active', b.getAttribute('data-area-filter') === state.areaFilter)
        );
        const spAreaSel = document.getElementById('sp-mobile-area-select');
        if (spAreaSel) spAreaSel.value = state.areaFilter;

        syncMenuLabels();
        bindEvents();
        renderWorkspace({ allowFlip: false });

        // Periodic two-clock freshness ticker (ticks elapsed minutes even if network hangs)
        setInterval(() => {
            const freshInfo = computeFreshnessState(state.data, Date.now(), state.networkOffline);
            syncFreshnessUI(freshInfo);
            if (state.hasPendingOrderDrift && !isInteractionHoldActive()) {
                state.heldLowerOrderKeys = null;
                state.hasPendingOrderDrift = false;
                renderWorkspace({ allowFlip: true });
            }
        }, CLOCK_TICK_MS);

        // Background 60s live telemetry poll
        setInterval(() => {
            if (document.visibilityState === 'visible') {
                fetchLiveStatus({ allowFlip: true, fromBackgroundPoll: true });
            }
        }, POLL_INTERVAL_MS);
    }

    // Export deterministic pure functions for unit-test parity verification
    window.StaffProMonitor = {
        parseObservedCount,
        computeFreshnessState,
        isStoreIndividuallyStale,
        computeWatchShare,
        normalizeBrandName,
        resolveStoreDisplay,
        fetchLiveStatus,
        getState: () => state
    };

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
