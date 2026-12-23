/**
 * 相席ナビ (AISEKI NAVI) - Main Application Script
 * Cached & Compressed for High-Speed Performance
 */

        const IS_STAFF = (window.APP_CONFIG && window.APP_CONFIG.isStaff) || false;
        const IS_STAFF_SESSION = IS_STAFF || Boolean(window.APP_CONFIG && window.APP_CONFIG.isStaffSession);
        const VALID_SAVED_REGIONS = new Set([
            'All', 'City:shinjuku', 'City:shibuya', 'City:umeda', 'City:namba', 'City:nagoya', 'City:fukuoka',
            'Kanto', 'Kinki', 'Chubu', 'Kyushu', 'Hokkaido', 'Tohoku', 'Chugoku', 'Shikoku', 'Korea'
        ]);
        const REGION_TO_ACTIVE_CITY = {
            'City:shinjuku': 'shinjuku',
            'City:shibuya': 'shibuya',
            'City:umeda': 'umeda',
            'City:namba': 'namba',
            'City:nagoya': 'nagoya',
            'City:fukuoka': 'fukuoka',
            'Hokkaido': 'sapporo',
            'Tohoku': 'sapporo',
            'Chugoku': 'hiroshima',
            'Korea': 'seoul'
        };
        function syncActiveCityFromRegion(regKey) {
            if (IS_STAFF) return;
            try {
                if (regKey === 'All') {
                    localStorage.removeItem('aiseki_active_city');
                } else if (REGION_TO_ACTIVE_CITY[regKey]) {
                    localStorage.setItem('aiseki_active_city', REGION_TO_ACTIVE_CITY[regKey]);
                }
            } catch (e) {}
        }
        let currentFilter = 'All';
        try {
            const regStorageKey = IS_STAFF ? 'aiseki_staff_region' : 'aiseki_selected_region';
            const savedReg = localStorage.getItem(regStorageKey) || 'All';
            if (VALID_SAVED_REGIONS.has(savedReg)) {
                currentFilter = savedReg;
            }
            const urlParams = new URLSearchParams(window.location.search || '');
            const qArea = (urlParams.get('area') || '').trim().toLowerCase();
            if (qArea && VALID_SAVED_REGIONS.has('City:' + qArea)) {
                currentFilter = 'City:' + qArea;
                syncActiveCityFromRegion(currentFilter);
            }
        } catch (e) {}
        let currentSearch = '';
        let currentSort = 'women';
        let currentAudience = 'men';
        let lastPinnedStoreName = '';
        let currentModalStoreName = '';
        let _openedDistinctStores = new Set();
        let _dismissedPinWatchStores = new Set();
        (function initInitialAudience() {
            if (IS_STAFF) return;
            try {
                const params = new URLSearchParams(window.location.search || '');
                const qMode = (params.get('mode') || '').toLowerCase();
                const savedAud = localStorage.getItem('aiseki_audience_mode') || 'men';
                if (qMode === 'women' || qMode === 'ladies') {
                    currentAudience = 'women';
                    localStorage.setItem('aiseki_audience_mode', 'women');
                } else if (qMode === 'men') {
                    currentAudience = 'men';
                    localStorage.setItem('aiseki_audience_mode', 'men');
                } else if (savedAud === 'women') {
                    currentAudience = 'women';
                }
            } catch (e) {}
        })();
        if (currentAudience === 'women') {
            currentSort = 'ladies_comfort';
        }
        let _chartJsLoadingPromise = null;
        let comparisonChartInstance = null;

        // --- Store Master (static/store_master.json): single source of truth for area label, coordinates & map anchor ---
        window.STORE_MASTER = {};
        let storeMasterMap = window.STORE_MASTER;
        let _brandInfoCache = Object.create(null);
        let _storeEventsCache = Object.create(null);
        let _lastRenderedSignature = '';
        let _updateUiRafId = null;
        let _pendingUiData = null;

        const STORE_SLUG_FALLBACK = {
            'OLG 渋谷本店': 'oriental-lounge-shibuya-honten',
            'OLG 恵比寿': 'oriental-lounge-ebisu',
            'OLG ag渋谷': 'ag-shibuya',
            'OLG 新宿': 'oriental-lounge-shinjuku',
            'OLG 上野': 'oriental-lounge-ueno',
            'OLG ag上野': 'ag-ueno',
            'OLG 錦糸町': 'oriental-lounge-kinshicho',
            'OLG 柏': 'oriental-lounge-kashiwa',
            'OLG 町田': 'oriental-lounge-machida',
            'OLG 横浜': 'oriental-lounge-yokohama',
            'OLG 大宮': 'oriental-lounge-omiya',
            'OLG 宇都宮': 'oriental-lounge-utsunomiya',
            'OLG 高崎': 'oriental-lounge-takasaki',
            'OLG 大阪駅前': 'oriental-lounge-osaka-ekimae',
            'OLG ag梅田': 'ag-umeda',
            'OLG 天満': 'oriental-lounge-tenma',
            'OLG 心斎橋': 'oriental-lounge-shinsaibashi',
            'OLG 難波': 'oriental-lounge-namba',
            'OLG 京都': 'oriental-lounge-kyoto',
            'OLG 神戸': 'oriental-lounge-kobe',
            'OLG 岡山': 'oriental-lounge-okayama',
            'OLG ag広島': 'ag-hiroshima',
            'OLG ag名古屋': 'ag-nagoya',
            'OLG 名古屋 錦': 'oriental-lounge-nagoya-nishiki',
            'OLG 名古屋 栄': 'oriental-lounge-nagoya-sakae',
            'OLG 静岡': 'oriental-lounge-shizuoka',
            'OLG 浜松': 'oriental-lounge-hamamatsu',
            'OLG ag金沢': 'ag-kanazawa',
            'OLG ag仙台': 'ag-sendai',
            'OLG 福岡': 'oriental-lounge-fukuoka',
            'OLG 小倉': 'oriental-lounge-kokura',
            'OLG 長崎': 'oriental-lounge-nagasaki',
            'OLG 大分': 'oriental-lounge-oita',
            'OLG 熊本': 'oriental-lounge-kumamoto',
            'OLG 宮崎': 'oriental-lounge-miyazaki',
            'OLG 鹿児島': 'oriental-lounge-kagoshima',
            'OLG ag沖縄': 'ag-okinawa',
            'OLG ソウル カンナム': 'oriental-lounge-seoul-gangnam',
            'OLG ソウル ホンデ': 'oriental-lounge-seoul-hongdae',
            'JIS SAPPORO': 'jis-sapporo',
            'JIS OMIYA': 'jis-omiya',
            'JIS SHINJUKU': 'jis-shinjuku',
            'JIS NISHISHINJUKU': 'jis-nishishinjuku',
            'JIS UMEDA': 'jis-umeda',
            'JIS NAMBA': 'jis-namba',
            'JIS CHAYAMACHI': 'jis-chayamachi',
            'JIS FUKUOKA': 'jis-fukuoka',
            'JIS KUMAMOTO': 'jis-kumamoto',
            'JIS MATSUYAMA': 'jis-matsuyama',
            'ASOBIBAR 新宿': 'asobibar-shinjuku',
            'ASOBIBAR 渋谷': 'asobibar-shibuya',
            'ASOBIBAR 恵比寿': 'asobibar-ebisu',
            'ASOBIBAR 梅田': 'asobibar-umeda',
            'ASOBIBAR 茶屋町': 'asobibar-chayamachi',
            'ASOBIBAR 心斎橋': 'asobibar-shinsaibashi',
            'ASOBIBAR 名古屋 栄': 'asobibar-nagoya-sakae',
            'ASOBIBAR 名古屋 住吉': 'asobibar-nagoya-sumiyoshi',
            'ASOBIBAR 神戸 三宮': 'asobibar-kobe-sannomiya',
            'ASOBIBAR 福岡 天神': 'asobibar-fukuoka-tenjin',
            'XIX OKAYAMA': 'xix-okayama',
            'YATAKOI UMEDA': 'yatakoi-umeda',
            'CLOVERS HIROSHIMA': 'clovers-hiroshima',
            'ALFA HIROSHIMA': 'alfa-hiroshima'
        };

        function getJstDate() {
            return new Date(Date.now() + 9 * 3600 * 1000);
        }
        function getJstHour() {
            return getJstDate().getUTCHours();
        }
        function getJstBusinessDayIndex() {
            const jst = getJstDate();
            if (jst.getUTCHours() <= 6) {
                jst.setUTCDate(jst.getUTCDate() - 1);
            }
            return jst.getUTCDay();
        }

        const PUBLIC_NAME_SLUG_FALLBACK = {
            'JIS（ジス）札幌': 'jis-sapporo',
            'JIS（ジス）大宮': 'jis-omiya',
            'JIS（ジス）新宿': 'jis-shinjuku',
            'JIS（ジス）西新宿': 'jis-nishishinjuku',
            'JIS（ジス）梅田': 'jis-umeda',
            'JIS（ジス）難波': 'jis-namba',
            'JIS（ジス）茶屋町': 'jis-chayamachi',
            'JIS（ジス）福岡': 'jis-fukuoka',
            'JIS（ジス）熊本': 'jis-kumamoto',
            'JIS（ジス）松山': 'jis-matsuyama',
            '相席ラウンジXIX 岡山': 'xix-okayama',
            'ヤタコイ 梅田茶屋町': 'yatakoi-umeda',
            '相席CLOVERS 広島': 'clovers-hiroshima',
            '相席ラウンジALFA 広島': 'alfa-hiroshima'
        };
        const _PUBLIC_TO_INTERNAL_FALLBACK = (() => {
            const slugToInternal = Object.create(null);
            for (const [intKey, sl] of Object.entries(STORE_SLUG_FALLBACK)) {
                if (sl && !slugToInternal[sl]) slugToInternal[sl] = intKey;
            }
            const pubToInternal = Object.create(null);
            for (const [pubName, sl] of Object.entries(PUBLIC_NAME_SLUG_FALLBACK)) {
                if (pubName && sl && slugToInternal[sl]) {
                    pubToInternal[pubName] = slugToInternal[sl];
                }
            }
            pubToInternal['オリエンタルラウンジ ソウル 江南(カンナム)'] = 'OLG ソウル カンナム';
            pubToInternal['オリエンタルラウンジ ソウル 弘大(ホンデ)'] = 'OLG ソウル ホンデ';
            return pubToInternal;
        })();
        function _toInternalMasterKey(name) {
            const s = String(name || '').trim();
            if (!s) return '';
            if (_PUBLIC_TO_INTERNAL_FALLBACK[s]) return _PUBLIC_TO_INTERNAL_FALLBACK[s];
            if (window.STORE_MASTER) {
                if (window.STORE_MASTER[s]) return s;
                for (const k of Object.keys(window.STORE_MASTER)) {
                    const info = window.STORE_MASTER[k];
                    if (info && (info.seo_name === s || info.display_name === s)) return k;
                }
            }
            if (s.indexOf('オリエンタルラウンジ ') === 0) return 'OLG ' + s.slice('オリエンタルラウンジ '.length);
            if (s.indexOf('ag（アグ）') === 0) return 'OLG ag' + s.slice('ag（アグ）'.length);
            if (s.indexOf('ASOBIBAR（アソビバー）') === 0) return 'ASOBIBAR ' + s.slice('ASOBIBAR（アソビバー）'.length);
            if (s.indexOf('JIS（ジス）') === 0) return 'JIS ' + s.slice('JIS（ジス）'.length);
            if (s.indexOf('相席ラウンジXIX ') === 0) return 'XIX ' + s.slice('相席ラウンジXIX '.length);
            if (s.indexOf('ヤタコイ ') === 0) return 'YATAKOI ' + s.slice('ヤタコイ '.length);
            if (s.indexOf('相席CLOVERS ') === 0) return 'CLOVERS ' + s.slice('相席CLOVERS '.length);
            if (s.indexOf('相席ラウンジALFA ') === 0) return 'ALFA ' + s.slice('相席ラウンジALFA '.length);
            return s;
        }
        function getStoreMasterInfo(storeName) {
            const key = String(storeName || '').trim();
            if (!key || !window.STORE_MASTER) return null;
            const normKey = _toInternalMasterKey(key);
            if (window.STORE_MASTER[key]) return window.STORE_MASTER[key];
            if (window.STORE_MASTER[normKey]) return window.STORE_MASTER[normKey];
            for (const k of Object.keys(window.STORE_MASTER)) {
                const info = window.STORE_MASTER[k];
                if (info && (info.seo_name === key || info.display_name === key)) return info;
            }
            return null;
        }
        function getStoreSlug(storeName) {
            if (storeName && typeof storeName === 'object' && storeName.slug) {
                return String(storeName.slug).trim();
            }
            const key = String(storeName || '').trim();
            if (!key) return '';
            if (window.lastData) {
                const pools = [window.lastData.ranking, window.lastData.full_data];
                for (const pool of pools) {
                    if (!Array.isArray(pool)) continue;
                    for (let i = 0; i < pool.length; i++) {
                        const it = pool[i];
                        if (it && it.slug && (it.name === key || it.seo_name === key)) {
                            return String(it.slug).trim();
                        }
                    }
                }
            }
            const mInfo = getStoreMasterInfo(key);
            if (mInfo && mInfo.slug) return String(mInfo.slug).trim();
            const normKey = _toInternalMasterKey(key);
            return STORE_SLUG_FALLBACK[key] || STORE_SLUG_FALLBACK[normKey] || PUBLIC_NAME_SLUG_FALLBACK[key] || '';
        }
        (function loadStoreMaster() {
            const doFetchMaster = () => {
                fetch('/static/store_master.json?v=20261211')
                    .then(r => r.ok ? r.json() : null)
                    .then(d => {
                        if (d && d.stores) {
                            window.STORE_MASTER = d.stores;
                            storeMasterMap = d.stores;
                            _brandInfoCache = Object.create(null);
                            if (currentSort === 'nearby' && userLocation && window.lastData && typeof updateUI === 'function') {
                                updateUI(window.lastData);
                            }
                        }
                    })
                    .catch(() => {});
            };
            if ('requestIdleCallback' in window) {
                window.requestIdleCallback(doFetchMaster, { timeout: 2500 });
            } else {
                setTimeout(doFetchMaster, 800);
            }
        })();

        // --- First-party analytics (event + short label only, no personal data) ---
        function trackEvent(event, label) {
            if (IS_STAFF || IS_STAFF_SESSION) return;
            try {
                const body = JSON.stringify({ event: String(event || ''), label: String(label || '').slice(0, 80) });
                if (navigator.sendBeacon) {
                    navigator.sendBeacon('/api/track', new Blob([body], { type: 'application/json' }));
                } else {
                    fetch('/api/track', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body, keepalive: true }).catch(() => {});
                }
            } catch (e) {}
        }
        window.trackEvent = trackEvent;

        document.addEventListener('click', (e) => {
            const a = e.target && e.target.closest ? e.target.closest('a, button') : null;
            if (!a) return;
            const id = a.id || '';
            const href = a.getAttribute('href') || '';
            const store = (typeof currentModalStoreName !== 'undefined' && currentModalStoreName) || '';
            if (id === 'modal-map-cafe-btn') trackEvent('map_cafe', store);
            else if (id === 'modal-map-bar-btn') trackEvent('map_bar', store);
            else if (id === 'modal-map-shisha-btn') trackEvent('map_bar', store ? `${store}:shisha` : 'shisha');
            else if (id === 'modal-map-yokocho-btn') trackEvent('map_bar', store ? `${store}:yokocho` : 'yokocho');
            else if (a.classList && a.classList.contains('map-btn') && a.closest('#modal-second-venue-cards')) {
                const vCard = a.closest('.second-venue-card');
                const vCat = vCard ? (vCard.getAttribute('data-category') || '') : '';
                const mapLbl = (vCat && vCat !== 'cafe' && vCat !== 'bar') ? (store ? `${store}:${vCat}` : vCat) : store;
                trackEvent(vCat === 'cafe' ? 'map_cafe' : 'map_bar', mapLbl);
            }
            else if (id === 'modal-official-link' || id === 'modal-top-official-link') trackEvent('official_click', store);
            else if (href.includes('x.com/aiseki_navi')) trackEvent('sns_click', 'x');
            else if (href.includes('threads.net/@aiseki_navi1') || href.includes('threads.com/@aiseki_navi1')) trackEvent('sns_click', 'threads');
            else if (href.includes('instagram.com/aiseki_navi1')) trackEvent('sns_click', 'instagram');
            else if (href.includes('note.com/aiseki_navi')) trackEvent('sns_click', 'note');
        }, true);

        // --- Store Events & Campaign State ---
        window.allEvents = [];
        let _eventsFetched = false;

        const AREA_ALIASES = {
            '西新宿': ['西新宿', 'nishishinjuku'],
            '新宿': ['新宿', 'shinjuku'],
            '茶屋町': ['茶屋町', 'chayamachi'],
            '梅田': ['梅田', 'umeda'],
            '大宮': ['大宮', 'omiya'],
            '渋谷': ['渋谷', 'shibuya'],
            '恵比寿': ['恵比寿', 'ebisu'],
            '上野': ['上野', 'ueno'],
            '六本木': ['六本木', 'roppongi'],
            '銀座': ['銀座', 'ginza'],
            '池袋': ['池袋', 'ikebukuro'],
            '町田': ['町田', 'machida'],
            '横浜': ['横浜', 'yokohama'],
            '千葉': ['千葉', 'chiba'],
            '柏': ['柏', 'kashiwa'],
            '錦糸町': ['錦糸町', 'kinshicho'],
            '難波': ['難波', 'なんば', 'namba'],
            '心斎橋': ['心斎橋', 'shinsaibashi'],
            '京都': ['京都', 'kyoto'],
            '神戸': ['神戸', 'kobe'],
            '福岡': ['福岡', '天神', 'fukuoka', 'tenjin'],
            '小倉': ['小倉', 'kokura'],
            '熊本': ['熊本', 'kumamoto'],
            '松山': ['松山', 'matsuyama'],
            '札幌': ['札幌', 'sapporo'],
            '仙台': ['仙台', 'sendai'],
            '名古屋': ['名古屋', 'nagoya'],
            '栄': ['栄', '名古屋栄', 'sakae'],
            '名古屋錦': ['名古屋錦', '名古屋 錦', 'nishiki'],
            '広島': ['広島', 'hiroshima'],
            '岡山': ['岡山', 'okayama'],
            '宇都宮': ['宇都宮', 'utsunomiya'],
            '高崎': ['高崎', 'takasaki'],
            '金沢': ['金沢', 'kanazawa'],
            '静岡': ['静岡', 'shizuoka'],
            '浜松': ['浜松', 'hamamatsu'],
            '天満': ['天満', 'tenma'],
            '大阪駅前': ['大阪駅前', 'osaka'],
            '長崎': ['長崎', 'nagasaki'],
            '大分': ['大分', 'oita'],
            '宮崎': ['宮崎', 'miyazaki'],
            '鹿児島': ['鹿児島', 'kagoshima'],
            '沖縄': ['沖縄', 'okinawa']
        };

        // --- Geolocation Coordinates for Each Major Area & Brand Hub ---
        const AREA_COORDINATES = {
            '西新宿': { lat: 35.6918, lng: 139.6974 },
            '新宿': { lat: 35.6938, lng: 139.7034 },
            '茶屋町': { lat: 34.7058, lng: 135.4988 },
            '梅田': { lat: 34.7025, lng: 135.4983 },
            '大宮': { lat: 35.9063, lng: 139.6240 },
            '渋谷': { lat: 35.6595, lng: 139.7005 },
            '恵比寿': { lat: 35.6467, lng: 139.7101 },
            '上野': { lat: 35.7118, lng: 139.7744 },
            '六本木': { lat: 35.6628, lng: 139.7314 },
            '銀座': { lat: 35.6719, lng: 139.7649 },
            '池袋': { lat: 35.7295, lng: 139.7109 },
            '町田': { lat: 35.5420, lng: 139.4457 },
            '横浜': { lat: 35.4658, lng: 139.6220 },
            '千葉': { lat: 35.6131, lng: 140.1134 },
            '柏': { lat: 35.8622, lng: 139.9710 },
            '錦糸町': { lat: 35.6967, lng: 139.8144 },
            '難波': { lat: 34.6669, lng: 135.5013 },
            'なんば': { lat: 34.6669, lng: 135.5013 },
            '心斎橋': { lat: 34.6750, lng: 135.5005 },
            '京都': { lat: 35.0037, lng: 135.7701 },
            '河原町': { lat: 35.0037, lng: 135.7701 },
            '神戸': { lat: 34.6946, lng: 135.1934 },
            '三宮': { lat: 34.6946, lng: 135.1934 },
            '福岡': { lat: 33.5897, lng: 130.3986 },
            '天神': { lat: 33.5897, lng: 130.3986 },
            '中洲': { lat: 33.5930, lng: 130.4060 },
            '小倉': { lat: 33.8863, lng: 130.8828 },
            '熊本': { lat: 32.8032, lng: 130.7079 },
            '松山': { lat: 33.8392, lng: 132.7656 },
            '高松': { lat: 34.3428, lng: 134.0465 },
            '札幌': { lat: 43.0554, lng: 141.3533 },
            'すすきの': { lat: 43.0554, lng: 141.3533 },
            '仙台': { lat: 38.2619, lng: 140.8710 },
            '国分町': { lat: 38.2619, lng: 140.8710 },
            '名古屋': { lat: 35.1706, lng: 136.9039 },
            '栄': { lat: 35.1685, lng: 136.9080 },
            '錦': { lat: 35.1712, lng: 136.9045 },
            '広島': { lat: 34.3928, lng: 132.4636 },
            '岡山': { lat: 34.6663, lng: 133.9185 },
            '宇都宮': { lat: 36.5590, lng: 139.8984 },
            '高崎': { lat: 36.3225, lng: 139.0127 },
            '金沢': { lat: 36.5613, lng: 136.6562 },
            '静岡': { lat: 34.9717, lng: 138.3891 },
            '浜松': { lat: 34.7037, lng: 137.7348 },
            '天満': { lat: 34.7050, lng: 135.5130 },
            '大阪駅前': { lat: 34.7010, lng: 135.4980 },
            '長崎': { lat: 32.7448, lng: 129.8737 },
            '大分': { lat: 33.2382, lng: 131.6067 },
            '宮崎': { lat: 31.9111, lng: 131.4239 },
            '鹿児島': { lat: 31.5966, lng: 130.5571 },
            '沖縄': { lat: 26.2166, lng: 127.6842 },
            '那覇': { lat: 26.2166, lng: 127.6842 },
            'カンナム': { lat: 37.4979, lng: 127.0276 },
            '江南': { lat: 37.4979, lng: 127.0276 },
            'ホンデ': { lat: 37.5563, lng: 126.9236 },
            '弘大': { lat: 37.5563, lng: 126.9236 },
            'ソウル': { lat: 37.5665, lng: 126.9780 }
        };

        const REGION_DEFAULT_COORDINATES = {
            'Kanto': { lat: 35.6895, lng: 139.6917 },
            'Kinki': { lat: 34.6937, lng: 135.5023 },
            'Chubu': { lat: 35.1815, lng: 136.9066 },
            'Kyushu': { lat: 33.5904, lng: 130.4017 },
            'Hokkaido': { lat: 43.0642, lng: 141.3469 },
            'Tohoku': { lat: 38.2682, lng: 140.8694 },
            'Chugoku': { lat: 34.3853, lng: 132.4553 },
            'Shikoku': { lat: 33.8416, lng: 132.7657 },
            'Korea': { lat: 37.5665, lng: 126.9780 }
        };

        // Japanese map for English store names
        const EN_TO_JA_COORDS = {
            'NISHISHINJUKU': '西新宿', 'SHINJUKU': '新宿', 'SHIBUYA': '渋谷',
            'EBISU': '恵比寿', 'UENO': '上野', 'MACHIDA': '町田', 'KASHIWA': '柏',
            'OMIYA': '大宮', 'YOKOHAMA': '横浜', 'UTSUNOMIYA': '宇都宮',
            'TAKASAKI': '高崎', 'SAPPORO': '札幌', 'SENDAI': '仙台',
            'NAGOYA': '名古屋', 'SHIZUOKA': '静岡', 'HAMAMATSU': '浜松',
            'KANAZAWA': '金沢', 'CHAYAMACHI': '茶屋町', 'UMEDA': '梅田',
            'NAMBA': '難波', 'SHINSAIBASHI': '心斎橋', 'TENMA': '天満',
            'KYOTO': '京都', 'KOBE': '神戸', 'OKAYAMA': '岡山',
            'HIROSHIMA': '広島', 'MATSUYAMA': '松山', 'FUKUOKA': '福岡',
            'KOKURA': '小倉', 'NAGASAKI': '長崎', 'OITA': '大分',
            'KUMAMOTO': '熊本', 'MIYAZAKI': '宮崎', 'KAGOSHIMA': '鹿児島',
            'OKINAWA': '沖縄', 'SEOUL': 'ソウル', 'GANGNAM': 'カンナム',
            'HONGDAE': 'ホンデ'
        };

        function getStoreCoordinates(store) {
            const master = getStoreMasterInfo(store.name);
            if (master && typeof master.lat === 'number' && typeof master.lng === 'number') {
                return { lat: master.lat, lng: master.lng };
            }
            const rawName = String(store.name || '').toUpperCase();
            let searchTarget = rawName;

            // Expand romanized tokens to Japanese (e.g. JIS UMEDA -> JIS UMEDA 梅田)
            const words = rawName.replace(/[^A-Z0-9]/g, ' ').split(/\s+/);
            for (const w of words) {
                if (EN_TO_JA_COORDS[w]) {
                    searchTarget += ' ' + EN_TO_JA_COORDS[w];
                }
            }

            // Check keys sorted by length descending so '西新宿' matches before '新宿'
            const sortedAreaKeys = Object.keys(AREA_COORDINATES).sort((a, b) => b.length - a.length);
            for (const key of sortedAreaKeys) {
                if (searchTarget.includes(key.toUpperCase())) {
                    return AREA_COORDINATES[key];
                }
            }

            // Fallback to region center
            if (store.region && REGION_DEFAULT_COORDINATES[store.region]) {
                return REGION_DEFAULT_COORDINATES[store.region];
            }
            return { lat: 35.6895, lng: 139.6917 };
        }

        function calculateDistanceKm(lat1, lon1, lat2, lon2) {
            const R = 6371; // Earth radius in km
            const dLat = (lat2 - lat1) * Math.PI / 180;
            const dLon = (lon2 - lon1) * Math.PI / 180;
            const a = Math.sin(dLat / 2) * Math.sin(dLat / 2) +
                      Math.cos(lat1 * Math.PI / 180) * Math.cos(lat2 * Math.PI / 180) *
                      Math.sin(dLon / 2) * Math.sin(dLon / 2);
            const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
            return R * c;
        }

        let userLocation = null;
        let isLocating = false;

        function setNearbySort() {
            if (userLocation) {
                const prevSortBtn = document.querySelector('.sort-controls .sort-btn.active');
                currentSort = 'nearby';
                _pendingListFlipReason = 'sort';
                document.querySelectorAll('.sort-btn').forEach(b => {
                    b.classList.toggle('active', b.dataset.sort === 'nearby');
                });
                const nextSortBtn = document.querySelector('.sort-controls .sort-btn.active');
                _animatePillGlide(nextSortBtn && nextSortBtn.closest('.sort-controls'), prevSortBtn, nextSortBtn);
                syncMobileSortTrigger();
                if (window.lastData) updateUI(window.lastData);
                return;
            }

            if (!navigator.geolocation) {
                alert('お使いのブラウザ・端末は位置情報機能に対応していません。');
                return;
            }

            if (isLocating) return;
            isLocating = true;
            const btn = document.getElementById('nearby-sort-btn');
            if (btn) btn.textContent = '取得中...';

            navigator.geolocation.getCurrentPosition(
                (pos) => {
                    isLocating = false;
                    userLocation = {
                        lat: pos.coords.latitude,
                        lng: pos.coords.longitude
                    };
                    if (btn) btn.textContent = '現在地順';
                    const prevSortBtn = document.querySelector('.sort-controls .sort-btn.active');
                    currentSort = 'nearby';
                    _pendingListFlipReason = 'sort';
                    document.querySelectorAll('.sort-btn').forEach(b => {
                        b.classList.toggle('active', b.dataset.sort === 'nearby');
                    });
                    const nextSortBtn = document.querySelector('.sort-controls .sort-btn.active');
                    _animatePillGlide(nextSortBtn && nextSortBtn.closest('.sort-controls'), prevSortBtn, nextSortBtn);
                    syncMobileSortTrigger();
                    if (window.lastData) updateUI(window.lastData);
                },
                (err) => {
                    isLocating = false;
                    if (btn) btn.textContent = '現在地順';
                    console.warn('Geolocation error:', err);
                    if (err.code === 1) {
                        alert('位置情報の利用が許可されませんでした。ブラウザや端末の設定で位置情報を許可して再度お試しください。');
                    } else {
                        alert('現在地を取得できませんでした。電波の良い場所で再度お試しください。');
                    }
                },
                { enableHighAccuracy: false, timeout: 8000, maximumAge: 60000 }
            );
        }

        const JIS_STORE_TO_AREAS = {
            'JIS SHINJUKU': ['新宿', 'shinjuku'],
            'JIS NISHISHINJUKU': ['西新宿', 'nishishinjuku'],
            'JIS UMEDA': ['梅田', 'umeda'],
            'JIS CHAYAMACHI': ['茶屋町', 'chayamachi'],
            'JIS NAMBA': ['難波', 'なんば', 'namba'],
            'JIS FUKUOKA': ['福岡', '天神', 'fukuoka', 'tenjin'],
            'JIS SAPPORO': ['札幌', 'sapporo'],
            'JIS OMIYA': ['大宮', 'omiya'],
            'JIS KUMAMOTO': ['熊本', 'kumamoto'],
            'JIS MATSUYAMA': ['松山', 'matsuyama']
        };

        const OLG_17_STORES_JS = [
            'OLG ag仙台', 'OLG 宇都宮', 'OLG 高崎', 'OLG 大宮', 'OLG 柏', 'OLG 錦糸町',
            'OLG ag上野', 'OLG 上野', 'OLG 新宿', 'OLG 渋谷本店', 'OLG ag渋谷',
            'OLG 恵比寿', 'OLG 町田', 'OLG 横浜', 'OLG 難波', 'OLG 福岡', 'OLG 小倉'
        ];

        function _storeMatchesArea(storeName, areaKeyword) {
            const intStore = _toInternalMasterKey(storeName);
            const intKw = _toInternalMasterKey(areaKeyword);
            const cleanStore = String(intStore || storeName || '').toUpperCase().replace(/\s+/g, '');
            const cleanKw = String(intKw || areaKeyword || '').toUpperCase().replace(/\s+/g, '');
            if (!cleanStore || !cleanKw) return false;

            if (intStore && intKw && intStore.toUpperCase() === intKw.toUpperCase()) {
                return true;
            }

            // 0. Canonical full store name exact match (e.g. 'OLG 新宿', 'OLG ag渋谷', 'OLG 名古屋 栄')
            if (cleanKw.startsWith('OLG') || cleanKw.startsWith('JIS') || cleanKw.startsWith('ALFA') || cleanKw.startsWith('CLOVERS') || cleanKw.startsWith('XIX') || cleanKw.startsWith('YATAKOI')) {
                return cleanStore === cleanKw;
            }

            // 1. Direct exact matching for JIS shops
            const cleanJis = String(intStore || storeName).toUpperCase().trim();
            if (JIS_STORE_TO_AREAS[cleanJis]) {
                const ak = String(areaKeyword).toLowerCase().trim();
                return JIS_STORE_TO_AREAS[cleanJis].includes(ak);
            }

            // 2. Strict ag vs OLG brand separation across ALL cities
            const isAgStore = cleanStore.includes('AG');
            const isAgKw = cleanKw.includes('AG');
            if (isAgStore !== isAgKw) return false;

            // 3. Shibuya Honten vs Shibuya Ekimae separation
            if (cleanStore.includes('渋谷駅前')) {
                if (cleanKw.includes('渋谷本店') || cleanKw === '渋谷' || cleanKw === 'SHIBUYA') return false;
            }
            if (cleanStore.includes('渋谷本店')) {
                if (cleanKw.includes('渋谷駅前')) return false;
            }

            // 4. Nagoya Sakae vs Nishiki separation & Kinshicho guard
            if (cleanStore.includes('錦糸町') || cleanStore.includes('KINSHICHO')) {
                if (cleanKw === '錦' || cleanKw === 'NISHIKI' || cleanKw.includes('名古屋') || cleanKw.includes('NAGOYA')) return false;
            }
            if (cleanKw.includes('錦糸町') || cleanKw.includes('KINSHICHO')) {
                if (!cleanStore.includes('錦糸町') && !cleanStore.includes('KINSHICHO')) return false;
            }
            if (cleanStore.includes('栄')) {
                if (cleanKw.includes('錦') || cleanKw.includes('NISHIKI') || cleanKw === '名古屋' || cleanKw === 'NAGOYA') return false;
            }
            if (cleanStore.includes('錦') && !cleanStore.includes('錦糸町')) {
                if (cleanKw.includes('栄') || cleanKw.includes('SAKAE') || cleanKw === '名古屋' || cleanKw === 'NAGOYA') return false;
            }

            // 5. Shinjuku vs Nishishinjuku & Umeda vs Chayamachi vs Osaka Ekimae separation
            if (cleanStore.includes('西新宿') || cleanStore.includes('NISHISHINJUKU')) {
                if (cleanKw === 'SHINJUKU' || cleanKw === '新宿') return false;
            }
            if ((cleanStore.includes('SHINJUKU') || cleanStore.includes('新宿')) && !cleanStore.includes('NISHI') && !cleanStore.includes('西新宿')) {
                if (cleanKw.includes('西新宿') || cleanKw.includes('NISHISHINJUKU')) return false;
            }
            if (cleanStore.includes('茶屋町') || cleanStore.includes('CHAYAMACHI')) {
                if (['UMEDA', '梅田', '東梅田', '大阪駅前'].includes(cleanKw)) return false;
            }
            if (cleanStore.includes('大阪駅前')) {
                if (['UMEDA', '梅田', '東梅田', '茶屋町', 'CHAYAMACHI'].includes(cleanKw)) return false;
            }
            if ((cleanStore.includes('UMEDA') || cleanStore.includes('梅田')) && !cleanStore.includes('CHAYAMACHI') && !cleanStore.includes('茶屋町')) {
                if (cleanKw.includes('茶屋町') || cleanKw.includes('CHAYAMACHI') || cleanKw.includes('大阪駅前')) return false;
            }

            // 6. Direct substring match
            if (cleanKw.includes(cleanStore) || cleanStore.includes(cleanKw)) return true;

            // 7. Alias mapping match
            const sn = String(storeName).toLowerCase().replace(/\s+/g, '');
            const ak = String(areaKeyword).toLowerCase().replace(/\s+/g, '');
            for (const [key, aliases] of Object.entries(AREA_ALIASES)) {
                if (key.toLowerCase() === ak || aliases.some(a => a.toLowerCase() === ak)) {
                    if (aliases.some(alias => sn.includes(alias.toLowerCase()))) return true;
                }
            }
            return false;
        }

        let _eventsLoadingPromise = null;

        function _getBadgeTypeForStoreEvents(matchedEvs) {
            if (!matchedEvs || matchedEvs.length === 0) return '';
            return matchedEvs.some(e => e.tag === '割引・特典') ? '公式特典' : '公式フェア';
        }

        async function loadEvents() {
            if (_eventsFetched && window.allEvents.length > 0) return window.allEvents;
            if (_eventsLoadingPromise) return _eventsLoadingPromise;
            _eventsLoadingPromise = (async () => {
                try {
                    const res = await fetch('/api/events');
                    if (res.ok) {
                        const data = await res.json();
                        window.allEvents = data.events || [];
                        _storeEventsCache = Object.create(null);
                        _eventsFetched = true;
                        // Re-render ranking ONLY if visible event badges actually differ from SSR badges
                        if (shouldShowEvents() && window.lastData && Array.isArray(window.lastData.ranking)) {
                            const hasDiff = window.lastData.ranking.some(s => {
                                const computed = _getBadgeTypeForStoreEvents(getStoreSpecificEvents(s.name));
                                return computed !== (s.ssr_event_badge || '');
                            });
                            if (hasDiff) {
                                updateUI(window.lastData);
                            } else {
                                const staleState = getDataStaleState(window.lastData);
                                _lastRenderedSignature = _computeUiSignature(window.lastData) + `#stale:${staleState}`;
                            }
                        }
                    }
                } catch (err) {
                    console.warn('Failed to load events:', err);
                } finally {
                    _eventsLoadingPromise = null;
                }
                return window.allEvents;
            })();
            return _eventsLoadingPromise;
        }

        function getEventsForStore(storeName) {
            if (!window.allEvents || window.allEvents.length === 0) return [];
            const key = String(storeName || '').trim();
            if (_storeEventsCache[key] && _storeEventsCache[key].all) {
                return _storeEventsCache[key].all;
            }
            const intName = _toInternalMasterKey(key);
            const clean = key.toUpperCase();
            const cleanInt = intName.toUpperCase();
            const isJis = clean.includes('JIS') || cleanInt.includes('JIS');
            const isOlg = clean.includes('OLG') || clean.includes('ORIENTAL') || clean.includes('オリエンタル') || cleanInt.includes('OLG') || cleanInt.includes('AG');

            const all = window.allEvents.filter(ev => {
                // Filter out ubiquitous default perks & administrative notices
                const t = ev.title || '';
                if (t.includes('フード食べ放題') || t.includes('女性限定フード') || t.includes('イベントを一挙ご紹介') ||
                    t.includes('各店イベント') || t.includes('今月のイベント') || t.includes('募集停止') ||
                    t.includes('メンテナンス') || t.includes('システム障害') || t.includes('規約改定') ||
                    t.includes('プライバシーポリシー') || t.includes('臨時休業') || t.includes('営業時間変更のお知らせ')) return false;
                const evStoreUp = ev.store_name ? String(ev.store_name).toUpperCase().trim() : '';
                if (evStoreUp && (evStoreUp === clean || evStoreUp === cleanInt || _toInternalMasterKey(ev.store_name).toUpperCase().trim() === cleanInt)) return true;

                if (isJis && ev.brand === 'JIS') {
                    if (!ev.target_stores || ev.target_stores.length === 0) {
                        return ev.target_label === '全店共通' || ev.target_label === 'JIS全店';
                    }
                    return ev.target_stores.some(area => _storeMatchesArea(storeName, area));
                }
                if (isOlg && (ev.brand === 'OLG' || ev.brand === 'オリエンタルラウンジ' || ev.brand === 'ORIENTAL_LOUNGE')) {
                    let targets = ev.target_stores || [];
                    if (targets.length === 0 && t.includes('17店舗')) {
                        targets = OLG_17_STORES_JS;
                    }
                    if (!targets || targets.length === 0) {
                        return ev.target_label === '全店共通' && (t.includes('【全店】') || t.includes('【全店舗】'));
                    }
                    return targets.some(area => _storeMatchesArea(storeName, area));
                }
                return false;
            });
            const specific = all.filter(e => {
                const es = e.store_name ? String(e.store_name).toUpperCase().trim() : '';
                return (es && (es === clean || es === cleanInt || _toInternalMasterKey(e.store_name).toUpperCase().trim() === cleanInt)) ||
                    (e.target_stores && e.target_stores.length > 0 && e.target_label !== '全店共通' && e.target_label !== 'JIS全店') ||
                    (e.title && e.title.includes('17店舗'));
            });
            _storeEventsCache[key] = { all, specific };
            return all;
        }

        // Returns only STORE-SPECIFIC events (excludes all-store / brand-wide events)
        function getStoreSpecificEvents(storeName) {
            if (!window.allEvents || window.allEvents.length === 0) return [];
            const key = String(storeName || '').trim();
            if (_storeEventsCache[key] && _storeEventsCache[key].specific) {
                return _storeEventsCache[key].specific;
            }
            getEventsForStore(storeName);
            return (_storeEventsCache[key] && _storeEventsCache[key].specific) || [];
        }

        // --- Staff Events Visibility Control ---
        // In staff mode, events are hidden by default to prioritize analytics and operations
        let staffHideEvents = false;
        if (IS_STAFF) {
            try {
                staffHideEvents = localStorage.getItem('olg_staff_hide_events') !== 'false';
            } catch (e) {
                staffHideEvents = true;
            }
        }

        function shouldShowEvents() {
            if (IS_STAFF && staffHideEvents) return false;
            return true;
        }

        function toggleStaffEvents() {
            if (!IS_STAFF) return;
            staffHideEvents = !staffHideEvents;
            try {
                localStorage.setItem('olg_staff_hide_events', staffHideEvents ? 'true' : 'false');
            } catch (e) {}
            applyStaffEventsState();
            if (typeof showRefreshToast === 'function') {
                showRefreshToast(staffHideEvents ? 'イベント非表示に設定しました（業務集中）' : 'イベント表示をONにしました');
            }
            if (!staffHideEvents && !_eventsFetched) {
                loadEvents();
            }
            if (window.lastData && window.lastData.ranking) {
                updateUI(window.lastData);
            }
        }

        function applyStaffEventsState() {
            if (!IS_STAFF) return;
            document.body.classList.toggle('staff-events-hidden', staffHideEvents);

            const toggleBtn = document.getElementById('staff-toggle-events-btn');
            const toggleIcon = document.getElementById('staff-toggle-events-icon');
            const toggleLabel = document.getElementById('staff-toggle-events-label');
            const headerEventsBtn = document.getElementById('events-btn');

            if (headerEventsBtn) {
                headerEventsBtn.style.display = staffHideEvents ? 'none' : '';
            }

            if (toggleBtn && toggleLabel) {
                toggleBtn.style.background = '';
                toggleBtn.style.borderColor = '';
                toggleBtn.style.color = '';
                if (staffHideEvents) {
                    toggleBtn.classList.remove('active');
                    toggleBtn.classList.add('events-hidden');
                    if (toggleIcon) toggleIcon.textContent = '●';
                    toggleLabel.textContent = 'イベント非表示: ON';
                } else {
                    toggleBtn.classList.remove('events-hidden');
                    toggleBtn.classList.add('active');
                    if (toggleIcon) toggleIcon.textContent = '●';
                    toggleLabel.textContent = 'イベント表示: ON';
                }
            }
        }

        if (IS_STAFF) {
            applyStaffEventsState();
            document.addEventListener('DOMContentLoaded', applyStaffEventsState);
        }
        const THEME_ORDER = ['default', 'list', 'light'];
        const THEME_LABELS = {
            default: 'ダークモード（ニュートラル黒）',
            list: 'リストモード（1行表示）',
            light: 'ライトモード（昼・白背景）'
        };
        let currentScheme = 'dark';
        let currentDensity = 'card';
        try {
            const savedSc = localStorage.getItem('aiseki_color_scheme');
            const savedDn = localStorage.getItem('aiseki_view_density');
            const legacyTheme = localStorage.getItem('olg_view_theme') || (localStorage.getItem('olg_compact_view') === 'true' ? 'list' : 'default');
            currentScheme = savedSc ? (savedSc === 'light' ? 'light' : 'dark') : (legacyTheme === 'light' ? 'light' : 'dark');
            currentDensity = savedDn ? (savedDn === 'list' ? 'list' : 'card') : ((legacyTheme === 'list' || localStorage.getItem('olg_compact_view') === 'true') ? 'list' : 'card');
        } catch (e) {}
        let currentTheme = currentDensity === 'list' ? 'list' : (currentScheme === 'light' ? 'light' : 'default');
        let pinnedStores = [];
        try {
            const rawPinned = localStorage.getItem('olg_pinned_stores');
            const parsedPinned = rawPinned ? JSON.parse(rawPinned) : [];
            if (Array.isArray(parsedPinned)) {
                pinnedStores = Array.from(new Set(parsedPinned.map(v => String(v || '').trim()).filter(Boolean)));
            }
        } catch (e) {
            pinnedStores = [];
        }

        function applyThemeClasses() {
            const isLight = currentScheme === 'light';
            const isList = currentDensity === 'list';
            currentTheme = isList ? 'list' : (isLight ? 'light' : 'default');
            document.body.classList.remove('theme-flat');
            document.body.classList.toggle('theme-light', isLight);
            document.body.classList.toggle('compact-mode', isList);
            document.body.classList.toggle('theme-list', isList);
            if (isList) {
                document.querySelectorAll('#ranking-list .ranking-item.is-inspector-selected, #pinned-list .ranking-item.is-inspector-selected, #preopen-ranking-list .ranking-item.is-inspector-selected').forEach(el => {
                    el.classList.remove('is-inspector-selected');
                });
            }
            document.documentElement.classList.toggle('theme-light', isLight);
            document.documentElement.setAttribute('data-scheme', isLight ? 'light' : 'dark');
            document.documentElement.setAttribute('data-density', isList ? 'list' : 'card');
            // Purge any in-flight pill glide ghosts carrying previous theme RGB background colors
            document.querySelectorAll('.an-pill-glide-ghost').forEach(g => {
                try {
                    if (typeof g.getAnimations === 'function') {
                        g.getAnimations().forEach(a => a.cancel());
                    }
                } catch (e) {}
                g.remove();
            });
            document.querySelectorAll('.is-pill-receiving').forEach(el => el.classList.remove('is-pill-receiving'));
            document.querySelectorAll('.an-pill-glide-host').forEach(el => el.classList.remove('an-pill-glide-host'));
            document.querySelectorAll('.theme-pill-btn').forEach(btn => {
                const bt = btn.dataset.theme;
                const active = (bt === 'list' && isList) || (bt === 'light' && isLight && !isList) || (bt === 'default' && !isLight && !isList);
                btn.classList.toggle('active', active);
            });
            const quickLbl = document.getElementById('quick-daylight-label');
            if (quickLbl) {
                quickLbl.textContent = isLight ? 'ダーク' : 'ライト';
            }
            const compactBtn = document.getElementById('compact-btn');
            const compactLbl = document.getElementById('compact-btn-label');
            if (compactBtn) {
                compactBtn.classList.toggle('active', isList);
            }
            if (compactLbl) {
                compactLbl.textContent = isList ? 'カード' : 'リスト';
            }
            const metaTheme = document.getElementById('meta-theme-color');
            if (metaTheme) {
                metaTheme.setAttribute('content', isLight ? '#f6f6f7' : '#111113');
            }
        }

        // Apply saved scheme & density immediately on load
        let staffPinFocus = false;
        let _staffPrevDensityBeforeWatch = null;
        if (IS_STAFF) {
            try {
                staffPinFocus = localStorage.getItem('aiseki_staff_pin_focus') === '1';
                if (staffPinFocus) {
                    _staffPrevDensityBeforeWatch = currentDensity;
                    currentDensity = 'list';
                }
            } catch (e) {
                staffPinFocus = false;
            }
        }
        applyThemeClasses();

        function syncStaffPinFocusState() {
            if (!IS_STAFF) return;
            const renderedPinCount = document.querySelectorAll('#pinned-list .ranking-item').length;
            const hasPins = renderedPinCount > 0;
            document.body.classList.toggle('staff-watch-compact', staffPinFocus);
            document.body.classList.toggle('has-staff-pins', staffPinFocus && hasPins);
            const btn = document.getElementById('staff-pin-focus-btn');
            const lbl = document.getElementById('staff-pin-focus-label');
            const hint = document.getElementById('staff-watch-hint');
            if (btn) btn.classList.toggle('active', staffPinFocus);
            if (lbl) {
                lbl.textContent = staffPinFocus
                    ? (hasPins ? `1画面ウォッチ: ON（固定${renderedPinCount}店）` : '1画面ウォッチ: ON（1行スリム）')
                    : '1画面競合ウォッチ';
            }
            if (hint) {
                hint.classList.toggle('hidden', !(staffPinFocus && !hasPins));
            }
        }

        function toggleStaffPinFocus() {
            if (!IS_STAFF) return;
            staffPinFocus = !staffPinFocus;
            try {
                localStorage.setItem('aiseki_staff_pin_focus', staffPinFocus ? '1' : '0');
            } catch (e) {}
            if (staffPinFocus) {
                _staffPrevDensityBeforeWatch = currentDensity;
                currentDensity = 'list';
                applyThemeClasses();
            } else {
                currentDensity = _staffPrevDensityBeforeWatch || 'card';
                _staffPrevDensityBeforeWatch = null;
                applyThemeClasses();
            }
            syncStaffPinFocusState();
            if (typeof showRefreshToast === 'function') {
                showRefreshToast(staffPinFocus ? '1画面競合ウォッチをONにしました' : '通常表示に戻しました');
            }
        }
        window.toggleStaffPinFocus = toggleStaffPinFocus;

        if (IS_STAFF) {
            syncStaffPinFocusState();
            document.addEventListener('DOMContentLoaded', syncStaffPinFocusState);
        }

        function persistSchemeAndDensity() {
            try {
                localStorage.setItem('aiseki_color_scheme', currentScheme);
                localStorage.setItem('aiseki_view_density', currentDensity);
                localStorage.setItem('olg_compact_view', currentDensity === 'list' ? 'true' : 'false');
                localStorage.setItem('olg_view_theme', currentScheme === 'light' ? 'light' : 'default');
            } catch (e) {}
        }

        function setViewTheme(themeName, notify = false) {
            if (themeName === 'list') {
                currentDensity = 'list';
            } else if (themeName === 'card') {
                currentDensity = 'card';
            } else if (themeName === 'light') {
                currentScheme = 'light';
            } else {
                currentScheme = 'dark';
            }
            persistSchemeAndDensity();
            applyThemeClasses();
            if (typeof refreshActiveChartsTheme === 'function') {
                refreshActiveChartsTheme();
            }
            if (typeof refreshPcInspectorTheme === 'function') {
                refreshPcInspectorTheme();
            }
            if (notify && typeof showRefreshToast === 'function') {
                showRefreshToast(`表示切替: ${THEME_LABELS[currentTheme] || ''}`);
            }
        }

        function toggleDayNightTheme() {
            currentScheme = (currentScheme === 'light') ? 'dark' : 'light';
            persistSchemeAndDensity();
            applyThemeClasses();
            if (typeof refreshActiveChartsTheme === 'function') {
                refreshActiveChartsTheme();
            }
            if (typeof refreshPcInspectorTheme === 'function') {
                refreshPcInspectorTheme();
            }
        }

        function toggleCardListView() {
            currentDensity = (currentDensity === 'list') ? 'card' : 'list';
            persistSchemeAndDensity();
            applyThemeClasses();
            if (typeof refreshPcInspectorTheme === 'function') {
                refreshPcInspectorTheme();
            }
        }
        window.toggleCardListView = toggleCardListView;

        function toggleMobileSearch() {
            const omni = document.getElementById('plan2-omnibar');
            const btn = document.getElementById('sp-search-toggle-btn');
            const inp = document.getElementById('search-input');
            if (!omni) return;
            const open = omni.classList.toggle('is-search-open');
            if (btn) btn.classList.toggle('active', open);
            if (open && inp) {
                setTimeout(() => { try { inp.focus(); } catch (e) {} }, 30);
            }
        }
        window.toggleMobileSearch = toggleMobileSearch;

        // Domain change announcement banner logic
        function initDomainNotice() {
            if (IS_STAFF) return;
            try {
                if (!localStorage.getItem('hide_domain_notice_aiseki_navi_v1')) {
                    const banner = document.getElementById('domain-notice-banner');
                    if (banner) banner.classList.remove('hidden');
                }
            } catch (e) {}
        }
        function dismissDomainNotice() {
            const banner = document.getElementById('domain-notice-banner');
            if (banner) {
                banner.style.opacity = '0';
                banner.style.transform = 'translateY(-6px)';
                setTimeout(() => {
                    banner.classList.add('hidden');
                }, 200);
            }
            try {
                localStorage.setItem('hide_domain_notice_aiseki_navi_v1', '1');
            } catch (e) {}
        }
        function initHowToOnboarding() {
            // Auto-popup disabled to avoid interrupting first-time visitors and Core Web Vitals.
            // Users can open #how-to-modal anytime via the "使い方" button.
        }

        if (document.readyState === 'loading') {
            document.addEventListener('DOMContentLoaded', () => {
                initDomainNotice();
            });
        } else {
            initDomainNotice();
        }

        function toggleCompact() {
            const idx = THEME_ORDER.indexOf(currentTheme);
            const nextTheme = THEME_ORDER[(idx + 1) % THEME_ORDER.length];
            setViewTheme(nextTheme, false);
        }

        // Save Pinned Stores & surface 1-tap Watch / Home-Screen prompt on add
        function _isWomenAudienceActive() {
            return !IS_STAFF && currentAudience === 'women';
        }

        function _defaultWatchCondForAudience() {
            return _isWomenAudienceActive() ? 'women_comfort' : 'zero_wait';
        }

        function _watchCtaLabelForAudience(armed) {
            if (armed) return '通知待機中（解除）';
            return _isWomenAudienceActive() ? '女子待ち0で通知' : '女性優位で通知';
        }

        function _lineConsultCtaLabelForAudience() {
            return _isWomenAudienceActive() ? '友達にLINEで送る' : '相方にLINEで送る';
        }

        function _getVoterDeviceId() {
            try {
                let id = localStorage.getItem('aiseki_voter_id');
                if (!id) {
                    id = (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : (Date.now().toString(36) + Math.random().toString(36).slice(2));
                    localStorage.setItem('aiseki_voter_id', id);
                }
                return id;
            } catch (e) {
                return '';
            }
        }

        function _getSavedStoreWatchCond(storeName) {
            const slug = getStoreSlug(storeName);
            if (!slug) return '';
            try {
                const raw = localStorage.getItem('aiseki_watch_' + slug);
                if (!raw) return '';
                const parsed = JSON.parse(raw);
                if (parsed && parsed.cond && (Date.now() - Number(parsed.ts || 0) < 6 * 3600 * 1000)) {
                    return String(parsed.cond);
                }
                localStorage.removeItem('aiseki_watch_' + slug);
            } catch (e) {}
            return '';
        }

        async function _toggleStoreWatchCore(storeName, statusEl) {
            if (!storeName || _isKoreaStore({ name: storeName })) return '';
            const slug = getStoreSlug(storeName);
            if (!slug) return '';
            const storageKey = 'aiseki_watch_' + slug;
            const bgPushKey = 'olg_bg_push_v1:' + slug;
            const existing = _getSavedStoreWatchCond(storeName);
            if (existing) {
                try {
                    localStorage.removeItem(storageKey);
                    localStorage.removeItem(bgPushKey);
                } catch (e) {}
                if ('serviceWorker' in navigator && 'PushManager' in window) {
                    try {
                        const reg = await navigator.serviceWorker.getRegistration();
                        const sub = reg ? await reg.pushManager.getSubscription() : null;
                        if (sub) {
                            const sj = sub.toJSON();
                            await fetch('/api/push/unsubscribe', {
                                method: 'POST',
                                headers: { 'Content-Type': 'application/json' },
                                body: JSON.stringify({ endpoint: sj.endpoint, store_slug: slug })
                            });
                        }
                    } catch (e) {}
                }
                if (statusEl) statusEl.textContent = 'この店舗の通知待機を解除しました。';
                return '';
            }

            const isW = _isWomenAudienceActive();
            const cond = _defaultWatchCondForAudience();
            // Request Notification permission synchronously inside user gesture BEFORE first await fetch (Safari / iOS requirement)
            let perm = 'default';
            const canWebPush = ('serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window);
            if (canWebPush) {
                try {
                    perm = Notification.permission === 'granted'
                        ? 'granted'
                        : await Notification.requestPermission();
                } catch (e) {
                    perm = 'default';
                }
            }

            const isProbe = IS_STAFF_SESSION || /(?:^|[?&])staff_test=(?:1|true)(?:&|$)/i.test(window.location.search || '');
            let rateLimited = false;
            try {
                const payload = {
                    store_name: _toInternalMasterKey(storeName) || storeName,
                    target_cond: cond,
                    voter_id: _getVoterDeviceId()
                };
                if (isProbe) payload.staff_test = true;
                const wiRes = await fetch('/api/watch-intent', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(payload)
                });
                if (wiRes.status === 429) {
                    rateLimited = true;
                }
            } catch (e) {}

            if (rateLimited) {
                if (statusEl) statusEl.textContent = '短時間に多くの設定が行われたため、少し時間をおいてお試しください。';
                return '';
            }

            try {
                localStorage.setItem(storageKey, JSON.stringify({ cond: cond, ts: Date.now() }));
            } catch (e) {}

            let pushNote = isW
                ? 'この画面を開いている間、毎分の自動更新で女子待ち0目安（女性3名以上かつ男性先行）到達をお知らせします。'
                : 'この画面を開いている間、毎分の自動更新で女性優位（10名以上かつ女性>=男性）到達をお知らせします。';
            if (canWebPush && perm === 'granted') {
                try {
                    const reg = await navigator.serviceWorker.getRegistration();
                    if (reg) {
                        await navigator.serviceWorker.ready;
                        let sub = await reg.pushManager.getSubscription();
                        if (!sub) {
                            const keyRes = await fetch('/api/push/vapid-public-key');
                            const keyJson = await keyRes.json();
                            const pubKey = keyJson && (keyJson.public_key || keyJson.publicKey);
                            if (pubKey) {
                                const pad = '='.repeat((4 - (pubKey.length % 4)) % 4);
                                const b64 = (pubKey + pad).replace(/-/g, '+').replace(/_/g, '/');
                                const rawData = window.atob(b64);
                                const arr = new Uint8Array(rawData.length);
                                for (let i = 0; i < rawData.length; ++i) arr[i] = rawData.charCodeAt(i);
                                sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: arr });
                            }
                        }
                        if (sub) {
                            const subPayload = {
                                store_name: _toInternalMasterKey(storeName) || storeName,
                                store_slug: slug,
                                target_cond: cond,
                                subscription: sub.toJSON()
                            };
                            if (isProbe) subPayload.staff_test = true;
                            const sr = await fetch('/api/push/subscribe', {
                                method: 'POST',
                                headers: { 'Content-Type': 'application/json' },
                                body: JSON.stringify(subPayload)
                            });
                            if (sr.ok) {
                                try {
                                    localStorage.setItem(bgPushKey, JSON.stringify({ cond: cond, ts: Date.now() }));
                                } catch (e) {}
                                pushNote = isW
                                    ? '通知設定完了：画面を閉じていても女子待ち0・案内スムーズになり次第お知らせします。'
                                    : '通知設定完了：画面を閉じていても女性優位（待ち0目安）になり次第お知らせします。';
                            }
                        }
                    }
                } catch (e) {}
            } else if (/iPhone|iPad|iPod/i.test(navigator.userAgent || '') && !isPwaStandalone()) {
                pushNote = '監視を開始しました（iPhoneは共有メニュー →「ホーム画面に追加」で画面を閉じていても無料通知が届きます）。';
            }
            if (statusEl) statusEl.textContent = pushNote;
            return cond;
        }

        function syncPinWatchPromptUI(storeName) {
            if (IS_STAFF) return;
            const box = document.getElementById('pin-watch-prompt');
            if (!box) return;
            if (!storeName || !pinnedStores.includes(storeName) || _isKoreaStore({ name: storeName }) || _dismissedPinWatchStores.has(storeName)) {
                box.classList.add('hidden');
                return;
            }
            const isW = _isWomenAudienceActive();
            const bInfo = detectBrandInfo(storeName);
            const cond = _getSavedStoreWatchCond(storeName);
            const txtEl = document.getElementById('pin-watch-prompt-text');
            const armBtn = document.getElementById('pin-watch-arm-btn');
            const pwaBtn = document.getElementById('pin-pwa-shortcut-btn');
            if (txtEl) {
                if (cond) {
                    txtEl.textContent = isW || cond === 'women_comfort'
                        ? `「${bInfo.fullDisplayTitle}」を監視中（女子待ち0・案内スムーズでお知らせ）`
                        : `「${bInfo.fullDisplayTitle}」を監視中（女性10名以上かつ女性優位でお知らせ）`;
                } else {
                    txtEl.textContent = isW
                        ? `「${bInfo.fullDisplayTitle}」を固定しました。女子待ち0（即案内目安）になったら通知を受け取れます。`
                        : `「${bInfo.fullDisplayTitle}」を固定しました。女性優位（待ち0目安）になったら通知を受け取れます。`;
                }
            }
            if (armBtn) {
                const armed = Boolean(cond);
                armBtn.setAttribute('aria-pressed', armed ? 'true' : 'false');
                armBtn.classList.toggle('is-active', armed);
                armBtn.textContent = _watchCtaLabelForAudience(armed);
            }
            if (pwaBtn) {
                const showPwa = !isPwaStandalone() && isMobileInstallTarget();
                pwaBtn.classList.toggle('hidden', !showPwa);
            }
            box.classList.remove('hidden');
        }

        async function armPinnedStoreWatch() {
            const target = (lastPinnedStoreName && pinnedStores.includes(lastPinnedStoreName))
                ? lastPinnedStoreName
                : (pinnedStores[pinnedStores.length - 1] || '');
            if (!target) return;
            lastPinnedStoreName = target;
            _dismissedPinWatchStores.delete(target);
            const stEl = document.getElementById('pin-watch-status');
            await _toggleStoreWatchCore(target, stEl);
            syncPinWatchPromptUI(target);
        }

        async function triggerHeaderWatchNotify() {
            let target = '';
            if (typeof selectedInspectorStoreName === 'string' && selectedInspectorStoreName && !_isKoreaStore({ name: selectedInspectorStoreName })) {
                target = selectedInspectorStoreName;
            } else if (lastPinnedStoreName && pinnedStores.includes(lastPinnedStoreName)) {
                target = lastPinnedStoreName;
            } else if (pinnedStores.length > 0) {
                target = pinnedStores[pinnedStores.length - 1];
            } else if (window.lastData && Array.isArray(window.lastData.ranking)) {
                const firstDom = window.lastData.ranking.find(s => s && s.name && !_isKoreaStore(s));
                if (firstDom) target = firstDom.name;
            }
            if (!target) return;
            if (!pinnedStores.includes(target) && typeof togglePin === 'function') {
                togglePin(target);
            } else {
                lastPinnedStoreName = target;
                _dismissedPinWatchStores.delete(target);
                syncPinWatchPromptUI(target);
            }
            const box = document.getElementById('pin-watch-prompt');
            if (box) {
                box.classList.remove('hidden');
                try { box.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); } catch (e) {}
            }
            await armPinnedStoreWatch();
        }

        function dismissPinWatchPrompt() {
            if (lastPinnedStoreName) {
                _dismissedPinWatchStores.add(lastPinnedStoreName);
            }
            const box = document.getElementById('pin-watch-prompt');
            if (box) box.classList.add('hidden');
            const stEl = document.getElementById('pin-watch-status');
            if (stEl) stEl.textContent = '';
        }

        function syncModalWatchUI(storeName) {
            if (IS_STAFF) return;
            const bar = document.getElementById('modal-top-consult-bar');
            const lineLbl = document.getElementById('modal-line-consult-label');
            const btn = document.getElementById('modal-quick-watch-btn');
            const lbl = document.getElementById('modal-quick-watch-label');
            const st = document.getElementById('modal-quick-watch-status');
            if (lineLbl) lineLbl.textContent = _lineConsultCtaLabelForAudience();
            if (!bar) return;
            const isKor = _isKoreaStore({ name: storeName });
            if (btn) btn.classList.toggle('hidden', isKor);
            if (st) st.textContent = '';
            if (!btn || isKor) return;
            const cond = _getSavedStoreWatchCond(storeName);
            const armed = Boolean(cond);
            btn.setAttribute('aria-pressed', armed ? 'true' : 'false');
            btn.classList.toggle('is-active', armed);
            if (lbl) lbl.textContent = _watchCtaLabelForAudience(armed);
        }

        async function toggleModalStoreWatch() {
            if (!currentModalStoreName) return;
            const st = document.getElementById('modal-quick-watch-status');
            const cond = await _toggleStoreWatchCore(currentModalStoreName, st);
            const btn = document.getElementById('modal-quick-watch-btn');
            const lbl = document.getElementById('modal-quick-watch-label');
            if (btn) {
                const armed = Boolean(cond);
                btn.setAttribute('aria-pressed', armed ? 'true' : 'false');
                btn.classList.toggle('is-active', armed);
                if (lbl) lbl.textContent = _watchCtaLabelForAudience(armed);
            }
            if (lastPinnedStoreName === currentModalStoreName) {
                syncPinWatchPromptUI(currentModalStoreName);
            }
        }

        function evaluatePinnedWatchLiveStatus(data) {
            if (IS_STAFF || !data || !Array.isArray(data.ranking)) return;
            const stEl = document.getElementById('pin-watch-status');
            for (let i = 0; i < data.ranking.length; i++) {
                const found = data.ranking[i];
                if (!found || !found.name) continue;
                const sname = found.name;
                const cond = _getSavedStoreWatchCond(sname);
                if (!cond) continue;
                const w = Number(found.women || 0);
                const m = Number(found.men || 0);
                const tot = w + m;
                const wpct = tot > 0 ? Math.round((w / tot) * 100) : 0;
                const hit = (cond === 'female_55' && w >= 10 && wpct >= 55)
                    || (cond === 'zero_wait' && w >= 10 && w >= m)
                    || (cond === 'evening_peak' && w >= 14)
                    || (cond === 'women_comfort' && w >= 3 && tot >= 8 && m >= w);
                if (hit) {
                    const b = detectBrandInfo(sname);
                    const msg = cond === 'women_comfort'
                        ? `条件到達：${b.fullDisplayTitle} が現在 女性${w}名・男性${m}名（女子待ち0・案内スムーズ圏）です。`
                        : `条件到達：${b.fullDisplayTitle} が現在 女性${w}名・男性${m}名（女性比${wpct}%）で入店好機です。`;
                    if (pinnedStores.includes(sname) && !_dismissedPinWatchStores.has(sname) && stEl) {
                        const box = document.getElementById('pin-watch-prompt');
                        if (box) box.classList.remove('hidden');
                        stEl.textContent = msg;
                    } else if (currentModalStoreName === sname) {
                        const mst = document.getElementById('modal-quick-watch-status');
                        if (mst) mst.textContent = msg;
                    }
                    break;
                }
            }
        }

        function togglePin(storeName) {
            const normName = String(storeName || '').trim();
            if (!normName) return;
            const wasPinned = pinnedStores.includes(normName);
            if (wasPinned) {
                pinnedStores = pinnedStores.filter(name => name !== normName);
                if (lastPinnedStoreName === normName) {
                    lastPinnedStoreName = pinnedStores[pinnedStores.length - 1] || '';
                }
            } else {
                pinnedStores.push(normName);
                lastPinnedStoreName = normName;
                _dismissedPinWatchStores.delete(normName);
                if (!IS_STAFF) {
                    try { localStorage.setItem('aiseki_high_intent', '1'); } catch (e) {}
                }
                if (typeof isPcSplitActive === 'function' && isPcSplitActive()) {
                    selectedInspectorStore = normName;
                }
            }
            try {
                localStorage.setItem('olg_pinned_stores', JSON.stringify(pinnedStores));
            } catch (e) {}
            syncStaffPinFocusState();

            // Re-render immediately (with smooth FLIP card glide between list & pinned section)
            _pendingListFlipReason = 'pin';
            if (window.lastData) {
                updateUI(window.lastData);
            }
            if (!IS_STAFF) {
                if (!wasPinned) {
                    syncPinWatchPromptUI(normName);
                    checkPwaBannerVisibility();
                } else {
                    syncPinWatchPromptUI(lastPinnedStoreName);
                }
            }
        }

        const SEARCH_KANA_ALIASES = [
            ['しんじゅく', '新宿 西新宿'],
            ['しぶや', '渋谷'],
            ['えびす', '恵比寿'],
            ['うえの', '上野'],
            ['きんしちょう', '錦糸町'],
            ['まちだ', '町田'],
            ['よこはま', '横浜'],
            ['おおみや', '大宮'],
            ['かしわ', '柏'],
            ['うつのみや', '宇都宮'],
            ['たかさき', '高崎'],
            ['なごや', '名古屋 栄 錦'],
            ['さかえ', '栄 名古屋'],
            ['にしき', '錦 名古屋'],
            ['うめだ', '梅田 茶屋町 大阪駅前'],
            ['ちゃやまち', '茶屋町 梅田'],
            ['なんば', '難波 心斎橋'],
            ['しんさいばし', '心斎橋 難波'],
            ['てんま', '天満'],
            ['きょうと', '京都'],
            ['こうべ', '神戸 三宮'],
            ['さんのみや', '神戸 三宮'],
            ['ひろしま', '広島'],
            ['おかやま', '岡山'],
            ['まつやま', '松山'],
            ['ふくおか', '福岡 天神 小倉'],
            ['てんじん', '福岡 天神'],
            ['こくら', '小倉'],
            ['さっぽろ', '札幌 すすきの'],
            ['せんだい', '仙台'],
            ['おきなわ', '沖縄 那覇']
        ];

        function expandSearchQueryWithAliases(q) {
            if (!q) return '';
            for (let i = 0; i < SEARCH_KANA_ALIASES.length; i++) {
                const [kana, kanji] = SEARCH_KANA_ALIASES[i];
                if (q === kana || kana.startsWith(q) && q.length >= 3) {
                    return { raw: q, altTokens: kanji.toLowerCase().split(/\s+/) };
                }
            }
            return { raw: q, altTokens: null };
        }

        function syncSearchClearBtn() {
            const input = document.getElementById('search-input');
            const clearBtn = document.getElementById('search-clear-btn');
            if (!clearBtn) return;
            const hasVal = Boolean(input && String(input.value || '').length > 0);
            clearBtn.classList.toggle('hidden', !hasVal);
        }

        function handleSearch(query) {
            currentSearch = String(query || '').trim().toLowerCase();
            syncSearchClearBtn();
            if (window.lastData) updateUI(window.lastData);
        }

        function clearSearchInput() {
            const input = document.getElementById('search-input');
            if (input) {
                input.value = '';
            }
            currentSearch = '';
            syncSearchClearBtn();
            if (window.lastData) updateUI(window.lastData);
            if (input) {
                try { input.focus(); } catch (e) {}
            }
        }

        function syncRegionFilterButtons() {
            document.querySelectorAll('.filter-btn[data-region]').forEach(b => {
                b.classList.toggle('active', b.dataset.region === currentFilter);
            });
            const moreBtn = document.getElementById('more-areas-btn');
            const morePop = document.getElementById('more-areas-popover');
            if (moreBtn) {
                const activeInMore = morePop ? morePop.querySelector(`.filter-btn[data-region="${currentFilter}"]`) : null;
                if (activeInMore) {
                    moreBtn.classList.add('active');
                    moreBtn.textContent = `${activeInMore.textContent.trim()} ▾`;
                } else {
                    moreBtn.classList.remove('active');
                    moreBtn.textContent = 'その他 ▾';
                }
            }
            const gpsChip = document.getElementById('quick-nearby-chip');
            if (gpsChip) {
                gpsChip.classList.toggle('active', currentSort === 'nearby');
            }
        }

        function resetAllFilters() {
            currentFilter = 'All';
            currentSearch = '';
            try { localStorage.setItem('aiseki_selected_region', 'All'); } catch (e) {}
            const input = document.getElementById('search-input');
            if (input) input.value = '';
            syncSearchClearBtn();
            syncRegionFilterButtons();
            if (window.lastData) {
                updateUI(window.lastData);
            }
        }

        (function initSearchEscapeShortcut() {
            const bindEsc = () => {
                const input = document.getElementById('search-input');
                if (!input || input._escBound) return;
                input._escBound = true;
                input.addEventListener('keydown', (e) => {
                    if (e.key === 'Escape' && input.value) {
                        e.preventDefault();
                        clearSearchInput();
                    }
                });
                syncSearchClearBtn();
            };
            bindEsc();
            if (document.readyState === 'loading') {
                document.addEventListener('DOMContentLoaded', bindEsc);
            }
        })();

        const UI_SVG_ARROW_NE = '<svg class="ui-svg-ne" width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 9L9 3M9 3H4.5M9 3V7.5"/></svg>';
        const UI_SVG_TREND_UP = '<svg class="moat-svg" width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="1 8.5 4.2 5.3 6.8 7 11 2.8"/></svg>';
        const UI_SVG_TREND_DOWN = '<svg class="moat-svg" width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="1 3.5 4.5 7 7 5 11 9"/></svg>';

        function stripBadgeEmojiPrefix(raw) {
            return String(raw || '')
                .replace(/^[\u{1F300}-\u{1FAFF}\u2600-\u27BF\u2197\u2198\uFE0E\uFE0F\s]+/gu, '')
                .replace(/^推定:\s*/, '')
                .trim();
        }

        function evaluateLadiesStoreJs(store) {
            const w = Math.max(0, Number(store && store.women) || 0);
            const m = Math.max(0, Number(store && store.men) || 0);
            const tot = w + m;
            if (tot === 0) {
                return { score: -1000, badge: '', cls: '', micro: '' };
            }
            let hasEv = false;
            let evTitle = '';
            if (shouldShowEvents() && store) {
                if (_eventsFetched && window.allEvents && window.allEvents.length > 0) {
                    const matched = getStoreSpecificEvents(store.name);
                    if (matched && matched.length > 0) {
                        hasEv = true;
                        evTitle = matched[0].title || '';
                    }
                } else if (store.ssr_event_badge) {
                    hasEv = true;
                    evTitle = store.ssr_event_title || '';
                }
            }
            const votes = (store && store.votes) || {};
            const evBonus = hasEv ? 45 : 0;
            const voteBonus = (votes.smooth > 0 && votes.smooth >= (votes.waiting || 0)) ? 15 : 0;
            const wpct = Math.round((w / tot) * 100);
            const mpct = 100 - wpct;
            const evSuffix = hasEv ? ` ・ 特典: ${escapeHtml((evTitle || '店舗限定イベント開催中').slice(0, 26))}` : '';

            if (w === 0 && m > 0) {
                return {
                    score: 65 + Math.min(20, m * 1.2) + evBonus * 0.5,
                    badge: '現在女性0名（1組目案内）',
                    cls: 'ladies-good',
                    title: `現在男性${m}名のみ・女性の1組目入店になるため近隣店とも比較推奨`,
                    micro: `現在男性${m}名のみ（女性1組目案内）${evSuffix}`
                };
            }
            if ((tot < 8 && m >= 1) || (w < 3 && m >= 4 && mpct >= 82)) {
                if (m >= 1 && m < 4 && w <= 6) {
                    return {
                        score: 150 + m * 8 + evBonus + voteBonus,
                        badge: 'ゆったり2軒目向き',
                        cls: 'ladies-good',
                        title: '落ち着いた人数帯・友達とカフェ感覚でゆっくり話したい夜向き',
                        micro: `落ち着いた人数帯・夜カフェ感覚で話しやすい${evSuffix}`
                    };
                }
                return {
                    score: 135 + Math.min(25, w * 8) + evBonus * 0.6,
                    badge: '少人数・男性先行',
                    cls: 'ladies-good',
                    title: `男性${m}名・女性${w}名（少人数帯）・待ち時間はほぼゼロ`,
                    micro: `少人数帯（男性${m}名・女性${w}名）${evSuffix}`
                };
            }
            if (w >= 3 && tot >= 8 && m >= 4 && m >= w && mpct <= 85) {
                const lead = m - w;
                return {
                    score: 300 + Math.min(45, lead * 2.5) + Math.min(55, m * 1.5) + evBonus + voteBonus,
                    badge: '女子待ち0・即案内圏',
                    cls: 'ladies-vip',
                    title: `女性${w}名・男性${m}名が来店中（男性比${mpct}%）・受付待ちほぼゼロで即案内されやすい状態`,
                    micro: `女性${w}名・男性${m}名（待ちほぼ0分）${evSuffix}`
                };
            }
            if (w >= 3 && tot >= 8 && m >= 4 && mpct > 85) {
                return {
                    score: 178 + evBonus * 0.6 + voteBonus * 0.5,
                    badge: '男性多め・即案内',
                    cls: 'ladies-good',
                    title: `男性比率${mpct}%と高め（男性${m}名・女性${w}名）・待ち時間はほぼゼロ`,
                    micro: `男性多め（男性${m}名・女性${w}名）${evSuffix}`
                };
            }
            if (m >= 4 && wpct <= 62) {
                return {
                    score: 215 + Math.min(45, m * 1.4) - Math.max(0, (w - m) * 1.2) + evBonus + voteBonus,
                    badge: 'スムーズ相席圏',
                    cls: 'ladies-good',
                    title: `男女バランス良好（男性${m}名・女性${w}名）・席替えも自然に回りやすい状態`,
                    micro: `好バランス（男性${m}名・女性${w}名）・席替え回転◎${evSuffix}`
                };
            }
            if (m >= 1 && m < 4 && w <= 6) {
                return {
                    score: 150 + m * 8 + evBonus + voteBonus,
                    badge: 'ゆったり2軒目向き',
                    cls: 'ladies-good',
                    title: '落ち着いた人数帯・友達とカフェ感覚でゆっくり話したい夜向き',
                    micro: `落ち着いた人数帯・夜カフェ感覚で話しやすい${evSuffix}`
                };
            }
            if (m === 0 && w > 0) {
                return {
                    score: 15 + evBonus * 0.5,
                    badge: '男性来店待ち',
                    cls: 'ladies-warn',
                    title: `現在女性${w}名のみ・相席スタートまで少し待つ可能性あり`,
                    micro: `現在女性${w}名のみ・近隣の男性先行店も比較推奨${evSuffix}`
                };
            }
            const surplus = Math.max(0, w - m);
            return {
                score: Math.max(25, 110 - surplus * 1.6) + evBonus * 0.6,
                badge: '女子多め・待ち注意',
                cls: 'ladies-warn',
                title: `女性比率${wpct}%で女子組が集中中・近隣の男性先行店へ回る方がスムーズ`,
                micro: `女性比${wpct}%で女子集中・近隣の男性先行店が快適${evSuffix}`
            };
        }

        function syncMobileSortTrigger() {
            const trigger = document.getElementById('mobile-sort-btn');
            if (!trigger) return;
            const isDefaultMen = (currentAudience !== 'women' && currentSort === 'women');
            const isDefaultWomen = (currentAudience === 'women' && currentSort === 'ladies_comfort');
            if (isDefaultMen || isDefaultWomen) {
                trigger.textContent = '並び順 ▾';
                trigger.classList.remove('is-custom-sort');
                return;
            }
            const labelMap = {
                women: '女性順 ▾',
                men: '男性順 ▾',
                ratio: '比率順 ▾',
                ladies_comfort: '待ち0順 ▾',
                nearby: '現在地順 ▾'
            };
            trigger.textContent = labelMap[currentSort] || '並び順 ▾';
            trigger.classList.add('is-custom-sort');
        }

        function toggleMobileTrustBar(btn) {
            const bar = document.getElementById('fv-trust-bar');
            if (!bar) return;
            const expanded = bar.classList.toggle('is-expanded');
            if (btn) {
                btn.setAttribute('aria-expanded', expanded ? 'true' : 'false');
                btn.textContent = expanded ? '閉じる ▴' : '出典・精度 ▾';
            }
        }
        window.toggleMobileTrustBar = toggleMobileTrustBar;

        function applyAudienceModeDOM() {
            if (IS_STAFF) return;
            const isWomen = currentAudience === 'women';
            document.body.classList.toggle('audience-women', isWomen);
            document.querySelectorAll('.audience-pill-btn').forEach(btn => {
                btn.classList.toggle('active', btn.dataset.audience === currentAudience);
            });
            const quickLinks = document.getElementById('ladies-mode-quicklinks');
            if (quickLinks) {
                quickLinks.classList.toggle('hidden', !isWomen);
            }
            document.querySelectorAll('.sort-btn').forEach(b => {
                b.classList.toggle('active', b.dataset.sort === currentSort);
            });
            syncMobileSortTrigger();
            if (lastPinnedStoreName) {
                syncPinWatchPromptUI(lastPinnedStoreName);
            }
            if (currentModalStoreName) {
                syncModalWatchUI(currentModalStoreName);
            }
        }

        function setAudienceMode(mode, notify = false) {
            if (IS_STAFF) return;
            const prevAudBtn = document.querySelector('.audience-mode-toggle .audience-pill-btn.active');
            const nextMode = (mode === 'women') ? 'women' : 'men';
            const modeChanged = currentAudience !== nextMode;
            currentAudience = nextMode;
            try {
                localStorage.setItem('aiseki_audience_mode', currentAudience);
            } catch (e) {}
            if (currentAudience === 'women') {
                currentSort = 'ladies_comfort';
            } else if (currentSort === 'ladies_comfort') {
                currentSort = 'women';
            }
            applyAudienceModeDOM();
            const nextAudBtn = document.querySelector('.audience-mode-toggle .audience-pill-btn.active');
            if (modeChanged) {
                _animatePillGlide(nextAudBtn && nextAudBtn.closest('.audience-mode-toggle'), prevAudBtn, nextAudBtn);
                _pendingListFlipReason = 'audience';
            }
            if (window.lastData) {
                updateUI(window.lastData);
            }
            if (!IS_STAFF && !IS_STAFF_SESSION && notify && navigator.sendBeacon) {
                try {
                    navigator.sendBeacon('/api/track', new Blob([JSON.stringify({
                        event: 'share',
                        label: 'audience_mode:' + currentAudience
                    })], { type: 'application/json' }));
                } catch (e) {}
            }
        }

        if (!IS_STAFF) {
            applyAudienceModeDOM();
            if (document.readyState === 'loading') {
                document.addEventListener('DOMContentLoaded', applyAudienceModeDOM);
            }
        }

        function setSort(sortType) {
            if (!IS_STAFF && sortType === 'ladies_comfort' && currentAudience !== 'women') {
                setAudienceMode('women', false);
                return;
            }
            const prevSortBtn = document.querySelector('.sort-controls .sort-btn.active');
            const sortChanged = currentSort !== sortType;
            currentSort = sortType;
            document.querySelectorAll('.sort-btn').forEach(b => {
                b.classList.toggle('active', b.dataset.sort === sortType);
            });
            const nextSortBtn = document.querySelector('.sort-controls .sort-btn.active');
            if (sortChanged) {
                _animatePillGlide(nextSortBtn && nextSortBtn.closest('.sort-controls'), prevSortBtn, nextSortBtn);
                _pendingListFlipReason = 'sort';
            }
            syncMobileSortTrigger();
            syncRegionFilterButtons();
            if (window.lastData) updateUI(window.lastData);
        }

        // Add filter button listeners (with localStorage persistence + cross-page city sync + popover auto-close + sliding active pill)
        document.querySelectorAll('.filter-btn[data-region]').forEach(btn => {
            btn.addEventListener('click', () => {
                const prevQuickChip = document.querySelector('#area-quick-chips .filter-btn.active, #area-quick-chips .more-areas-trigger.active');
                currentFilter = btn.dataset.region || 'All';
                try {
                    localStorage.setItem(IS_STAFF ? 'aiseki_staff_region' : 'aiseki_selected_region', currentFilter);
                } catch (e) {}
                syncActiveCityFromRegion(currentFilter);
                syncRegionFilterButtons();
                const nextQuickChip = document.querySelector('#area-quick-chips .filter-btn.active, #area-quick-chips .more-areas-trigger.active');
                _animatePillGlide(document.getElementById('area-quick-chips'), prevQuickChip, nextQuickChip);
                const morePop = document.getElementById('more-areas-popover');
                if (morePop && typeof morePop.hidePopover === 'function') {
                    try { morePop.hidePopover(); } catch (e) {}
                }
                if (window.lastData) {
                    updateUI(window.lastData);
                }
            });
        });
        syncRegionFilterButtons();

        let isInitialLoad = true;
        let _renderedFromSSR = false;
        const clientAnalysisCache = {}; // storeName -> { data, fetchedAt }
        const CLIENT_CACHE_TTL = 10 * 60 * 1000; // 10 minutes
        let prefetchTriggered = false;

        // Age (seconds) of a status payload based on its JST timestamp ("YYYY-MM-DD HH:MM:SS")
        function getStatusAgeSec(data) {
            try {
                const ts = data && data.timestamp;
                if (!ts) return Infinity;
                const t = new Date(ts.replace(' ', 'T') + '+09:00').getTime();
                if (isNaN(t)) return Infinity;
                return Math.max(0, (Date.now() - t) / 1000);
            } catch (e) {
                return Infinity;
            }
        }

        // Reusable DOM pool for store cards (zero 1,500-node teardown/clone on women-mode hydration, sort/filter switches, and 30s polls)
        const _cardDomPool = new Map();
        const _prevStoreCounts = new Map();
        let _lastAnimatedTimestamp = '';
        let _allowDeltaTickerThisPass = false;

        var _pendingListFlipReason = '';
        var _analysisSheetCloseTimer = null;
        var _menuSheetCloseTimer = null;
        var _prevRenderedInspectorStore = '';

        function _prefersReducedMotion() {
            try {
                if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
                    return true;
                }
                if (document.body) {
                    const cs = window.getComputedStyle(document.body);
                    if (cs && cs.animationName === 'none' && cs.transitionProperty === 'none') {
                        return true;
                    }
                }
                return false;
            } catch (e) {
                return false;
            }
        }

        function _animatePillGlide(container, prevBtn, nextBtn) {
            if (!container || !prevBtn || !nextBtn || prevBtn === nextBtn || _prefersReducedMotion()) return;
            if (typeof prevBtn.animate !== 'function') return;
            try {
                const prevRect = prevBtn.getBoundingClientRect();
                const nextRect = nextBtn.getBoundingClientRect();
                if (prevRect.width < 4 || nextRect.width < 4 || prevRect.height < 4) return;
                if (Math.abs(prevRect.top - nextRect.top) > 20) return;

                container.querySelectorAll('.an-pill-glide-ghost').forEach(g => g.remove());
                container.querySelectorAll('.is-pill-receiving').forEach(el => el.classList.remove('is-pill-receiving'));

                const hostRect = container.getBoundingClientRect();
                const nextCs = window.getComputedStyle(nextBtn);
                const bg = nextCs.backgroundColor;
                if (!bg || bg === 'rgba(0, 0, 0, 0)' || bg === 'transparent') return;

                const ghost = document.createElement('span');
                ghost.className = 'an-pill-glide-ghost';
                ghost.setAttribute('aria-hidden', 'true');
                ghost.style.backgroundColor = bg;
                ghost.style.borderRadius = nextCs.borderRadius || '10px';
                ghost.style.left = `${nextRect.left - hostRect.left + (container.scrollLeft || 0)}px`;
                ghost.style.top = `${nextRect.top - hostRect.top + (container.scrollTop || 0)}px`;
                ghost.style.width = `${nextRect.width}px`;
                ghost.style.height = `${nextRect.height}px`;

                container.classList.add('an-pill-glide-host');
                nextBtn.classList.add('is-pill-receiving');
                container.appendChild(ghost);

                const dx = prevRect.left - nextRect.left;
                const anim = ghost.animate(
                    [
                        { transform: `translate3d(${dx}px, 0, 0)`, width: `${prevRect.width}px` },
                        { transform: 'translate3d(0, 0, 0)', width: `${nextRect.width}px` }
                    ],
                    { duration: 170, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' }
                );
                let cleaned = false;
                const cleanup = () => {
                    if (cleaned) return;
                    cleaned = true;
                    nextBtn.classList.remove('is-pill-receiving');
                    if (ghost.parentNode) ghost.remove();
                };
                if (anim && anim.finished && typeof anim.finished.then === 'function') {
                    anim.finished.then(cleanup, cleanup);
                } else {
                    setTimeout(cleanup, 185);
                }
            } catch (e) {}
        }

        function _captureListFlipPositions() {
            if (isInitialLoad || _prefersReducedMotion()) return null;
            const map = new Map();
            const vh = window.innerHeight || 900;
            const nodes = document.querySelectorAll('#pinned-list > .ranking-item[data-store], #ranking-list > .ranking-item[data-store]');
            for (let i = 0; i < nodes.length; i++) {
                const el = nodes[i];
                const rect = el.getBoundingClientRect();
                if (rect.height > 0 && rect.bottom >= -160 && rect.top <= vh + 260) {
                    map.set(el, {
                        top: rect.top,
                        left: rect.left,
                        parentId: el.parentElement ? el.parentElement.id : ''
                    });
                    if (map.size >= 22) break;
                }
            }
            return map.size > 0 ? map : null;
        }

        function _playListFlipAnimation(prevTopMap, flipReason = '') {
            if (!prevTopMap || prevTopMap.size === 0 || _prefersReducedMotion()) return;
            const isDesktopMultiColPinned = (window.innerWidth || 900) > 768;
            const fadeJobs = [];
            const moveJobs = [];
            // Phase 0: Cancel any in-flight WAAPI FLIP transforms BEFORE measuring resting grid geometry
            prevTopMap.forEach((_, el) => {
                if (el && el._anFlipAnim && typeof el._anFlipAnim.cancel === 'function') {
                    try { el._anFlipAnim.cancel(); } catch (e) {}
                    el._anFlipAnim = null;
                    el.style.willChange = '';
                }
            });
            // Phase 1: Batch all resting DOM geometry reads (zero interleaved read/write layout thrash)
            prevTopMap.forEach((prevInfo, el) => {
                if (!el || !el.isConnected || typeof el.animate !== 'function') return;
                const parentId = el.parentElement ? el.parentElement.id : '';
                if (parentId !== 'pinned-list' && parentId !== 'ranking-list') return;
                const crossedContainer = prevInfo.parentId && prevInfo.parentId !== parentId;
                if (isDesktopMultiColPinned && (crossedContainer || flipReason === 'pin')) {
                    if (crossedContainer) fadeJobs.push(el);
                    return;
                }
                const newRect = el.getBoundingClientRect();
                if (newRect.height <= 0) return;
                const dx = (typeof prevInfo.left === 'number') ? (prevInfo.left - newRect.left) : 0;
                const dy = prevInfo.top - newRect.top;
                if ((Math.abs(dx) < 3 && Math.abs(dy) < 3) || Math.abs(dy) > 960 || Math.abs(dx) > 1200) return;
                moveJobs.push({ el, dx, dy });
            });
            // Phase 2: Start compositor-only 2D WAAPI animations
            const dur = flipReason === 'reorder' ? 320 : 240;
            const curve = 'cubic-bezier(0.32, 0.72, 0, 1)';
            for (let i = 0; i < fadeJobs.length; i++) {
                const el = fadeJobs[i];
                try {
                    el._anFlipAnim = el.animate([{ opacity: 0.76 }, { opacity: 1 }], { duration: 150, easing: curve });
                } catch (e) {}
            }
            for (let i = 0; i < moveJobs.length; i++) {
                const { el, dx, dy } = moveJobs[i];
                try {
                    el.style.willChange = 'transform';
                    const anim = el.animate(
                        [
                            { transform: `translate3d(${dx}px, ${dy}px, 0)` },
                            { transform: 'translate3d(0, 0, 0)' }
                        ],
                        { duration: dur, easing: curve }
                    );
                    el._anFlipAnim = anim;
                    const clearWc = () => {
                        if (el._anFlipAnim === anim) {
                            el._anFlipAnim = null;
                        }
                        el.style.willChange = '';
                    };
                    if (anim && anim.finished && typeof anim.finished.then === 'function') {
                        anim.finished.then(clearWc, clearWc);
                    } else {
                        setTimeout(clearWc, dur + 30);
                    }
                } catch (e) {
                    el.style.willChange = '';
                }
            }
        }

        function _setStaticCountText(el, val) {
            if (!el) return;
            const nextStr = String(val);
            if (el._odoTimer) {
                clearTimeout(el._odoTimer);
                el._odoTimer = null;
            }
            if (el._odoActive || el.textContent !== nextStr) {
                el._odoActive = false;
                el.textContent = nextStr;
            }
        }

        function _animateOdometerCount(el, prevVal, nextVal) {
            if (!el) return;
            const pNum = Number(prevVal);
            const nNum = Number(nextVal);
            const nextStr = String(nextVal);
            const prevStr = Number.isFinite(pNum) ? String(pNum) : '';
            if (!Number.isFinite(pNum) || !Number.isFinite(nNum) || pNum === nNum || prevStr.length > nextStr.length || _prefersReducedMotion()) {
                _setStaticCountText(el, nextVal);
                return;
            }
            if (el._odoTimer) {
                clearTimeout(el._odoTimer);
                el._odoTimer = null;
            }

            const dirUp = nNum > pNum;
            const targetLen = nextStr.length;
            const pAligned = prevStr.padStart(targetLen, ' ');

            const wrap = document.createElement('span');
            wrap.className = 'odo-wrap';

            for (let i = 0; i < targetLen; i++) {
                const pCh = pAligned[i];
                const nCh = nextStr[i];
                const col = document.createElement('span');
                col.className = 'odo-col';

                if (pCh === nCh) {
                    col.textContent = nCh;
                } else {
                    const track = document.createElement('span');
                    track.className = dirUp ? 'odo-track is-up' : 'odo-track is-down';
                    const topSpan = document.createElement('span');
                    const botSpan = document.createElement('span');
                    if (dirUp) {
                        topSpan.className = pCh === ' ' ? 'odo-digit is-ghost' : 'odo-digit';
                        topSpan.setAttribute('aria-hidden', 'true');
                        topSpan.textContent = pCh === ' ' ? '0' : pCh;
                        botSpan.className = 'odo-digit';
                        botSpan.textContent = nCh;
                    } else {
                        topSpan.className = 'odo-digit';
                        topSpan.textContent = nCh;
                        botSpan.className = pCh === ' ' ? 'odo-digit is-ghost' : 'odo-digit';
                        botSpan.setAttribute('aria-hidden', 'true');
                        botSpan.textContent = pCh === ' ' ? '0' : pCh;
                    }
                    track.appendChild(topSpan);
                    track.appendChild(botSpan);
                    col.appendChild(track);
                }
                wrap.appendChild(col);
            }

            el._odoActive = true;
            el.replaceChildren(wrap);
            el._odoTimer = setTimeout(() => {
                el._odoTimer = null;
                el._odoActive = false;
                el.textContent = nextStr;
            }, 340);
        }
        window._animateOdometerCount = _animateOdometerCount;

        function _triggerCountTicker(el, cls, durationMs = 520) {
            if (!el || !el.classList || _prefersReducedMotion()) return;
            const timerKey = `_tkTimer_${cls}`;
            if (el[timerKey]) {
                clearTimeout(el[timerKey]);
                el.classList.remove(cls);
                requestAnimationFrame(() => {
                    el.classList.add(cls);
                });
            } else {
                el.classList.add(cls);
            }
            el[timerKey] = setTimeout(() => {
                el.classList.remove(cls);
                el[timerKey] = null;
            }, durationMs);
        }

        function _syncPrevStoreCounts(stores) {
            if (!Array.isArray(stores)) return;
            for (let i = 0; i < stores.length; i++) {
                const st = stores[i];
                const k = st && st.name ? String(st.name).trim() : '';
                if (k) {
                    _prevStoreCounts.set(k, {
                        women: Number(st.women || 0),
                        men: Number(st.men || 0)
                    });
                }
            }
        }

        function _cacheCardRefs(item) {
            if (item._refs) return item._refs;
            item._refs = {
                pinBtn: item.querySelector('.pin-btn'),
                analysisBtn: item.querySelector('.analysis-btn'),
                rankBadge: item.querySelector('.rank-badge'),
                badgeEl: item.querySelector('.brand-badge'),
                areaEl: item.querySelector('.area-tag'),
                freshnessEl: item.querySelector('.card-freshness-tag'),
                freshnessFullEl: item.querySelector('.card-freshness-tag .card-freshness-full'),
                freshnessSpEl: item.querySelector('.card-freshness-tag .card-freshness-sp'),
                distTag: item.querySelector('.distance-tag'),
                momTag: item.querySelector('.momentum-tag'),
                storeNameEl: item.querySelector('.store-name'),
                humanLineEl: item.querySelector('.cm-human-line'),
                specRowEl: item.querySelector('.store-spec-row'),
                specTextEl: item.querySelector('.store-spec-row .spec-text'),
                specPriceMainEl: item.querySelector('.store-spec-row .spec-price-main'),
                specHoursAgeExtraEl: item.querySelector('.store-spec-row .spec-hours-age-extra'),
                mapLinkEl: item.querySelector('.store-spec-row .card-map-link'),
                priceLinkEl: item.querySelector('.store-spec-row .card-price-link'),
                microEl: item.querySelector('.store-micro-metrics'),
                moatRowEl: item.querySelector('.moat-signals-row'),
                ladiesCountEl: item.querySelector('.stat.ladies .count'),
                menCountEl: item.querySelector('.stat.men .count'),
                ladiesDiffEl: item.querySelector('.stat.ladies .stat-diff'),
                menDiffEl: item.querySelector('.stat.men .stat-diff'),
                ladiesUsualEl: item.querySelector('.stat.ladies .stat-usual'),
                menUsualEl: item.querySelector('.stat.men .stat-usual'),
                ladiesBar: item.querySelector('.bar-fill-ladies'),
                menBar: item.querySelector('.bar-fill-men'),
                occBarEl: item.querySelector('.occupancy-bar'),
                statsGroupEl: item.querySelector('.stats-group'),
                bentoRatioHero: item.querySelector('.bento-ratio-hero'),
                bentoKickerLabel: item.querySelector('.bento-kicker-label'),
                bentoVerdictPill: item.querySelector('.bento-verdict-pill'),
                bentoRatioNum: item.querySelector('.bento-ratio-num'),
                bentoRatioCaption: item.querySelector('.bento-ratio-caption'),
                slimGapChipEl: item.querySelector('.slim-gap-chip'),
                slimGapPfxEl: item.querySelector('.slim-gap-chip .gap-pfx'),
                slimGapValEl: item.querySelector('.slim-gap-chip .gap-val'),
                ladiesLabelEl: item.querySelector('.stat.ladies .label'),
                menLabelEl: item.querySelector('.stat.men .label'),
                plan2SubEl: item.querySelector('.plan2-card-sub'),
                plan2ForecastEl: item.querySelector('.plan2-footer-forecast'),
                plan2PriceLinkEl: item.querySelector('.plan2-footer-price-link'),
            };
            return item._refs;
        }
        (function _seedCardPoolFromSsr() {
            try {
                const ssrCards = document.querySelectorAll('#ranking-list .ranking-item[data-store], #pinned-list .ranking-item[data-store]');
                for (let i = 0; i < ssrCards.length; i++) {
                    const el = ssrCards[i];
                    const sName = el.getAttribute('data-store');
                    if (sName && !_cardDomPool.has(sName)) {
                        _cacheCardRefs(el);
                        _cardDomPool.set(sName, el);
                    }
                }
            } catch (e) {}
        })();

        function _isKoreaStore(store) {
            if (!store) return false;
            if (store.region === 'Korea') return true;
            const raw = `${store.name || ''} ${store.seo_name || ''}`;
            const up = raw.toUpperCase();
            return raw.includes('カンナム') || raw.includes('ホンデ') || raw.includes('ソウル') ||
                up.includes('GANGNAM') || up.includes('HONGDAE') || up.includes('SEOUL');
        }

        function _isAllDomesticClosedJs(data) {
            if (data && Array.isArray(data.ranking) && data.ranking.length > 0) {
                const domStores = data.ranking.filter(s => s && !_isKoreaStore(s));
                if (domStores.length > 0) {
                    return domStores.every(s => !s.is_open_now && (Math.max(0, Number(s.women || 0)) + Math.max(0, Number(s.men || 0))) === 0);
                }
            }
            return Boolean(window.TOP_PROVENANCE_META && window.TOP_PROVENANCE_META.is_daytime_10m);
        }

        function _isDaytime10MinCadenceJs(data) {
            try {
                const nowJst = new Date(Date.now() + 9 * 3600 * 1000);
                const jstHour = nowJst.getUTCHours();
                const jstMin = nowJst.getUTCMinutes();
                if (jstHour >= 7 && jstHour < 17) {
                    return _isAllDomesticClosedJs(data);
                }
                if (jstHour === 17 && jstMin < 15 && data && data.timestamp) {
                    const snapMs = new Date(String(data.timestamp).replace(' ', 'T') + '+09:00').getTime();
                    if (Number.isFinite(snapMs)) {
                        const snapJst = new Date(snapMs + 9 * 3600 * 1000);
                        if (snapJst.getUTCDate() === nowJst.getUTCDate() && snapJst.getUTCHours() >= 7 && snapJst.getUTCHours() < 17) {
                            return true;
                        }
                    }
                }
                return false;
            } catch (e) {
                return false;
            }
        }

        function isDaytime10MinMode(data) {
            return _isDaytime10MinCadenceJs(data) && _isAllDomesticClosedJs(data);
        }

        function getDataStaleState(data) {
            if (!data || data.is_seed) return 'live';
            const ageSec = getStatusAgeSec(data);
            if (!Number.isFinite(ageSec)) return 'live';
            const daytime10m = _isDaytime10MinCadenceJs(data);
            const delayedSec = daytime10m ? 1020 : 300;
            const haltedSec = daytime10m ? 1620 : 600;
            if (ageSec >= haltedSec) return 'halted';
            if (ageSec >= delayedSec) return 'delayed';
            return 'live';
        }

        function syncStaleHeaderAndBanner(data) {
            if (IS_STAFF || !data) return 'live';
            const staleState = getDataStaleState(data);
            const daytime10m = isDaytime10MinMode(data);
            const allDomClosed = _isAllDomesticClosedJs(data);
            const curJstHour = new Date(Date.now() + 9 * 3600 * 1000).getUTCHours();
            const isAfterCloseNight = staleState === 'live' && allDomClosed && curJstHour < 7;
            const rawTs = data.timestamp ? String(data.timestamp).trim() : '';
            const tsTimePart = rawTs.includes(' ') ? rawTs.split(' ')[1] : (rawTs.includes('T') ? rawTs.split('T')[1] : rawTs);
            const hm = (tsTimePart && tsTimePart.length >= 5 && tsTimePart[2] === ':') ? tsTimePart.slice(0, 5) : '--:--';
            const totalStores = Array.isArray(data.ranking) && data.ranking.length >= 50 ? data.ranking.length : 63;

            const lastUpdateEl = document.getElementById('last-update');
            if (lastUpdateEl && hm !== '--:--') {
                lastUpdateEl.textContent = hm;
            }
            const kickerBar = document.getElementById('live-kicker-bar');
            const kickerDot = document.getElementById('live-kicker-dot');
            const kickerText = document.getElementById('live-kicker-text');
            if (kickerBar && kickerText) {
                kickerBar.setAttribute('data-stale', staleState);
                if (staleState === 'live') {
                    kickerBar.classList.remove('is-stale');
                    if (isAfterCloseNight) {
                        if (kickerDot) kickerDot.classList.add('hidden');
                        kickerText.textContent = '営業時間外 · 開店後に再開';
                    } else if (daytime10m) {
                        if (kickerDot) kickerDot.classList.add('hidden');
                        kickerText.textContent = '営業前 · 夜間1分更新';
                    } else {
                        if (kickerDot) kickerDot.classList.toggle('hidden', hm === '--:--');
                        kickerText.textContent = hm !== '--:--' ? `${hm} 観測` : '観測データ取得中';
                    }
                } else {
                    kickerBar.classList.add('is-stale');
                    if (kickerDot) kickerDot.classList.add('hidden');
                    const stateSuffix = staleState === 'delayed' ? '遅延' : '停止中';
                    kickerText.textContent = hm !== '--:--' ? `${hm} · ${stateSuffix}` : `更新${stateSuffix}`;
                }
            }
            const commonStatusNote = document.getElementById('ranking-common-status-note');
            if (commonStatusNote && !IS_STAFF) {
                if (staleState !== 'live') {
                    commonStatusNote.textContent = hm !== '--:--'
                        ? `最終観測 ${hm}時点の記録（推定待ち表示を停止中）`
                        : '更新遅延のため最後の観測記録を表示中';
                } else if (daytime10m || isAfterCloseNight) {
                    commonStatusNote.textContent = '現在は営業時間外です（開店時刻・同曜日のピーク実績を表示中）';
                } else {
                    commonStatusNote.textContent = '通常営業店はエリアと人数変化を表示（待ち発生・POS実測店のみ色付き表示）';
                }
            }
            const h1El = document.getElementById('main-hero-h1');
            if (h1El && !IS_STAFF) {
                h1El.textContent = (staleState === 'live' && !data.is_seed && !daytime10m)
                    ? `相席ラウンジ、いま入れる店は？全国${totalStores}店の男女人数を1分更新`
                    : `相席ラウンジ、いま入れる店は？全国${totalStores}店の男女人数を横断チェック`;
            }
            const haltBanner = document.getElementById('stale-halt-banner');
            const haltHm = document.getElementById('stale-last-hm');
            if (haltHm && hm !== '--:--') {
                haltHm.textContent = hm;
            }
            if (haltBanner) {
                haltBanner.classList.toggle('hidden', staleState !== 'halted');
            }
            return staleState;
        }

        function _isPreopenZeroStore(store) {
            if (!store) return false;
            const tot = Math.max(0, Number(store.women || 0)) + Math.max(0, Number(store.men || 0));
            return !store.is_open_now && tot === 0;
        }

        // The server renders only the top ranks (SSR_RANK_LIMIT in index.html). Append the remaining stores
        // from the embedded payload right after hydration so open stores go to #ranking-list and pre-open 0:0 stores go to #preopen-ranking-list.
        function appendDeferredSsrStores(data) {
            const rankingListEl = document.getElementById('ranking-list');
            const preopenListEl = document.getElementById('preopen-ranking-list');
            const preopenDetailsEl = document.getElementById('preopen-stores-details');
            const preopenCountEl = document.getElementById('preopen-count-num');
            if (!rankingListEl || !data || !Array.isArray(data.ranking)) return 0;

            const domStores = data.ranking.filter(s => s && !_isKoreaStore(s));
            const allClosed = !IS_STAFF && !data.is_seed && domStores.length > 0 && domStores.every(s => _isPreopenZeroStore(s));

            const present = new Set();
            document.querySelectorAll('#ranking-list .ranking-item[data-store], #pinned-list .ranking-item[data-store], #preopen-ranking-list .ranking-item[data-store]').forEach(el => {
                present.add(el.getAttribute('data-store'));
            });
            const missingOpen = [];
            const missingPreopen = [];
            data.ranking.forEach((s, idx) => {
                if (!s || !s.name || present.has(s.name) || pinnedStores.includes(s.name)) return;
                if (!IS_STAFF && !allClosed && _isPreopenZeroStore(s) && !_isKoreaStore(s)) {
                    missingPreopen.push({ store: s, idx });
                } else {
                    missingOpen.push({ store: s, idx });
                }
            });
            const cleanNameCounts = {};
            data.ranking.forEach(s => {
                const bInfo = detectBrandInfo(s);
                const key = bInfo.cleanName || s.name;
                cleanNameCounts[key] = (cleanNameCounts[key] || 0) + 1;
            });
            if (missingOpen.length > 0) {
                const frag = document.createDocumentFragment();
                missingOpen.forEach(({ store, idx }) => {
                    const bInfo = detectBrandInfo(store);
                    const key = bInfo.cleanName || store.name;
                    const globalIdx = (typeof store.ssr_rank === 'number' && store.ssr_rank > 0) ? store.ssr_rank - 1 : idx;
                    renderStore(store, idx, frag, false, globalIdx, (cleanNameCounts[key] || 0) > 1, false);
                });
                rankingListEl.appendChild(frag);
            }
            if (preopenListEl && missingPreopen.length > 0) {
                const preFrag = document.createDocumentFragment();
                missingPreopen.forEach(({ store }) => {
                    const bInfo = detectBrandInfo(store);
                    const key = bInfo.cleanName || store.name;
                    renderStore(store, -1, preFrag, false, null, (cleanNameCounts[key] || 0) > 1, false);
                });
                preopenListEl.appendChild(preFrag);
                if (preopenCountEl) preopenCountEl.textContent = String(preopenListEl.children.length);
                if (preopenDetailsEl) preopenDetailsEl.classList.remove('hidden');
            }
            return missingOpen.length + missingPreopen.length;
        }

        function syncPrAlternativesSection(topStoreItems) {
            const sectionEl = document.getElementById('pr-alternatives-section');
            const gridEl = document.getElementById('pr-alternatives-grid');
            if (!sectionEl || !gridEl) return;
            const isStaffView = Boolean(IS_STAFF_SESSION || document.body.classList.contains('staff-mode'));
            const master = getAffiliateMaster();
            if (isStaffView || !master || !master.enabled || !Array.isArray(master.infeedSlots) || master.infeedSlots.length === 0) {
                sectionEl.classList.add('hidden');
                return;
            }
            sectionEl.classList.remove('hidden');
            const existing = gridEl.querySelectorAll('.context-lead-row.pr-card-item');
            if (existing.length === master.infeedSlots.length) {
                master.infeedSlots.forEach((slotCfg, idx) => {
                    patchInfeedPrElement(existing[idx], slotCfg, topStoreItems);
                });
                return;
            }
            const frag = document.createDocumentFragment();
            master.infeedSlots.forEach(slotCfg => {
                const el = createInfeedPrElement(slotCfg, topStoreItems);
                if (el) frag.appendChild(el);
            });
            gridEl.replaceChildren(frag);
        }

        function _reconcileLegacyPinnedStores(stores) {
            if (!Array.isArray(stores) || stores.length === 0 || !Array.isArray(pinnedStores) || pinnedStores.length === 0) {
                return false;
            }
            const exactSet = new Set();
            const byDisplayTitle = Object.create(null);
            stores.forEach(s => {
                if (!s || !s.name) return;
                const nm = String(s.name).trim();
                if (!nm) return;
                exactSet.add(nm);
                const disp = detectBrandInfo(s).fullDisplayTitle;
                if (disp) {
                    byDisplayTitle[disp] = byDisplayTitle[disp] ? '__AMBIGUOUS__' : nm;
                }
            });
            let changed = false;
            const healed = [];
            const seen = new Set();
            pinnedStores.forEach(raw => {
                const nm = String(raw || '').trim();
                if (!nm) {
                    changed = true;
                    return;
                }
                let resolved = nm;
                if (!exactSet.has(nm)) {
                    const disp = detectBrandInfo(nm).fullDisplayTitle;
                    const mapped = disp ? byDisplayTitle[disp] : '';
                    if (mapped && mapped !== '__AMBIGUOUS__') {
                        resolved = mapped;
                        changed = true;
                    }
                }
                if (!seen.has(resolved)) {
                    seen.add(resolved);
                    healed.push(resolved);
                } else {
                    changed = true;
                }
            });
            if (changed) {
                pinnedStores = healed;
                try {
                    localStorage.setItem('olg_pinned_stores', JSON.stringify(pinnedStores));
                } catch (e) {}
                window.__SSR_PINNED_HYDRATED = false;
            }
            return changed;
        }

        function _orderStoresForInitialInspector(data) {
            const ranking = (data && Array.isArray(data.ranking)) ? data.ranking : [];
            if (ranking.length === 0) return [];
            const pinSet = new Set(pinnedStores);
            const pinnedNonKr = [];
            const pinnedKr = [];
            const openRest = [];
            const preopenRest = [];
            const domStores = ranking.filter(s => s && !_isKoreaStore(s));
            const allClosed = !IS_STAFF && !data.is_seed && domStores.length > 0 && domStores.every(s => _isPreopenZeroStore(s));
            ranking.forEach(s => {
                if (!s || !s.name) return;
                if (pinSet.has(s.name)) {
                    if (_isKoreaStore(s)) pinnedKr.push(s);
                    else pinnedNonKr.push(s);
                } else if (!IS_STAFF && !allClosed && _isPreopenZeroStore(s) && !_isKoreaStore(s)) {
                    preopenRest.push(s);
                } else {
                    openRest.push(s);
                }
            });
            return [...pinnedNonKr, ...pinnedKr, ...openRest, ...preopenRest];
        }

        function _drainEarlyStoreUiQueue() {
            try {
                const q = window.__earlyStoreUiQueue;
                if (!Array.isArray(q) || q.length === 0) return;
                window.__earlyStoreUiQueue = [];
                q.forEach(act => {
                    if (!act || !act.store) return;
                    if (act.kind === 'pin') togglePin(act.store);
                    else if (act.kind === 'modal') openModal(act.store);
                    else if (act.kind === 'card') handleStoreCardClick(act.store);
                });
            } catch (e) {}
        }

        // Instant Load: Render server-embedded INITIAL_STATUS_DATA (0ms, zero network roundtrip) or localStorage cache
        function restoreCachedStatus() {
            try {
                const legacyPlaceholders = document.querySelectorAll('#pinned-list .pin-placeholder');
                if (legacyPlaceholders.length > 0) {
                    legacyPlaceholders.forEach(el => el.remove());
                    window.__SSR_PINNED_HYDRATED = false;
                }
                // 1. If SSR data is live (not a cold-start 0-count seed), hydrate or render it immediately in 0ms
                if (window.INITIAL_STATUS_DATA && Array.isArray(window.INITIAL_STATUS_DATA.ranking) && window.INITIAL_STATUS_DATA.ranking.length > 0 && !window.INITIAL_STATUS_DATA.is_seed) {
                    _reconcileLegacyPinnedStores(window.INITIAL_STATUS_DATA.ranking);
                    window.lastData = window.INITIAL_STATUS_DATA;
                    isInitialLoad = false;
                    const initStaleState = syncStaleHeaderAndBanner(window.INITIAL_STATUS_DATA);
                    const rankingListEl = document.getElementById('ranking-list');
                    const pinnedListEl = document.getElementById('pinned-list');
                    const staffEventsMismatch = IS_STAFF && shouldShowEvents();
                    const pinnedAlreadyHydrated = (pinnedStores.length === 0) || Boolean(window.__SSR_PINNED_HYDRATED);
                    const canHydrateSsrZeroDom = (
                        !staffEventsMismatch &&
                        pinnedAlreadyHydrated &&
                        currentAudience === 'men' &&
                        currentFilter === 'All' &&
                        currentSort === 'women' &&
                        currentSearch === '' &&
                        rankingListEl &&
                        (rankingListEl.children.length > 0 || (pinnedAlreadyHydrated && pinnedListEl && pinnedListEl.children.length > 0))
                    );
                    if (canHydrateSsrZeroDom) {
                        _lastRenderedSignature = _computeUiSignature(window.INITIAL_STATUS_DATA) + `#stale:${initStaleState}`;
                        _lastAnimatedTimestamp = window.INITIAL_STATUS_DATA.timestamp || '';
                        _syncPrevStoreCounts(window.INITIAL_STATUS_DATA.ranking);
                        syncPrAlternativesSection(window.INITIAL_STATUS_DATA.ranking);
                        appendDeferredSsrStores(window.INITIAL_STATUS_DATA);
                        const byNameInit = new Map();
                        (window.INITIAL_STATUS_DATA.ranking || []).forEach(st => {
                            if (st && st.name) byNameInit.set(String(st.name).trim(), String(st.slug || st.id || st.name || '').trim());
                        });
                        const initDomStores = (window.INITIAL_STATUS_DATA.ranking || []).filter(s => s && !_isKoreaStore(s));
                        const initAllClosed = !window.INITIAL_STATUS_DATA.is_seed && initDomStores.length > 0 && initDomStores.every(s => !s.is_open_now && ((s.women || 0) + (s.men || 0)) === 0);
                        window._heldRankingOrderKeys = Array.from(rankingListEl.querySelectorAll(':scope > .ranking-item[data-store]'))
                            .map((el, idx) => {
                                const nm = String(el.getAttribute('data-store') || '').trim();
                                return byNameInit.get(nm) || nm || `__idx_${idx}`;
                            });
                        window._heldOrderContextSig = `${currentAudience}#${currentFilter}#${currentSort}#${currentSearch}#${pinnedStores.join(',')}#${initAllClosed ? '1' : '0'}`;
                        Promise.resolve().then(() => {
                            if (typeof syncPcInspector === 'function') {
                                syncPcInspector(_orderStoresForInitialInspector(window.INITIAL_STATUS_DATA));
                            }
                            _drainEarlyStoreUiQueue();
                        });
                    } else {
                        updateUI(window.INITIAL_STATUS_DATA);
                        Promise.resolve().then(_drainEarlyStoreUiQueue);
                    }
                    _renderedFromSSR = getStatusAgeSec(window.INITIAL_STATUS_DATA) < 20;
                    const loadingEl = document.getElementById('loading');
                    const contentEl = document.getElementById('content');
                    const errEl = document.getElementById('error-message');
                    if (loadingEl) loadingEl.classList.add('hidden');
                    if (contentEl) contentEl.classList.remove('hidden');
                    if (errEl) errEl.classList.add('hidden');
                    scheduleStatusCacheWrite(window.INITIAL_STATUS_DATA);
                    return;
                }
                // 2. Check localStorage cache (up to 6 hours) so user sees last known counts instead of zeros on cold redeploy
                const savedRaw = localStorage.getItem('olg_cached_status');
                if (savedRaw) {
                    const saved = JSON.parse(savedRaw);
                    if (saved && saved.data && !saved.data.is_seed && saved.savedAt && (Date.now() - saved.savedAt < 6 * 60 * 60 * 1000)) {
                        window.lastData = saved.data;
                        isInitialLoad = false;
                        updateUI(saved.data);
                        const loadingEl = document.getElementById('loading');
                        const contentEl = document.getElementById('content');
                        if (loadingEl) loadingEl.classList.add('hidden');
                        if (contentEl) contentEl.classList.remove('hidden');
                        return;
                    }
                }
                // 3. Fallback: even if SSR is a cold-start seed and localStorage is empty, keep SSR store cards visible immediately while polling /api/status
                if (window.INITIAL_STATUS_DATA && Array.isArray(window.INITIAL_STATUS_DATA.ranking) && window.INITIAL_STATUS_DATA.ranking.length > 0) {
                    _reconcileLegacyPinnedStores(window.INITIAL_STATUS_DATA.ranking);
                    window.lastData = window.INITIAL_STATUS_DATA;
                    isInitialLoad = false;
                    const initStaleState = syncStaleHeaderAndBanner(window.INITIAL_STATUS_DATA);
                    const rankingListEl = document.getElementById('ranking-list');
                    const pinnedListEl = document.getElementById('pinned-list');
                    const staffEventsMismatch = IS_STAFF && shouldShowEvents();
                    const pinnedAlreadyHydrated = (pinnedStores.length === 0) || Boolean(window.__SSR_PINNED_HYDRATED);
                    const canHydrateSsrSeedDom = (
                        !staffEventsMismatch &&
                        pinnedAlreadyHydrated &&
                        currentAudience === 'men' &&
                        currentFilter === 'All' &&
                        currentSort === 'women' &&
                        currentSearch === '' &&
                        rankingListEl &&
                        (rankingListEl.children.length > 0 || (pinnedAlreadyHydrated && pinnedListEl && pinnedListEl.children.length > 0))
                    );
                    if (!canHydrateSsrSeedDom) {
                        updateUI(window.INITIAL_STATUS_DATA);
                        Promise.resolve().then(_drainEarlyStoreUiQueue);
                    } else {
                        _lastRenderedSignature = _computeUiSignature(window.INITIAL_STATUS_DATA) + `#stale:${initStaleState}`;
                        _lastAnimatedTimestamp = window.INITIAL_STATUS_DATA.timestamp || '';
                        _syncPrevStoreCounts(window.INITIAL_STATUS_DATA.ranking);
                        syncPrAlternativesSection(window.INITIAL_STATUS_DATA.ranking);
                        appendDeferredSsrStores(window.INITIAL_STATUS_DATA);
                        const byNameInit = new Map();
                        (window.INITIAL_STATUS_DATA.ranking || []).forEach(st => {
                            if (st && st.name) byNameInit.set(String(st.name).trim(), String(st.slug || st.id || st.name || '').trim());
                        });
                        const initDomStores = (window.INITIAL_STATUS_DATA.ranking || []).filter(s => s && !_isKoreaStore(s));
                        const initAllClosed = !window.INITIAL_STATUS_DATA.is_seed && initDomStores.length > 0 && initDomStores.every(s => !s.is_open_now && ((s.women || 0) + (s.men || 0)) === 0);
                        window._heldRankingOrderKeys = Array.from(rankingListEl.querySelectorAll(':scope > .ranking-item[data-store]'))
                            .map((el, idx) => {
                                const nm = String(el.getAttribute('data-store') || '').trim();
                                return byNameInit.get(nm) || nm || `__idx_${idx}`;
                            });
                        window._heldOrderContextSig = `${currentAudience}#${currentFilter}#${currentSort}#${currentSearch}#${pinnedStores.join(',')}#${initAllClosed ? '1' : '0'}`;
                        Promise.resolve().then(() => {
                            if (typeof syncPcInspector === 'function') {
                                syncPcInspector(_orderStoresForInitialInspector(window.INITIAL_STATUS_DATA));
                            }
                            _drainEarlyStoreUiQueue();
                        });
                    }
                    const loadingEl = document.getElementById('loading');
                    const contentEl = document.getElementById('content');
                    if (loadingEl) loadingEl.classList.add('hidden');
                    if (contentEl) contentEl.classList.remove('hidden');
                }
            } catch (e) {
                _renderedFromSSR = false;
                console.error('restoreCachedStatus failed:', e);
            }
        }

        let _lastStatusEtag = '';

        // ---- localStorage status cache: idle-time, de-duplicated writes (avoid 30s main-thread JSON.stringify blocks) ----
        let _statusCachePending = null;
        let _statusCacheScheduled = false;
        let _statusCacheLastKey = '';
        function _statusCacheKey(data) {
            if (!data || typeof data !== 'object') return '';
            const r = Array.isArray(data.ranking) ? data.ranking.length : 0;
            return String(data.last_updated || data.updated_at || data.timestamp || '') + '|' + r + '|' + (_lastStatusEtag || '');
        }
        function _flushStatusCache() {
            _statusCacheScheduled = false;
            const data = _statusCachePending;
            _statusCachePending = null;
            if (!data || data.is_seed) return;
            const key = _statusCacheKey(data);
            if (key && key === _statusCacheLastKey) return;
            try {
                localStorage.setItem('olg_cached_status', JSON.stringify({ data: data, savedAt: Date.now() }));
                _statusCacheLastKey = key;
            } catch (e) {}
        }
        function scheduleStatusCacheWrite(data) {
            if (!data || data.is_seed) return;
            _statusCachePending = data;
            if (_statusCacheScheduled) return;
            _statusCacheScheduled = true;
            if (typeof window.requestIdleCallback === 'function') {
                window.requestIdleCallback(_flushStatusCache, { timeout: 4000 });
            } else {
                setTimeout(_flushStatusCache, 600);
            }
        }
        // Flush pending cache before the page is frozen / discarded
        window.addEventListener('pagehide', () => { if (_statusCacheScheduled) _flushStatusCache(); });

        // ---- /api/status single-flight + unified exponential backoff retry ----
        let _statusInFlight = null;
        let _retryTimer = null;
        let _retryDelay = 2500;
        const _RETRY_BASE_MS = 2500;
        const _RETRY_MAX_MS = 30000;
        let _retryPendingWhileHidden = false;

        function scheduleRetry(delay) {
            if (_retryTimer) {
                clearTimeout(_retryTimer);
                _retryTimer = null;
            }
            if (document.visibilityState === 'hidden') {
                // Defer until the tab becomes visible again (handled in visibilitychange listener)
                _retryPendingWhileHidden = true;
                return;
            }
            const wait = Math.max(500, Math.min(_RETRY_MAX_MS, Number(delay) || _RETRY_BASE_MS));
            _retryTimer = setTimeout(() => {
                _retryTimer = null;
                fetchData();
            }, wait);
        }

        function _bumpRetryDelay() {
            _retryDelay = Math.min(_RETRY_MAX_MS, Math.round(_retryDelay * 1.8));
        }

        function _resetRetryState() {
            _retryDelay = _RETRY_BASE_MS;
            _retryPendingWhileHidden = false;
            if (_retryTimer) {
                clearTimeout(_retryTimer);
                _retryTimer = null;
            }
        }

        async function fetchWithTimeout(url, timeoutMs = 15000, extraHeaders = null) {
            const controller = new AbortController();
            const timer = setTimeout(() => controller.abort(), timeoutMs);
            try {
                const opts = { signal: controller.signal };
                if (extraHeaders) opts.headers = extraHeaders;
                const response = await fetch(url, opts);
                clearTimeout(timer);
                return response;
            } catch (e) {
                clearTimeout(timer);
                throw e;
            }
        }

        async function prefetchKeyStores(_ranking) {
            // Disabled automatic multi-store /api/analysis prefetching to prevent cold-start & top-of-hour self-DDoS.
            // Store analysis is served in <10ms from local SQLite on-demand when the user opens a store modal.
            return;
        }

        function fetchData() {
            // Single-flight: concurrent callers (interval / visibilitychange / pageshow / pull-to-refresh) share one request
            if (_statusInFlight) return _statusInFlight;
            if (_retryTimer) {
                clearTimeout(_retryTimer);
                _retryTimer = null;
            }
            _statusInFlight = _fetchDataOnce().finally(() => {
                _statusInFlight = null;
            });
            return _statusInFlight;
        }

        async function _fetchDataOnce() {
            try {
                const reqHeaders = (!isInitialLoad && _lastStatusEtag) ? { 'If-None-Match': _lastStatusEtag } : null;
                const response = await fetchWithTimeout('/api/status', 15000, reqHeaders);
                if (response.status === 304) {
                    _resetRetryState();
                    return true;
                }
                if (!response.ok) throw new Error(`HTTP ${response.status}`);
                const respEtag = response.headers ? response.headers.get('ETag') : '';
                if (respEtag) _lastStatusEtag = respEtag;
                const data = await response.json();

                if (data.status === 'loading') {
                    const loadingRoot = document.getElementById('loading');
                    const loadingMsg = loadingRoot ? loadingRoot.querySelector('p') : null;
                    if (loadingMsg) {
                        if (!window._loadRetryCount) window._loadRetryCount = 0;
                        window._loadRetryCount++;
                        const dots = '.'.repeat((window._loadRetryCount % 3) + 1);
                        const elapsed = window._loadRetryCount * 3;
                        if (elapsed < 15) {
                            loadingMsg.textContent = `サーバー起動中${dots} まもなくデータを取得します`;
                        } else if (elapsed < 45) {
                            loadingMsg.textContent = `データ取得中${dots} もうしばらくお待ちください`;
                        } else {
                            loadingMsg.textContent = `接続に時間がかかっています${dots} 自動でリトライ中`;
                        }
                    }
                    // Server warming up: steady (non-escalating) cadence, single timer
                    scheduleRetry(_RETRY_BASE_MS);
                    return false;
                }

                if (data.error || data.status !== 'success') {
                    const list = document.getElementById('ranking-list');
                    if (!list || list.children.length === 0) {
                        showError();
                    }
                    return false;
                }

                // Never overwrite the UI with 0:0 cold-start seed data; retry until real scrape finishes (single timer, backoff)
                if (data.is_seed) {
                    scheduleRetry(_retryDelay);
                    _bumpRetryDelay();
                    return false;
                }

                isInitialLoad = false;
                if (!_eventsFetched && Array.isArray(data.ranking) && window.INITIAL_STATUS_DATA && Array.isArray(window.INITIAL_STATUS_DATA.ranking)) {
                    const ssrBadgeByName = Object.create(null);
                    window.INITIAL_STATUS_DATA.ranking.forEach(s => {
                        if (s && s.name && s.ssr_event_badge) {
                            ssrBadgeByName[s.name] = { b: s.ssr_event_badge, t: s.ssr_event_title || '' };
                        }
                    });
                    data.ranking.forEach(s => {
                        if (s && s.name && !s.ssr_event_badge && ssrBadgeByName[s.name]) {
                            s.ssr_event_badge = ssrBadgeByName[s.name].b;
                            s.ssr_event_title = ssrBadgeByName[s.name].t;
                        }
                    });
                }
                window.lastData = data;
                _resetRetryState();
                scheduleStatusCacheWrite(data);

                updateUI(data);
                const loadingDone = document.getElementById('loading');
                const contentDone = document.getElementById('content');
                const errorDone = document.getElementById('error-message');
                if (loadingDone) loadingDone.classList.add('hidden');
                if (contentDone) contentDone.classList.remove('hidden');
                if (errorDone) errorDone.classList.add('hidden');

                // Fetch events metadata once in background if events are enabled
                if (shouldShowEvents() && !_eventsFetched) {
                    loadEvents();
                }
                return true;
            } catch (e) {
                console.error("Fetch error:", e);
                if (isInitialLoad) {
                    const loadingEl = document.getElementById('loading');
                    const loadingMsg = loadingEl ? loadingEl.querySelector('p') : null;
                    if (loadingMsg) {
                        loadingMsg.textContent = 'サーバー起動中... 再接続しています';
                    }
                    // Consecutive errors: exponential backoff up to 30s (prevents self-DDoS during outages)
                    scheduleRetry(_retryDelay);
                    _bumpRetryDelay();
                } else {
                    console.warn("Background fetch failed, keeping existing data");
                }
                return false;
            }
        }

        let toastTimer = null;
        function showRefreshToast(message, isError = false) {
            const toast = document.getElementById('refresh-toast');
            if (!toast) return;
            toast.textContent = message;
            toast.classList.toggle('error', isError);
            toast.classList.remove('hidden');
            // trigger transition
            requestAnimationFrame(() => {
                toast.classList.add('show');
            });
            if (toastTimer) clearTimeout(toastTimer);
            toastTimer = setTimeout(() => {
                toast.classList.remove('show');
                setTimeout(() => toast.classList.add('hidden'), 300);
            }, 2500);
        }

        async function manualRefresh() {
            const btn = document.getElementById('refresh-btn');
            const labelSpan = btn ? btn.querySelector('span') : null;
            if (btn && btn.disabled) return;
            
            if (btn) {
                btn.disabled = true;
                btn.classList.add('spinning');
            }
            if (labelSpan) labelSpan.textContent = '更新中...';
            showRefreshToast('最新データを取得中...');
            
            let ok = false;
            try {
                ok = Boolean(await fetchData());
            } finally {
                if (btn) {
                    btn.classList.remove('spinning');
                    btn.disabled = false;
                }
                if (labelSpan) labelSpan.textContent = '更新';
            }

            if (ok) {
                const timeStr = (window.lastData && window.lastData.timestamp)
                    ? window.lastData.timestamp.split(' ')[1]
                    : new Date().toLocaleTimeString('ja-JP', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
                showRefreshToast(`最新データに更新しました (${timeStr})`);
            } else {
                showRefreshToast('最新データの取得に失敗しました。通信環境をご確認ください', true);
            }
        }

        // Map English location names to readable Japanese
        const EN_TO_JA_MAP = {
            'NISHISHINJUKU': '西新宿',
            'SHINJUKU': '新宿',
            'SHIBUYA': '渋谷',
            'EBISU': '恵比寿',
            'UENO': '上野',
            'MACHIDA': '町田',
            'KASHIWA': '柏',
            'OMIYA': '大宮',
            'YOKOHAMA': '横浜',
            'UTSUNOMIYA': '宇都宮',
            'TAKASAKI': '高崎',
            'SAPPORO': '札幌',
            'SENDAI': '仙台',
            'NAGOYA': '名古屋',
            'SHIZUOKA': '静岡',
            'HAMAMATSU': '浜松',
            'KANAZAWA': '金沢',
            'CHAYAMACHI': '梅田茶屋町',
            'UMEDA': '梅田',
            'NAMBA': '難波',
            'SHINSAIBASHI': '心斎橋',
            'TENMA': '天満',
            'KYOTO': '京都',
            'KOBE': '神戸',
            'OKAYAMA': '岡山',
            'HIROSHIMA': '広島',
            'MATSUYAMA': '松山',
            'FUKUOKA': '福岡天神',
            'KOKURA': '小倉',
            'NAGASAKI': '長崎',
            'OITA': '大分',
            'KUMAMOTO': '熊本',
            'MIYAZAKI': '宮崎',
            'KAGOSHIMA': '鹿児島',
            'OKINAWA': '沖縄',
            'SEOUL': 'ソウル',
            'GANGNAM': '江南(カンナム)',
            'HONGDAE': '弘大(ホンデ)'
        };

        // Map store name keywords to clear Prefecture/Area labels
        const AREA_LABEL_RULES = [
            { keys: ['札幌', 'SAPPORO'], label: '北海道・札幌' },
            { keys: ['仙台', 'SENDAI'], label: '宮城・仙台' },
            { keys: ['西新宿', 'NISHISHINJUKU', '新宿', 'SHINJUKU'], label: '東京・新宿' },
            { keys: ['渋谷', 'SHIBUYA'], label: '東京・渋谷' },
            { keys: ['恵比寿', 'EBISU'], label: '東京・恵比寿' },
            { keys: ['上野', 'UENO'], label: '東京・上野' },
            { keys: ['錦糸町', 'KINSHICHO'], label: '東京・錦糸町' },
            { keys: ['町田', 'MACHIDA'], label: '東京・町田' },
            { keys: ['横浜', 'YOKOHAMA'], label: '神奈川・横浜' },
            { keys: ['大宮', 'OMIYA'], label: '埼玉・大宮' },
            { keys: ['柏', 'KASHIWA'], label: '千葉・柏' },
            { keys: ['宇都宮', 'UTSUNOMIYA'], label: '栃木・宇都宮' },
            { keys: ['高崎', 'TAKASAKI'], label: '群馬・高崎' },
            { keys: ['名古屋', '名古屋錦', '名古屋 錦', '名古屋栄', '名古屋 栄', '栄', 'NAGOYA'], label: '愛知・名古屋' },
            { keys: ['静岡', 'SHIZUOKA'], label: '静岡' },
            { keys: ['浜松', 'HAMAMATSU'], label: '静岡・浜松' },
            { keys: ['金沢', 'KANAZAWA'], label: '石川・金沢' },
            { keys: ['茶屋町', 'CHAYAMACHI', '梅田', 'UMEDA'], label: '大阪・梅田' },
            { keys: ['天満', 'TENMA'], label: '大阪・天満' },
            { keys: ['心斎橋', 'SHINSAIBASHI'], label: '大阪・心斎橋' },
            { keys: ['難波', 'NAMBA'], label: '大阪・難波' },
            { keys: ['京都', 'KYOTO'], label: '京都' },
            { keys: ['神戸', '三宮', 'KOBE'], label: '兵庫・神戸' },
            { keys: ['岡山', 'OKAYAMA'], label: '岡山' },
            { keys: ['広島', 'HIROSHIMA'], label: '広島' },
            { keys: ['松山', 'MATSUYAMA'], label: '愛媛・松山' },
            { keys: ['福岡', '天神', 'FUKUOKA'], label: '福岡・天神' },
            { keys: ['小倉', 'KOKURA'], label: '福岡・小倉' },
            { keys: ['長崎', 'NAGASAKI'], label: '長崎' },
            { keys: ['大分', 'OITA'], label: '大分' },
            { keys: ['熊本', 'KUMAMOTO'], label: '熊本' },
            { keys: ['宮崎', 'MIYAZAKI'], label: '宮崎' },
            { keys: ['鹿児島', 'KAGOSHIMA'], label: '鹿児島' },
            { keys: ['沖縄', '那覇', 'OKINAWA'], label: '沖縄' },
            { keys: ['ソウル', 'カンナム', 'ホンデ', '江南', '弘大', 'SEOUL', 'GANGNAM', 'HONGDAE'], label: '韓国・ソウル' }
        ];

        // Pre-compiled regex pairs for O(1) setup during localizeStoreName
        const EN_TO_JA_REGEXPS = Object.entries(EN_TO_JA_MAP).map(([enKey, jaVal]) => ({
            regex: new RegExp(`\\b${enKey}\\b`, 'gi'),
            jaVal
        }));

        function localizeStoreName(cleanName) {
            let localized = cleanName.trim();
            const upper = localized.toUpperCase();
            if (EN_TO_JA_MAP[upper]) {
                return EN_TO_JA_MAP[upper];
            }
            if (!/[A-Za-z]/.test(localized)) {
                return localized;
            }
            for (let i = 0; i < EN_TO_JA_REGEXPS.length; i++) {
                const entry = EN_TO_JA_REGEXPS[i];
                localized = localized.replace(entry.regex, entry.jaVal);
            }
            return localized;
        }

        function detectAreaLabel(rawName, localizedName) {
            const master = getStoreMasterInfo(rawName);
            if (master && master.area_label) return master.area_label;
            const combined = `${rawName} ${localizedName}`.toUpperCase();
            for (const rule of AREA_LABEL_RULES) {
                for (const k of rule.keys) {
                    if (combined.includes(k.toUpperCase())) {
                        return rule.label;
                    }
                }
            }
            return '';
        }

        function normalizePublicBrandLabel(rawBrand, rawStoreName = '') {
            const sn = String(rawStoreName || '').trim();
            if (/^(?:OLG|ORIENTAL)\s+ag/i.test(sn) || /^ag(?:\s+|(?=[^a-zA-Z0-9])|$)/i.test(sn)) {
                return 'ag';
            }
            const b = String(rawBrand || '').trim();
            const bu = b.toUpperCase();
            if (bu === 'OLG' || bu === 'ORIENTAL' || b === 'オリエンタル') {
                return 'オリエンタルラウンジ';
            }
            if (bu === 'YATAKOI') {
                return 'ヤタコイ';
            }
            if (bu === 'AG') {
                return 'ag';
            }
            return b;
        }

        function detectBrandInfo(storeOrName) {
            const rawSource = (typeof storeOrName === 'object' ? (storeOrName.source || '') : '').toUpperCase().trim();
            const name = typeof storeOrName === 'object' ? String(storeOrName.name || '') : String(storeOrName || '');
            const trimmedName = name.trim();
            const cacheKey = `${rawSource}|${trimmedName}`;
            if (_brandInfoCache[cacheKey]) {
                return _brandInfoCache[cacheKey];
            }
            let code = 'OTHER';
            let cls = 'brand-other';
            let stripped = trimmedName;

            if (rawSource === 'ORIENTAL' || rawSource === 'OLG' || /^(?:OLG|ORIENTAL)(?:\s+|$)/i.test(trimmedName) || /^ag(?:\s+|(?=[^a-zA-Z0-9])|$)/i.test(trimmedName) || trimmedName.startsWith('オリエンタルラウンジ')) {
                if (/^(?:OLG|ORIENTAL)\s+ag/i.test(trimmedName) || /^ag(?:\s+|(?=[^a-zA-Z0-9])|$)/i.test(trimmedName)) {
                    code = 'ag';
                    cls = 'brand-ag';
                    stripped = trimmedName.replace(/^(?:OLG|ORIENTAL)\s+ag(?:\s*[（(]アグ[）)])?\s*/i, '').replace(/^ag(?:\s*[（(]アグ[）)])?\s*/i, '');
                } else {
                    code = 'オリエンタルラウンジ';
                    cls = 'brand-olg';
                    stripped = trimmedName.replace(/^(?:OLG|ORIENTAL)(?:\s+|$)/i, '').replace(/^オリエンタルラウンジ\s*/i, '');
                }
            } else if (rawSource === 'JIS' || /^JIS(?:\s+|[（(]|$)/i.test(trimmedName)) {
                code = 'JIS';
                cls = 'brand-jis';
                stripped = trimmedName.replace(/^JIS(?:\s*[（(]ジス[）)])?\s*/i, '');
            } else if (rawSource === 'ASOBIBAR' || /^ASOBIBAR(?:\s+|[（(]|$)/i.test(trimmedName)) {
                code = 'ASOBIBAR';
                cls = 'brand-asobibar';
                stripped = trimmedName.replace(/^ASOBIBAR(?:\s*[（(]アソビバー[）)])?\s*/i, '');
            } else if (rawSource === 'XIX' || /^XIX(?:\s+|[（(]|$)/i.test(trimmedName)) {
                code = 'XIX';
                cls = 'brand-xix';
                stripped = trimmedName.replace(/^XIX(?:\s*[（(]ジックス[）)])?\s*/i, '');
            } else if (rawSource === 'ALFA' || /ALFA/i.test(trimmedName)) {
                code = 'ALFA';
                cls = 'brand-alfa';
                stripped = trimmedName.replace(/^ALFA(?:\s+|$)/i, '');
            } else if (rawSource === 'YATAKOI' || trimmedName.includes('ヤタコイ') || /YATAKOI/i.test(trimmedName)) {
                code = 'ヤタコイ';
                cls = 'brand-yatakoi';
                stripped = trimmedName.replace(/^(?:ヤタコイ|YATAKOI)(?:\s+|$)/i, '');
            } else if (rawSource === 'CLOVERS' || /CLOVERS/i.test(trimmedName)) {
                code = 'CLOVERS';
                cls = 'brand-clovers';
                stripped = trimmedName.replace(/^CLOVERS(?:\s+|$)/i, '');
            } else {
                const prefix = trimmedName.split(/\s+/)[0] || '';
                code = normalizePublicBrandLabel(prefix).substring(0, 12);
            }

            const cleanName = stripped ? localizeStoreName(stripped) : code;
            const ssrArea = (typeof storeOrName === 'object' && storeOrName && storeOrName.ssr_area) ? storeOrName.ssr_area : '';
            const areaLabel = ssrArea || detectAreaLabel(trimmedName, cleanName);
            const fullDisplayTitle = (!cleanName || cleanName === code) ? code : `${code} ${cleanName}`;
            const result = { code, cls, cleanName, areaLabel, fullDisplayTitle };
            _brandInfoCache[cacheKey] = result;
            return result;
        }

        function escapeHtml(str) {
            return String(str)
                .replace(/&/g, '&amp;')
                .replace(/</g, '&lt;')
                .replace(/>/g, '&gt;')
                .replace(/"/g, '&quot;')
                .replace(/'/g, '&#39;');
        }

        function formatStoreFreshnessJs(store) {
            if (!store) return '';
            const isJis = (store.source_kind === 'jis_pos') || (store.has_jis_pos === true && store.jis_wait_m_grp != null) || Boolean(store.wait_estimate && store.wait_estimate.is_measured);
            const srcLbl = isJis ? 'JIS公式POS実測' : '公式サイト表示値';
            let epSec = Number(store.fetched_at || 0);
            if (!(epSec > 0) && window.lastData && window.lastData.timestamp) {
                const parsedMs = new Date(String(window.lastData.timestamp).replace(' ', 'T') + '+09:00').getTime();
                if (Number.isFinite(parsedMs)) epSec = parsedMs / 1000;
            }
            if (!(epSec > 0)) {
                return store.freshness_label || `${srcLbl}・計測待機中`;
            }
            const ageSec = Math.max(0, (Date.now() / 1000) - epSec);
            const ageMin = Math.floor(ageSec / 60);
            if (ageSec < 60) return `${srcLbl}・1分以内`;
            if (ageMin < 60) return `${srcLbl}・${ageMin}分前`;
            const jstDate = new Date((epSec + 9 * 3600) * 1000);
            const hh = String(jstDate.getUTCHours()).padStart(2, '0');
            const mm = String(jstDate.getUTCMinutes()).padStart(2, '0');
            return `${srcLbl}・${hh}:${mm}取得`;
        }

        function formatStoreFreshnessShortJs(store) {
            if (!store) return '';
            const isJis = (store.source_kind === 'jis_pos') || (store.has_jis_pos === true && store.jis_wait_m_grp != null) || Boolean(store.wait_estimate && store.wait_estimate.is_measured);
            const prefix = isJis ? 'POS実測・' : '';
            let epSec = Number(store.fetched_at || 0);
            if (!(epSec > 0) && window.lastData && window.lastData.timestamp) {
                const parsedMs = new Date(String(window.lastData.timestamp).replace(' ', 'T') + '+09:00').getTime();
                if (Number.isFinite(parsedMs)) epSec = parsedMs / 1000;
            }
            if (!(epSec > 0)) {
                return store.freshness_short || (isJis ? 'POS実測・待機中' : '計測待機中');
            }
            const ageSec = Math.max(0, (Date.now() / 1000) - epSec);
            const ageMin = Math.floor(ageSec / 60);
            if (ageSec < 60) return `${prefix}1分以内`;
            if (ageMin < 60) return `${prefix}${ageMin}分前`;
            const jstDate = new Date((epSec + 9 * 3600) * 1000);
            const hh = String(jstDate.getUTCHours()).padStart(2, '0');
            const mm = String(jstDate.getUTCMinutes()).padStart(2, '0');
            return `${prefix}${hh}:${mm}`;
        }

        function isAreaRedundantSpJs(areaLabel, branchTitle) {
            const a = String(areaLabel || '').replace(/エリア$/, '').trim();
            const b = String(branchTitle || '').replace(/店$/, '').trim();
            if (!a || !b) return false;
            if (a === b) return true;
            const tokens = a.split(/[・\/／\-\s　]+/).map(t => t.trim()).filter(t => t.length >= 2);
            return tokens.some(tok => {
                if (tok === '京都' && b.includes('東京') && !b.replace(/東京/g, '').includes('京都')) return false;
                return b.includes(tok);
            });
        }

        function formatMidnightRetentionPlainJs(pct) {
            if (pct === null || pct === undefined) return '';
            const n = Number(pct);
            if (!Number.isFinite(n)) return '';
            const iv = Math.round(n);
            if (iv >= 105) return `終電後も女性が増える店（${iv}%）`;
            if (iv >= 95) return `終電後もほぼ同数が残る（${iv}%）`;
            if (iv >= 65) {
                const wari = Math.max(6, Math.min(9, Math.round(iv / 10)));
                return `終電後も女性の約${wari}割が残る`;
            }
            return `終電前に帰る人が多め（終電後${iv}%）`;
        }

        function formatUsualDiffPlainJs(diffVal, genderLabel) {
            if (diffVal === null || diffVal === undefined || diffVal === '') return '';
            const d = Number(diffVal);
            if (!Number.isFinite(d)) return '';
            const di = Math.round(d);
            const p = genderLabel || '';
            if (di > 0) return `いつもより${p}+${di}人`;
            if (di < 0) return `いつもより${p}${Math.abs(di)}人少なめ`;
            return 'いつも並み';
        }

        function formatWaitPillJs(rawBadge, store) {
            const clean = stripBadgeEmojiPrefix(rawBadge).replace(/^(?:推定|実測|予測|目安|回遊制)\s*[:：｜|]\s*/, '').trim();
            if (!clean) return '';
            if ((store && store.is_flat_rate) || clean.includes('回遊') || clean.includes('定額')) {
                return `回遊制｜${clean}`;
            }
            const isJis = (store && store.source_kind === 'jis_pos') || Boolean(store && store.has_jis_pos) || String((store && store.source) || '').toLowerCase() === 'jis';
            if (isJis) {
                return `実測｜${clean.replace(/^JIS実測[:：\s]*/, '').trim()}`;
            }
            return `推定｜${clean}`;
        }

        function formatForecastPillJs(rawBadge) {
            let clean = stripBadgeEmojiPrefix(rawBadge).replace(/^(?:推定|実測|予測|目安)\s*[:：｜|]\s*/, '').trim();
            if (!clean) return '';
            const fcVerified = !(window.TOP_PROVENANCE_META && window.TOP_PROVENANCE_META.forecast_verified === false);
            if (!fcVerified) {
                clean = clean.replace(/予測/g, '目安');
                return `目安｜${clean}`;
            }
            return `推定｜${clean}`;
        }

        function getLocalizedBentoKicker(isWomenBentoView) {
            const areaLabels = {
                'City:shinjuku': '新宿',
                'City:shibuya': '渋谷・恵比寿',
                'City:umeda': '梅田・茶屋町',
                'City:namba': '難波・心斎橋',
                'City:nagoya': '名古屋',
                'City:fukuoka': '福岡',
                'Kanto': '関東',
                'Kinki': '関西',
                'Chubu': '中部',
                'Kyushu': '九州・沖縄',
                'Hokkaido': '北海道',
                'Tohoku': '東北',
                'Chugoku': '中国',
                'Shikoku': '四国',
            };
            const areaName = areaLabels[currentFilter] || '';
            if (isWomenBentoView) {
                return areaName ? `今夜${areaName}で女性がすぐ入れる1店` : '今夜女性がすぐ入れる注目1店';
            }
            if (currentSort === 'nearby') {
                return '現在地近くでいま入りやすい1店';
            }
            return areaName ? `今夜${areaName}ならここ一択` : '今夜全国ならここ一択';
        }
        // Blocks javascript:/data:/vbscript: etc. Returns '' when unsafe.
        function safeHttpUrl(u) {
            if (u == null) return '';
            const raw = String(u).trim();
            if (!raw) return '';
            try {
                const parsed = new URL(raw, window.location.origin);
                if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return '';
                return parsed.href;
            } catch (e) {
                return '';
            }
        }

        function renderStore(store, index, container, isPinned = false, globalIndex = null, isDuplicateName = false, isBentoHero = false) {
            const storeKey = (store && store.name) ? store.name : '';
            let item = storeKey ? _cardDomPool.get(storeKey) : null;
            if (!item) {
                const template = document.getElementById('ranking-item-template');
                const node = template.content.cloneNode(true);
                item = node.querySelector('.ranking-item');
                if (storeKey) {
                    item.setAttribute('data-store', storeKey);
                    _cardDomPool.set(storeKey, item);
                }
            }
            const refs = _cacheCardRefs(item);
            const pinBtn = refs.pinBtn;
            const analysisBtn = refs.analysisBtn;

            if (item._boundStore !== storeKey) {
                item._boundStore = storeKey;
                item.removeAttribute('onclick');
                item.style.cursor = 'pointer';
                item.onclick = () => handleStoreCardClick(store.name);
                // キーボード操作対応：カード自身にフォーカスがあるときだけ Enter / Space で開く（内部ボタンの操作は妨げない）
                item.setAttribute('tabindex', '0');
                item.onkeydown = (e) => {
                    if (e.target !== item) return;
                    if (e.key === 'Enter' || e.key === ' ' || e.key === 'Spacebar') {
                        e.preventDefault();
                        handleStoreCardClick(store.name);
                    }
                };
                const a11yStoreLabel = String(store.seo_name || store.name || '').trim();
                if (pinBtn) {
                    pinBtn.removeAttribute('onclick');
                    if (a11yStoreLabel) pinBtn.setAttribute('aria-label', 'お気に入り（' + a11yStoreLabel + '）');
                    pinBtn.onclick = (e) => {
                        e.stopPropagation();
                        togglePin(store.name);
                    };
                }
                if (analysisBtn) {
                    analysisBtn.removeAttribute('onclick');
                    if (a11yStoreLabel) analysisBtn.setAttribute('aria-label', '分析（' + a11yStoreLabel + 'の曜日・時間帯別データ）');
                    analysisBtn.onclick = (e) => {
                        e.stopPropagation();
                        openModal(store.name);
                    };
                }
            }

            if (pinBtn) {
                const isPinnedNow = pinnedStores.includes(store.name);
                pinBtn.classList.toggle('active', isPinnedNow);
                pinBtn.setAttribute('aria-pressed', isPinnedNow ? 'true' : 'false');
            }

            const isKoreaStore = _isKoreaStore(store);
            const isPreopenCard = !IS_STAFF && index < 0 && !isPinned;
            const displayRank = (isKoreaStore || isPreopenCard) ? '-' : (globalIndex !== null ? globalIndex + 1 : index + 1);
            const staleHalted = !IS_STAFF && getDataStaleState(window.lastData) === 'halted';

            item.classList.remove('rank-1', 'rank-2', 'rank-3', 'pinned-item', 'bento-hero-card');
            if (!isPinned) {
                if (!isKoreaStore && !isPreopenCard) {
                    if (index === 0) item.classList.add('rank-1');
                    else if (index === 1) item.classList.add('rank-2');
                    else if (index === 2) item.classList.add('rank-3');
                    if (isBentoHero && !IS_STAFF && !staleHalted) item.classList.add('bento-hero-card');
                }
            } else {
                item.classList.add('pinned-item');
            }

            if (refs.rankBadge) {
                refs.rankBadge.textContent = (typeof displayRank === 'number')
                    ? String(displayRank).padStart(2, '0')
                    : displayRank;
                refs.rankBadge.classList.toggle('is-rank-drifted', Boolean(!isPinned && !isKoreaStore && !isPreopenCard && store._isRankDrifted));
            }

            const brandInfo = detectBrandInfo(store);
            const badgeEl = refs.badgeEl;
            if (badgeEl) {
                badgeEl.className = 'brand-badge ' + brandInfo.cls;
                badgeEl.textContent = brandInfo.code;
            }

            const baseNameForArea = brandInfo.cleanName || store.name;
            const areaEl = refs.areaEl;
            if (areaEl) {
                if (brandInfo.areaLabel) {
                    const redundantSp = Boolean(store.area_redundant_sp) || isAreaRedundantSpJs(brandInfo.areaLabel, baseNameForArea);
                    areaEl.classList.remove('hidden');
                    areaEl.classList.toggle('is-redundant-on-sp', redundantSp);
                    areaEl.textContent = brandInfo.areaLabel;
                } else {
                    areaEl.classList.add('hidden');
                    areaEl.classList.remove('is-redundant-on-sp');
                    areaEl.textContent = '';
                }
            }

            const freshnessEl = refs.freshnessEl;
            if (freshnessEl) {
                const fText = formatStoreFreshnessJs(store);
                const fShort = formatStoreFreshnessShortJs(store) || fText;
                if (fText) {
                    const isJis = (store.source_kind === 'jis_pos') || Boolean(store.has_jis_pos) || String(store.source || '').toLowerCase() === 'jis';
                    freshnessEl.classList.remove('hidden');
                    freshnessEl.classList.toggle('is-pos', isJis);
                    if (refs.freshnessFullEl && refs.freshnessSpEl) {
                        refs.freshnessFullEl.textContent = fText;
                        refs.freshnessSpEl.textContent = fShort;
                    } else {
                        freshnessEl.textContent = fText;
                    }
                } else {
                    freshnessEl.classList.add('hidden');
                    if (refs.freshnessFullEl && refs.freshnessSpEl) {
                        refs.freshnessFullEl.textContent = '';
                        refs.freshnessSpEl.textContent = '';
                    } else {
                        freshnessEl.textContent = '';
                    }
                }
            }

            // Distance Tag (GPS Geolocation - ONLY visible when sorted by nearby)
            const distTag = refs.distTag;
            if (distTag) {
                if (currentSort === 'nearby' && typeof store._distKm === 'number' && userLocation) {
                    distTag.classList.remove('hidden');
                    if (store._distKm < 1.0) {
                        distTag.textContent = `${Math.round(store._distKm * 1000)}m`;
                    } else {
                        distTag.textContent = `${store._distKm.toFixed(1)}km`;
                    }
                } else {
                    distTag.classList.add('hidden');
                }
            }

            // 15-min Momentum Tag (or Women's Zero-Wait Comfort Badge when audience === 'women')
            const momTag = refs.momTag;
            const wDiff = Number(store.women_diff || 0);
            const mDiff = Number(store.men_diff || 0);
            const ladiesEval = (!IS_STAFF && currentAudience === 'women') ? evaluateLadiesStoreJs(store) : null;
            if (momTag) {
                momTag.classList.remove('ladies-vip', 'ladies-good', 'ladies-warn');
                const votes = store.votes || {};
                if (ladiesEval && ladiesEval.badge) {
                    momTag.classList.remove('hidden');
                    if (ladiesEval.cls) momTag.classList.add(ladiesEval.cls);
                    momTag.innerHTML = `<span class="moat-dot" aria-hidden="true"></span>${escapeHtml(stripBadgeEmojiPrefix(ladiesEval.badge))}`;
                    momTag.title = ladiesEval.title || '';
                } else if (wDiff >= 1) {
                    const hideDupOnBento = (
                        !IS_STAFF &&
                        currentAudience !== 'women' &&
                        wDiff >= 2 &&
                        !document.body.classList.contains('theme-list') &&
                        !document.body.classList.contains('compact-mode')
                    );
                    momTag.classList.toggle('hidden', hideDupOnBento);
                    momTag.innerHTML = `${UI_SVG_ARROW_NE}+${wDiff}名`;
                    momTag.title = `直近約15分で女性が+${wDiff}名増えています`;
                } else if (votes.smooth > 0 && votes.smooth >= (votes.waiting || 0)) {
                    momTag.classList.remove('hidden');
                    momTag.textContent = `即入店`;
                    momTag.title = `直近の現場レポートで「待ちなしで入れた」が報告されています`;
                } else {
                    momTag.classList.add('hidden');
                }
            }

            const baseName = brandInfo.cleanName || store.name;
            const storeNameEl = refs.storeNameEl;
            storeNameEl.textContent = '';
            if (isDuplicateName) {
                const prefixSpan = document.createElement('span');
                prefixSpan.className = 'store-brand-prefix';
                prefixSpan.textContent = `${brandInfo.code} `;
                storeNameEl.appendChild(prefixSpan);
            } else if (brandInfo.code && !String(baseName).toUpperCase().includes(String(brandInfo.code).toUpperCase())) {
                const prefixSpan = document.createElement('span');
                prefixSpan.className = 'store-brand-prefix is-plan2-brand';
                prefixSpan.textContent = `${brandInfo.code} `;
                storeNameEl.appendChild(prefixSpan);
            }
            const branchSpan = document.createElement('span');
            branchSpan.className = 'store-branch-name';
            branchSpan.textContent = baseName;
            storeNameEl.appendChild(branchSpan);

            // Display event badge ONLY if events are visible and current store has store-specific promotion
            if (shouldShowEvents()) {
                let badgeLabel = '';
                let badgeTitle = '';
                if (_eventsFetched && window.allEvents && window.allEvents.length > 0) {
                    const matchedEvs = getStoreSpecificEvents(store.name);
                    if (matchedEvs && matchedEvs.length > 0) {
                        badgeLabel = matchedEvs.some(e => e.tag === '割引・特典') ? '公式特典' : '公式フェア';
                        badgeTitle = matchedEvs[0].title || '';
                    }
                } else if (store.ssr_event_badge) {
                    badgeLabel = store.ssr_event_badge;
                    badgeTitle = store.ssr_event_title || '';
                }
                if (badgeLabel) {
                    const eventBadge = document.createElement('span');
                    eventBadge.className = 'event-tag-badge';
                    eventBadge.textContent = badgeLabel;
                    eventBadge.title = badgeTitle ? `店舗公式発表イベント：${badgeTitle}` : '店舗公式発表イベント';
                    storeNameEl.appendChild(eventBadge);
                }
            }

            const humanLineEl = refs.humanLineEl;
            if (humanLineEl) {
                const humanCopy = buildCleanMinimalHumanLine(store, !IS_STAFF && currentAudience === 'women');
                if (humanCopy) {
                    humanLineEl.classList.remove('hidden');
                    humanLineEl.textContent = humanCopy;
                } else {
                    humanLineEl.classList.add('hidden');
                    humanLineEl.textContent = '';
                }
            }

            const specRowEl = refs.specRowEl;
            const priceShort = store.spec_price_short || '';
            const hrsShort = store.spec_hours_short || store.today_hours_label || '';
            const ageShort = store.spec_age_short || '';
            if (refs.plan2SubEl) {
                if (IS_STAFF) {
                    const staffSegs = [];
                    const fShort = formatStoreFreshnessShortJs(store) || formatStoreFreshnessJs(store);
                    if (fShort) staffSegs.push(fShort);
                    const totNow = (Number(store.women) || 0) + (Number(store.men) || 0);
                    const uWPlain = (totNow > 0 && store.usual_w_diff !== null && store.usual_w_diff !== undefined)
                        ? (store.usual_w_plain || formatUsualDiffPlainJs(store.usual_w_diff, '女性'))
                        : '';
                    if (uWPlain) {
                        staffSegs.push(uWPlain);
                    } else if (brandInfo.areaLabel && !(Boolean(store.area_redundant_sp) || isAreaRedundantSpJs(brandInfo.areaLabel, baseName))) {
                        staffSegs.push(brandInfo.areaLabel);
                    } else if (hrsShort) {
                        staffSegs.push(`営業 ${hrsShort}`);
                    }
                    refs.plan2SubEl.textContent = staffSegs.join(' ・ ');
                } else {
                    const isWomenSub = currentAudience === 'women';
                    const concisePrice = isWomenSub
                        ? (store.is_flat_rate ? (priceShort.split(/[｜|]/)[1] || '女性定額').trim() : '女性チャージ0円・飲み放題無料')
                        : (priceShort.split(/[（(｜|]/)[0] || '').trim();
                    const subSegs = [];
                    if (currentSort === 'nearby' && typeof store._distKm === 'number' && userLocation) {
                        subSegs.push(store._distKm < 1.0 ? `現在地から${Math.round(store._distKm * 1000)}m` : `現在地から${store._distKm.toFixed(1)}km`);
                    } else if (brandInfo.areaLabel && !(Boolean(store.area_redundant_sp) || isAreaRedundantSpJs(brandInfo.areaLabel, baseName))) {
                        subSegs.push(brandInfo.areaLabel);
                    } else if (hrsShort) {
                        subSegs.push(hrsShort);
                    }
                    if (concisePrice) {
                        subSegs.push(concisePrice);
                    } else if (ageShort && ageShort !== '客層データ収集中') {
                        subSegs.push(ageShort);
                    }
                    refs.plan2SubEl.textContent = subSegs.join(' ・ ');
                }
            }
            if (specRowEl) {
                if (priceShort || hrsShort) {
                    specRowEl.classList.remove('hidden');
                    if (refs.specPriceMainEl && refs.specHoursAgeExtraEl) {
                        refs.specPriceMainEl.textContent = priceShort || (hrsShort ? `営業 ${hrsShort}` : '');
                        const extraSegs = [];
                        if (priceShort && hrsShort) extraSegs.push(`営業 ${hrsShort}`);
                        if (ageShort) extraSegs.push(ageShort);
                        refs.specHoursAgeExtraEl.textContent = extraSegs.length > 0 ? (' ｜ ' + extraSegs.join(' ｜ ')) : '';
                    } else if (refs.specTextEl) {
                        const segs = [];
                        if (priceShort) segs.push(priceShort);
                        if (hrsShort) segs.push(`営業 ${hrsShort}`);
                        if (ageShort) segs.push(ageShort);
                        refs.specTextEl.textContent = segs.join(' ｜ ');
                    }
                    if (refs.mapLinkEl) {
                        const mapHref = safeHttpUrl(store.map_url);
                        if (mapHref) {
                            refs.mapLinkEl.href = mapHref;
                            refs.mapLinkEl.classList.remove('hidden');
                        } else {
                            refs.mapLinkEl.classList.add('hidden');
                        }
                    }
                    if (refs.priceLinkEl) {
                        const slug = (!isKoreaStore && getStoreSlug(store.name)) || '';
                        refs.priceLinkEl.href = slug ? `/store/${encodeURIComponent(slug)}` : '/price-comparison';
                        refs.priceLinkEl.classList.remove('hidden', 'bento-only-link');
                        refs.priceLinkEl.setAttribute('data-cushion', '1');
                    }
                } else {
                    specRowEl.classList.add('hidden');
                }
            }
            if (refs.plan2PriceLinkEl) {
                const slug = (!isKoreaStore && getStoreSlug(store.name)) || '';
                refs.plan2PriceLinkEl.href = slug ? `/store/${encodeURIComponent(slug)}` : '/price-comparison';
                refs.plan2PriceLinkEl.setAttribute('data-cushion', '1');
            }

            const microEl = refs.microEl;
            if (microEl) {
                const midPlain = store.midnight_plain || formatMidnightRetentionPlainJs(store.midnight_retention_pct);
                if (ladiesEval && ladiesEval.micro) {
                    microEl.classList.remove('hidden');
                    microEl.innerHTML = ladiesEval.micro;
                } else if (store.core_time_short && midPlain) {
                    microEl.classList.remove('hidden');
                    microEl.innerHTML = `狙い目 ${escapeHtml(String(store.core_time_short))} <span class="micro-sep">｜</span> ${escapeHtml(midPlain)}`;
                } else if (store.core_time_short) {
                    microEl.classList.remove('hidden');
                    microEl.textContent = `狙い目 ${String(store.core_time_short)}`;
                } else if (midPlain) {
                    microEl.classList.remove('hidden');
                    microEl.textContent = midPlain;
                } else {
                    microEl.classList.add('hidden');
                    microEl.textContent = '';
                }
            }

            const moatRowEl = refs.moatRowEl;
            if (moatRowEl) {
                const isWomenView = !IS_STAFF && currentAudience === 'women';
                const we = store.wait_estimate || null;
                const fc = store.forecast_60m || null;
                const hasActiveGuests = ((store.women || 0) + (store.men || 0)) > 0 || Boolean(we && Number(we.est_men_wait_groups || 0) > 0);
                const prebuiltW = isWomenView ? store.wait_pill_women : store.wait_pill_men;
                const prebuiltF = isWomenView ? store.forecast_pill_women : store.forecast_pill_men;
                const cleanWBadge = hasActiveGuests ? (prebuiltW || formatWaitPillJs(we ? (isWomenView ? we.wait_badge_women : we.wait_badge_men) : '', store)) : '';
                const cleanFBadge = fc ? (prebuiltF || formatForecastPillJs(isWomenView ? fc.badge_women : fc.badge_men)) : '';
                const tm = store.turnover_momentum || null;
                const tmHasScore = Boolean(tm && tm.score !== null && tm.score !== undefined && Number.isFinite(Number(tm.score)));
                const tmLabel = (tmHasScore && tm.label && tm.label !== '判定対象外') ? stripBadgeEmojiPrefix(tm.label).replace(/滞留ぎみ/g, '入れ替わり少なめ') : '';
                const wb = store.weather_brief || null;
                const wbColdValid = Boolean(wb && wb.is_cold_surge && wb.temp_diff_c !== null && wb.temp_diff_c !== undefined && Number.isFinite(Number(wb.temp_diff_c)));
                if (cleanWBadge || cleanFBadge || tmLabel || wbColdValid) {
                    const pills = [];
                    if (cleanWBadge) {
                        const rawWTone = we ? (isWomenView ? (we.wait_tone_women || we.wait_tone) : we.wait_tone) : 'neutral';
                        const wTone = escapeHtml(rawWTone || 'neutral');
                        const wTitle = escapeHtml((we && we.pos_summary_short) || '');
                        pills.push(`<span class="moat-pill tone-${wTone}" title="${wTitle}"><span class="moat-dot" aria-hidden="true"></span>${escapeHtml(cleanWBadge)}</span>`);
                    }
                    if (cleanFBadge) {
                        const fTone = escapeHtml((fc && fc.badge_tone) || 'neutral');
                        const fTitle = escapeHtml((fc && fc.reason_short) || '');
                        const isCautionTrend = Boolean(fc && (fc.alert_code === 'crowd_rush_warn' || fc.alert_code === 'last_train_cliff' || fc.alert_code === 'male_glut_lock' || Number(fc.pred_delta_pt || 0) <= -5));
                        const fSvg = isCautionTrend ? UI_SVG_TREND_DOWN : UI_SVG_TREND_UP;
                        pills.push(`<span class="moat-pill tone-${fTone}" title="${fTitle}">${fSvg}${escapeHtml(cleanFBadge)}</span>`);
                    }
                    if (tmLabel) {
                        const tmTone = escapeHtml(tm.tone || 'neutral');
                        const tmTitle = escapeHtml(tm.desc || tm.reason || `席の動き指数: ${Number(tm.score)}点`);
                        pills.push(`<span class="moat-pill tone-${tmTone}" title="${tmTitle}"><span class="moat-dot" aria-hidden="true"></span>${escapeHtml(tmLabel)}</span>`);
                    }
                    if (wbColdValid) {
                        const dC = Number(wb.temp_diff_c).toFixed(1);
                        pills.push(`<span class="moat-pill tone-rain" title="前日比${dC}℃急冷（屋内需要サージ警戒）"><span class="moat-dot" aria-hidden="true"></span>急冷サージ</span>`);
                    }
                    moatRowEl.innerHTML = pills.join('');
                    moatRowEl.classList.remove('hidden');
                } else {
                    moatRowEl.classList.add('hidden');
                    moatRowEl.textContent = '';
                }
            }

            const ladiesCount = store.women || 0;
            const menCount = store.men || 0;
            const totalCount = ladiesCount + menCount;
            const prevCounts = storeKey ? _prevStoreCounts.get(storeKey) : null;
            const canAnimateDelta = Boolean(prevCounts && _allowDeltaTickerThisPass);
            const dW = prevCounts ? (ladiesCount - prevCounts.women) : 0;
            const dM = prevCounts ? (menCount - prevCounts.men) : 0;

            if (refs.ladiesCountEl) {
                if (canAnimateDelta && dW !== 0) {
                    _animateOdometerCount(refs.ladiesCountEl, prevCounts.women, ladiesCount);
                } else {
                    _setStaticCountText(refs.ladiesCountEl, ladiesCount);
                }
            }
            if (refs.menCountEl) {
                if (canAnimateDelta && dM !== 0) {
                    _animateOdometerCount(refs.menCountEl, prevCounts.men, menCount);
                } else {
                    _setStaticCountText(refs.menCountEl, menCount);
                }
            }

            const ladiesDiffEl = refs.ladiesDiffEl;
            if (ladiesDiffEl) {
                if (wDiff > 0) {
                    ladiesDiffEl.classList.remove('hidden');
                    ladiesDiffEl.textContent = `+${wDiff}`;
                    ladiesDiffEl.title = `直近約15分で女性+${wDiff}名`;
                } else {
                    ladiesDiffEl.classList.add('hidden');
                    ladiesDiffEl.textContent = '';
                }
            }
            const menDiffEl = refs.menDiffEl;
            if (menDiffEl) {
                if (mDiff > 0) {
                    menDiffEl.classList.remove('hidden');
                    menDiffEl.textContent = `+${mDiff}`;
                    menDiffEl.title = `直近約15分で男性+${mDiff}名`;
                } else {
                    menDiffEl.classList.add('hidden');
                    menDiffEl.textContent = '';
                }
            }

            const rawSlotLabel = String(store.usual_slot_label || '普段同時間帯');
            const slotLabelPrefixed = rawSlotLabel.includes('普段') ? rawSlotLabel : `普段の${rawSlotLabel}`;
            const ladiesUsualEl = refs.ladiesUsualEl;
            if (ladiesUsualEl) {
                const uWDiff = store.usual_w_diff;
                if (uWDiff !== null && uWDiff !== undefined && totalCount > 0) {
                    ladiesUsualEl.classList.remove('hidden', 'is-up', 'is-down');
                    if (uWDiff > 0) ladiesUsualEl.classList.add('is-up');
                    else if (uWDiff < 0) ladiesUsualEl.classList.add('is-down');
                    ladiesUsualEl.textContent = store.usual_w_plain || formatUsualDiffPlainJs(uWDiff, '女性');
                    ladiesUsualEl.title = `${slotLabelPrefixed}平均(${store.usual_women}名)との差`;
                } else {
                    ladiesUsualEl.classList.add('hidden');
                    ladiesUsualEl.textContent = '';
                }
            }
            const menUsualEl = refs.menUsualEl;
            if (menUsualEl) {
                const uMDiff = store.usual_m_diff;
                if (uMDiff !== null && uMDiff !== undefined && totalCount > 0) {
                    menUsualEl.classList.remove('hidden', 'is-up', 'is-down');
                    if (uMDiff > 0) menUsualEl.classList.add('is-up');
                    else if (uMDiff < 0) menUsualEl.classList.add('is-down');
                    menUsualEl.textContent = store.usual_m_plain || formatUsualDiffPlainJs(uMDiff, '男性');
                    menUsualEl.title = `${slotLabelPrefixed}平均(${store.usual_men}名)との差`;
                } else {
                    menUsualEl.classList.add('hidden');
                    menUsualEl.textContent = '';
                }
            }

            // Gender ratio bar & Editorial Bento hero metrics calculation
            const ladiesBar = refs.ladiesBar;
            const menBar = refs.menBar;
            const ladiesPct = totalCount > 0 ? Math.round((ladiesCount / totalCount) * 100) : 0;
            const menPct = totalCount > 0 ? (100 - ladiesPct) : 0;
            const isSmallSample = totalCount > 0 && totalCount < 10;
            if (totalCount > 0) {
                ladiesBar.style.width = ladiesPct + '%';
                menBar.style.width = menPct + '%';
            } else {
                ladiesBar.style.width = '0%';
                menBar.style.width = '0%';
            }
            if (refs.occBarEl) {
                refs.occBarEl.classList.toggle('is-empty', totalCount === 0);
            }

            const isWomenBentoView = (!IS_STAFF && currentAudience === 'women');
            if (refs.statsGroupEl) {
                refs.statsGroupEl.classList.toggle('is-zero-total', totalCount === 0);
            }
            if (refs.bentoRatioHero) {
                refs.bentoRatioHero.classList.toggle('is-small-sample', isSmallSample);
                refs.bentoRatioHero.classList.toggle('is-zero-total', totalCount === 0);
            }
            if (refs.bentoRatioNum) {
                const targetRatioPct = isWomenBentoView ? menPct : ladiesPct;
                if (canAnimateDelta && (dW !== 0 || dM !== 0) && item.classList.contains('bento-hero-card')) {
                    const prevTotal = prevCounts.women + prevCounts.men;
                    const prevLadiesPct = prevTotal > 0 ? Math.round((prevCounts.women / prevTotal) * 100) : 0;
                    const prevRatioPct = isWomenBentoView ? (prevTotal > 0 ? (100 - prevLadiesPct) : 0) : prevLadiesPct;
                    if (prevRatioPct !== targetRatioPct) {
                        _animateOdometerCount(refs.bentoRatioNum, prevRatioPct, targetRatioPct);
                    } else {
                        _setStaticCountText(refs.bentoRatioNum, targetRatioPct);
                    }
                } else {
                    _setStaticCountText(refs.bentoRatioNum, targetRatioPct);
                }
            }
            if (refs.bentoRatioCaption) {
                if (totalCount === 0) {
                    refs.bentoRatioCaption.textContent = store.is_suspended ? '休業・休止中' : (store.is_open_now ? '現在 0名' : '営業時間外');
                } else {
                    refs.bentoRatioCaption.textContent = isSmallSample ? '少人数のため参考値' : (isWomenBentoView ? '男性比' : '女性比');
                }
            }
            if (refs.bentoKickerLabel) {
                refs.bentoKickerLabel.textContent = getLocalizedBentoKicker(isWomenBentoView);
            }
            if (refs.bentoVerdictPill) {
                const curStaleState = (!IS_STAFF && window.lastData) ? getDataStaleState(window.lastData) : 'live';
                const rawTsStr = (window.lastData && window.lastData.timestamp) ? String(window.lastData.timestamp).trim() : '';
                const rawTsTime = rawTsStr.includes(' ') ? rawTsStr.split(' ')[1] : (rawTsStr.includes('T') ? rawTsStr.split('T')[1] : rawTsStr);
                const curHm = (rawTsTime && rawTsTime.length >= 5 && rawTsTime[2] === ':') ? rawTsTime.slice(0, 5) : '';
                const hasWaitEst = Boolean(store.wait_estimate && (store.wait_estimate.est_wait_men_min != null || store.wait_estimate.est_men_wait_groups != null));
                const waitMenMin = hasWaitEst ? Math.max(0, Number(store.wait_estimate.est_wait_men_min || 0)) : 0;
                const isJisPos = (store.source_kind === 'jis_pos') || Boolean(store.has_jis_pos) || String(store.source || '').toLowerCase() === 'jis';
                const isJisPosMeasured = isJisPos && (store.jis_wait_m_grp != null);
                const jisWaitGrp = isJisPosMeasured ? Math.max(0, Number(store.jis_wait_m_grp)) : 0;
                const areaCand = (!store.area_redundant_sp && brandInfo && brandInfo.areaLabel) ? String(brandInfo.areaLabel).replace(/エリア$/, '').trim() : '';

                const buildFixedQuietSub = (isStaleNow) => {
                    if (isStaleNow) {
                        const tail = curHm ? `${curHm}時点` : '最終観測記録';
                        return areaCand ? `${areaCand} · ${tail}` : tail;
                    }
                    let deltaOne = '';
                    const wDiff = Number(store.women_diff || 0);
                    const mDiff = Number(store.men_diff || 0);
                    const uwd = store.usual_w_diff != null ? Math.round(Number(store.usual_w_diff)) : 0;
                    if (isWomenBentoView) {
                        if (mDiff >= 2) deltaOne = `15分で男性 +${mDiff}名`;
                        else if (menCount - ladiesCount >= 4) deltaOne = `男性 +${menCount - ladiesCount}名先行`;
                        else if (totalCount >= 10 && ladiesPct >= 45 && ladiesPct <= 55) deltaOne = '男女拮抗';
                    } else {
                        if (wDiff >= 2) deltaOne = `15分で女性 +${wDiff}名`;
                        else if (uwd >= 3) deltaOne = `普段比 女性+${uwd}名`;
                        else if (ladiesCount - menCount >= 6) deltaOne = `女性 +${ladiesCount - menCount}名優位`;
                        else if (totalCount >= 10 && ladiesPct >= 45 && ladiesPct <= 55) deltaOne = '男女拮抗';
                    }
                    if (areaCand && deltaOne) return `${areaCand} · ${deltaOne}`;
                    if (areaCand) return areaCand;
                    if (deltaOne) return deltaOne;
                    if (ladiesCount > menCount) return '女性優位・スムーズ案内圏';
                    if (ladiesCount === menCount && totalCount > 0) return '男女同数・営業中';
                    return '現在営業中';
                };

                let vLabel = '入店人数を集計中';
                let vOk = true;
                let vClosed = false;
                let vQuiet = false;
                if (totalCount === 0) {
                    if (store.is_suspended) {
                        vLabel = store.suspension_badge || '休業・公式配信休止中';
                        vOk = false;
                        vClosed = true;
                    } else if (store.is_open_now) {
                        vLabel = '営業中（0 : 0）';
                        vOk = true;
                        vClosed = false;
                    } else {
                        vLabel = '営業時間外';
                        vOk = false;
                        vClosed = true;
                    }
                } else if (!IS_STAFF && curStaleState !== 'live') {
                    vLabel = buildFixedQuietSub(true);
                    vOk = true;
                    vQuiet = true;
                } else if (isWomenBentoView) {
                    const lEv = ladiesEval || evaluateLadiesStoreJs(store);
                    if (lEv.tier === 'zero_wait_vip' || lEv.tier === 'smooth_rotation') {
                        vLabel = buildFixedQuietSub(false);
                        vOk = true;
                        vQuiet = !IS_STAFF;
                    } else {
                        vLabel = lEv.badge;
                        vOk = false;
                    }
                } else if (isJisPosMeasured) {
                    vLabel = jisWaitGrp === 0 ? 'いま待ち0組（公式POS実測）' : `男性待ち${jisWaitGrp}組（公式POS実測）`;
                    vOk = jisWaitGrp === 0;
                } else if (hasWaitEst && waitMenMin > 0) {
                    vLabel = `やや混雑（男性待ち約${waitMenMin}分）`;
                    vOk = false;
                } else if (ladiesCount === 0 && menCount > 0) {
                    vLabel = '男性先行中（女性来店待ち）';
                    vOk = false;
                } else if (hasWaitEst) {
                    vLabel = buildFixedQuietSub(false);
                    vOk = true;
                    vQuiet = !IS_STAFF;
                } else {
                    vLabel = ladiesCount >= menCount ? buildFixedQuietSub(false) : '入店人数を集計中';
                    vOk = ladiesCount >= menCount;
                    vQuiet = !IS_STAFF && ladiesCount >= menCount;
                }
                refs.bentoVerdictPill.textContent = vLabel;
                refs.bentoVerdictPill.classList.toggle('is-ok', vOk);
                refs.bentoVerdictPill.classList.toggle('is-wait', !vOk);
                refs.bentoVerdictPill.classList.toggle('is-closed', vClosed);
                refs.bentoVerdictPill.classList.toggle('is-quiet', vQuiet);
            }

            if (refs.slimGapChipEl) {
                let sgPfx = '';
                let sgVal = '0:0';
                let sgTone = 'is-closed';
                if (totalCount > 0) {
                    const hasWaitEstGap = Boolean(store.wait_estimate && (store.wait_estimate.est_wait_men_min != null || store.wait_estimate.est_men_wait_groups != null));
                    const waitMenMinGap = hasWaitEstGap ? Math.max(0, Number(store.wait_estimate.est_wait_men_min || 0)) : 0;
                    const isJisPosGap = (store.source_kind === 'jis_pos') || Boolean(store.has_jis_pos) || String(store.source || '').toLowerCase() === 'jis';
                    const isJisMeasuredGap = isJisPosGap && (store.jis_wait_m_grp != null);
                    const jisWaitGrpGap = isJisMeasuredGap ? Math.max(0, Number(store.jis_wait_m_grp)) : 0;
                    if (isWomenBentoView) {
                        const diffMW = menCount - ladiesCount;
                        if (diffMW > 0) {
                            sgPfx = '男 ';
                            sgVal = `+${diffMW}名`;
                            sgTone = 'is-ok';
                        } else if (diffMW < 0) {
                            sgPfx = '女 ';
                            sgVal = `+${Math.abs(diffMW)}名`;
                            sgTone = 'is-neutral';
                        } else {
                            sgPfx = '';
                            sgVal = '男女同数';
                            sgTone = 'is-ok';
                        }
                    } else {
                        const diffWM = ladiesCount - menCount;
                        if (diffWM > 0) {
                            sgPfx = '女 ';
                            sgVal = `+${diffWM}名`;
                        } else if (diffWM < 0) {
                            sgPfx = '男 ';
                            sgVal = `+${Math.abs(diffWM)}名`;
                        } else {
                            sgPfx = '';
                            sgVal = '男女同数';
                        }
                        const hasWaitWarn = (isJisMeasuredGap && jisWaitGrpGap > 0) || (hasWaitEstGap && waitMenMinGap > 0);
                        if (hasWaitWarn) {
                            sgTone = 'is-warn';
                        } else if (diffWM >= 5 || (diffWM >= 1 && ((isJisMeasuredGap && jisWaitGrpGap === 0) || (hasWaitEstGap && waitMenMinGap === 0)))) {
                            sgTone = 'is-ok';
                        } else if (diffWM > 0) {
                            sgTone = 'is-warn';
                        } else {
                            sgTone = 'is-neutral';
                        }
                    }
                }
                refs.slimGapChipEl.className = 'slim-gap-chip ' + sgTone;
                if (refs.slimGapPfxEl) refs.slimGapPfxEl.textContent = sgPfx;
                if (refs.slimGapValEl) refs.slimGapValEl.textContent = sgVal;
            }

            if (refs.plan2ForecastEl) {
                const fc = store.forecast_60m || null;
                if (totalCount === 0) {
                    if (store.is_suspended) {
                        refs.plan2ForecastEl.textContent = store.suspension_short || '公式サイトで最新営業状況をご確認ください';
                    } else if (store.is_open_now) {
                        refs.plan2ForecastEl.textContent = '現在営業中（入店あり次第・毎分自動更新）';
                    } else {
                        const openHm = store.open_time_short || ((hrsShort.match(/(\d{1,2}:\d{2})/) || [])[1]) || '';
                        let showOpenSoon = false;
                        if (openHm && openHm.includes(':')) {
                            const [oh, om] = openHm.split(':').map(n => parseInt(n, 10));
                            const nowD = new Date();
                            const jstMin = ((nowD.getUTCHours() + 9) % 24) * 60 + nowD.getUTCMinutes();
                            if (Number.isFinite(oh) && Number.isFinite(om) && jstMin < (oh * 60 + om)) {
                                showOpenSoon = true;
                            }
                        }
                        refs.plan2ForecastEl.textContent = showOpenSoon ? `本日 ${openHm} オープン予定` : '営業時間外（開店後に自動更新）';
                    }
                } else if (fc && fc.pred_60m_wpct !== null && fc.pred_60m_wpct !== undefined && Number.isFinite(Number(fc.pred_60m_wpct))) {
                    const wp = Math.round(Number(fc.pred_60m_wpct));
                    const dPt = Number(fc.pred_delta_pt || 0);
                    const fcVerified = !(window.TOP_PROVENANCE_META && window.TOP_PROVENANCE_META.forecast_verified === false);
                    const pfx = fcVerified ? '60分後予測' : '60分後目安';
                    if (isWomenBentoView) {
                        refs.plan2ForecastEl.textContent = `${pfx}：男性${100 - wp}%（女性${wp}%）`;
                    } else {
                        const sfx = (wp >= 65 && dPt >= -4)
                            ? '（好調持続）'
                            : (dPt >= 4 ? '（女性増加傾向）' : (dPt <= -8 ? (wp >= 55 ? '（女性優位維持）' : '（減少傾向）') : '（安定）'));
                        refs.plan2ForecastEl.textContent = `${pfx}：女性${wp}%${sfx}`;
                    }
                } else if (store.core_time_short) {
                    refs.plan2ForecastEl.textContent = `狙い目時間帯：${store.core_time_short}`;
                } else {
                    refs.plan2ForecastEl.textContent = formatStoreFreshnessJs(store) || '1分ごとに自動更新中';
                }
            }

            // Hybrid Motion (Plan A: Per-Digit Odometer + Plan C: 0.9s Left-Edge Soft One-Shot)
            const isWomenAudience = (!IS_STAFF && currentAudience === 'women');
            if (canAnimateDelta) {
                if (dW > 0 && ladiesDiffEl && !ladiesDiffEl.classList.contains('hidden')) {
                    _triggerCountTicker(ladiesDiffEl, 'diff-soft-glow', 760);
                }
                if (dM > 0 && menDiffEl && !menDiffEl.classList.contains('hidden')) {
                    _triggerCountTicker(menDiffEl, 'diff-soft-glow', 760);
                }
                if (IS_STAFF) {
                    if (dW > 0) {
                        _triggerCountTicker(item, 'card-delta-up', 950);
                    } else if (dM > 0) {
                        _triggerCountTicker(item, 'card-delta-up-men', 950);
                    }
                } else if ((isWomenAudience && dM > 0) || (!isWomenAudience && dW > 0)) {
                    _triggerCountTicker(item, 'card-delta-up', 950);
                }
            }

            if (container) {
                container.appendChild(item);
            }
        }

        function _computeUiSignature(data) {
            const stores = (data && data.ranking) || [];
            const storeSig = stores.map(s => {
                const v = s.votes || {};
                const isWView = !IS_STAFF && currentAudience === 'women';
                const wb = (s.wait_estimate && (isWView ? s.wait_estimate.wait_badge_women : s.wait_estimate.wait_badge_men)) || '';
                const fb = (s.forecast_60m && (isWView ? s.forecast_60m.badge_women : s.forecast_60m.badge_men)) || '';
                return `${s.name}:${s.women}:${s.men}:${s.women_diff || 0}:${s.men_diff || 0}:${s.usual_w_diff ?? ''}:${s.usual_m_diff ?? ''}:${v.smooth || 0}:${v.waiting || 0}:${wb}:${fb}`;
            }).join('|');
            const locSig = userLocation ? `${userLocation.lat.toFixed(3)},${userLocation.lng.toFixed(3)}` : '';
            const nearbyMasterSig = (currentSort === 'nearby' && window.STORE_MASTER) ? Object.keys(window.STORE_MASTER).length : 0;
            const evCount = shouldShowEvents() ? (_eventsFetched ? ((window.allEvents && window.allEvents.length) || 0) : 'ssr') : -1;
            return `${data.timestamp || ''}#${currentAudience}#${currentFilter}#${currentSort}#${currentSearch}#${pinnedStores.join(',')}#${locSig}#${nearbyMasterSig}#${evCount}#${storeSig}`;
        }

        function updateUI(data) {
            if (!data || !data.ranking) return;
            const rankingList = document.getElementById('ranking-list');
            // Render synchronously on first paint or direct user actions (_pendingListFlipReason) for instant 0ms INP
            if (!_lastRenderedSignature || _pendingListFlipReason || (rankingList && rankingList.children.length === 0)) {
                if (_updateUiRafId !== null) {
                    cancelAnimationFrame(_updateUiRafId);
                    _updateUiRafId = null;
                }
                _pendingUiData = null;
                _performUpdateUI(data);
                return;
            }
            // Coalesce rapid back-to-back updateUI calls (e.g. store_master + status + events arriving in the same tick)
            _pendingUiData = data;
            if (_updateUiRafId !== null) return;
            _updateUiRafId = requestAnimationFrame(() => {
                _updateUiRafId = null;
                if (_pendingUiData) {
                    _performUpdateUI(_pendingUiData);
                }
            });
        }

        function _performUpdateUI(data) {
            const rankingList = document.getElementById('ranking-list');
            const pinnedList = document.getElementById('pinned-list');
            const pinnedContainer = document.getElementById('pinned-list-container');
            const preopenDetails = document.getElementById('preopen-stores-details');
            const preopenList = document.getElementById('preopen-ranking-list');
            const preopenCountEl = document.getElementById('preopen-count-num');
            const daytimeBanner = document.getElementById('daytime-forecast-banner');
            const todayArenaBar = document.getElementById('today-arena-context-bar');

            const stores = data.ranking;
            if (!stores || stores.length === 0) return;
            _reconcileLegacyPinnedStores(stores);

            const staleState = syncStaleHeaderAndBanner(data);
            if (!IS_STAFF && currentModalStoreName) {
                const openModalEl = document.getElementById('analysis-modal');
                if (openModalEl && !openModalEl.classList.contains('hidden')) {
                    renderModalQuickSpecBar(currentModalStoreName);
                }
            }
            const nextSig = _computeUiSignature(data) + `#stale:${staleState}`;
            if (!_pendingListFlipReason && nextSig === _lastRenderedSignature && (rankingList.children.length > 0 || (pinnedList && pinnedList.children.length > 0))) {
                return;
            }
            _lastRenderedSignature = nextSig;
            _allowDeltaTickerThisPass = Boolean(
                _prevStoreCounts.size > 0 &&
                (!data.timestamp || data.timestamp !== _lastAnimatedTimestamp)
            );

            // Count occurrences of each cleanName across all stores so duplicate names get their brand prefixed
            const cleanNameCounts = {};
            stores.forEach(s => {
                const bInfo = detectBrandInfo(s);
                const key = bInfo.cleanName || s.name;
                cleanNameCounts[key] = (cleanNameCounts[key] || 0) + 1;
            });

            const searchSpec = currentSearch ? expandSearchQueryWithAliases(currentSearch) : null;
            let filteredStores = stores.filter(store => {
                const matchRegion = matchesRegionOrCityFilter(store, currentFilter);
                if (!matchRegion) return false;
                if (currentSearch === '') return true;
                const bInfo = detectBrandInfo(store);
                const searchable = `${store.name} ${bInfo.code} ${bInfo.cleanName} ${bInfo.areaLabel}`.toLowerCase();
                if (searchable.includes(currentSearch)) return true;
                if (searchSpec && Array.isArray(searchSpec.altTokens)) {
                    return searchSpec.altTokens.some(tok => tok && searchable.includes(tok));
                }
                return false;
            });

            (function renderActiveFilterSummary() {
                const summaryBar = document.getElementById('active-filter-summary');
                const metricsEl = document.getElementById('active-filter-metrics');
                if (!summaryBar || !metricsEl) return;
                const isFiltered = (currentFilter !== 'All') || (currentSearch !== '');
                if (!isFiltered) {
                    summaryBar.classList.add('hidden');
                    return;
                }
                const activeRegionBtn = document.querySelector('.filter-btn.active');
                const regionText = (currentFilter !== 'All' && activeRegionBtn) ? activeRegionBtn.textContent.trim() : '';
                const inputEl = document.getElementById('search-input');
                const rawQuery = (inputEl && inputEl.value ? inputEl.value.trim() : currentSearch).slice(0, 24);
                let condLabel = '';
                if (regionText && rawQuery) {
                    condLabel = `${regionText}・「${rawQuery}」`;
                } else if (regionText) {
                    condLabel = regionText;
                } else {
                    condLabel = `検索「${rawQuery}」`;
                }

                let sumW = 0;
                let sumM = 0;
                let vipZeroWait = 0;
                for (let i = 0; i < filteredStores.length; i++) {
                    const st = filteredStores[i];
                    const w = Math.max(0, Number(st.women) || 0);
                    const m = Math.max(0, Number(st.men) || 0);
                    sumW += w;
                    sumM += m;
                    if (w >= 3 && (w + m) >= 8 && m >= 4 && m >= w) vipZeroWait++;
                }
                const tot = sumW + sumM;
                const wPct = tot > 0 ? Math.round((sumW / tot) * 100) : 0;
                const isWomenMode = !IS_STAFF && currentAudience === 'women';

                metricsEl.replaceChildren();
                const strongEl = document.createElement('strong');
                strongEl.className = 'afs-title';
                strongEl.textContent = `${condLabel} ${filteredStores.length}店舗`;
                metricsEl.appendChild(strongEl);

                if (filteredStores.length > 0) {
                    const sepEl = document.createElement('span');
                    sepEl.className = 'afs-sep';
                    sepEl.textContent = '｜';
                    metricsEl.appendChild(sepEl);

                    const wSpan = document.createElement('span');
                    wSpan.className = 'afs-w';
                    wSpan.textContent = `女性 ${sumW}名`;

                    const colonSpan = document.createElement('span');
                    colonSpan.className = 'afs-colon';
                    colonSpan.textContent = ' : ';

                    const mSpan = document.createElement('span');
                    mSpan.className = 'afs-m';
                    mSpan.textContent = `男性 ${sumM}名`;

                    if (isWomenMode) {
                        metricsEl.appendChild(mSpan);
                        metricsEl.appendChild(colonSpan);
                        metricsEl.appendChild(wSpan);
                        if (vipZeroWait > 0) {
                            const subEl = document.createElement('span');
                            subEl.className = 'afs-sub';
                            subEl.textContent = `（待ち0圏 ${vipZeroWait}店）`;
                            metricsEl.appendChild(subEl);
                        }
                    } else {
                        metricsEl.appendChild(wSpan);
                        metricsEl.appendChild(colonSpan);
                        metricsEl.appendChild(mSpan);
                        if (tot > 0) {
                            const subEl = document.createElement('span');
                            subEl.className = 'afs-sub';
                            subEl.textContent = `（女性比 ${wPct}%）`;
                            metricsEl.appendChild(subEl);
                        }
                    }
                }
                summaryBar.classList.remove('hidden');
            })();
            evaluatePinnedWatchLiveStatus(data);

            // Pre-calculate distance if user location is available
            if (userLocation) {
                stores.forEach(s => {
                    const coords = getStoreCoordinates(s);
                    s._distKm = calculateDistanceKm(userLocation.lat, userLocation.lng, coords.lat, coords.lng);
                });
            }

            const _isKorea = (s) => _isKoreaStore(s) ? 1 : 0;
            const _isSusp = (s) => (s && s.is_suspended && ((Number(s.women) || 0) + (Number(s.men) || 0)) === 0) ? 1 : 0;

            if (currentSort === 'nearby' && userLocation) {
                filteredStores.sort((a, b) => {
                    const korDiff = _isKorea(a) - _isKorea(b);
                    if (korDiff !== 0) return korDiff;
                    const suspDiff = _isSusp(a) - _isSusp(b);
                    if (suspDiff !== 0) return suspDiff;
                    const distA = (typeof a._distKm === 'number') ? a._distKm : 99999;
                    const distB = (typeof b._distKm === 'number') ? b._distKm : 99999;
                    if (Math.abs(distA - distB) > 0.05) return distA - distB;
                    return (b.women - a.women) || (b.men - a.men);
                });
            } else if (currentSort === 'ladies_comfort') {
                filteredStores.sort((a, b) => {
                    const korDiff = _isKorea(a) - _isKorea(b);
                    if (korDiff !== 0) return korDiff;
                    const suspDiff = _isSusp(a) - _isSusp(b);
                    if (suspDiff !== 0) return suspDiff;
                    const sA = evaluateLadiesStoreJs(a).score;
                    const sB = evaluateLadiesStoreJs(b).score;
                    if (Math.abs(sB - sA) > 0.05) return sB - sA;
                    return (b.men - a.men) || (a.women - b.women);
                });
            } else if (currentSort === 'men') {
                filteredStores.sort((a, b) => (_isKorea(a) - _isKorea(b)) || (_isSusp(a) - _isSusp(b)) || (b.men - a.men) || (b.women - a.women));
            } else if (currentSort === 'ratio') {
                // Minimum headcount tier (women >= 10 = ~5 pairs) prevents tiny 1-4 pair stores
                // (e.g. 4 women / 0 men = 100%) from ranking above active stores with rotation depth.
                const _ratioTier = (s) => ((s.women || 0) >= 10 ? 2 : ((s.women || 0) + (s.men || 0) > 0 ? 1 : 0));
                filteredStores.sort((a, b) => {
                    const korDiff = _isKorea(a) - _isKorea(b);
                    if (korDiff !== 0) return korDiff;
                    const suspDiff = _isSusp(a) - _isSusp(b);
                    if (suspDiff !== 0) return suspDiff;
                    const tierDiff = _ratioTier(b) - _ratioTier(a);
                    if (tierDiff !== 0) return tierDiff;
                    const totalA = a.women + a.men;
                    const totalB = b.women + b.men;
                    const pctA = totalA === 0 ? -1 : (a.women / totalA);
                    const pctB = totalB === 0 ? -1 : (b.women / totalB);
                    if (Math.abs(pctB - pctA) > 0.001) return pctB - pctA;
                    return b.women - a.women;
                });
            } else {
                filteredStores.sort((a, b) => (_isKorea(a) - _isKorea(b)) || (_isSusp(a) - _isSusp(b)) || (b.women - a.women) || (b.men - a.men));
            }

            if (filteredStores.length === 0) {
                const emptyBox = document.createElement('div');
                emptyBox.className = 'empty-filter-state';
                const emptyTitle = document.createElement('p');
                emptyTitle.className = 'empty-filter-title';
                emptyTitle.textContent = '該当する店舗がありません';
                emptyBox.appendChild(emptyTitle);

                if (currentFilter !== 'All' || currentSearch !== '') {
                    const emptySub = document.createElement('p');
                    emptySub.className = 'empty-filter-sub';
                    emptySub.textContent = '検索キーワードまたはエリア条件を解除すると、全店舗の現在人数を確認できます。';
                    const resetBtn = document.createElement('button');
                    resetBtn.type = 'button';
                    resetBtn.className = 'empty-filter-reset-btn';
                    resetBtn.textContent = '条件をリセットして全店舗を表示';
                    resetBtn.onclick = resetAllFilters;
                    emptyBox.appendChild(emptySub);
                    emptyBox.appendChild(resetBtn);
                }

                rankingList.replaceChildren(emptyBox);
                pinnedList.replaceChildren();
                pinnedContainer.classList.add('hidden');
                if (preopenList) preopenList.replaceChildren();
                if (preopenDetails) preopenDetails.classList.add('hidden');
                if (daytimeBanner) daytimeBanner.classList.add('hidden');
                syncPrAlternativesSection([]);
                syncPcInspector([]);
                _syncPrevStoreCounts(stores);
                if (data.timestamp) _lastAnimatedTimestamp = data.timestamp;
                _allowDeltaTickerThisPass = false;
                return;
            }

            const pinnedItems = [];
            const otherItems = [];

            filteredStores.forEach((store, realIndex) => {
                const bInfo = detectBrandInfo(store);
                const key = bInfo.cleanName || store.name;
                const isDup = (cleanNameCounts[key] || 0) > 1;
                if (pinnedStores.includes(store.name)) {
                    pinnedItems.push({ store, rank: realIndex, isDup });
                } else {
                    otherItems.push({ store, rank: realIndex, isDup });
                }
            });

            const wantListFlip = Boolean(!isInitialLoad && !_prefersReducedMotion() && (_pendingListFlipReason || _allowDeltaTickerThisPass));
            const flipPrevTops = wantListFlip ? _captureListFlipPositions() : null;

            if (pinnedItems.length > 0) {
                pinnedContainer.classList.remove('hidden');
                const pinnedCountNoteEl = document.getElementById('pinned-count-note');
                if (pinnedCountNoteEl) pinnedCountNoteEl.textContent = `${pinnedItems.length}件ピン留め中`;
                const pinnedDom = pinnedList.children;
                const canPatchPinnedInPlace = (
                    pinnedDom.length === pinnedItems.length &&
                    pinnedItems.every((it, idx) => {
                        const key = String(it.store.name || '').trim();
                        return key && pinnedDom[idx] && pinnedDom[idx].getAttribute('data-store') === key && _cardDomPool.get(key) === pinnedDom[idx];
                    })
                );
                if (canPatchPinnedInPlace) {
                    pinnedItems.forEach(item => {
                        renderStore(item.store, -1, null, true, item.rank, item.isDup);
                    });
                } else {
                    const pinnedFrag = document.createDocumentFragment();
                    pinnedItems.forEach(item => {
                        renderStore(item.store, -1, pinnedFrag, true, item.rank, item.isDup);
                    });
                    pinnedList.replaceChildren(pinnedFrag);
                }
            } else {
                if (pinnedList.children.length > 0) {
                    pinnedList.replaceChildren();
                }
                const pinnedCountNoteEl = document.getElementById('pinned-count-note');
                if (pinnedCountNoteEl) pinnedCountNoteEl.textContent = '';
                pinnedContainer.classList.add('hidden');
            }

            // Separate Open/Active stores from Pre-Open 0:0 stores (except in Staff Mode or Korea-only filter)
            let mainRankingItems = otherItems;
            let preopenItems = [];
            let allClosedMode = false;
            if (!IS_STAFF && currentFilter !== 'Korea') {
                const openCands = [];
                const preCands = [];
                otherItems.forEach(it => {
                    if (_isPreopenZeroStore(it.store) && !_isKorea(it.store)) {
                        preCands.push(it);
                    } else {
                        openCands.push(it);
                    }
                });
                const allDomStores = stores.filter(s => s && !_isKorea(s));
                const isGlobalAllClosed = !data.is_seed && allDomStores.length > 0 && allDomStores.every(s => _isPreopenZeroStore(s));
                if (isGlobalAllClosed) {
                    allClosedMode = true;
                    mainRankingItems = otherItems.slice().sort((a, b) => {
                        const korDiff = _isKorea(a.store) - _isKorea(b.store);
                        if (korDiff !== 0) return korDiff;
                        const pkA = Number(a.store.wd_peak_women || a.store.peak_band_avg_w || 0);
                        const pkB = Number(b.store.wd_peak_women || b.store.peak_band_avg_w || 0);
                        if (Math.abs(pkB - pkA) > 0.05) return pkB - pkA;
                        return (b.store.women - a.store.women) || (b.store.men - a.store.men);
                    });
                    preopenItems = [];
                } else {
                    mainRankingItems = openCands;
                    preopenItems = preCands;
                }
            }

            if (daytimeBanner) {
                daytimeBanner.classList.toggle('hidden', !allClosedMode);
            }
            if (todayArenaBar) {
                todayArenaBar.classList.toggle('hidden', allClosedMode);
            }

            // 3-Company Consensus: Hold row order during background 60s polls so targets never move under the user's thumb,
            // while updating .rank-badge to the true live rank (fixes P1-1 visual rank/headcount inversion).
            const pendingReorderBar = document.getElementById('pending-reorder-bar');
            const holdContextSig = `${currentAudience}#${currentFilter}#${currentSort}#${currentSearch}#${pinnedStores.join(',')}#${allClosedMode ? '1' : '0'}`;
            const _holdKeyOf = (it, fallbackIdx) => {
                const st = (it && it.store) || {};
                const k = String(st.slug || st.id || st.name || '').trim();
                return k || `__idx_${fallbackIdx}`;
            };
            const freshOrderKeys = mainRankingItems.map((it, idx) => _holdKeyOf(it, idx));
            const actualRankMap = new Map();
            const actualDisplayRankMap = new Map();
            mainRankingItems.forEach((it, idx) => {
                const k = _holdKeyOf(it, idx);
                if (!actualRankMap.has(k)) {
                    actualRankMap.set(k, idx);
                    actualDisplayRankMap.set(k, typeof it.rank === 'number' ? it.rank : idx);
                }
            });
            const isAtTopIdle = (
                !isInitialLoad &&
                (window.scrollY || 0) <= 64 &&
                (typeof _anyModalOpen !== 'function' || !_anyModalOpen()) &&
                (Date.now() - (window._lastRankingUserActivityAt || 0) >= 15000)
            );
            const shouldResetHeldOrder = (
                IS_STAFF ||
                isInitialLoad ||
                isAtTopIdle ||
                Boolean(_pendingListFlipReason) ||
                window._heldOrderContextSig !== holdContextSig ||
                !Array.isArray(window._heldRankingOrderKeys) ||
                window._heldRankingOrderKeys.length === 0
            );
            if (shouldResetHeldOrder) {
                window._heldRankingOrderKeys = freshOrderKeys;
                window._heldOrderContextSig = holdContextSig;
                if (pendingReorderBar) pendingReorderBar.classList.add('hidden');
            } else {
                const byKey = new Map();
                mainRankingItems.forEach((it, idx) => byKey.set(_holdKeyOf(it, idx), it));
                const kept = [];
                const seenKeys = new Set();
                window._heldRankingOrderKeys.forEach(k => {
                    if (byKey.has(k) && !seenKeys.has(k)) {
                        kept.push(byKey.get(k));
                        seenKeys.add(k);
                    }
                });
                mainRankingItems.forEach((it, idx) => {
                    const k = _holdKeyOf(it, idx);
                    if (!seenKeys.has(k)) {
                        kept.push(it);
                        seenKeys.add(k);
                    }
                });
                const keptKeys = kept.map((it, idx) => _holdKeyOf(it, idx));
                const hasRankDrift = keptKeys.length === freshOrderKeys.length && keptKeys.some((k, idx) => k !== freshOrderKeys[idx]);
                mainRankingItems = kept;
                window._heldRankingOrderKeys = keptKeys;
                if (pendingReorderBar) {
                    pendingReorderBar.classList.toggle('hidden', !hasRankDrift);
                }
            }

            const domChildren = rankingList.children;
            let canPatchRankingInPlace = mainRankingItems.length > 0 && domChildren.length === mainRankingItems.length;
            if (canPatchRankingInPlace) {
                for (let ci = 0; ci < domChildren.length; ci++) {
                    const child = domChildren[ci];
                    const expectedKey = String(mainRankingItems[ci].store.name || '').trim();
                    if (!expectedKey || child.getAttribute('data-store') !== expectedKey || _cardDomPool.get(expectedKey) !== child) {
                        canPatchRankingInPlace = false;
                        break;
                    }
                }
            }

            const allowHero = !IS_STAFF && !allClosedMode && staleState !== 'halted';
            if (canPatchRankingInPlace) {
                mainRankingItems.forEach((item, idx) => {
                    const hk = _holdKeyOf(item, idx);
                    const actualIdx = actualRankMap.has(hk) ? actualRankMap.get(hk) : idx;
                    const displayRank = actualDisplayRankMap.has(hk)
                        ? actualDisplayRankMap.get(hk)
                        : (typeof item.rank === 'number' ? item.rank : actualIdx);
                    item.store._isRankDrifted = (actualIdx !== idx);
                    const hasGuests = ((item.store.women || 0) + (item.store.men || 0)) > 0;
                    renderStore(item.store, idx, null, false, displayRank, item.isDup, allowHero && idx === 0 && hasGuests);
                });
            } else {
                const rankingFrag = document.createDocumentFragment();
                mainRankingItems.forEach((item, idx) => {
                    const hk = _holdKeyOf(item, idx);
                    const actualIdx = actualRankMap.has(hk) ? actualRankMap.get(hk) : idx;
                    const displayRank = actualDisplayRankMap.has(hk)
                        ? actualDisplayRankMap.get(hk)
                        : (typeof item.rank === 'number' ? item.rank : actualIdx);
                    item.store._isRankDrifted = (actualIdx !== idx);
                    const hasGuests = ((item.store.women || 0) + (item.store.men || 0)) > 0;
                    renderStore(item.store, idx, rankingFrag, false, displayRank, item.isDup, allowHero && idx === 0 && hasGuests);
                });
                rankingList.replaceChildren(rankingFrag);
            }
            if (IS_STAFF) {
                syncStaffPinFocusState();
            }

            if (flipPrevTops && (_pendingListFlipReason || !canPatchRankingInPlace)) {
                _playListFlipAnimation(flipPrevTops, _pendingListFlipReason);
            }
            _pendingListFlipReason = '';

            if (preopenDetails && preopenList) {
                if (preopenItems.length > 0) {
                    const preDom = preopenList.children;
                    const canPatchPreopenInPlace = (
                        preDom.length === preopenItems.length &&
                        preopenItems.every((it, idx) => {
                            const key = String(it.store.name || '').trim();
                            return key && preDom[idx] && preDom[idx].getAttribute('data-store') === key && _cardDomPool.get(key) === preDom[idx];
                        })
                    );
                    if (canPatchPreopenInPlace) {
                        preopenItems.forEach(item => {
                            renderStore(item.store, -1, null, false, null, item.isDup, false);
                        });
                    } else {
                        const preFrag = document.createDocumentFragment();
                        preopenItems.forEach(item => {
                            renderStore(item.store, -1, preFrag, false, null, item.isDup, false);
                        });
                        preopenList.replaceChildren(preFrag);
                    }
                    if (preopenCountEl) preopenCountEl.textContent = String(preopenItems.length);
                    preopenDetails.classList.remove('hidden');
                } else {
                    if (preopenList.children.length > 0) {
                        preopenList.replaceChildren();
                    }
                    preopenDetails.classList.add('hidden');
                }
            }

            syncPrAlternativesSection(mainRankingItems.length > 0 ? mainRankingItems : otherItems);

            _syncPrevStoreCounts(stores);
            if (data.timestamp) _lastAnimatedTimestamp = data.timestamp;
            _allowDeltaTickerThisPass = false;
            const inspectorOrderedStores = [
                ...pinnedItems.map(x => x.store),
                ...mainRankingItems.map(x => x.store),
                ...preopenItems.map(x => x.store)
            ];
            syncPcInspector(inspectorOrderedStores.length > 0 ? inspectorOrderedStores : filteredStores);
            if (typeof currentModalStoreName !== 'undefined' && currentModalStoreName) {
                const openMdl = document.getElementById('analysis-modal');
                if (openMdl && !openMdl.classList.contains('hidden')) {
                    renderModalMoatForecast(currentModalStoreName);
                }
            }
        }

        // --- High-Speed Affiliate & Promotion Master Integration ---
        let currentGuideCategory = 'all';

        function getAffiliateMaster() {
            if (typeof AFFILIATE_MASTER !== 'undefined') {
                return AFFILIATE_MASTER;
            }
            return {
                enabled: !IS_STAFF_SESSION,
                categories: [
                    { id: 'all', name: 'すべて', icon: '' },
                    { id: 'beauty', name: 'メンズ脱毛・美肌', icon: '', highlight: true },
                    { id: 'night', name: '乾杯・翌朝ケア', icon: '', highlight: true },
                    { id: 'dating', name: '恋活・即日出会い', icon: '', highlight: true },
                    { id: 'grooming', name: 'ファッション・身だしなみ', icon: '' }
                ],
                items: [],
                infeedSlots: []
            };
        }

        function _getContextJstHour() {
            try {
                const ts = window.lastData && window.lastData.timestamp ? String(window.lastData.timestamp) : '';
                const m = ts.match(/\b(\d{2}):\d{2}/);
                if (m) return parseInt(m[1], 10);
            } catch (e) {}
            const now = new Date();
            const jst = new Date(now.getTime() + (now.getTimezoneOffset() + 540) * 60000);
            return jst.getHours();
        }

        function _hasSnsInflowContext() {
            try {
                if (window.APP_CONFIG && window.APP_CONFIG.hasSnsInflow) return true;
                const qs = window.location && window.location.search ? new URLSearchParams(window.location.search) : null;
                if (qs && (qs.get('s') || '').trim()) return true;
            } catch (e) {}
            return false;
        }

        function resolveInfeedContext(slotConfig, topStoreItems) {
            const master = getAffiliateMaster();
            const isWomenMode = (currentAudience === 'women') || document.body.classList.contains('audience-women');
            const menItems = Array.isArray(master.items) ? master.items : [];
            const womenItems = Array.isArray(master.womenItems) ? master.womenItems : [];
            const findMen = (id) => menItems.find(i => i.id === id) || menItems[0] || null;
            const findWomen = (id) => womenItems.find(i => i.id === id) || womenItems[0] || null;
            const appCfg = (typeof window !== 'undefined' && window.APP_CONFIG) ? window.APP_CONFIG : {};
            const bachelorSharesInstant = (appCfg.bachelorSharesInstant !== false);
            const allowWomenDating = Boolean(appCfg.monetizedWomenDating);

            const top4 = (Array.isArray(topStoreItems) ? topStoreItems : [])
                .slice(0, 4)
                .map(entry => (entry && entry.store ? entry.store : entry))
                .filter(Boolean);
            const activeStores = top4.filter(s => ((Number(s.women) || 0) + (Number(s.men) || 0)) >= 6);
            const maleHeavyCount = activeStores.filter(s => (Number(s.men) || 0) > (Number(s.women) || 0)).length;
            const maxMenWait = top4.reduce((mx, s) => {
                const wMin = Number(s && s.wait_estimate && s.wait_estimate.est_men_wait_min) || 0;
                return wMin > mx ? wMin : mx;
            }, 0);
            const sumW = activeStores.reduce((acc, s) => acc + (Number(s.women) || 0), 0);
            const sumM = activeStores.reduce((acc, s) => acc + (Number(s.men) || 0), 0);
            const avgWPct = (sumW + sumM) > 0 ? Math.round((sumW / (sumW + sumM)) * 100) : 55;
            const jstHour = _getContextJstHour();
            const isNightHours = (jstHour >= 18 || jstHour <= 4);
            const isHybridSecondSlot = Boolean(
                slotConfig && (slotConfig.slotTheme === 'venue_care_hybrid' || slotConfig.slotKey === 'rank10_context')
            );

            if (isHybridSecondSlot) {
                if (isWomenMode) {
                    if (jstHour >= 23 || jstHour <= 4) {
                        const item = findWomen((slotConfig && slotConfig.womenLateItemId) || 'women_cosme_salon');
                        if (!item) return null;
                        return {
                            mode: 'women_late_care',
                            item,
                            kicker: '夜遊び帰りの髪・肌リセット',
                            title: '空調の効いた店内帰りも翌朝まとまる「サロン品質ナイトヘア＆肌ケア」',
                            sub: '帰宅後シンプルなステップでツヤ髪・うるおい肌をキープ。公式オンライン限定枠',
                            cta: '公式ショップを見る ›',
                            editorialHref: '/guide/dress-code-cleanliness',
                            editorialLabel: 'ラウンジの間接照明で映える清潔感・ケア基準を見る ›'
                        };
                    }
                    const item = findWomen((slotConfig && slotConfig.womenItemId) || 'women_second_venue');
                    if (!item) return null;
                    return {
                        mode: 'women_venue_reserve',
                        item,
                        kicker: '女子会ディナー・ホテルラウンジ予約',
                        title: '相席前の0次会カフェ・ご褒美女子会に「一休.comレストラン」',
                        sub: '乾杯スパークリング付きやアフタヌーンティーなどWEB限定プランを空席検索',
                        cta: '人気プランを見る ›',
                        editorialHref: '/for-women',
                        editorialLabel: '女性向け完全無料ガイド・待ちゼロ活用術を見る ›'
                    };
                }

                if (jstHour >= 20 || jstHour <= 4) {
                    const item = findMen((slotConfig && slotConfig.itemId) || 'second_venue_reservation');
                    if (!item) return null;
                    return {
                        mode: 'night_second_venue',
                        item,
                        kicker: '2軒目バー・後日デートの席確保に',
                        title: '着席45分後の2軒目・次回ディナーで迷わない「一休.comレストラン」',
                        sub: '週末の満席歩き回りを回避。駅近の隠れ家バー・厳選ダイニングをスマホで空席予約',
                        cta: '空席・プランを見る ›',
                        editorialHref: '/guide/second-venue',
                        editorialLabel: '着席45分で自然に2軒目へ誘うフレーズ・立ち回り ›'
                    };
                }

                if (jstHour >= 19) {
                    const item = findMen((slotConfig && slotConfig.eveningPrepItemId) || 'night_care_supplement');
                    if (!item) return null;
                    return {
                        mode: 'evening_toast_care',
                        item,
                        kicker: '飲み放題・2軒目を楽しむ夜の準備',
                        title: '翌朝も軽やかに動きたい夜の「乾杯サポート・ナイトケアサプリ」',
                        sub: '乾杯前後にサッと取り入れやすい携帯設計。仕事帰りの相席や急な2軒目のお供に',
                        cta: '公式サイトを見る ›',
                        editorialHref: '/guide/second-venue',
                        editorialLabel: '飲み放題ペース配分・2軒目移動のスマートな立ち回り ›'
                    };
                }

                if (jstHour >= 17) {
                    const item = findMen((slotConfig && slotConfig.eveningSkincareItemId) || 'mens_skincare_clinic');
                    if (!item) return null;
                    return {
                        mode: 'evening_skincare',
                        item,
                        kicker: '仕事帰りの皮脂テカリ・乾燥ケア',
                        title: '70cmソファ席に入る前に整える「ORBIS Mr.（オルビス ミスター）」',
                        sub: '夕方のおでこ・鼻まわりのテカリを抑えて清潔感をキープ。初回限定トライアルあり',
                        cta: '初回セット詳細 ›',
                        editorialHref: '/guide/first-10-minutes',
                        editorialLabel: '最初の10分で席替えされない距離70cmの印象法則 ›'
                    };
                }

                const item = findMen((slotConfig && slotConfig.daytimeItemId) || 'spu_styleup');
                if (!item) return null;
                return {
                    mode: 'daytime_styleup',
                    item,
                    kicker: '相席で浮かない大人私服・身だしなみ',
                    title: '週末のラウンジ選びと一緒に整える「SPU スタイルアップ便」',
                    sub: 'スタイリスト監修の清潔感ある大人カジュアル一式が毎月届くコーデ定期便',
                    cta: '今月のコーデを見る ›',
                    editorialHref: '/guide/dress-code-cleanliness',
                    editorialLabel: 'ブランド別NG服装早見表・70cm清潔感チェック ›'
                };
            }

            if (isWomenMode) {
                if (allowWomenDating) {
                    const item = findWomen((slotConfig && slotConfig.womenItemId) || 'women_dating_bachelor');
                    if (item && item.id === 'women_dating_bachelor') {
                        return {
                            mode: 'women_1on1',
                            item,
                            kicker: '1対1・女性完全無料',
                            title: '複数人の相席より落ち着いて話したい日は「審査制1対1カフェデート」',
                            sub: '顔写真公開・メッセージ往復なし。希望日時を入れるだけで週末カフェデートを調整',
                            cta: item.infeedCta || '女性無料の詳細 ›',
                            editorialHref: '/guide/lounge-vs-screened-date',
                            editorialLabel: '相席ラウンジと審査制デートの違いを比較 ›'
                        };
                    }
                }
                if (jstHour >= 23 || jstHour <= 4) {
                    const lateItem = findWomen('women_cosme_salon');
                    if (!lateItem) return null;
                    return {
                        mode: 'women_late_care',
                        item: lateItem,
                        kicker: '夜遊び帰りの髪・肌リセット',
                        title: '空調の効いた店内帰りも翌朝まとまる「サロン品質ナイトヘア＆肌ケア」',
                        sub: '帰宅後シンプルなステップでツヤ髪・うるおい肌をキープ。公式オンライン限定枠',
                        cta: '公式ショップを見る ›',
                        editorialHref: '/for-women#live-board',
                        editorialLabel: 'いま女子待ちゼロで入れる全国LIVEボードを見る ›'
                    };
                }
                const venueItem = findWomen('women_second_venue');
                if (!venueItem) return null;
                return {
                    mode: 'women_0th_cafe',
                    item: venueItem,
                    kicker: '合流前の0次会カフェ・女子会予約',
                    title: '受付で待つより駅チカカフェで乾杯してから「一休.comレストラン」',
                    sub: '相席前の0次会カフェやご褒美女子会ディナーをWEB限定プランでスマートに空席確保',
                    cta: venueItem.infeedCta || '人気プランを見る ›',
                    editorialHref: '/for-women#live-board',
                    editorialLabel: '女性向け完全無料ガイド・待ちゼロ店舗一覧を見る ›'
                };
            }

            if (activeStores.length >= 2 && (maleHeavyCount >= 2 || maxMenWait >= 20 || avgWPct < 46)) {
                const item = findMen((slotConfig && slotConfig.crowdedItemId) || 'dating_instant');
                if (!item) return null;
                return {
                    mode: 'crowded_wait',
                    item,
                    kicker: '上位店が男性先行・混雑気味の夜に',
                    title: '入店待ちを避けたい夜は「近くで今日飲める恋活アプリ」も併用',
                    sub: '待機時間を無駄にせず、同エリアで今から合流できる相手をスマホで検索',
                    cta: '無料で探す ›',
                    editorialHref: '/concierge',
                    editorialLabel: '徒歩圏でいま待ちなしの穴場＆ハシゴ診断を見る ›'
                };
            }

            if (isNightHours && _hasSnsInflowContext()) {
                const venueItem = findMen('second_venue_reservation');
                if (venueItem) {
                    return {
                        mode: 'sns_night_venue',
                        item: venueItem,
                        kicker: '今夜の着席45分後・2軒目の席確保に',
                        title: '飛び込み満席で迷わないよう席だけ先に確認「一休.comレストラン」',
                        sub: '相席で会話が弾んだあとにスマートに誘える駅近の隠れ家バー・夜カフェをスマホで空席検索',
                        cta: '周辺の空席を見る ›',
                        editorialHref: '/concierge',
                        editorialLabel: '現在地エリアの穴場・徒歩ハシゴ診断を見る ›'
                    };
                }
            }

            if (!isNightHours && activeStores.length < 2) {
                const item = findMen((slotConfig && slotConfig.daytimeItemId) || 'mens_hair_removal');
                if (!item) return null;
                return {
                    mode: 'daytime_prep',
                    item,
                    kicker: '来店前の身だしなみ・清潔感ケア',
                    title: '70cmソファ席の間接照明で差がつく「夕方の口元・清潔感ケア」',
                    sub: '仕事帰りそのまま立ち寄ってもヒゲ剃り跡や肌荒れが気にならない初回プラン',
                    cta: '初回プラン詳細 ›',
                    editorialHref: '/guide/dress-code-cleanliness',
                    editorialLabel: 'ブランド別NG服装・70cm清潔感チェックを見る ›'
                };
            }

            const item = findMen((slotConfig && slotConfig.itemId) || 'dating_bachelor');
            if (!item) return null;
            if (bachelorSharesInstant) {
                return {
                    mode: 'evening_1on1',
                    item,
                    kicker: '2対2より1対1で話したい日の選択肢',
                    title: '相席より1対1で落ち着いて会いたい日の「定番恋活・デートアプリ」',
                    sub: '複数人の相席が合わない日や1名利用の夜に、近隣で1対1のカフェ・食事相手を探せる定番サービス',
                    cta: '公式詳細 ›',
                    editorialHref: '/guide/lounge-vs-screened-date',
                    editorialLabel: '相席ラウンジ vs 1対1デート徹底比較 ›'
                };
            }
            return {
                mode: 'evening_1on1',
                item,
                kicker: '2対2より1対1で話したい日の選択肢',
                title: 'メッセージ不要で週1回デートが決まる「審査制1対1カフェデート」',
                sub: '希望日時を入れるだけでAIが相手を調整。落ち着いたカフェやバーで1対1対話',
                cta: '公式詳細 ›',
                editorialHref: '/guide/lounge-vs-screened-date',
                editorialLabel: '相席ラウンジ vs 審査制1対1デート徹底比較 ›'
            };
        }
        window.resolveInfeedContext = resolveInfeedContext;

        function buildTrackedAffiliateUrl(rawUrl) {
            if (!rawUrl || !rawUrl.startsWith('/link/')) return rawUrl || '';
            if (rawUrl.includes('from=')) return rawUrl;
            const curPath = (window.location && window.location.pathname) || '/';
            const sep = rawUrl.includes('?') ? '&' : '?';
            return `${rawUrl}${sep}from=${encodeURIComponent(curPath)}`;
        }

        function patchInfeedPrElement(wrapper, slotConfig, topStoreItems) {
            if (!wrapper) return null;
            const ctx = resolveInfeedContext(slotConfig || {}, topStoreItems);
            if (!ctx || !ctx.item) return null;
            const targetSlotKey = (slotConfig && slotConfig.slotKey) || 'rank4_context';
            const prevSlotKey = wrapper.getAttribute('data-context-slot') || '';
            const prevMode = wrapper.getAttribute('data-context-mode') || '';
            const prevHref = wrapper.getAttribute('data-context-href') || '';
            if (prevSlotKey === targetSlotKey && prevMode === ctx.mode && prevHref === ctx.item.url && wrapper.querySelector('.pr-context-main')) {
                return wrapper;
            }
            wrapper.setAttribute('data-context-slot', targetSlotKey);
            wrapper.setAttribute('data-context-mode', ctx.mode);
            wrapper.setAttribute('data-context-href', ctx.item.url);

            const isExtLink = Boolean(ctx.item.url && (ctx.item.url.startsWith('http') || ctx.item.url.startsWith('/link/')));
            const trackedHref = buildTrackedAffiliateUrl(ctx.item.url);
            const targetAttrs = isExtLink ? ' target="_blank" rel="nofollow sponsored noopener"' : '';
            const pixelHtml = ctx.item.trackingImg
                ? `<img class="pr-tracking-pixel" src="${escapeHtml(ctx.item.trackingImg)}" width="1" height="1" alt="" loading="lazy" aria-hidden="true">`
                : '';

            wrapper.innerHTML = `
                <a class="pr-context-main" href="${escapeHtml(trackedHref)}"${targetAttrs}>
                    <div class="pr-context-body">
                        <div class="pr-context-meta">
                            <span class="pr-disclosure-pill">PR</span>
                            <span class="pr-context-kicker">${escapeHtml(ctx.kicker)}</span>
                        </div>
                        <div class="pr-context-title">${escapeHtml(ctx.title)}</div>
                        <div class="pr-context-sub">${escapeHtml(ctx.sub)}</div>
                    </div>
                    <span class="pr-context-cta">${escapeHtml(ctx.cta)}</span>
                </a>
                <div class="pr-context-foot">
                    <a class="pr-editorial-sublink" href="${escapeHtml(ctx.editorialHref)}">${escapeHtml(ctx.editorialLabel)}</a>
                </div>
                ${pixelHtml}
            `;
            if (!isExtLink) {
                const mainLink = wrapper.querySelector('.pr-context-main');
                if (mainLink) {
                    mainLink.onclick = (e) => {
                        e.preventDefault();
                        openGuideModal(ctx.item.category);
                    };
                }
            }
            return wrapper;
        }

        function createInfeedPrElement(slotConfig, topStoreItems) {
            if (IS_STAFF_SESSION || document.body.classList.contains('staff-mode')) return null;
            const master = getAffiliateMaster();
            if (!master.enabled) return null;

            const wrapper = document.createElement('aside');
            wrapper.className = 'context-lead-row pr-card-item';
            wrapper.setAttribute('aria-label', 'プロモーションおよび比較ガイド');
            return patchInfeedPrElement(wrapper, slotConfig, topStoreItems);
        }

        function renderModalPrSlot(storeName) {
            const slot = document.getElementById('modal-pr-slot');
            if (slot) {
                slot.classList.add('hidden');
                slot.innerHTML = '';
            }
        }

        function renderModalMoatForecast(storeName) {
            const box = document.getElementById('modal-moat-forecast-box');
            if (!box) return;
            if (!storeName || String(storeName).indexOf('ソウル') !== -1) {
                box.classList.add('hidden');
                box.innerHTML = '';
                return;
            }
            const ranking = (window.lastData && Array.isArray(window.lastData.ranking)) ? window.lastData.ranking : [];
            const st = ranking.find(s => s && s.name === storeName);
            if (!st) {
                box.classList.add('hidden');
                box.innerHTML = '';
                return;
            }
            const we = st.wait_estimate || null;
            const fc = st.forecast_60m || null;
            const wb = st.weather_brief || null;
            const wNow = Number(st.women || 0);
            const mNow = Number(st.men || 0);
            const totNow = wNow + mNow;
            const hasActive = totNow > 0 || Boolean(we && Number(we.est_men_wait_groups || 0) > 0);
            if ((!we && !fc) || (!hasActive && !st.is_open_now)) {
                box.classList.add('hidden');
                box.innerHTML = '';
                return;
            }

            const isWomenView = !IS_STAFF && currentAudience === 'women';
            let weatherHtml = '';
            if (wb && wb.city) {
                const tempTxt = (wb.temp_c !== null && wb.temp_c !== undefined) ? ` ${Number(wb.temp_c).toFixed(1)}℃` : '';
                weatherHtml = `<span class="moat-weather-chip${wb.is_rainy ? ' is-rainy' : ''}"><span class="moat-dot" aria-hidden="true"></span>${escapeHtml(wb.city)} ${escapeHtml(wb.condition || '')}${escapeHtml(tempTxt)}</span>`;
            }

            let fcCardHtml = '';
            if (fc && fc.pred_60m_wpct !== null && fc.pred_60m_wpct !== undefined) {
                const fTone = escapeHtml(fc.badge_tone || 'neutral');
                const dPt = Number(fc.pred_delta_pt || 0);
                const dLabel = dPt > 0 ? `+${dPt}pt` : `${dPt}pt`;
                const cleanFcWomen = stripBadgeEmojiPrefix(fc.badge_women || '1時間後もスムーズ案内圏');
                const cleanFcMenRaw = stripBadgeEmojiPrefix(fc.badge_men || '');
                // Avoid repeating "60分後 XX%予測" when primaryRatioHtml right above already displays "女性比 XX%"
                const cleanFcMen = /60分後\s*\d+%\s*予測/.test(cleanFcMenRaw) ? '' : cleanFcMenRaw;
                const flipRiskTxt = (fc.flip_risk_pct != null && Number.isFinite(Number(fc.flip_risk_pct)))
                    ? `男女逆転リスク <strong>${Number(fc.flip_risk_pct)}%</strong>`
                    : '男女逆転リスク <strong>集計中</strong>';
                const subHeadline = isWomenView
                    ? escapeHtml(cleanFcWomen)
                    : `${flipRiskTxt}${cleanFcMen ? ' ・ ' + escapeHtml(cleanFcMen) : ''}`;
                const acc = fc.accuracy || null;
                let accHtml = '';
                if (acc && Number(acc.resolved_count || 0) >= 3 && acc.mae_wpct != null && acc.within_10pt_pct != null && Number.isFinite(Number(acc.mae_wpct)) && Number.isFinite(Number(acc.within_10pt_pct))) {
                    accHtml = `<div class="moat-acc-track">直近${Number(acc.resolved_count)}回検証：平均ズレ <strong>±${Number(acc.mae_wpct).toFixed(1)}pt</strong> ・ ±10pt的中 <strong>${Number(acc.within_10pt_pct).toFixed(0)}%</strong></div>`;
                }
                const wpNum = Number(fc.pred_60m_wpct);
                const primaryRatioHtml = isWomenView
                    ? `男性比 <strong>${100 - wpNum}%</strong><div class="moat-card-counts-sub">男${Number(fc.pred_60m_men || 0)}名 : 女${Number(fc.pred_60m_women || 0)}名</div>`
                    : `女性比 <strong>${wpNum}%</strong><div class="moat-card-counts-sub">女${Number(fc.pred_60m_women || 0)}名 : 男${Number(fc.pred_60m_men || 0)}名</div>`;
                fcCardHtml = `
                    <div class="moat-modal-card tone-${fTone}">
                        <div class="moat-card-eyebrow">
                            <span>60分後予測</span>
                            <span class="moat-delta-chip">${escapeHtml(dLabel)}</span>
                        </div>
                        <div class="moat-card-primary">
                            ${primaryRatioHtml}
                        </div>
                        <div class="moat-card-status">${subHeadline}</div>
                        ${accHtml}
                    </div>
                `;
            } else {
                fcCardHtml = `
                    <div class="moat-modal-card tone-neutral">
                        <div class="moat-card-eyebrow"><span>60分後予測</span></div>
                        <div class="moat-card-primary">少人数（合計${totNow}名・6名以上で算出）</div>
                        ${!IS_STAFF ? '<div class="moat-inline-links"><a href="/stats#forecast-accuracy" class="moat-modal-link">予測検証ログ ›</a></div>' : ''}
                    </div>
                `;
            }

            let waitCardHtml = '';
            if (we) {
                const rawModalWTone = isWomenView ? (we.wait_tone_women || we.wait_tone) : we.wait_tone;
                const wTone = escapeHtml(rawModalWTone || 'neutral');
                let srcLabel = '推定';
                let srcCls = 'is-inferred';
                if (we.is_standing_free) {
                    srcLabel = '自由回遊';
                    srcCls = 'is-standing';
                } else if (we.is_measured) {
                    srcLabel = 'POS実測';
                    srcCls = 'is-measured';
                }
                const mainBadgeRaw = stripBadgeEmojiPrefix(isWomenView ? (we.wait_badge_women || '待ち時間情報なし') : (we.wait_badge_men || '待ち時間情報なし'));
                const parenMatch = mainBadgeRaw.match(/^(.+?)[（(]([^）)]+)[）)]$/);
                const waitPrimaryHtml = parenMatch
                    ? `${escapeHtml(parenMatch[1].trim())}<div class="moat-card-counts-sub">${escapeHtml(parenMatch[2].trim())}</div>`
                    : escapeHtml(mainBadgeRaw);
                waitCardHtml = `
                    <div class="moat-modal-card tone-${wTone}">
                        <div class="moat-card-eyebrow">
                            <span>待ち時間目安</span>
                            <span class="moat-source-chip ${srcCls}">${srcLabel}</span>
                        </div>
                        <div class="moat-card-primary">${waitPrimaryHtml}</div>
                    </div>
                `;
            }

            box.innerHTML = `
                ${weatherHtml ? `<div class="moat-modal-head"><span class="moat-modal-title">60分後予測・待ち目安</span>${weatherHtml}</div>` : ''}
                <div class="moat-modal-grid">
                    ${fcCardHtml}
                    ${waitCardHtml}
                </div>
            `;
            box.classList.remove('hidden');
        }

        // ==========================================
        // Modal A11y Helper（全11モーダル共通）
        // - Invoker 記憶 → モーダル内へフォーカス移動 → 閉じたら元の要素へ復帰
        // - 開いている間は背面 .container を inert 化（Tab 抜け・誤操作防止）
        // - 背面ホイールスクロール遮断（html の overflow には一切触れない／全モーダル閉時は無介入）
        // ※ var 宣言：スクリプト評価途中で open/close が呼ばれても TDZ にならないようにする
        // ==========================================
        var _lastModalInvoker = null;
        var _modalWheelGuardBound = false;
        var MODAL_FOCUSABLE_SELECTOR = 'a[href], button:not([disabled]), summary, select:not([disabled]), input:not([disabled]):not([type="hidden"]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

        function _anyModalOpen() {
            return Boolean(document.querySelector('.modal:not(.hidden):not(.is-sheet-closing)'));
        }

        function _isFocusRestorable(el) {
            if (!el || el === document.body || el === document.documentElement || typeof el.focus !== 'function') return false;
            if (!el.isConnected) return false;
            if (el.closest && el.closest('.modal')) return false;
            try {
                if (el.getClientRects().length === 0) return false;
            } catch (e) {
                return false;
            }
            return true;
        }

        function _bindModalWheelGuard() {
            if (_modalWheelGuardBound) return;
            _modalWheelGuardBound = true;
            document.addEventListener('wheel', (e) => {
                if (!_anyModalOpen()) return;
                const t = e.target;
                if (t && t.closest && t.closest('.modal-content')) return;
                if (e.cancelable) e.preventDefault();
            }, { passive: false, capture: true });
        }

        function activateModalA11y(modalId) {
            try {
                const modal = document.getElementById(modalId);
                if (!modal || modal.classList.contains('hidden')) return;
                const hasOtherOpen = Array.prototype.some.call(
                    document.querySelectorAll('.modal:not(.hidden):not(.is-sheet-closing)'),
                    (m) => m !== modal
                );
                const active = document.activeElement;
                if (!hasOtherOpen && active && active !== document.body && !(active.closest && active.closest('.modal'))) {
                    _lastModalInvoker = active;
                }
                const container = document.querySelector('.container');
                if (container) container.inert = true;
                _bindModalWheelGuard();
                const focusTarget = modal.querySelector('.close-btn-pill') || modal.querySelector(MODAL_FOCUSABLE_SELECTOR);
                if (focusTarget && typeof focusTarget.focus === 'function') {
                    focusTarget.focus({ preventScroll: true });
                }
            } catch (e) {}
        }

        function deactivateModalA11y(modalId) {
            try {
                if (_anyModalOpen()) return;
                const container = document.querySelector('.container');
                if (container) container.inert = false;
                if (document.body && document.body.style.overflow === 'hidden') document.body.style.overflow = '';
                const invoker = _lastModalInvoker;
                _lastModalInvoker = null;
                if (_isFocusRestorable(invoker)) invoker.focus({ preventScroll: true });
            } catch (e) {}
        }

        function openGuideModal(initialCategory = 'all') {
            if (IS_STAFF_SESSION) return;
            currentGuideCategory = initialCategory;
            renderGuideModal();
            document.getElementById('guide-modal')?.classList.remove('hidden');
            activateModalA11y('guide-modal');
        }

        function filterGuideCategory(catId) {
            currentGuideCategory = catId;
            renderGuideModal();
        }

        function renderGuideModal() {
            const master = getAffiliateMaster();
            const isWomenMode = !IS_STAFF && currentAudience === 'women';
            const activeCategories = (isWomenMode && Array.isArray(master.womenCategories) && master.womenCategories.length > 0)
                ? master.womenCategories
                : (master.categories || []);
            const activeItems = (isWomenMode && Array.isArray(master.womenItems) && master.womenItems.length > 0)
                ? master.womenItems
                : (master.items || []);

            if (!activeCategories.some(c => c.id === currentGuideCategory)) {
                currentGuideCategory = 'all';
            }

            const titleEl = document.getElementById('guide-modal-title');
            const leadEl = document.getElementById('guide-modal-lead');
            const tipsBoxEl = document.getElementById('guide-tips-box');
            if (titleEl) {
                titleEl.textContent = isWomenMode
                    ? '女性向け｜1対1無料デート＆自分磨き特集'
                    : '身だしなみ・おすすめサービス特集';
            }
            if (leadEl) {
                leadEl.innerHTML = isWomenMode
                    ? '「大人数の相席より<strong>1対1のカフェで落ち着いて話したい日</strong>」に使える審査制アプリや、近距離の間接照明でも自信が持てる<strong>『美肌・乾杯ナイトケア』</strong>を厳選しました。'
                    : '仕事帰りでも口元が気にならない<strong>『ヒゲ脱毛・スキンケア』</strong>、飲み放題や2軒目の夜に心強い<strong>『乾杯ナイトケアサプリ』</strong>、服選びに迷わない<strong>『きれいめ私服の定期便』</strong>、お店が混んでいる日に頼れる<strong>『恋活アプリ』</strong>をまとめました。';
            }
            if (tipsBoxEl) {
                tipsBoxEl.innerHTML = isWomenMode
                    ? `
                        <h4>女性ペアが待ちゼロ＆快適に楽しむ3つのコツ</h4>
                        <ul>
                            <li><strong>① 男性が先行している大型店を選ぶ：</strong> 女余りの有名店へ行くと受付で30分待たされやすくなります。男性比率が高い店舗なら待ちゼロで広いソファ席へ案内されやすいです。</li>
                            <li><strong>② 顔写真付き身分証の「原本」を忘れずに：</strong> 運転免許証・マイナンバーカード・パスポート等の原本が1人でも欠けるとペアごと入店できません。</li>
                            <li><strong>③ 席替え（チェンジ）はお手洗い帰りにスマートに：</strong> 会話が噛み合わない席で無理に粘らず、30〜40分を目安にスタッフへそっと伝えると角を立てずに移動できます（詳しくは <a href="/for-women" style="color: inherit; text-decoration: underline;">初めての女性向け安心ガイド</a> へ）。</li>
                        </ul>
                    `
                    : `
                        <h4>お店選びと当日のちょっとしたコツ</h4>
                        <ul>
                            <li><strong>① 行く前に「男女比バー」を見ておく：</strong> 女性の人数だけでなく、ピンク（女性）の割合が高い店舗を選ぶと、入ってから待たされずに座りやすくなります。</li>
                            <li><strong>② ソファ席は距離が近いので「清潔感」が大事：</strong> 照明は暗めですが、席の距離が近いぶん夕方のヒゲや肌のテカリは意外と目に入ります。事前に少し整えておくだけで安心感が変わります。</li>
                            <li><strong>③ 2軒目に誘うなら22時半〜23時頃に：</strong> 終電近くになると帰り支度の空気になりやすいので、話が盛り上がったら少し早めに「近くで甘いものでも食べに行かない？」と声をかけるのが自然です。</li>
                        </ul>
                    `;
            }

            const tabsEl = document.getElementById('guide-category-tabs');
            const listEl = document.getElementById('guide-app-list');

            // Render category tabs
            if (tabsEl && activeCategories) {
                tabsEl.innerHTML = activeCategories.map(cat => {
                    const isActive = cat.id === currentGuideCategory;
                    const highlightClass = cat.highlight ? 'tab-pill-highlight' : '';
                    const iconHtml = cat.icon ? `<span class="tab-icon">${cat.icon}</span>` : '';
                    return `
                        <button type="button" class="guide-tab-pill ${isActive ? 'active' : ''} ${highlightClass}" onclick="filterGuideCategory('${cat.id}')">
                            ${iconHtml}
                            <span class="tab-label">${escapeHtml(cat.name)}</span>
                        </button>
                    `;
                }).join('');
            }

            // Filter items by category
            let filteredItems = activeItems;
            if (currentGuideCategory !== 'all') {
                filteredItems = filteredItems.filter(i => i.category === currentGuideCategory);
            }

            // Render item cards
            if (listEl) {
                if (filteredItems.length === 0) {
                    listEl.innerHTML = `<p class="guide-empty-msg">このジャンルの提携プログラムは順次追加予定です。</p>`;
                    return;
                }

                listEl.innerHTML = filteredItems.map(item => {
                    const isExt = item.url && (item.url.startsWith('http') || item.url.startsWith('/link/'));
                    const trackedHref = buildTrackedAffiliateUrl(item.url);
                    const pointsHtml = (item.points && item.points.length > 0) ? `
                        <ul class="guide-points-list">
                            ${item.points.map(p => `<li><span class="check-icon">✓</span> ${escapeHtml(p)}</li>`).join('')}
                        </ul>
                    ` : '';

                    return `
                        <div class="guide-app-card ${item.featured ? 'card-featured' : ''} category-${item.category}">
                            <div class="guide-app-header-row">
                                <span class="guide-app-badge pr-badge" style="background:rgba(200,164,110,0.2);color:var(--accent-gold);font-weight:800;border:1px solid rgba(200,164,110,0.35);">PR</span>
                                <span class="guide-app-badge">${escapeHtml(item.badge || 'おすすめ')}</span>
                                <span class="guide-category-tag">${escapeHtml(item.tag || '')}</span>
                            </div>
                            <div class="guide-app-main">
                                <div class="guide-app-info">
                                    <h4 class="guide-app-name">${escapeHtml(item.name)}</h4>
                                    <p class="guide-app-target"><strong>おすすめ：</strong>${escapeHtml(item.target)}</p>
                                    <p class="guide-app-desc">${escapeHtml(item.desc)}</p>
                                    ${pointsHtml}
                                </div>
                                <div class="guide-app-cta-wrap">
                                    <a href="${escapeHtml(trackedHref)}" ${isExt ? 'target="_blank" rel="nofollow sponsored noopener"' : `onclick="event.preventDefault(); showRefreshToast('アフィリエイトURL設定完了後に公式ページへ遷移します')"`} class="guide-app-cta">
                                        ${escapeHtml(item.cta || '詳細・キャンペーンを見る ›')}
                                    </a>
                                    ${item.trackingImg ? `<img border="0" width="1" height="1" src="${escapeHtml(item.trackingImg)}" alt="" style="display:none;">` : ''}
                                </div>
                            </div>
                        </div>
                    `;
                }).join('');
            }
        }

        function closeGuideModal() {
            document.getElementById('guide-modal')?.classList.add('hidden');
            deactivateModalA11y('guide-modal');
        }

        // Mobile Menu / Drawer Modal
        function openMenuModal() {
            const modal = document.getElementById('menu-modal');
            if (modal) {
                if (_menuSheetCloseTimer) {
                    clearTimeout(_menuSheetCloseTimer);
                    _menuSheetCloseTimer = null;
                }
                modal.classList.remove('is-sheet-closing', 'is-sheet-dragging');
                modal.style.backgroundColor = '';
                const mc = modal.querySelector('.modal-content');
                if (mc) mc.style.transform = '';
                modal.classList.remove('hidden');
                document.body.style.overflow = 'hidden';
                activateModalA11y('menu-modal');
            }
        }

        function closeMenuModal(opts) {
            const modal = document.getElementById('menu-modal');
            if (!modal || modal.classList.contains('hidden')) {
                deactivateModalA11y('menu-modal');
                if (!_anyModalOpen() && document.body) document.body.style.overflow = '';
                return;
            }
            const mc = modal.querySelector('.modal-content');
            const useSheetSlideOut = Boolean(
                !modal.classList.contains('is-sheet-closing') &&
                window.innerWidth <= 768 &&
                !_prefersReducedMotion() &&
                !(opts && opts.immediate)
            );
            if (useSheetSlideOut) {
                modal.classList.remove('is-sheet-dragging');
                modal.style.backgroundColor = '';
                modal.classList.add('is-sheet-closing');
                deactivateModalA11y('menu-modal');
                if (!_anyModalOpen() && document.body) document.body.style.overflow = '';
                if (_menuSheetCloseTimer) clearTimeout(_menuSheetCloseTimer);
                _menuSheetCloseTimer = setTimeout(() => {
                    _menuSheetCloseTimer = null;
                    modal.classList.add('hidden');
                    modal.classList.remove('is-sheet-closing');
                    if (mc) mc.style.transform = '';
                    deactivateModalA11y('menu-modal');
                    if (!_anyModalOpen() && document.body) document.body.style.overflow = '';
                }, 160);
            } else {
                if (_menuSheetCloseTimer) {
                    clearTimeout(_menuSheetCloseTimer);
                    _menuSheetCloseTimer = null;
                }
                modal.classList.remove('is-sheet-closing', 'is-sheet-dragging');
                modal.style.backgroundColor = '';
                if (mc) mc.style.transform = '';
                modal.classList.add('hidden');
                deactivateModalA11y('menu-modal');
                if (!_anyModalOpen() && document.body) document.body.style.overflow = '';
            }
        }

        // Editorial Articles Selector Modal
        function openArticlesModal() {
            const modal = document.getElementById('articles-modal');
            if (modal) {
                const lazyTpl = document.getElementById('articles-modal-lazy-tpl');
                if (lazyTpl && lazyTpl.content) {
                    lazyTpl.replaceWith(lazyTpl.content);
                }
                modal.classList.remove('hidden');
                document.body.style.overflow = 'hidden';
                activateModalA11y('articles-modal');
            }
        }

        function closeArticlesModal() {
            const modal = document.getElementById('articles-modal');
            if (modal) {
                modal.classList.add('hidden');
                if (!_anyModalOpen()) document.body.style.overflow = '';
            }
            deactivateModalA11y('articles-modal');
        }

        // Beginner / How-To Guide Modal
        function openHowToModal() {
            const modal = document.getElementById('how-to-modal');
            if (modal) {
                modal.classList.remove('hidden');
                document.body.style.overflow = 'hidden';
                activateModalA11y('how-to-modal');
            }
        }

        function closeHowToModal(fromUserAction = false) {
            const modal = document.getElementById('how-to-modal');
            if (modal) {
                modal.classList.add('hidden');
                if (!_anyModalOpen()) document.body.style.overflow = '';
            }
            deactivateModalA11y('how-to-modal');
            const cb = document.getElementById('how-to-dont-show-cb');
            if (fromUserAction || (cb && cb.checked)) {
                try {
                    localStorage.setItem('seen_how_to_guide_v1', '1');
                } catch (e) {}
            }
        }

        function getOfficialBrandUrl(brandCode, rawName) {
            const name = String(rawName || '');
            if (brandCode === 'ag' || /^ag\s/i.test(name)) return 'https://ag-ree.jp/';
            if (brandCode === 'OLG' || brandCode === 'オリエンタルラウンジ') return 'https://oriental-lounge.com/';
            if (brandCode === 'JIS') return 'https://jis.bar/';
            if (brandCode === 'ASOBIBAR') return 'https://asobibar.net/';
            if (brandCode === 'XIX') return 'https://xix-thelounge.com/';
            if (brandCode === 'ALFA') return 'https://aiseki-hiroshima.com/';
            if (brandCode === 'ヤタコイ') return 'https://yatakoi.com/';
            if (brandCode === 'CLOVERS') return 'https://bar-clovers.com/';
            return 'https://oriental-lounge.com/';
        }

        const CITY_CLUSTER_KEYWORDS = {
            'City:shinjuku': ['新宿', '西新宿', 'SHINJUKU'],
            'City:shibuya': ['渋谷', '恵比寿', 'SHIBUYA', 'EBISU'],
            'City:umeda': ['梅田', '茶屋町', '天満', '大阪駅前', 'UMEDA', 'CHAYAMACHI', 'TENMA'],
            'City:namba': ['難波', 'なんば', '心斎橋', 'NAMBA', 'SHINSAIBASHI'],
            'City:nagoya': ['名古屋', '名古屋 栄', '名古屋栄', '名古屋 錦', '名古屋錦', '名古屋 住吉', '名古屋住吉', 'NAGOYA', 'SAKAE', 'NISHIKI'],
            'City:fukuoka': ['福岡', '天神', '中洲', '小倉', 'FUKUOKA', 'TENJIN', 'KOKURA']
        };

        const CITY_CLUSTER_REGION = {
            'City:shinjuku': 'Kanto',
            'City:shibuya': 'Kanto',
            'City:umeda': 'Kinki',
            'City:namba': 'Kinki',
            'City:nagoya': 'Chubu',
            'City:fukuoka': 'Kyushu'
        };

        function matchesRegionOrCityFilter(store, filterVal) {
            if (!filterVal || filterVal === 'All') return true;
            if (CITY_CLUSTER_KEYWORDS[filterVal]) {
                const masterInfo = getStoreMasterInfo(store && store.name);
                const effectiveRegion = (store && store.region && store.region !== 'Other') ? store.region : (masterInfo && masterInfo.region);
                const reqRegion = CITY_CLUSTER_REGION[filterVal];
                if (reqRegion && effectiveRegion && effectiveRegion !== reqRegion) return false;
                const bInfo = detectBrandInfo(store);
                const haystack = `${store.name || ''} ${bInfo.cleanName || ''} ${bInfo.areaLabel || ''}`.toUpperCase();
                return CITY_CLUSTER_KEYWORDS[filterVal].some(k => haystack.includes(k.toUpperCase()));
            }
            return store.region === filterVal;
        }

        // --- SNS Share Functions (PR-free & jargon-free '今夜のおすすめ3店' card for LINE & friends) ---
        function _resolveCleanShareAreaParam() {
            const map = {
                'City:shinjuku': 'shinjuku',
                'City:shibuya': 'shibuya',
                'City:umeda': 'umeda',
                'City:namba': 'namba',
                'City:nagoya': 'nagoya',
                'City:fukuoka': 'fukuoka',
            };
            return map[currentFilter] || '';
        }

        function buildRankingShareText() {
            const regionNames = {
                'All': '全国', 'Kanto': '関東', 'Kinki': '関西', 'Chubu': '中部',
                'Kyushu': '九州', 'Hokkaido': '北海道', 'Tohoku': '東北',
                'Chugoku': '中国', 'Shikoku': '四国', 'Korea': '韓国',
                'City:shinjuku': '新宿エリア', 'City:shibuya': '渋谷・恵比寿エリア',
                'City:umeda': '梅田・茶屋町エリア', 'City:namba': '難波・心斎橋エリア',
                'City:nagoya': '名古屋エリア', 'City:fukuoka': '福岡エリア'
            };
            const areaTitle = regionNames[currentFilter] || '全国';
            const hm = (window.lastData && window.lastData.timestamp && String(window.lastData.timestamp).includes(' '))
                ? String(window.lastData.timestamp).split(' ')[1].slice(0, 5)
                : '現在';
            const isWomenShare = !IS_STAFF && currentAudience === 'women';
            let text = isWomenShare
                ? `いま待ちなしで座りやすい3店（${areaTitle}・${hm}実測・女性無料）\n`
                : `いまどこ入る？ ${areaTitle}のおすすめ3店（${hm}実測）\n`;
            if (window.lastData && window.lastData.ranking) {
                const basePool = window.lastData.ranking.filter(s => {
                    if (currentFilter === 'All') return s.region !== 'Korea';
                    return matchesRegionOrCityFilter(s, currentFilter);
                }).filter(s => ((s.women || 0) + (s.men || 0)) > 0);
                if (isWomenShare) {
                    basePool.sort((a, b) => evaluateLadiesStoreJs(b).score - evaluateLadiesStoreJs(a).score);
                }
                const list = basePool.slice(0, 3);
                const rankLabels = ['1位', '2位', '3位'];
                list.forEach((s, i) => {
                    const b = detectBrandInfo(s);
                    const w = Number(s.women || 0);
                    const m = Number(s.men || 0);
                    const tot = w + m;
                    let note = '';
                    if (isWomenShare) {
                        note = (w >= 3 && m >= w) ? '・待ち0目安' : '・案内スムーズ';
                    } else if (m === 0 && w > 0) {
                        note = '・男性すぐ相席';
                    } else if (tot >= 10 && Math.abs(w - m) <= Math.ceil(tot * 0.1)) {
                        note = '・男女ほぼ同数';
                    } else if (tot >= 10 && w > m) {
                        note = '・女性多め';
                    }
                    text += `${rankLabels[i]} ${b.fullDisplayTitle}（女性${w}名・男性${m}名${note}）\n`;
                });
            }
            return text.trim();
        }

        async function shareCurrentRanking(platform) {
            const areaParam = _resolveCleanShareAreaParam();
            const modeQs = (!IS_STAFF && currentAudience === 'women') ? '&mode=women' : '';
            const srcQs = (platform === 'line' || platform === 'copy' || platform === 'native') ? '&s=line_share' : '';
            const shareQs = areaParam
                ? `?share=top3&area=${encodeURIComponent(areaParam)}${modeQs}${srcQs}`
                : `?share=top3${modeQs}${srcQs}`;
            const shareUrl = window.location.origin + '/' + shareQs;
            const shareText = buildRankingShareText();
            trackEvent('share', 'ranking_' + (platform || 'line'));

            if (platform === 'native' && navigator.share) {
                try {
                    await navigator.share({ title: '相席ナビ｜いまどこ入る？おすすめ3店', text: shareText, url: shareUrl });
                    return;
                } catch (e) {}
            }
            if (platform === 'line') {
                const lineUrl = `https://social-plugins.line.me/lineit/share?url=${encodeURIComponent(shareUrl)}&text=${encodeURIComponent(shareText + ' どっち行く？')}`;
                window.open(lineUrl, '_blank', 'noopener,noreferrer');
            } else if (platform === 'x' || platform === 'native') {
                const xUrl = `https://twitter.com/intent/tweet?text=${encodeURIComponent(shareText + '\n' + shareUrl + '\n#相席ナビ #相席ラウンジ')}`;
                window.open(xUrl, '_blank', 'noopener,noreferrer');
            } else if (platform === 'copy') {
                try {
                    await navigator.clipboard.writeText(`${shareText}\n${shareUrl}`);
                    showRefreshToast('上位3店の人数と相談リンクをコピーしました');
                } catch (e) {
                    showRefreshToast('URL: ' + shareUrl);
                }
            }
        }

        function _findNearestRivalForConsult(targetStoreName) {
            if (!window.lastData || !Array.isArray(window.lastData.ranking)) return null;
            const all = window.lastData.ranking.filter(s => s && s.name && s.name !== targetStoreName && !_isKoreaStore(s));
            if (all.length === 0) return null;
            const baseCoord = getStoreCoordinates({ name: targetStoreName });
            const targetB = detectBrandInfo(targetStoreName);
            const targetArea = detectAreaLabel(targetStoreName, targetB.cleanName);
            let best = null;
            let bestScore = Infinity;
            for (let i = 0; i < all.length; i++) {
                const cand = all[i];
                const cw = Number(cand.women || 0);
                const cm = Number(cand.men || 0);
                if ((cw + cm) <= 0) continue;
                const cCoord = getStoreCoordinates(cand);
                if (baseCoord && cCoord) {
                    const km = calculateDistanceKm(baseCoord.lat, baseCoord.lng, cCoord.lat, cCoord.lng);
                    if (km <= 2.2 && km < bestScore) {
                        bestScore = km;
                        best = cand;
                    }
                } else {
                    const cb = detectBrandInfo(cand);
                    const cArea = detectAreaLabel(cand.name, cb.cleanName);
                    if (targetArea && cArea === targetArea && best === null) {
                        best = cand;
                    }
                }
            }
            return best;
        }

        function shareStoreStatus(storeNameOrPlatform, maybePlatform) {
            const hasTwoArgs = typeof maybePlatform === 'string' && maybePlatform.length > 0;
            const targetStoreName = hasTwoArgs ? storeNameOrPlatform : currentModalStoreName;
            const platform = hasTwoArgs ? maybePlatform : storeNameOrPlatform;
            trackEvent('share', 'store_' + (platform || 'line'));
            const slug = getStoreSlug(targetStoreName);
            const isConsult = (platform === 'line' || platform === 'copy');
            const isW = _isWomenAudienceActive();
            const baseShareUrl = slug ? `https://aiseki-navi.com/store/${slug}` : (window.location.origin + window.location.pathname);
            const nowB = new Date();
            const jstB = new Date(nowB.getTime() + (nowB.getTimezoneOffset() + 540) * 60000);
            const bucket10m = String(jstB.getMonth() + 1).padStart(2, '0') + String(jstB.getDate()).padStart(2, '0') + String(jstB.getHours()).padStart(2, '0') + String(Math.floor(jstB.getMinutes() / 10));
            const consultQs = isW ? `?mode=women&s=line_share&t=${bucket10m}` : `?s=line_share&t=${bucket10m}`;
            const shareUrl = (isConsult && slug) ? `${baseShareUrl}${consultQs}` : baseShareUrl;
            const bInfo = detectBrandInfo(targetStoreName);
            const hm = (window.lastData && window.lastData.timestamp && String(window.lastData.timestamp).includes(' '))
                ? String(window.lastData.timestamp).split(' ')[1].slice(0, 5)
                : '現在';
            let curW = 0;
            let curM = 0;
            if (window.lastData && window.lastData.ranking) {
                const found = window.lastData.ranking.find(s => s.name === targetStoreName);
                if (found) {
                    curW = Number(found.women || 0);
                    curM = Number(found.men || 0);
                }
            }
            const rival = _findNearestRivalForConsult(targetStoreName);
            let rivalBit = '';
            if (rival) {
                const rb = detectBrandInfo(rival);
                rivalBit = `｜近くの${rb.fullDisplayTitle}は 女性${Number(rival.women || 0)}名・男性${Number(rival.men || 0)}名`;
            }

            if (isConsult) {
                let consultLead = '';
                if ((curW + curM) > 0) {
                    if (isW) {
                        const wHint = (curW >= 3 && curM >= curW) ? '・待ち0目安' : '';
                        consultLead = `いま ${bInfo.fullDisplayTitle} 女性無料（女性${curW}名・男性${curM}名${wHint}・${hm}実測）${rivalBit}。どっち行く？`;
                    } else {
                        consultLead = `いま ${bInfo.fullDisplayTitle} 女性${curW}名・男性${curM}名（${hm}実測）${rivalBit}。どっち行く？`;
                    }
                } else {
                    consultLead = isW
                        ? `今夜どこ行く？ ${bInfo.fullDisplayTitle}（女性無料）と周辺店舗のリアルタイム混雑見込み`
                        : `今夜どこ入る？ ${bInfo.fullDisplayTitle}と周辺店舗のリアルタイム男女人数・混雑見込み`;
                }
                if (platform === 'line') {
                    const lineUrl = `https://social-plugins.line.me/lineit/share?url=${encodeURIComponent(shareUrl)}&text=${encodeURIComponent(consultLead)}`;
                    window.open(lineUrl, '_blank', 'noopener,noreferrer');
                } else {
                    const copyFull = `${consultLead}\n${shareUrl}`;
                    try {
                        navigator.clipboard.writeText(copyFull).then(() => {
                            showRefreshToast('LINE相談テキストとURLをコピーしました');
                        }).catch(() => {
                            showRefreshToast('URL: ' + shareUrl);
                        });
                    } catch (e) {
                        showRefreshToast('URL: ' + shareUrl);
                    }
                }
                return;
            }

            // X / public social share (strictly official brand names, never internal #OLG code)
            const evs = getStoreSpecificEvents(targetStoreName);
            let eventText = '';
            if (evs && evs.length > 0) {
                eventText = `\n開催中イベント: ${evs[0].title}`;
            }
            const cleanArea = (bInfo.cleanName || '').replace(/店$/, '').trim();
            const areaTag = cleanArea ? ` #${cleanArea}相席` : '';
            const safeBrandTagMap = {
                'OLG': ' #オリエンタルラウンジ',
                'ag': ' #ag',
                'JIS': ' #JIS',
                'ASOBIBAR': ' #ASOBIBAR',
                'YATAKOI': ' #ヤタコイ',
                'ヤタコイ': ' #ヤタコイ'
            };
            const brandTag = safeBrandTagMap[bInfo.code] || '';
            const liveLine = (curW + curM) > 0
                ? `いま女性${curW}名・男性${curM}名（${hm}実測）${rivalBit}`
                : 'リアルタイム男女人数・時間帯別推移を公開中';
            const xText = `${bInfo.fullDisplayTitle}｜${liveLine}${eventText}\n${shareUrl}\n#相席ナビ${brandTag}${areaTag} #相席ラウンジ`;
            const xUrl = `https://twitter.com/intent/tweet?text=${encodeURIComponent(xText)}`;
            window.open(xUrl, '_blank', 'noopener,noreferrer');
        }

        function openLegalModal() {
            document.getElementById('legal-modal')?.classList.remove('hidden');
            activateModalA11y('legal-modal');
        }

        function closeLegalModal() {
            document.getElementById('legal-modal')?.classList.add('hidden');
            deactivateModalA11y('legal-modal');
        }

        // --- SNS Viral Post Generator Modal Logic ---
        function generatePresetText(preset) {
            const shareUrl = window.location.origin + window.location.pathname;
            const stores = (window.lastData && window.lastData.ranking) ? [...window.lastData.ranking] : [];
            const ts = (window.lastData && window.lastData.timestamp) ? window.lastData.timestamp.split(' ')[1].slice(0, 5) : '現在';

            if (stores.length === 0) {
                return `全国の相席ラウンジ現在人数「相席ナビ」\n${shareUrl}\n#相席ナビ #相席ラウンジ`;
            }

            const medals = ['🥇', '🥈', '🥉'];
            let list = [];
            let header = '';
            let subnote = '';
            let tags = '#相席ナビ #相席ラウンジ';
            let isAnaba = false;
            let showEvents = true;

            if (preset === 'threads') {
                const domStores = stores.filter(s => s.region !== 'Korea');
                const totW = domStores.reduce((acc, s) => acc + (s.women || 0), 0);
                const totM = domStores.reduce((acc, s) => acc + (s.men || 0), 0);
                const top3 = domStores.slice().sort((a, b) => (b.women - a.women) || (b.men - a.men)).slice(0, 3);
                const tLines = [
                    `【${ts}時点】全国相席ラウンジ リアルタイム速報🥂`,
                    `現在 全国${domStores.length}店舗合計：女性${totW.toLocaleString()}名 ／ 男性${totM.toLocaleString()}名`,
                    '',
                    '🏆 全国リアルタイムTOP3'
                ];
                top3.forEach((s, idx) => {
                    const b = detectBrandInfo(s);
                    const w = s.women || 0;
                    const m = s.men || 0;
                    const pct = (w + m) > 0 ? Math.round((w / (w + m)) * 100) : 0;
                    tLines.push(`${medals[idx]} ${b.fullDisplayTitle}（女性${w}名 / 男性${m}名・女性比${pct}%）`);
                });
                const cityDefs = [
                    { label: '新宿', filter: 'City:shinjuku' },
                    { label: '渋谷・恵比寿', filter: 'City:shibuya' },
                    { label: '梅田・茶屋町', filter: 'City:umeda' },
                    { label: '難波・心斎橋', filter: 'City:namba' },
                    { label: '名古屋', filter: 'City:nagoya' },
                    { label: '福岡', filter: 'City:fukuoka' }
                ];
                const citySummary = [];
                cityDefs.forEach(c => {
                    const cand = domStores.filter(s => matchesRegionOrCityFilter(s, c.filter))
                                          .sort((a, b) => (b.women - a.women) || (b.men - a.men))[0];
                    if (cand && (cand.women || 0) > 0) {
                        const b = detectBrandInfo(cand);
                        citySummary.push(`・${c.label}：${b.fullDisplayTitle}（女${cand.women}:男${cand.men}）`);
                    }
                });
                if (citySummary.length > 0) {
                    tLines.push('', '📍 主要街の現在トップ', ...citySummary.slice(0, 4));
                }
                tLines.push(
                    '',
                    '💡 席替えが回る「女性10名以上（約5組）」かつ女性比率55%以上の店舗を狙うのが鉄則です。',
                    `▼ 全51店舗の現在人数＆料金・イベント比較`,
                    `${window.location.origin}/price-comparison`,
                    '#相席ラウンジ #相席ナビ #オリエンタルラウンジ #JIS'
                );
                return tLines.join('\n');
            }

            if (preset === 'price') {
                return [
                    '【相席ラウンジ全51店舗「料金・イベント・現在人数」比較ボード】',
                    '',
                    '・相席前の単独（待機）料金（220〜330円/10分 or 定額パス）',
                    '・4つの時間帯別（〜20時/20〜22時/22〜24時/24時〜）の相席10分単価',
                    '・男性1名（ソロ）入店可否＆店舗別の開催中イベント',
                    '・席替え余地を考慮した「女性10名以上（約5組）」の推奨基準',
                    '・公式営業時間に基づくオープン中の「0 : 0」表記',
                    '',
                    '▼比較ボード（エリア別・全店一覧）',
                    `${window.location.origin}/price-comparison`,
                    '▼詳しい見方・活用ガイド',
                    `${window.location.origin}/guide/price-event-comparison`,
                    '#相席ナビ #相席ラウンジ #オリエンタルラウンジ #JIS #ag'
                ].join('\n');
            }

            if (preset === 'events') {
                const eventStores = stores.filter(s => {
                    const evs = getStoreSpecificEvents(s.name);
                    return evs && evs.length > 0;
                }).sort((a, b) => (b.women - a.women) || (b.men - a.men));

                if (eventStores.length > 0) {
                    list = eventStores.slice(0, 3);
                    header = `${ts}時点、今日イベント・特典をやっていて人が集まってる3店舗🎉`;
                    subnote = `キャンペーン中で普段より雰囲気良さそうな店舗はこちら👇`;
                    tags = `#相席ナビ #相席ラウンジ #イベント`;
                } else {
                    list = stores.slice().sort((a, b) => (b.women - a.women) || (b.men - a.men)).slice(0, 3);
                    header = `${ts}時点、いま女性が多く入っている上位3店舗🍻`;
                    tags = `#相席ナビ #相席ラウンジ`;
                }
            } else if (preset === 'timely') {
                const jstHour = getJstHour();

                if (jstHour >= 17 && jstHour < 20) {
                    header = `${ts}時点、仕事帰りに待ち時間なしで入りやすい3店舗🍸`;
                    subnote = `混み始める前の早い時間から人が入っている店舗です👇`;
                    tags = `#相席ナビ #相席ラウンジ #仕事帰り`;
                    list = stores.slice().sort((a, b) => (b.women - a.women) || (b.men - a.men)).slice(0, 3);
                } else if (jstHour >= 20 && jstHour < 24) {
                    header = `${ts}時点、いま一番盛り上がっている上位3店舗🍻`;
                    subnote = `ピーク時間で人が増えているので、向かう前に人数チェック推奨です👇`;
                    tags = `#相席ナビ #相席ラウンジ`;
                    list = stores.slice().sort((a, b) => (b.women - a.women) || (b.men - a.men)).slice(0, 3);
                } else if (jstHour >= 0 && jstHour < 6) {
                    header = `${ts}時点、終電後もまだ賑わっている3店舗🌙`;
                    subnote = `2軒目・3軒目で朝まで飲めるお店を探している方はこちら👇`;
                    tags = `#相席ナビ #相席ラウンジ #深夜営業`;
                    list = stores.filter(s => (s.women || 0) + (s.men || 0) > 0)
                                 .sort((a, b) => (b.women - a.women) || (b.men - a.men))
                                 .slice(0, 3);
                    if (list.length === 0) list = stores.slice(0, 3);
                } else {
                    header = `${ts}時点、いま人が入っている注目3店舗☀️`;
                    subnote = `今日どこ行くか迷っている方は、各店の現在人数を参考にどうぞ👇`;
                    tags = `#相席ナビ #相席ラウンジ`;
                    list = stores.slice().sort((a, b) => (b.women - a.women) || (b.men - a.men)).slice(0, 3);
                }
            } else if (preset === 'kanto') {
                list = stores.filter(s => s.region === 'Kanto').sort((a, b) => (b.women - a.women) || (b.men - a.men)).slice(0, 3);
                header = `${ts}時点、関東でいま女性が多い上位3店舗🗼`;
                tags = `#相席ナビ #相席ラウンジ #新宿 #渋谷`;
            } else if (preset === 'kansai') {
                list = stores.filter(s => s.region === 'Kinki').sort((a, b) => (b.women - a.women) || (b.men - a.men)).slice(0, 3);
                header = `${ts}時点、関西でいま女性が多い上位3店舗🐙`;
                tags = `#相席ナビ #相席ラウンジ #梅田 #難波`;
            } else if (preset === 'anaba') {
                isAnaba = true;
                list = stores.filter(s => (s.women || 0) >= 10).sort((a, b) => {
                    const rA = a.women / Math.max(1, a.women + a.men);
                    const rB = b.women / Math.max(1, b.women + b.men);
                    return (rB - rA) || (b.women - a.women);
                }).slice(0, 3);
                header = `${ts}時点、いま女性比率が高めで入りやすい穴場3店舗✨`;
                tags = `#相席ナビ #相席ラウンジ #穴場`;
            } else if (currentAudience === 'women') {
                list = stores.filter(s => (s.women || 0) >= 3 && (s.men || 0) >= 4).sort((a, b) => {
                    return evaluateLadiesStoreJs(b).score - evaluateLadiesStoreJs(a).score;
                }).slice(0, 3);
                if (list.length === 0) {
                    list = stores.slice().sort((a, b) => evaluateLadiesStoreJs(b).score - evaluateLadiesStoreJs(a).score).slice(0, 3);
                }
                header = `今日ここどう？いま待ち時間なしで入れて男女バランスもいい店舗メモ（${ts}時点・女性無料）`;
                tags = `#相席ナビ #女子会`;
            } else {
                list = stores.slice().sort((a, b) => (b.women - a.women) || (b.men - a.men)).slice(0, 3);
                header = `${ts}時点、いま女性が多く入っている上位3店舗`;
                tags = `#相席ナビ #相席ラウンジ`;
            }

            const finalShareUrl = currentAudience === 'women' ? `${shareUrl}?mode=women` : shareUrl;

            const lines = [header];
            if (subnote) {
                lines.push(subnote);
            }

            list.forEach((s, i) => {
                const b = detectBrandInfo(s);
                const w = s.women || 0;
                const m = s.men || 0;
                const tot = w + m;
                const pct = tot > 0 ? Math.round((w / tot) * 100) : 0;
                
                let lineStr = '';
                if (isAnaba) {
                    lineStr = `${medals[i]} ${b.fullDisplayTitle}（女${pct}%｜女性${w} / 男性${m}）`;
                } else {
                    lineStr = `${medals[i]} ${b.fullDisplayTitle}（女性${w}名 / 男性${m}名）`;
                }

                if (showEvents) {
                    const matchedEvs = getStoreSpecificEvents(s.name);
                    if (matchedEvs && matchedEvs.length > 0) {
                        const topEv = matchedEvs[0];
                        lineStr += `\n   └ 📢 ${topEv.title}`;
                    }
                }
                lines.push(lineStr);
            });

            lines.push(`\n現在の人数・男女バランスはこちら\n${typeof finalShareUrl !== 'undefined' ? finalShareUrl : shareUrl}\n${tags}`);
            return lines.join('\n');
        }

        function selectSnsPreset(preset) {
            document.querySelectorAll('.sns-tab-btn').forEach(btn => {
                btn.classList.toggle('active', btn.dataset.preset === preset);
            });
            const ta = document.getElementById('sns-preview-textarea');
            if (ta) {
                ta.value = generatePresetText(preset);
            }
        }

        function openSnsModal(initialPreset) {
            const evStores = (window.lastData && window.lastData.ranking) 
                ? window.lastData.ranking.filter(s => getStoreSpecificEvents(s.name).length > 0) 
                : [];
            let defaultPreset = initialPreset;
            if (!defaultPreset) {
                if (evStores.length > 0) {
                    defaultPreset = 'events';
                } else if (currentFilter === 'Kanto') {
                    defaultPreset = 'kanto';
                } else if (currentFilter === 'Kinki') {
                    defaultPreset = 'kansai';
                } else {
                    defaultPreset = 'timely';
                }
            }
            selectSnsPreset(defaultPreset);
            document.getElementById('sns-modal')?.classList.remove('hidden');
            activateModalA11y('sns-modal');
        }

        function closeSnsModal() {
            document.getElementById('sns-modal')?.classList.add('hidden');
            deactivateModalA11y('sns-modal');
        }

        async function postGeneratedSns(platform) {
            const ta = document.getElementById('sns-preview-textarea');
            const text = ta ? ta.value : generatePresetText('events');
            if (platform === 'x') {
                const xUrl = `https://twitter.com/intent/tweet?text=${encodeURIComponent(text)}`;
                window.open(xUrl, '_blank', 'noopener,noreferrer');
            } else if (platform === 'line') {
                const lineUrl = `https://social-plugins.line.me/lineit/share?text=${encodeURIComponent(text)}`;
                window.open(lineUrl, '_blank', 'noopener,noreferrer');
            } else {
                try {
                    await navigator.clipboard.writeText(text);
                    showRefreshToast('✓ 速報テキストをコピーしました');
                } catch (e) {}
            }
        }

        function showError() {
            document.getElementById('loading').classList.add('hidden');
            document.getElementById('content').classList.add('hidden');
            document.getElementById('error-message').classList.remove('hidden');
        }

        // --- Clean Minimal Human Copy & PC Split Inspector (Plan A) ---
        var selectedInspectorStore = '';
        var lastInspectorVisibleStores = [];
        var _inspectorResizeTimer = null;

        function buildCleanMinimalHumanLine(store, isWomenView) {
            if (!store) return '';
            if (isWomenView && store.human_line_women) return store.human_line_women;
            if (!isWomenView && store.human_line) return store.human_line;

            const w = Math.max(0, Number(store.women || 0));
            const m = Math.max(0, Number(store.men || 0));
            const tot = w + m;
            const openT = store.open_time_short || (String(store.today_hours_label || '').match(/(\d{1,2}:\d{2})/) || [])[1] || '夕方';
            if (tot === 0) {
                if (store.wd_peak_hour != null && store.wd_peak_women != null && Number(store.wd_peak_women) >= 3) {
                    const dayP = store.wd_label ? `${store.wd_label}曜` : '同曜日';
                    return `本日${openT}オープン。${dayP}のピーク実績は${store.wd_peak_hour}時台（女性平均${Math.round(Number(store.wd_peak_women))}名）`;
                }
                return store.is_open_now
                    ? '現在オープン中（女性0名・男性0名）｜これから来店が始まる時間帯'
                    : `本日${openT}オープン（現在は営業時間外）`;
            }
            const wPct = Math.round((w / tot) * 100);
            if (isWomenView) {
                if (m === 0 && w > 0) return `現在女性${w}名のみ（男性0名）。相席開始まで少し待つ可能性あり`;
                if (tot < 10) return `男性${m}名・女性${w}名｜少人数のため参考値（落ち着いた時間帯）`;
                if (m >= 4 && m >= w) return `男性${m}名が先行中（女性${w}名）。女性は待ちほぼ0で即着席しやすい`;
                if (wPct >= 40 && wPct <= 60) return `男女ほぼ同数（女性${w}・男性${m}）。席替えも自然に回りやすい状況`;
                return `女性${w}名・男性${m}名で女性多め。近隣の男性先行店も比較がおすすめ`;
            }
            if (w === 0 && m > 0) return `いま女性0名（男性${m}名）。男性は待ちの可能性大`;
            const uwd = store.usual_w_diff;
            const usl = store.usual_slot_label || '普段同時間帯';
            const diffSuffix = (uwd !== null && uwd !== undefined && Number(uwd) !== 0)
                ? (Number(uwd) > 0 ? `｜いつもの${usl}より女性+${Math.round(Number(uwd))}人` : `｜いつもの${usl}より女性${Math.round(Number(uwd))}人`)
                : '';
            if (m === 0 && w > 0) {
                return tot < 10
                    ? `女性${w}名が待機中（男性0名）。男性は入店即相席｜少人数のため参考値`
                    : `女性${w}名が待機中・男性0名。男性は入店即相席${diffSuffix}`;
            }
            if (tot < 10) {
                return `女性${w}・男性${m}｜男性待ち0組目安｜少人数のため比率は参考値`;
            }
            const waitM = Number((store.wait_estimate && store.wait_estimate.est_wait_men_min) || 0);
            if (waitM > 0) {
                return `女性${w}・男性${m}｜男性待ち目安${waitM}分（推定）｜男性はやや混雑${diffSuffix}`;
            }
            if (wPct >= 45 && wPct <= 55) {
                return `男女ほぼ同数（女性${w}・男性${m}）｜すぐ相席になりやすい${diffSuffix}`;
            }
            if (wPct > 55) {
                return `女性が多め（女性${w}・男性${m}）｜男性待ち0組目安（推定）${diffSuffix}`;
            }
            if (wPct >= 40) {
                return `女性${w}・男性${m}｜男性待ち0組目安（推定）${diffSuffix}`;
            }
            return `男性が先行中（女性${w}・男性${m}）｜男性は待機注意${diffSuffix}`;
        }

        function isPcSplitActive() {
            if (IS_STAFF) return false;
            if (document.body.classList.contains('theme-list') || document.body.classList.contains('compact-mode')) return false;
            if (window.innerWidth < 1024) return false;
            const insp = document.getElementById('pc-store-inspector');
            if (!insp) return false;
            return getComputedStyle(insp).display !== 'none';
        }

        function _buildInspectorSparklineSvg(points, isLight, opts) {
            const cleanVals = Array.isArray(points)
                ? points.filter(v => v !== null && v !== undefined && v !== '' && Number.isFinite(Number(v))).map(v => Math.max(0, Number(v)))
                : [];
            if (cleanVals.length < 2) {
                return '';
            }
            const width = 320;
            const height = 52;
            const padX = 8;
            const padTop = 8;
            const padBottom = 8;
            const maxVal = Math.max(...cleanVals, 5);
            const minVal = 0;
            const span = Math.max(1, maxVal - minVal);
            const stepX = (width - padX * 2) / Math.max(1, cleanVals.length - 1);

            const coords = cleanVals.map((v, idx) => {
                const x = +(padX + idx * stepX).toFixed(1);
                const y = +(height - padBottom - ((v - minVal) / span) * (height - padTop - padBottom)).toFixed(1);
                return { x, y };
            });

            const hasForecastTail = Boolean(opts && opts.forecastTail && coords.length >= 3);
            const solidEndIdx = hasForecastTail ? coords.length - 2 : coords.length - 1;

            let solidPath = `M${coords[0].x},${coords[0].y}`;
            for (let i = 0; i < solidEndIdx; i++) {
                const p0 = coords[i];
                const p1 = coords[i + 1];
                const cx = +((p0.x + p1.x) / 2).toFixed(1);
                solidPath += ` C${cx},${p0.y} ${cx},${p1.y} ${p1.x},${p1.y}`;
            }

            let forecastPath = '';
            if (hasForecastTail) {
                const pNow = coords[solidEndIdx];
                const pPred = coords[coords.length - 1];
                const cx = +((pNow.x + pPred.x) / 2).toFixed(1);
                forecastPath = `M${pNow.x},${pNow.y} C${cx},${pNow.y} ${cx},${pPred.y} ${pPred.x},${pPred.y}`;
            }

            const areaEndPt = coords[solidEndIdx];
            const firstPt = coords[0];
            const areaPath = `${solidPath} L${areaEndPt.x},${height} L${firstPt.x},${height} Z`;
            const strokeHex = isLight ? '#e11d48' : '#f47296';
            const fillRgba = isLight ? 'rgba(225, 29, 72, 0.10)' : 'rgba(244, 114, 150, 0.14)';
            const dotStroke = isLight ? '#ffffff' : '#1a1a1e';
            const nowPt = coords[solidEndIdx];
            const predPt = coords[coords.length - 1];

            return `<svg viewBox="0 0 ${width} ${height}" width="100%" height="52" preserveAspectRatio="xMidYMid meet" aria-hidden="true" style="display:block; overflow:visible;">
                <path d="${areaPath}" fill="${fillRgba}"></path>
                <path d="${solidPath}" fill="none" stroke="${strokeHex}" stroke-width="2.2" stroke-linecap="round"></path>
                ${forecastPath ? `<path d="${forecastPath}" fill="none" stroke="${strokeHex}" stroke-width="2" stroke-dasharray="5 4" stroke-linecap="round" opacity="0.88"></path>` : ''}
                <circle cx="${nowPt.x}" cy="${nowPt.y}" r="3.6" fill="${strokeHex}" stroke="${dotStroke}" stroke-width="1.6"></circle>
                ${hasForecastTail ? `<circle cx="${predPt.x}" cy="${predPt.y}" r="3.2" fill="${dotStroke}" stroke="${strokeHex}" stroke-width="1.8"></circle>` : ''}
            </svg>`;
        }

        let _prevInspectorSnapshot = { storeName: '', w: 0, m: 0, ts: '' };
        let _pcInspectorSelectedDay = '';
        const _pcInspectorInFlight = Object.create(null);

        function syncPcInspector(visibleStores) {
            const inspector = document.getElementById('pc-store-inspector');
            if (!inspector || IS_STAFF) return;

            if (Array.isArray(visibleStores)) {
                lastInspectorVisibleStores = visibleStores;
            }
            const list = Array.isArray(lastInspectorVisibleStores) ? lastInspectorVisibleStores : [];

            if (list.length === 0) {
                document.querySelectorAll('#ranking-list .ranking-item.is-inspector-selected, #pinned-list .ranking-item.is-inspector-selected, #preopen-ranking-list .ranking-item.is-inspector-selected').forEach(el => {
                    el.classList.remove('is-inspector-selected');
                });
                inspector.innerHTML = `
                    <div>
                        <div class="cmi-top-row">
                            <span class="cmi-status-pill is-wait">該当店舗なし</span>
                        </div>
                        <h3 class="cmi-title">条件に合う店舗が見つかりません</h3>
                        <p class="cmi-summary">検索キーワードやエリア絞り込みを解除すると、リアルタイム詳細をここで比較できます。</p>
                    </div>
                `;
                return;
            }

            let target = list.find(s => s && s.name === selectedInspectorStore);
            if (!target && selectedInspectorStore && window.lastData && Array.isArray(window.lastData.ranking)) {
                const hasRenderedCard = Array.from(
                    document.querySelectorAll('#pinned-list .ranking-item[data-store], #ranking-list .ranking-item[data-store], #preopen-ranking-list .ranking-item[data-store]')
                ).some(el => el.getAttribute('data-store') === selectedInspectorStore);
                if (hasRenderedCard) {
                    target = window.lastData.ranking.find(s => s && s.name === selectedInspectorStore) || null;
                }
            }
            if (!target) {
                target = list[0];
                selectedInspectorStore = (target && target.name) ? target.name : '';
            }
            if (!target) return;

            const splitActive = isPcSplitActive();
            document.querySelectorAll('#ranking-list .ranking-item[data-store], #pinned-list .ranking-item[data-store], #preopen-ranking-list .ranking-item[data-store]').forEach(el => {
                el.classList.toggle('is-inspector-selected', splitActive && el.getAttribute('data-store') === selectedInspectorStore);
            });

            if (_prevRenderedInspectorStore && _prevRenderedInspectorStore !== selectedInspectorStore && !_prefersReducedMotion()) {
                inspector.classList.remove('is-switching-store');
                void inspector.offsetWidth;
                inspector.classList.add('is-switching-store');
                if (inspector._anSwapTimer) clearTimeout(inspector._anSwapTimer);
                inspector._anSwapTimer = setTimeout(() => {
                    inspector.classList.remove('is-switching-store');
                }, 185);
            }
            _prevRenderedInspectorStore = selectedInspectorStore;

            const bInfo = detectBrandInfo(target);
            const fullTitle = bInfo.fullDisplayTitle;
            const areaLabel = bInfo.areaLabel || '';
            const w = Math.max(0, Number(target.women || 0));
            const m = Math.max(0, Number(target.men || 0));
            const tot = w + m;
            // 0:0 (closed / pre-open) → both bars 0% (no fake 50:50 split)
            const wPct = tot > 0 ? Math.round((w / tot) * 100) : 0;
            const mPct = tot > 0 ? (100 - wPct) : 0;
            const isWomenView = !IS_STAFF && currentAudience === 'women';
            const isLight = document.body.classList.contains('theme-light');
            const hasWaitEstInsp = Boolean(target.wait_estimate && (target.wait_estimate.est_wait_men_min != null || target.wait_estimate.est_men_wait_groups != null));
            const waitM = hasWaitEstInsp ? Math.max(0, Number(target.wait_estimate.est_wait_men_min || 0)) : 0;

            const isJisPosInsp = ((target.source_kind === 'jis_pos') || Boolean(target.has_jis_pos) || String(target.source || '').toLowerCase() === 'jis') && (target.jis_wait_m_grp != null);
            const jisWaitGrpInsp = isJisPosInsp ? Math.max(0, Number(target.jis_wait_m_grp)) : 0;
            let statusLabel = '入店人数を集計中';
            let statusCls = 'is-ok';
            if (tot === 0) {
                if (target.is_open_now) {
                    statusLabel = '営業中（0 : 0）';
                    statusCls = 'is-ok';
                } else {
                    statusLabel = '営業時間外';
                    statusCls = 'is-wait is-closed';
                }
            } else if (isWomenView) {
                if (m >= 4 && m >= w) {
                    statusLabel = '女性待ち0・即案内圏';
                    statusCls = 'is-ok';
                } else if (m >= 4 && wPct <= 62) {
                    statusLabel = '案内スムーズ（待ちほぼ0）';
                    statusCls = 'is-ok';
                } else {
                    statusLabel = '女性組がやや多め';
                    statusCls = 'is-wait';
                }
            } else if (isJisPosInsp) {
                statusLabel = jisWaitGrpInsp === 0 ? 'いま待ち0組（公式POS実測）' : `男性待ち${jisWaitGrpInsp}組（公式POS実測）`;
                statusCls = jisWaitGrpInsp === 0 ? 'is-ok' : 'is-wait';
            } else if (hasWaitEstInsp && waitM > 0) {
                statusLabel = `やや混雑（男性待ち約${waitM}分）`;
                statusCls = 'is-wait';
            } else if (w === 0 && m > 0) {
                statusLabel = '男性先行中（女性来店待ち）';
                statusCls = 'is-wait';
            } else if (hasWaitEstInsp) {
                statusLabel = '即相席圏（推定待ち0分）';
                statusCls = 'is-ok';
            } else {
                statusLabel = w >= m ? '女性優位・案内目安算出中' : '入店人数を集計中';
                statusCls = w >= m ? 'is-ok' : 'is-wait';
            }

            const inspHrs = target.spec_hours_short || target.today_hours_label || '';
            const inspPrice = isWomenView
                ? (target.is_flat_rate ? ((target.spec_price_short || '').split(/[｜|]/)[1] || '女性定額').trim() : '女性チャージ0円・飲み放題無料')
                : ((target.spec_price_short || '').split(/[（(｜|]/)[0] || '').trim();
            const inspSubParts = [];
            if (inspHrs) inspSubParts.push(inspHrs);
            if (inspPrice) inspSubParts.push(inspPrice);
            let summaryText = inspSubParts.length > 0 ? inspSubParts.join(' ・ ') : buildCleanMinimalHumanLine(target, isWomenView);
            if (target.core_time_short && !inspSubParts.length) {
                summaryText += `（狙い目 ${target.core_time_short}）`;
            }

            const fc = target.forecast_60m || null;
            const hasPred = Boolean(fc && typeof fc.pred_60m_women === 'number' && Number.isFinite(fc.pred_60m_women));
            const predW = hasPred ? Math.max(0, Math.round(fc.pred_60m_women)) : null;
            const cached = clientAnalysisCache[target.name];
            let curvePoints = [];
            let curveLabel = '';
            let curveRight = '';
            let isForecastSpark = false;
            const hasUsual = typeof target.usual_women === 'number' && Number.isFinite(target.usual_women) && target.usual_women > 0;

            if (cached && cached.data && cached.data.hourly) {
                const dayKeys = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
                const dKey = dayKeys[getJstBusinessDayIndex()];
                const dayMap = (cached.data.hourly_by_weekday && cached.data.hourly_by_weekday[dKey]) || cached.data.hourly || {};
                const slotHours = [19, 20, 21, 22, 23, 0, 1];
                curvePoints = slotHours.map(h => Math.max(0, Number(dayMap[h] || 0)));
                const maxSlotVal = Math.max(...curvePoints);
                const maxIdx = curvePoints.indexOf(maxSlotVal);
                const peakHour = slotHours[maxIdx >= 0 ? maxIdx : 3];
                if (maxSlotVal > 0) {
                    curveLabel = '同曜日の女性推移（19時〜翌1時）';
                    curveRight = `ピーク目安 ${peakHour}時頃（約${Math.round(maxSlotVal)}名）`;
                } else if (hasUsual && hasPred && tot > 0) {
                    curveLabel = 'いま〜60分後の女性人数見通し';
                    curvePoints = [Math.max(0, target.usual_women), w, predW];
                    isForecastSpark = true;
                    const diff60 = predW - w;
                    const diffStr = diff60 > 0 ? `+${diff60}` : (diff60 < 0 ? `${diff60}` : '横ばい');
                    curveRight = `60分後予測 約${predW}名（${diffStr}）`;
                } else {
                    curveLabel = 'いま〜60分後の女性人数見通し';
                    curvePoints = [];
                    curveRight = hasPred ? `60分後予測 約${predW}名` : '';
                }
            } else {
                // Measured-only sparkline: requires both usual_women and pred_60m_women (no synthetic lead-in point)
                curveLabel = 'いま〜60分後の女性人数見通し';
                if (hasUsual && hasPred && tot > 0) {
                    curvePoints = [Math.max(0, target.usual_women), w, predW];
                    isForecastSpark = true;
                } else {
                    curvePoints = [];
                }
                if (tot === 0) {
                    curveRight = '営業開始後に予測を表示';
                } else if (hasPred) {
                    const diff60 = predW - w;
                    const diffStr = diff60 > 0 ? `+${diff60}` : (diff60 < 0 ? `${diff60}` : '横ばい');
                    curveRight = `60分後予測 約${predW}名（${diffStr}）`;
                } else {
                    curveRight = '';
                }
            }

            const allPool = (window.lastData && Array.isArray(window.lastData.ranking)) ? window.lastData.ranking : list;
            let altCandidates = allPool.filter(s => s && s.name && s.name !== target.name && bInfo.areaLabel && detectBrandInfo(s).areaLabel === bInfo.areaLabel);
            if (altCandidates.length === 0) {
                altCandidates = allPool.filter(s => s && s.name && s.name !== target.name && target.region && s.region === target.region);
            }
            altCandidates.sort((a, b) => {
                if (isWomenView) {
                    return ((b.men || 0) - (b.women || 0)) - ((a.men || 0) - (a.women || 0));
                }
                return ((b.women || 0) - (a.women || 0)) || ((a.men || 0) - (b.men || 0));
            });
            const altStore = altCandidates[0] || null;
            let hopHtml = '';
            if (altStore) {
                const altBrand = detectBrandInfo(altStore);
                const altW = Math.max(0, Number(altStore.women || 0));
                const altM = Math.max(0, Number(altStore.men || 0));
                const hopKicker = bInfo.areaLabel && altBrand.areaLabel === bInfo.areaLabel
                    ? `${escapeHtml(bInfo.areaLabel)}エリアの比較・移動候補`
                    : '同エリア圏の比較候補';
                hopHtml = `
                    <div class="cmi-hop-box">
                        <div style="min-width:0;">
                            <div class="cmi-hop-kicker">${hopKicker}</div>
                            <div class="cmi-hop-name">${escapeHtml(altBrand.fullDisplayTitle)} <span class="u-nowrap">（女性${altW}・男性${altM}）</span></div>
                        </div>
                        <button type="button" class="cmi-hop-btn" data-hop-target="1">切替 ›</button>
                    </div>
                `;
            }

            const officialUrl = getOfficialBrandUrl(bInfo.code, target.name);
            const detailSlug = (target.region !== 'Korea' && String(target.name || '').indexOf('ソウル') === -1)
                ? (getStoreSlug(target.name) || '')
                : '';

            // Auto-warm hourly analysis for selected PC inspector store so embedded chart renders without opening a modal
            if ((!cached || (Date.now() - cached.fetchedAt >= CLIENT_CACHE_TTL)) && isPcSplitActive() && !_pcInspectorInFlight[target.name]) {
                _pcInspectorInFlight[target.name] = true;
                fetch('/api/analysis/' + encodeURIComponent(target.name))
                    .then(r => r.ok ? r.json() : null)
                    .then(d => {
                        delete _pcInspectorInFlight[target.name];
                        if (d && !d.error) {
                            clientAnalysisCache[target.name] = { data: d, fetchedAt: Date.now() };
                            if (selectedInspectorStore === target.name && isPcSplitActive()) {
                                syncPcInspector(lastInspectorVisibleStores);
                            }
                        }
                    })
                    .catch(() => { delete _pcInspectorInFlight[target.name]; });
            }

            // Build embedded Hourly x Weekday Dual-Bar Chart directly inside PC Right Inspector
            const dayDefs = [
                ['Mon', '月'], ['Tue', '火'], ['Wed', '水'], ['Thu', '木'],
                ['Fri', '金'], ['Sat', '土'], ['Sun', '日']
            ];
            const defaultDayKey = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'][getJstBusinessDayIndex()];
            const activeInspDay = _pcInspectorSelectedDay || defaultDayKey;
            const nowJstHr = getJstHour();
            let inspChartHtml = '';
            let renderedHourlyBars = false;
            if (cached && cached.data && (cached.data.hourly_by_weekday || cached.data.hourly)) {
                const wMap = (cached.data.hourly_by_weekday && cached.data.hourly_by_weekday[activeInspDay]) || cached.data.hourly || {};
                const mMap = (cached.data.hourly_men_by_weekday && cached.data.hourly_men_by_weekday[activeInspDay]) || cached.data.hourly_men || {};
                const hrs = [18, 19, 20, 21, 22, 23, 0, 1, 2, 3];
                const barRows = hrs.map(h => [h, Math.max(0, Number(wMap[h] || 0)), Math.max(0, Number(mMap[h] || 0))]);
                const hasAnyHourlyData = barRows.some(r => r[1] > 0 || r[2] > 0);
                if (hasAnyHourlyData) {
                    renderedHourlyBars = true;
                    const maxBar = Math.max(...barRows.map(r => Math.max(r[1], r[2])), 20);
                    const barsHtml = barRows.map(([h, fw, fm]) => {
                        const totH = fw + fm;
                        const pctTxt = totH > 0 ? `${Math.round((fw / totH) * 100)}%` : '-';
                        const fPx = fw > 0 ? Math.max(4, Math.round((fw / maxBar) * 66)) : 2;
                        const mPx = fm > 0 ? Math.max(4, Math.round((fm / maxBar) * 66)) : 2;
                        const isCur = h === nowJstHr;
                        return `<div class="cmi-hbar-col${isCur ? ' is-now' : ''}">
                            <span class="cmi-hbar-pct">${pctTxt}</span>
                            <div class="cmi-hbar-pair">
                                <span class="cmi-hbar-w" style="height:${fPx}px"></span>
                                <span class="cmi-hbar-m" style="height:${mPx}px"></span>
                            </div>
                            <span class="cmi-hbar-hr">${h}時</span>
                        </div>`;
                    }).join('');
                    const dayBtnsHtml = dayDefs.map(([dk, dl]) =>
                        `<button type="button" class="cmi-day-btn${activeInspDay === dk ? ' active' : ''}" data-insp-day="${dk}">${dl}</button>`
                    ).join('');
                    inspChartHtml = `
                        <div class="cmi-embedded-chart">
                            <div class="cmi-echart-head">
                                <span class="cmi-echart-title">時間帯別・曜日別の混雑推移</span>
                                <div class="cmi-day-strip">${dayBtnsHtml}</div>
                            </div>
                            <div class="cmi-hbar-grid">${barsHtml}</div>
                            <div class="cmi-echart-foot">
                                <span class="cmi-echart-legend"><i class="is-w"></i>女性 <i class="is-m"></i>男性</span>
                                <span>${escapeHtml(target.core_time_short ? '狙い目 ' + target.core_time_short : (curveRight || '実測平均'))}</span>
                            </div>
                        </div>
                    `;
                }
            }
            if (!renderedHourlyBars) {
                const sparkSvg = (Array.isArray(curvePoints) && curvePoints.length >= 2)
                    ? _buildInspectorSparklineSvg(curvePoints, isLight, { forecastTail: isForecastSpark })
                    : '';
                const emptyMsg = cached ? '時間帯別の統計ログを蓄積中です' : '時間帯データを読み込み中...';
                inspChartHtml = `
                    <div class="cmi-curve-wrap">
                        <div class="cmi-curve-head">
                            <span class="cmi-curve-lbl">${escapeHtml(curveLabel)}</span>
                            <span class="cmi-curve-val">${escapeHtml(curveRight)}</span>
                        </div>
                        ${sparkSvg || `<p class="cmi-curve-pending cmi-curve-val" style="margin:6px 0 0;">${emptyMsg}</p>`}
                    </div>
                `;
            }

            const fcPct = (fc && fc.pred_60m_wpct != null && Number.isFinite(Number(fc.pred_60m_wpct))) ? `${Math.round(Number(fc.pred_60m_wpct))}%` : null;
            const fcSub = fcPct
                ? `女${Math.round(Number(fc.pred_60m_women || 0))} : 男${Math.round(Number(fc.pred_60m_men || 0))}`
                : (tot === 0 ? '営業開始後に算出' : '6名以上で算出');
            const wDiff15 = Number(target.women_diff || 0);
            const mDiff15 = Number(target.men_diff || 0);
            const deltaChip = (wDiff15 > 0 || mDiff15 > 0)
                ? `<span class="cmi-delta-pill">直近15分 ${wDiff15 > 0 ? '女+' + wDiff15 : ''}${wDiff15 > 0 && mDiff15 > 0 ? ' / ' : ''}${mDiff15 > 0 ? '男+' + mDiff15 : ''}</span>`
                : '';

            inspector.innerHTML = `
                <div>
                    <div class="cmi-top-row">
                        <span class="cmi-status-pill ${statusCls}">${escapeHtml(statusLabel)}</span>
                        <span class="cmi-area-pill">${escapeHtml(areaLabel ? areaLabel + 'エリア' : '')}</span>
                    </div>
                    <div class="cmi-title-row">
                        <h3 class="cmi-title">${escapeHtml(fullTitle)}</h3>
                        ${deltaChip}
                    </div>
                    <p class="cmi-summary">${escapeHtml(summaryText)}</p>
                    <div class="cmi-slim-duo">
                        <div class="cmi-metrics-box">
                            <div class="cmi-counts-row">
                                <div class="cmi-counts-pair">
                                    <div>
                                        <div class="cmi-count-lbl">女性</div>
                                        <div class="cmi-count-val is-w"><span class="cmi-num">${w}</span><span class="cmi-count-unit">名</span></div>
                                    </div>
                                    <div>
                                        <div class="cmi-count-lbl">男性</div>
                                        <div class="cmi-count-val is-m"><span class="cmi-num">${m}</span><span class="cmi-count-unit">名</span></div>
                                    </div>
                                </div>
                                <div style="text-align:right;">
                                    <div class="cmi-count-lbl">${isWomenView ? '男性比' : '女性比'}</div>
                                    <div class="cmi-curve-val cmi-ratio-big">${tot === 0 ? '時間外' : (tot < 10 ? '参考値' : `${isWomenView ? mPct : wPct}%`)}</div>
                                </div>
                            </div>
                            <div class="cmi-ratio-bar${tot === 0 ? ' is-empty' : ''}">
                                <div class="cmi-bar-w" style="width:${tot > 0 ? wPct : 0}%;"></div>
                                <div class="cmi-bar-m" style="width:${tot > 0 ? mPct : 0}%;"></div>
                            </div>
                        </div>
                        <div class="cmi-forecast-mini">
                            <div class="cmi-count-lbl">60分後予測</div>
                            <div class="cmi-fc-main">${fcPct ? escapeHtml(fcPct) : '集計中'}</div>
                            <div class="cmi-fc-sub">${escapeHtml(fcSub)}</div>
                        </div>
                    </div>
                    ${inspChartHtml}
                    ${hopHtml}
                </div>
                <div class="cmi-actions cmi-actions-compact">
                    ${detailSlug
                        ? `<a href="/store/${escapeHtml(detailSlug)}" class="cmi-store-page-link is-apple-primary-cta" data-cushion="1">料金・店舗詳細を見る ›</a>`
                        : `<button type="button" class="cmi-secondary-btn is-apple-primary-cta">詳細ログを見る ›</button>`}
                    <div class="cmi-actions-subrow">
                        <a href="${escapeHtml(officialUrl)}" target="_blank" rel="noopener noreferrer" class="cmi-primary-cta is-apple-tonal-btn">公式サイト ${UI_SVG_ARROW_NE}</a>
                        <button type="button" class="cmi-line-consult-btn is-apple-tonal-btn">${escapeHtml(_lineConsultCtaLabelForAudience())}</button>
                    </div>
                </div>
            `;

            inspector.querySelectorAll('[data-insp-day]').forEach(btn => {
                btn.onclick = (ev) => {
                    ev.stopPropagation();
                    _pcInspectorSelectedDay = btn.getAttribute('data-insp-day') || '';
                    syncPcInspector(lastInspectorVisibleStores);
                };
            });

            const curTs = (window.lastData && window.lastData.timestamp) || '';
            if (
                _prevInspectorSnapshot.storeName === target.name &&
                _prevInspectorSnapshot.ts &&
                curTs &&
                curTs !== _prevInspectorSnapshot.ts
            ) {
                if (w !== _prevInspectorSnapshot.w) {
                    _animateOdometerCount(inspector.querySelector('.cmi-count-val.is-w .cmi-num'), _prevInspectorSnapshot.w, w);
                }
                if (m !== _prevInspectorSnapshot.m) {
                    _animateOdometerCount(inspector.querySelector('.cmi-count-val.is-m .cmi-num'), _prevInspectorSnapshot.m, m);
                }
            }
            _prevInspectorSnapshot = { storeName: target.name, w, m, ts: curTs };

            const hopBtn = inspector.querySelector('.cmi-hop-btn');
            if (hopBtn && altStore) {
                hopBtn.onclick = () => handleStoreCardClick(altStore.name);
            }
            const officialCta = inspector.querySelector('.cmi-primary-cta');
            if (officialCta) {
                officialCta.onclick = () => trackEvent('official_click', target.name);
            }
            const lineConsultCta = inspector.querySelector('.cmi-line-consult-btn');
            if (lineConsultCta) {
                lineConsultCta.onclick = () => shareStoreStatus(target.name, 'line');
            }
            const detailBtn = inspector.querySelector('.cmi-secondary-btn');
            if (detailBtn) {
                detailBtn.onclick = () => openModal(target.name);
            }
        }

        function refreshPcInspectorTheme() {
            if (IS_STAFF) return;
            const list = (Array.isArray(lastInspectorVisibleStores) && lastInspectorVisibleStores.length > 0)
                ? lastInspectorVisibleStores
                : ((window.lastData && window.lastData.ranking) || []);
            if (list.length > 0) {
                syncPcInspector(list);
            }
        }

        let _lastHandledCardClickKey = '';
        let _lastHandledCardClickAt = 0;

        function handleStoreCardClick(storeName) {
            const key = String(storeName || '').trim();
            if (!key) return;
            const nowPerf = (typeof performance !== 'undefined' && typeof performance.now === 'function') ? performance.now() : Date.now();
            if (_lastHandledCardClickKey === key && (nowPerf - _lastHandledCardClickAt) < 40) {
                return;
            }
            _lastHandledCardClickKey = key;
            _lastHandledCardClickAt = nowPerf;

            if (!IS_STAFF) {
                _openedDistinctStores.add(key);
                if (_openedDistinctStores.size >= 2) {
                    try { localStorage.setItem('aiseki_high_intent', '1'); } catch (e) {}
                }
            }
            if (isPcSplitActive()) {
                const wasAlreadySelected = (selectedInspectorStore === key && _prevRenderedInspectorStore === key);
                if (wasAlreadySelected) {
                    openModal(key);
                    return;
                }
                selectedInspectorStore = key;
                if (!IS_STAFF && pinnedStores.includes(key)) {
                    lastPinnedStoreName = key;
                    syncPinWatchPromptUI(key);
                }
                trackEvent('store_open', key);
                const list = (Array.isArray(lastInspectorVisibleStores) && lastInspectorVisibleStores.length > 0)
                    ? lastInspectorVisibleStores
                    : _orderStoresForInitialInspector(window.lastData || { ranking: [] });
                syncPcInspector(list);

                const cached = clientAnalysisCache[key];
                if (!cached || (Date.now() - cached.fetchedAt >= CLIENT_CACHE_TTL)) {
                    fetch('/api/analysis/' + encodeURIComponent(key))
                        .then(r => r.ok ? r.json() : null)
                        .then(d => {
                            if (d && !d.error) {
                                clientAnalysisCache[key] = { data: d, fetchedAt: Date.now() };
                                if (selectedInspectorStore === key) {
                                    syncPcInspector(lastInspectorVisibleStores);
                                }
                            }
                        })
                        .catch(() => {});
                }
                return;
            }
            openModal(key);
        }
        window.handleStoreCardClick = handleStoreCardClick;
        window.toggleDayNightTheme = toggleDayNightTheme;

        window.addEventListener('resize', () => {
            if (_inspectorResizeTimer) clearTimeout(_inspectorResizeTimer);
            _inspectorResizeTimer = setTimeout(() => {
                if (isPcSplitActive()) {
                    refreshPcInspectorTheme();
                }
            }, 140);
        });

        // --- Analysis Modal Logic ---
        let dailyChartInstance = null;
        let weekdayAnalysisChartInstance = null;
        let hourlyWeekdayChartInstance = null;
        let currentAnalysisData = null;
        let allDates = [];
        let visibleDateCount = 7;
        let currentData = null;

        // Modal generation counter + AbortController: rapid A→B switching must never let stale A responses overwrite B
        let _modalGen = 0;
        let _modalAbort = null;

        function _beginModalGeneration() {
            if (_modalAbort) {
                try { _modalAbort.abort(); } catch (e) {}
            }
            _modalAbort = (typeof AbortController === 'function') ? new AbortController() : null;
            _modalGen += 1;
            return _modalGen;
        }

        function _isModalGenCurrent(gen) {
            return gen === _modalGen;
        }

        function renderModalQuickSpecBar(storeName) {
            const box = document.getElementById('modal-quick-spec-bar');
            if (!box) return;
            if (IS_STAFF) {
                box.classList.add('hidden');
                box.textContent = '';
                return;
            }
            const list = (window.lastData && Array.isArray(window.lastData.ranking))
                ? window.lastData.ranking
                : ((window.INITIAL_STATUS_DATA && Array.isArray(window.INITIAL_STATUS_DATA.ranking)) ? window.INITIAL_STATUS_DATA.ranking : []);
            const store = list.find(s => s && s.name === storeName) || null;
            if (!store) {
                box.classList.add('hidden');
                box.textContent = '';
                return;
            }
            const priceShort = store.spec_price_short || '';
            const hrsShort = store.today_hours_label || store.spec_hours_short || '';
            const ageShort = (store.spec_age_short && !String(store.spec_age_short).includes('収集中')) ? store.spec_age_short : '';
            const mapHref = safeHttpUrl(store.map_url);
            const detailSlug = (String(storeName || '').indexOf('ソウル') === -1) ? getStoreSlug(storeName) : '';

            if (!priceShort && !hrsShort && !mapHref) {
                box.classList.add('hidden');
                box.textContent = '';
                return;
            }

            box.textContent = '';
            const topRow = document.createElement('div');
            topRow.className = 'mqs-primary-row';

            const priceEl = document.createElement('span');
            priceEl.className = 'mqs-price-text';
            priceEl.textContent = priceShort.replace(/｜/g, ' ・ ') || (hrsShort ? `本日 ${hrsShort}` : storeName);
            topRow.appendChild(priceEl);

            const actionWrap = document.createElement('div');
            actionWrap.className = 'mqs-actions';
            if (mapHref) {
                const mapBtn = document.createElement('a');
                mapBtn.className = 'mqs-action-pill is-map';
                mapBtn.href = mapHref;
                mapBtn.target = '_blank';
                mapBtn.rel = 'noopener noreferrer';
                mapBtn.textContent = 'Googleマップ';
                actionWrap.appendChild(mapBtn);
            }
            const priceBtn = document.createElement('a');
            priceBtn.className = 'mqs-action-pill';
            priceBtn.href = detailSlug ? `/store/${detailSlug}#store-nearby-rivals-section` : '/price-comparison';
            priceBtn.textContent = '料金・近隣詳細';
            priceBtn.setAttribute('data-cushion', '1');
            actionWrap.appendChild(priceBtn);
            topRow.appendChild(actionWrap);
            box.appendChild(topRow);

            const metaItems = [];
            if (priceShort && hrsShort) metaItems.push(`本日 ${hrsShort}`);
            if (ageShort) metaItems.push(ageShort);
            if (metaItems.length > 0) {
                const metaRow = document.createElement('div');
                metaRow.className = 'mqs-meta-row mqs-meta-chips';
                metaItems.forEach(txt => {
                    const chip = document.createElement('span');
                    chip.className = 'mqs-meta-chip';
                    chip.textContent = txt;
                    metaRow.appendChild(chip);
                });
                box.appendChild(metaRow);
            }

            // Same-area nearby rival stores quick-hop strip right inside bottom sheet
            const curArea = (detectBrandInfo(store).areaLabel || '');
            if (curArea) {
                const rivals = list.filter(s => s && s.name !== storeName && (detectBrandInfo(s).areaLabel || '') === curArea && ((s.women || 0) + (s.men || 0) > 0))
                    .sort((a, b) => currentAudience === 'women'
                        ? (evaluateLadiesStoreJs(b).score - evaluateLadiesStoreJs(a).score)
                        : ((b.women || 0) - (a.women || 0)))
                    .slice(0, 3);
                if (rivals.length > 0) {
                    const hopWrap = document.createElement('div');
                    hopWrap.className = 'mqs-rival-hop-row';
                    const hopLbl = document.createElement('span');
                    hopLbl.className = 'mqs-rival-lbl';
                    hopLbl.textContent = `${curArea}の他店:`;
                    hopWrap.appendChild(hopLbl);
                    rivals.forEach(rv => {
                        const rb = detectBrandInfo(rv);
                        const shortLabel = rb.code === 'オリエンタルラウンジ' ? rb.cleanName : rb.fullDisplayTitle;
                        const btn = document.createElement('button');
                        btn.type = 'button';
                        btn.className = 'mqs-rival-pill mqs-rival-chip';
                        btn.textContent = `${shortLabel}（女${rv.women || 0}・男${rv.men || 0}）`;
                        btn.addEventListener('click', () => openModal(rv.name));
                        hopWrap.appendChild(btn);
                    });
                    box.appendChild(hopWrap);
                }
            }
            box.classList.remove('hidden');
        }

        async function openModal(storeName) {
            loadChartJs(); // Pre-trigger Chart.js download in parallel with data fetch
            if (_analysisSheetCloseTimer) {
                clearTimeout(_analysisSheetCloseTimer);
                _analysisSheetCloseTimer = null;
            }
            const prevModalStore = currentModalStoreName;
            const gen = _beginModalGeneration();
            const signal = _modalAbort ? _modalAbort.signal : undefined;
            currentModalStoreName = storeName;
            if (!IS_STAFF && storeName) {
                _openedDistinctStores.add(storeName);
                if (_openedDistinctStores.size >= 2) {
                    try { localStorage.setItem('aiseki_high_intent', '1'); } catch (e) {}
                }
            }
            trackEvent('store_open', storeName);
            const modal = document.getElementById('analysis-modal');
            const modalContent = modal.querySelector('.modal-content');
            const wasModalAlreadyOpen = Boolean(
                modal &&
                !modal.classList.contains('hidden') &&
                !modal.classList.contains('is-sheet-closing')
            );
            modal.classList.remove('is-sheet-closing', 'is-sheet-dragging');
            modal.style.backgroundColor = '';
            if (modalContent) modalContent.style.transform = '';
            if (wasModalAlreadyOpen && prevModalStore && prevModalStore !== storeName && !_prefersReducedMotion()) {
                modal.classList.remove('is-switching-store');
                void modal.offsetWidth;
                modal.classList.add('is-switching-store');
                if (modal._anSwapTimer) clearTimeout(modal._anSwapTimer);
                modal._anSwapTimer = setTimeout(() => {
                    modal.classList.remove('is-switching-store');
                }, 185);
            }
            const title = document.getElementById('modal-store-name');
            const banner = document.getElementById('live-comparison-banner');
            const bInfo = detectBrandInfo(storeName);

            renderModalQuickSpecBar(storeName);
            syncModalWatchUI(storeName);

            const officialUrl = getOfficialBrandUrl(bInfo.code, storeName);
            const officialLinkEl = document.getElementById('modal-official-link');
            if (officialLinkEl) officialLinkEl.href = officialUrl;
            const topShareActionsEl = document.getElementById('modal-top-share-actions') || document.querySelector('.modal-top-share-actions');
            if (topShareActionsEl) topShareActionsEl.classList.add('hidden');
            const topOfficialLinkEl = document.getElementById('modal-top-official-link');
            if (topOfficialLinkEl) topOfficialLinkEl.href = officialUrl;
            const modalStoreDetailEl = document.getElementById('modal-store-detail-link');
            if (modalStoreDetailEl) {
                const detailSlug = (String(storeName || '').indexOf('ソウル') === -1) ? getStoreSlug(storeName) : '';
                if (detailSlug) {
                    modalStoreDetailEl.href = '/store/' + encodeURIComponent(detailSlug);
                    // 主役CTAの2段構成（タイトル＋サブ／右端ピル）を保証（textContent 経由で XSS 安全）
                    let ctaTitleEl = modalStoreDetailEl.querySelector('.modal-store-cta-title');
                    let ctaSubEl = modalStoreDetailEl.querySelector('.modal-store-cta-sub');
                    if (!ctaTitleEl) {
                        modalStoreDetailEl.textContent = '';
                        const mainEl = document.createElement('span');
                        mainEl.className = 'modal-store-cta-main';
                        ctaTitleEl = document.createElement('span');
                        ctaTitleEl.className = 'modal-store-cta-title';
                        ctaSubEl = document.createElement('span');
                        ctaSubEl.className = 'modal-store-cta-sub';
                        mainEl.appendChild(ctaTitleEl);
                        mainEl.appendChild(ctaSubEl);
                        const pillEl = document.createElement('span');
                        pillEl.className = 'modal-store-cta-pill';
                        pillEl.setAttribute('aria-hidden', 'true');
                        pillEl.textContent = '詳細を見る ›';
                        modalStoreDetailEl.appendChild(mainEl);
                        modalStoreDetailEl.appendChild(pillEl);
                    }
                    ctaTitleEl.textContent = '料金・店舗詳細を見る ›';
                    if (ctaSubEl) ctaSubEl.textContent = '料金システム・近隣比較・2軒目マップ';
                    modalStoreDetailEl.classList.remove('hidden');
                } else {
                    modalStoreDetailEl.classList.add('hidden');
                }
            }
            renderModalPrSlot(storeName);
            renderModalMoatForecast(storeName);
            if (shouldShowEvents() && !_eventsFetched) {
                loadEvents().then(() => {
                    if (currentModalStoreName === storeName) renderModalEvents(storeName);
                });
            }
            renderModalEvents(storeName);
            renderModalCrowdVotes(storeName);
            renderModalSecondVenues(storeName, gen);

            modal.classList.remove('hidden');
            activateModalA11y('analysis-modal');
            if (modalContent) modalContent.scrollTop = 0;

            // Check frontend cache first for instant (0ms) display
            const cached = clientAnalysisCache[storeName];
            if (cached && (Date.now() - cached.fetchedAt < CLIENT_CACHE_TTL)) {
                title.textContent = bInfo.fullDisplayTitle;
                currentAnalysisData = cached.data;
                await renderCharts(cached.data);
                return;
            }

            title.textContent = bInfo.fullDisplayTitle + " 読み込み中...";
            renderLiveComparisonBanner({ store_name: storeName });

            try {
                const response = await fetch('/api/analysis/' + encodeURIComponent(storeName), signal ? { signal } : undefined);
                if (!_isModalGenCurrent(gen)) return;
                if (!response.ok) throw new Error(`HTTP ${response.status}`);
                const data = await response.json();
                if (!_isModalGenCurrent(gen)) return;

                if (data.error) {
                    title.textContent = "Error: " + data.error;
                    return;
                }

                clientAnalysisCache[storeName] = { data: data, fetchedAt: Date.now() };
                title.textContent = bInfo.fullDisplayTitle;
                currentAnalysisData = data;
                await renderCharts(data);

            } catch (e) {
                if (!_isModalGenCurrent(gen) || (e && e.name === 'AbortError')) return;
                console.error(e);
                title.textContent = "データの取得に失敗しました";
            }
        }

        function _destroyModalCharts() {
            if (dailyChartInstance) { dailyChartInstance.destroy(); dailyChartInstance = null; }
            if (weekdayAnalysisChartInstance) { weekdayAnalysisChartInstance.destroy(); weekdayAnalysisChartInstance = null; }
            if (hourlyWeekdayChartInstance) { hourlyWeekdayChartInstance.destroy(); hourlyWeekdayChartInstance = null; }
            currentAnalysisData = null;
        }

        function closeModal(opts) {
            // Abort in-flight analysis fetch and invalidate pending async renders for the closed store
            _beginModalGeneration();
            if (_modalAbort) {
                try { _modalAbort.abort(); } catch (e) {}
                _modalAbort = null;
            }
            const modal = document.getElementById('analysis-modal');
            const mc = modal ? modal.querySelector('.modal-content') : null;
            const useSheetSlideOut = Boolean(
                modal &&
                !modal.classList.contains('hidden') &&
                !modal.classList.contains('is-sheet-closing') &&
                window.innerWidth <= 768 &&
                !_prefersReducedMotion() &&
                !(opts && opts.immediate)
            );
            if (useSheetSlideOut) {
                modal.classList.remove('is-sheet-dragging', 'is-switching-store');
                modal.style.backgroundColor = '';
                modal.classList.add('is-sheet-closing');
                deactivateModalA11y('analysis-modal');
                if (!IS_STAFF) {
                    checkPwaBannerVisibility();
                }
                if (_analysisSheetCloseTimer) clearTimeout(_analysisSheetCloseTimer);
                _analysisSheetCloseTimer = setTimeout(() => {
                    _analysisSheetCloseTimer = null;
                    modal.classList.add('hidden');
                    modal.classList.remove('is-sheet-closing');
                    if (mc) mc.style.transform = '';
                    deactivateModalA11y('analysis-modal');
                    _destroyModalCharts();
                }, 160);
            } else {
                if (_analysisSheetCloseTimer) {
                    clearTimeout(_analysisSheetCloseTimer);
                    _analysisSheetCloseTimer = null;
                }
                if (modal) {
                    modal.classList.remove('is-sheet-closing', 'is-sheet-dragging', 'is-switching-store');
                    modal.style.backgroundColor = '';
                    modal.classList.add('hidden');
                }
                if (mc) mc.style.transform = '';
                deactivateModalA11y('analysis-modal');
                if (!IS_STAFF) {
                    checkPwaBannerVisibility();
                }
                _destroyModalCharts();
            }
        }

        // --- Live User Crowd Votes (UGC) & Store-Pinpoint 2nd Venue Map Search (anchor from store_master.json) ---
        function getFullBrandStoreQuery(bInfo) {
            const brandFull = bInfo.code === 'OLG' ? 'オリエンタルラウンジ' : bInfo.code;
            return `${brandFull}${bInfo.cleanName} ${bInfo.areaLabel || ''}`.trim();
        }

        // --- 2nd Venue Guide & Smart Fallback (No GCP Paid API, Free Web Intent Only) ---
        let secondVenuesMasterCache = null;
        let currentModalSecondVenues = [];
        let currentModalSecondTips = [];
        let currentModalSecondTimingRules = [];
        let currentSecondActiveTab = 'all';

        async function fetchSecondVenuesMaster() {
            if (secondVenuesMasterCache) return secondVenuesMasterCache;
            try {
                const res = await fetch('/static/second_venues.json');
                if (res.ok) {
                    secondVenuesMasterCache = await res.json();
                    return secondVenuesMasterCache;
                }
            } catch (err) {
                console.warn('[second_venues] Failed to load static/second_venues.json:', err);
            }
            return { venues_by_area: {}, situation_tips: [], timing_rules: [] };
        }

        function resolveAreaKeyForStore(storeName, masterInfo) {
            const s = String(storeName || '').trim();
            const sLower = s.toLowerCase();
            const combined = [
                s,
                (masterInfo && masterInfo.display_name) || '',
                (masterInfo && masterInfo.area_label) || '',
                (masterInfo && masterInfo.map_anchor) || ''
            ].join(' ');

            if (combined.includes('恵比寿') || sLower.includes('ebisu')) return 'ebisu';
            if (combined.includes('銀座') || combined.includes('有楽町') || sLower.includes('ginza')) return 'ginza';
            if (combined.includes('横浜') || sLower.includes('yokohama')) return 'yokohama';
            if (combined.includes('道頓堀') || combined.includes('難波') || combined.includes('なんば') || sLower.includes('namba')) return 'namba';
            if (combined.includes('心斎橋') || sLower.includes('shinsaibashi')) return 'shinsaibashi';
            if (combined.includes('梅田') || combined.includes('北新地') || sLower.includes('umeda')) return 'umeda';
            if (combined.includes('栄') || combined.includes('錦') || combined.includes('名古屋') || sLower.includes('sakae')) return 'sakae';
            if (combined.includes('天神') || combined.includes('大名') || combined.includes('中洲') || combined.includes('博多') || combined.includes('福岡') || sLower.includes('tenjin')) return 'tenjin';
            if (combined.includes('すすきの') || combined.includes('札幌') || sLower.includes('susukino')) return 'susukino';
            if (combined.includes('渋谷') || sLower.includes('shibuya')) return 'shibuya';
            if (combined.includes('新宿') || sLower.includes('shinjuku')) return 'shinjuku';
            return null;
        }

        function createFallbackSecondVenues(cleanName, storeAnchor) {
            return [
                {
                    id: `fallback-cafe-${cleanName}`,
                    name: `${cleanName}周辺の夜カフェ・スイーツ`,
                    category: 'cafe',
                    category_label: '夜カフェ',
                    walk_minutes: 3,
                    budget: '¥1,000〜¥2,000',
                    features: ['落ち着いた照明', '甘いもの・スイーツ', 'ゆったり会話'],
                    map_query: `${storeAnchor} 近く 夜カフェ スイーツ カフェバー`,
                    comment: '退店後の口直しや落ち着いた会話に最適。Googleマップで現在営業中の近くの夜カフェをワンタップ検索。'
                },
                {
                    id: `fallback-bar-${cleanName}`,
                    name: `${cleanName}周辺の隠れ家バー・バル`,
                    category: 'bar',
                    category_label: 'バー・バル',
                    walk_minutes: 4,
                    budget: '¥2,000〜¥4,000',
                    features: ['カウンター席あり', '落ち着いた大人の空間', 'サクッと1杯'],
                    map_query: `${storeAnchor} 近く 隠れ家バー ワインバル ダイニングバー`,
                    comment: '騒がしい店内から横並びのカウンターへ。距離を縮めたい時にすぐ見つかる周辺バー検索。'
                },
                {
                    id: `fallback-shisha-${cleanName}`,
                    name: `${cleanName}周辺のシーシャカフェ`,
                    category: 'shisha',
                    category_label: 'シーシャ',
                    walk_minutes: 3,
                    budget: '¥2,000〜¥3,000',
                    features: ['ソファ席', 'リラックス空間', 'お酒が弱くても安心'],
                    map_query: `${storeAnchor} 近く シーシャ カフェ ラウンジ`,
                    comment: 'ゆったりソファで深く語り合えるシーシャ。深夜営業の店舗を優先してマップ検索。'
                },
                {
                    id: `fallback-yokocho-${cleanName}`,
                    name: `${cleanName}周辺の横丁・大衆バル`,
                    category: 'yokocho',
                    category_label: '横丁',
                    walk_minutes: 3,
                    budget: '¥2,000〜¥3,500',
                    features: ['はしご酒', '賑やかで活気あり', 'カジュアル'],
                    map_query: `${storeAnchor} 近く 横丁 大衆バル 居酒屋`,
                    comment: 'もう1杯ワイワイ楽しく飲みたいときに。気軽に入れる周辺のバル・横丁をマップ検索。'
                }
            ];
        }

        async function renderModalSecondVenues(storeName, gen) {
            const modalGen = (typeof gen === 'number') ? gen : _modalGen;
            const headingEl = document.getElementById('modal-second-venue-heading');
            const cafeBtn = document.getElementById('modal-map-cafe-btn');
            const barBtn = document.getElementById('modal-map-bar-btn');
            const shishaBtn = document.getElementById('modal-map-shisha-btn');
            const yokochoBtn = document.getElementById('modal-map-yokocho-btn');
            const listEl = document.getElementById('modal-second-venue-list');
            if (!listEl) return;

            const bInfo = detectBrandInfo(storeName);
            const rawKey = String(storeName || '').trim();
            const master = getStoreMasterInfo(rawKey);
            const storeAnchor = (master && master.map_anchor) || getFullBrandStoreQuery(bInfo);
            const brandLabel = normalizePublicBrandLabel(bInfo.code, rawKey);
            const cleanName = bInfo.cleanName || '';
            const fullStoreHeading = (cleanName && cleanName !== brandLabel) ? `${brandLabel} ${cleanName}` : brandLabel;

            if (headingEl) {
                headingEl.textContent = `${fullStoreHeading} 近くの2軒目＆切り出しTips`;
            }

            // Quick footer map search links update
            if (cafeBtn) {
                cafeBtn.innerHTML = `夜カフェ検索 ${UI_SVG_ARROW_NE}`;
                cafeBtn.href = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(storeAnchor + ' 近く 夜カフェ スイーツ カフェバー')}`;
            }
            if (barBtn) {
                barBtn.innerHTML = `バー検索 ${UI_SVG_ARROW_NE}`;
                barBtn.href = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(storeAnchor + ' 近く 隠れ家バー ワインバル ダイニングバー')}`;
            }
            if (shishaBtn) {
                shishaBtn.href = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(storeAnchor + ' 近く シーシャ カフェ ラウンジ')}`;
            }
            if (yokochoBtn) {
                yokochoBtn.href = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(storeAnchor + ' 近く 横丁 大衆バル 居酒屋')}`;
            }

            // Fetch master data
            const masterData = await fetchSecondVenuesMaster();
            // Stale: user already switched/closed the modal while second_venues.json was loading
            if (!_isModalGenCurrent(modalGen)) return;
            const venuesByArea = masterData.venues_by_area || {};
            currentModalSecondTips = masterData.situation_tips || [];
            currentModalSecondTimingRules = masterData.timing_rules || [];

            const areaKey = resolveAreaKeyForStore(storeName, master);
            if (areaKey && venuesByArea[areaKey] && venuesByArea[areaKey].length > 0) {
                currentModalSecondVenues = venuesByArea[areaKey];
            } else {
                currentModalSecondVenues = createFallbackSecondVenues(cleanName, storeAnchor);
            }

            // Render Tips list
            renderSecondTipsCards(currentModalSecondTips);

            // Default to 'all' tab
            switchSecondVenueTab('all');
        }

        function renderSecondVenueCards(category) {
            const listEl = document.getElementById('modal-second-venue-list');
            if (!listEl) return;

            const rawFiltered = (category === 'all')
                ? currentModalSecondVenues
                : currentModalSecondVenues.filter(v => v.category === category);
            const filtered = (category === 'all' && Array.isArray(rawFiltered))
                ? rawFiltered.slice(0, 2)
                : rawFiltered;

            if (!filtered || filtered.length === 0) {
                listEl.innerHTML = `
                    <div class="second-venue-empty">
                        <p style="margin: 0; color: var(--text-sub); font-size: 0.85rem;">該当するスポットが見つかりませんでした。下のGoogleマップ検索をご利用ください。</p>
                    </div>
                `;
                return;
            }

            const html = filtered.map(v => {
                const mapQuery = v.map_query || (v.name + ' 近く');
                const mapUrl = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(mapQuery)}`;
                const lineShareText = `【2軒目候補】${v.name}（${v.category_label || ''}・徒歩${v.walk_minutes || 3}分）\n${mapUrl}`;
                const lineShareUrl = `https://line.me/R/msg/text/?${encodeURIComponent(lineShareText)}`;
                const featuresHtml = (v.features || []).map(f => `<span class="venue-tag">#${escapeHtml(f)}</span>`).join('');
                return `
                    <div class="second-venue-card" data-category="${escapeHtml(v.category)}">
                        <div class="second-venue-card-header">
                            <div class="second-venue-badges">
                                <span class="venue-category-badge ${escapeHtml(v.category)}">${escapeHtml(v.category_label || '')}</span>
                                <span class="venue-walk-badge">徒歩${escapeHtml(String(v.walk_minutes || '3'))}分</span>
                            </div>
                            <span class="venue-budget-pill">${escapeHtml(v.budget || '')}</span>
                        </div>
                        <h3 class="second-venue-name">${escapeHtml(v.name)}</h3>
                        <p class="second-venue-comment">${escapeHtml(v.comment || '')}</p>
                        ${featuresHtml ? `<div class="second-venue-tags">${featuresHtml}</div>` : ''}
                        <div class="second-venue-card-actions">
                            <a href="${mapUrl}" target="_blank" rel="noopener noreferrer" class="venue-action-btn map-btn">
                                マップ ${UI_SVG_ARROW_NE}
                            </a>
                            <button type="button" class="venue-action-btn copy-btn" data-copy-text="${escapeHtml(v.name || '')}" data-copy-msg="店名をコピーしました">
                                店名コピー
                            </button>
                            <a href="${lineShareUrl}" target="_blank" rel="noopener noreferrer" class="venue-action-btn line-btn">
                                LINE共有
                            </a>
                        </div>
                    </div>
                `;
            }).join('');

            listEl.innerHTML = html;
        }

        function renderSecondTipsCards(tips) {
            const tipsEl = document.getElementById('modal-second-tips-list');
            if (!tipsEl) return;

            if (!tips || tips.length === 0) {
                tipsEl.innerHTML = '<p style="color: var(--text-sub); font-size: 0.85rem; padding: 12px;">Tipsを読み込み中...</p>';
                return;
            }

            const html = tips.map(tip => `
                <div class="second-tip-card">
                    <div class="second-tip-header">
                        <span class="second-tip-tag">${escapeHtml(tip.tag || 'おすすめ')}</span>
                        <h3 class="second-tip-situation">${escapeHtml(tip.situation || '')}</h3>
                    </div>
                    <div class="second-tip-phrase-box">
                        <p class="second-tip-phrase">「${escapeHtml(tip.phrase || '')}」</p>
                        <button type="button" class="tip-phrase-copy-btn" data-copy-text="${escapeHtml(tip.phrase || '')}" data-copy-msg="フレーズをコピーしました">
                            フレーズをコピー
                        </button>
                    </div>
                    <p class="second-tip-point"><strong>狙いと解説:</strong> ${escapeHtml(tip.point || '')}</p>
                </div>
            `).join('');

            tipsEl.innerHTML = html;
        }

        function switchSecondVenueTab(tabCategory) {
            currentSecondActiveTab = tabCategory;
            const tabsContainer = document.getElementById('modal-second-venue-tabs');
            if (tabsContainer) {
                const btns = tabsContainer.querySelectorAll('.second-tab-btn');
                btns.forEach(b => {
                    b.classList.toggle('active', b.dataset.tab === tabCategory);
                });
            }

            const listEl = document.getElementById('modal-second-venue-list');
            const tipsEl = document.getElementById('modal-second-tips-list');

            if (tabCategory === 'tips') {
                if (listEl) listEl.classList.add('hidden');
                if (tipsEl) tipsEl.classList.remove('hidden');
            } else {
                if (tipsEl) tipsEl.classList.add('hidden');
                if (listEl) {
                    listEl.classList.remove('hidden');
                    renderSecondVenueCards(tabCategory);
                }
            }
        }

        function toggleSecondTimingDetails() {
            const details = document.getElementById('modal-second-venue-timing-details');
            const arrow = document.getElementById('timing-toggle-arrow');
            if (!details) return;

            const isHidden = details.classList.contains('hidden');
            if (isHidden) {
                details.classList.remove('hidden');
                if (arrow) arrow.textContent = '▴ 閉じる';
            } else {
                details.classList.add('hidden');
                if (arrow) arrow.textContent = '▾ 理由を見る';
            }
        }

        function copySecondVenueText(text, btnElement, successMsg) {
            if (!text) return;
            const msg = successMsg || 'コピーしました';

            const onSuccess = () => {
                if (typeof showRefreshToast === 'function') {
                    showRefreshToast(`📋 ${msg}`);
                }
                if (btnElement) {
                    const originalText = btnElement.innerHTML;
                    btnElement.innerHTML = '✓ コピー完了';
                    btnElement.classList.add('copied');
                    setTimeout(() => {
                        btnElement.innerHTML = originalText;
                        btnElement.classList.remove('copied');
                    }, 2000);
                }
            };

            const fallbackCopy = () => {
                const textarea = document.createElement('textarea');
                textarea.value = text;
                textarea.style.position = 'fixed';
                textarea.style.opacity = '0';
                document.body.appendChild(textarea);
                textarea.select();
                try {
                    document.execCommand('copy');
                    onSuccess();
                } catch (e) {
                    console.error('Fallback copy failed', e);
                }
                document.body.removeChild(textarea);
            };

            if (navigator.clipboard && navigator.clipboard.writeText) {
                navigator.clipboard.writeText(text).then(onSuccess).catch(fallbackCopy);
            } else {
                fallbackCopy();
            }
        }

        // Click delegation for copy buttons (replaces inline onclick + escapeJsString → no JS-string injection surface)
        document.addEventListener('click', (e) => {
            const btn = e.target && e.target.closest ? e.target.closest('[data-copy-text]') : null;
            if (!btn) return;
            if (!btn.closest('#modal-second-venue-list, #modal-second-tips-list')) return;
            e.preventDefault();
            copySecondVenueText(btn.getAttribute('data-copy-text') || '', btn, btn.getAttribute('data-copy-msg') || 'コピーしました');
        });

        window.switchSecondVenueTab = switchSecondVenueTab;
        window.toggleSecondTimingDetails = toggleSecondTimingDetails;
        window.copySecondVenueText = copySecondVenueText;

        let lastModalVoteType = null;

        function updateVoteNumbersUI(votes) {
            const v = votes || { smooth: 0, waiting: 0, lively: 0 };
            const sEl = document.getElementById('vote-count-smooth');
            const wEl = document.getElementById('vote-count-waiting');
            const lEl = document.getElementById('vote-count-lively');
            const waitSumEl = document.getElementById('modal-vote-wait-summary');
            if (sEl) sEl.textContent = v.smooth || 0;
            if (wEl) wEl.textContent = v.waiting || 0;
            if (lEl) lEl.textContent = v.lively || 0;
            if (waitSumEl) {
                const samples = parseInt(v.reported_wait_samples || 0, 10) || 0;
                const avgVal = v.reported_wait_avg;
                if (samples > 0 && avgVal !== null && avgVal !== undefined) {
                    waitSumEl.style.display = 'block';
                    waitSumEl.textContent = '直近4時間の現場待ち実測：平均 約' + Math.round(Number(avgVal)) + '分（' + samples + '件の共有）';
                } else {
                    waitSumEl.style.display = 'none';
                    waitSumEl.textContent = '';
                }
            }
        }

        function renderModalCrowdVotes(storeName) {
            lastModalVoteType = null;
            const feedbackEl = document.getElementById('modal-vote-feedback');
            if (feedbackEl) feedbackEl.classList.add('hidden');

            // Votes are already embedded in each store object from /api/status (and updated every 30s)
            let initialVotes = { smooth: 0, waiting: 0, lively: 0 };
            if (window.lastData && Array.isArray(window.lastData.ranking)) {
                const found = window.lastData.ranking.find(s => s.name === storeName);
                if (found && found.votes) initialVotes = found.votes;
            }
            updateVoteNumbersUI(initialVotes);
        }

        // Anonymous per-device ID (random, stored only in this browser) used for duplicate-vote prevention.
        // More reliable than IP on mobile networks where many users share one IP.
        function getVoterId() {
            try {
                let id = localStorage.getItem('aiseki_voter_id');
                if (!id) {
                    id = (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : (Date.now().toString(36) + Math.random().toString(36).slice(2));
                    localStorage.setItem('aiseki_voter_id', id);
                }
                return id;
            } catch (e) {
                return '';
            }
        }

        async function submitCrowdVote(voteType, optionalWaitMinutes) {
            if (!currentModalStoreName) return;
            const feedbackEl = document.getElementById('modal-vote-feedback');
            if (IS_STAFF) {
                if (feedbackEl) {
                    feedbackEl.classList.remove('hidden');
                    feedbackEl.textContent = 'スタッフモード中は計測汚染防止のため現場投票は記録されません';
                }
                return;
            }
            lastModalVoteType = voteType;
            const reqPayload = {
                store_name: currentModalStoreName,
                vote_type: voteType,
                voter_id: getVoterId()
            };
            if (optionalWaitMinutes !== undefined && optionalWaitMinutes !== null) {
                reqPayload.wait_minutes = optionalWaitMinutes;
            }
            try {
                const res = await fetch('/api/vote', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(reqPayload)
                });
                const d = await res.json();
                if (d && d.votes) {
                    updateVoteNumbersUI(d.votes);
                    if (window.lastData && Array.isArray(window.lastData.ranking)) {
                        const found = window.lastData.ranking.find(s => s.name === currentModalStoreName);
                        if (found) found.votes = d.votes;
                    }
                }
                if (feedbackEl) {
                    feedbackEl.classList.remove('hidden');
                    if (d.status === 'duplicate' && d.reason === 'rate_limited') {
                        feedbackEl.textContent = '短時間に多くの投票があったため、少し時間をおいてお試しください';
                    } else if (d.reason === 'updated_wait') {
                        feedbackEl.textContent = '✓ 受付待ち時間の目安を記録しました。ありがとうございます';
                    } else if (d.status === 'duplicate') {
                        feedbackEl.textContent = '✓ 先ほど投票済みです（ご協力ありがとうございます）';
                    } else {
                        feedbackEl.textContent = '✓ 現場状況を共有しました。ありがとうございます';
                    }
                }
            } catch (e) {
                if (feedbackEl) {
                    feedbackEl.classList.remove('hidden');
                    feedbackEl.textContent = '通信エラーが発生しました';
                }
            }
        }

        function submitCrowdWaitMinutes(waitMin) {
            const chosenType = lastModalVoteType || (waitMin === 0 ? 'smooth' : 'waiting');
            return submitCrowdVote(chosenType, waitMin);
        }
        window.submitCrowdVote = submitCrowdVote;
        window.submitCrowdWaitMinutes = submitCrowdWaitMinutes;

        // Render events relevant to the current store inside analysis modal
        function renderModalEvents(storeName) {
            const section = document.getElementById('modal-event-section');
            const list = document.getElementById('modal-event-list');
            if (!section || !list) return;

            // In staff mode with events disabled, hide event section completely
            if (!shouldShowEvents()) {
                section.classList.add('hidden');
                list.innerHTML = '';
                return;
            }

            // ONLY show genuine store-specific events for this store (NO fallback to global/all-store events)
            const rawEvs = getStoreSpecificEvents(storeName);
            if (!rawEvs || rawEvs.length === 0) {
                section.classList.add('hidden');
                list.innerHTML = '';
                return;
            }

            // Deduplicate events by title (strip bracketed store tag e.g. 【名古屋栄】 to prevent identical duplicate cards)
            const seenTitles = new Set();
            const evs = [];
            for (const ev of rawEvs) {
                const baseTitle = String(ev.title || '').replace(/【[^】]+】/g, '').trim();
                if (baseTitle && seenTitles.has(baseTitle)) continue;
                if (baseTitle) seenTitles.add(baseTitle);
                evs.push(ev);
            }

            // Smart Sort:
            // 1. Women-specific events first (so ladies perks like JCB gifts / food free are at the top)
            // 2. High-value discounts & perks next
            // 3. Campaigns & general events
            const sortedEvs = [...evs].sort((a, b) => {
                const aWomen = (a.gender === 'women' || (a.title && a.title.includes('女性'))) ? 2 : 0;
                const bWomen = (b.gender === 'women' || (b.title && b.title.includes('女性'))) ? 2 : 0;
                if (bWomen !== aWomen) return bWomen - aWomen;
                const aDisc = a.tag === '割引・特典' ? 1 : 0;
                const bDisc = b.tag === '割引・特典' ? 1 : 0;
                if (bDisc !== aDisc) return bDisc - aDisc;
                return 0;
            });

            let html = '';
            // Render ALL store events (no cut-off)
            sortedEvs.forEach(ev => {
                let bannerHtml = '';
                const safeBanner = safeHttpUrl(ev.banner_url);
                const safeEvUrl = safeHttpUrl(ev.url);
                if (safeBanner) {
                    bannerHtml = `
                        <div class="event-banner-wrap">
                            <img src="${escapeHtml(safeBanner)}" alt="${escapeHtml(ev.title)}" class="event-banner-img" loading="lazy" decoding="async" onerror="this.closest('.event-item-card').classList.remove('has-banner'); this.parentElement.remove();">
                        </div>
                    `;
                }

                let genderBadge = '';
                if (ev.gender === 'women' || (ev.title && ev.title.includes('女性'))) {
                    genderBadge = '<span class="event-pill-tag tag-women">女性限定</span>';
                } else if (ev.gender === 'men' || (ev.title && (ev.title.includes('男性') || ev.title.includes('🚹')))) {
                    genderBadge = '<span class="event-pill-tag tag-men">男性限定</span>';
                }

                html += `
                    <div class="event-item-card ${safeBanner ? 'has-banner' : ''}">
                        ${bannerHtml}
                        <div class="event-item-main">
                            <div class="event-item-left">
                                <div class="event-item-title">${escapeHtml(ev.title)}</div>
                                <div class="event-item-meta">
                                    <span class="event-pill-tag ${escapeHtml(ev.tag_cls || 'tag-event')}">${escapeHtml(ev.tag || 'イベント')}</span>
                                    ${genderBadge}
                                    <span class="event-store-label">${escapeHtml(ev.target_label || '対象店舗')}</span>
                                    <span style="color:var(--text-secondary); font-size:0.72rem;">${escapeHtml(ev.date_str || '')}</span>
                                </div>
                            </div>
                            ${safeEvUrl ? `<a href="${escapeHtml(safeEvUrl)}" target="_blank" rel="noopener noreferrer" class="event-cta-btn" onclick="event.stopPropagation();">
                                <span>公式詳細</span>
                                ${UI_SVG_ARROW_NE}
                            </a>` : ''}
                        </div>
                    </div>
                `;
            });
            list.innerHTML = html;
            section.classList.remove('hidden');
        }

        // --- All Events Modal Logic ---
        let currentEventsFilter = 'ALL';

        function renderAllEventsList(filterCategory = 'ALL') {
            currentEventsFilter = filterCategory;
            const container = document.getElementById('all-events-container');
            if (!container) return;

            if (!window.allEvents || window.allEvents.length === 0) {
                container.innerHTML = '<p style="text-align:center; color:var(--text-secondary); padding:20px;">現在公開中のイベント情報はありません。</p>';
                return;
            }

            let filtered = window.allEvents;
            if (filterCategory === 'JIS') {
                filtered = window.allEvents.filter(ev => ev.brand === 'JIS');
            } else if (filterCategory === 'ORIENTAL_LOUNGE' || filterCategory === 'オリエンタルラウンジ') {
                filtered = window.allEvents.filter(ev => ev.brand === 'オリエンタルラウンジ');
            } else if (filterCategory === 'DISCOUNT') {
                filtered = window.allEvents.filter(ev => ev.tag === '割引・特典');
            } else if (filterCategory === 'WOMEN') {
                filtered = window.allEvents.filter(ev => ev.gender === 'women' || (ev.title && ev.title.includes('女性')));
            }

            if (filtered.length === 0) {
                container.innerHTML = '<p style="text-align:center; color:var(--text-secondary); padding:20px;">該当するイベントはありません。</p>';
                return;
            }

            let html = '';
            filtered.forEach(ev => {
                let bannerHtml = '';
                const safeBanner = safeHttpUrl(ev.banner_url);
                const safeEvUrl = safeHttpUrl(ev.url);
                if (safeBanner) {
                    bannerHtml = `
                        <div class="event-banner-wrap">
                            <img src="${escapeHtml(safeBanner)}" alt="${escapeHtml(ev.title)}" class="event-banner-img" loading="lazy" decoding="async" onerror="this.closest('.event-item-card').classList.remove('has-banner'); this.parentElement.remove();">
                        </div>
                    `;
                }

                let genderBadge = '';
                if (ev.gender === 'women' || (ev.title && ev.title.includes('女性'))) {
                    genderBadge = '<span class="event-pill-tag tag-women tag-sm">女性限定</span>';
                } else if (ev.gender === 'men' || (ev.title && (ev.title.includes('男性') || ev.title.includes('🚹')))) {
                    genderBadge = '<span class="event-pill-tag tag-men tag-sm">男性限定</span>';
                }

                html += `
                    <div class="event-item-card ${safeBanner ? 'has-banner' : ''}">
                        ${bannerHtml}
                        <div class="event-item-main">
                            <div class="event-item-left">
                                <div class="event-item-title">${escapeHtml(ev.title)}</div>
                                <div class="event-item-meta">
                                    <span class="event-pill-tag ${escapeHtml(ev.tag_cls || 'tag-event')}">${escapeHtml(ev.tag || 'イベント')}</span>
                                    ${genderBadge}
                                    <span class="brand-badge ${ev.brand === 'OLG' || ev.brand === 'オリエンタルラウンジ' ? 'brand-olg' : 'brand-jis'}" style="font-size:0.68rem; padding:1px 5px;">${escapeHtml(ev.brand === 'OLG' ? 'オリエンタルラウンジ' : ev.brand)}</span>
                                    <span class="event-store-label">${escapeHtml(ev.target_label || '全店')}</span>
                                    <span style="color:var(--text-secondary); font-size:0.72rem;">${escapeHtml(ev.date_str || '')}</span>
                                </div>
                            </div>
                            ${safeEvUrl ? `<a href="${escapeHtml(safeEvUrl)}" target="_blank" rel="noopener noreferrer" class="event-cta-btn" onclick="event.stopPropagation();">
                                <span>公式詳細</span>
                                ${UI_SVG_ARROW_NE}
                            </a>` : ''}
                        </div>
                    </div>
                `;
            });
            container.innerHTML = html;
        }

        function filterEventsModal(category, btnEl) {
            document.querySelectorAll('#events-category-tabs .events-tab-btn').forEach(btn => {
                btn.classList.remove('active');
            });
            if (btnEl) btnEl.classList.add('active');
            renderAllEventsList(category);
        }

        async function openEventsModal() {
            const modal = document.getElementById('events-modal');
            const container = document.getElementById('all-events-container');
            if (!modal) return;
            modal.classList.remove('hidden');
            activateModalA11y('events-modal');

            if (!window.allEvents || window.allEvents.length === 0) {
                container.innerHTML = '<div style="text-align:center; padding:20px;"><div class="spinner" style="margin:0 auto 10px auto;"></div>最新イベント＆各店限定バナーを読み込み中...</div>';
                await loadEvents();
            }

            renderAllEventsList('ALL');
            document.querySelectorAll('#events-category-tabs .events-tab-btn').forEach(btn => {
                btn.classList.toggle('active', btn.dataset.filter === 'ALL');
            });
        }

        function closeEventsModal() {
            document.getElementById('events-modal')?.classList.add('hidden');
            deactivateModalA11y('events-modal');
        }

        // Close on clicking background ONLY when pointer gesture both started and ended on backdrop (fixes P1-3 drag-out mis-close)
        function _bindModalBackdropClose(modalId, closeFn) {
            const modalEl = document.getElementById(modalId);
            if (!modalEl) return;
            let startedOnBackdrop = false;
            modalEl.addEventListener('pointerdown', (e) => {
                startedOnBackdrop = (e.target === modalEl);
            }, { passive: true });
            modalEl.addEventListener('pointercancel', () => {
                startedOnBackdrop = false;
            }, { passive: true });
            modalEl.addEventListener('click', (e) => {
                const validBackdropClick = (e.target === modalEl) && (startedOnBackdrop || e.detail === 0);
                startedOnBackdrop = false;
                if (validBackdropClick) closeFn();
            });
        }
        _bindModalBackdropClose('analysis-modal', closeModal);
        _bindModalBackdropClose('comparison-modal', closeComparisonModal);
        _bindModalBackdropClose('legal-modal', closeLegalModal);
        _bindModalBackdropClose('guide-modal', closeGuideModal);
        _bindModalBackdropClose('articles-modal', closeArticlesModal);
        _bindModalBackdropClose('sns-modal', closeSnsModal);
        _bindModalBackdropClose('events-modal', closeEventsModal);
        _bindModalBackdropClose('how-to-modal', closeHowToModal);
        _bindModalBackdropClose('menu-modal', closeMenuModal);
        _bindModalBackdropClose('pwa-guide-modal', closePwaGuideModal);

        window._lastRankingUserActivityAt = Date.now();
        ['pointerdown', 'wheel', 'touchmove', 'keydown'].forEach((evtName) => {
            window.addEventListener(evtName, () => {
                window._lastRankingUserActivityAt = Date.now();
            }, { passive: true });
        });
        function applyPendingReorder() {
            window._heldRankingOrderKeys = null;
            _lastRenderedSignature = '';
            _pendingListFlipReason = 'reorder';
            document.getElementById('pending-reorder-bar')?.classList.add('hidden');
            if (window.lastData) updateUI(window.lastData);
        }
        window.applyPendingReorder = applyPendingReorder;
        document.getElementById('pending-reorder-pill')?.addEventListener('click', applyPendingReorder);
        document.addEventListener('visibilitychange', () => {
            if (document.visibilityState === 'visible' && window._heldRankingOrderKeys && !document.getElementById('pending-reorder-bar')?.classList.contains('hidden')) {
                applyPendingReorder();
            }
        });

        // Close any active modal with ESC key（開いているモーダルがあるときのみ）
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape') {
                if (!_anyModalOpen()) return;
                closePwaGuideModal();
                closeModal();
                closeComparisonModal();
                closeLegalModal();
                closeGuideModal();
                closeArticlesModal();
                closeMenuModal();
                closeSnsModal();
                closeEventsModal();
                closeHowToModal();
                closeReportModal();
            }
        });

        // Helper to adapt Chart colors dynamically based on light/dark mode
        function getChartThemeColors() {
            const isLight = document.body.classList.contains('theme-light');
            return {
                textColor: isLight ? '#18181b' : '#f4f4f5',
                subTextColor: isLight ? '#52525b' : '#b4b4be',
                gridColor: isLight ? 'rgba(24, 24, 27, 0.08)' : 'rgba(244, 244, 245, 0.09)',
                axisLineColor: isLight ? 'rgba(24, 24, 27, 0.18)' : 'rgba(244, 244, 245, 0.18)',
                womenBar: isLight ? '#e11d48' : 'rgba(244, 114, 150, 0.92)',
                menBar: isLight ? '#007aff' : 'rgba(96, 165, 250, 0.90)',
                womenLine: isLight ? '#e11d48' : '#f47296',
                womenFill: isLight ? 'rgba(225, 29, 72, 0.11)' : 'rgba(244, 114, 150, 0.15)',
                menLine: isLight ? '#007aff' : '#60a5fa',
                menFill: isLight ? 'rgba(0, 122, 255, 0.11)' : 'rgba(96, 165, 250, 0.14)'
            };
        }

        function refreshActiveChartsTheme() {
            const th = getChartThemeColors();
            const activeCharts = [
                comparisonChartInstance,
                weekdayAnalysisChartInstance,
                hourlyWeekdayChartInstance,
                dailyChartInstance
            ];
            activeCharts.forEach((ch) => {
                if (!ch || !ch.options) return;
                try {
                    if (ch.options.scales) {
                        Object.keys(ch.options.scales).forEach((axisKey) => {
                            const scale = ch.options.scales[axisKey];
                            if (!scale) return;
                            if (scale.ticks) {
                                scale.ticks.color = axisKey === 'x' ? th.textColor : th.subTextColor;
                            }
                            if (scale.grid && scale.grid.display !== false) {
                                scale.grid.color = th.gridColor;
                            }
                        });
                    }
                    if (ch.options.plugins && ch.options.plugins.legend && ch.options.plugins.legend.labels) {
                        ch.options.plugins.legend.labels.color = th.textColor;
                    }
                    if (Array.isArray(ch.data && ch.data.datasets)) {
                        ch.data.datasets.forEach((ds, idx) => {
                            const isLine = ch.config && ch.config.type === 'line';
                            if (idx === 0) {
                                if (isLine) {
                                    ds.borderColor = th.womenLine;
                                    ds.backgroundColor = th.womenFill;
                                } else {
                                    ds.backgroundColor = th.womenBar;
                                }
                            } else if (idx === 1) {
                                if (isLine) {
                                    ds.borderColor = th.menLine;
                                    ds.backgroundColor = th.menFill;
                                } else {
                                    ds.backgroundColor = th.menBar;
                                }
                            }
                        });
                    }
                    ch.update('none');
                } catch (e) {}
            });
        }

        // --- Robust Chart.js Loader (self-hosted /static/chart.min.js, 100% immune to adblockers) ---
        function loadChartJs() {
            if (window.Chart) return Promise.resolve(window.Chart);
            if (!_chartJsLoadingPromise) {
                _chartJsLoadingPromise = new Promise((resolve, reject) => {
                    const existing = document.querySelector('script[src*="chart.min.js"]') || document.querySelector('script[src*="chart.js"]');
                    if (existing) {
                        let checks = 0;
                        const interval = setInterval(() => {
                            if (window.Chart) {
                                clearInterval(interval);
                                resolve(window.Chart);
                            } else if (++checks > 60) {
                                clearInterval(interval);
                                injectScript();
                            }
                        }, 50);
                        existing.addEventListener('load', () => {
                            clearInterval(interval);
                            resolve(window.Chart);
                        }, { once: true });
                        existing.addEventListener('error', () => {
                            clearInterval(interval);
                            injectScript();
                        }, { once: true });
                    } else {
                        injectScript();
                    }

                    function injectScript() {
                        const script = document.createElement('script');
                        script.src = '/static/chart.min.js?v=20261021';
                        script.async = true;
                        script.onload = () => resolve(window.Chart);
                        script.onerror = (err) => {
                            _chartJsLoadingPromise = null;
                            console.error('Failed to load local Chart.js:', err);
                            reject(err);
                        };
                        document.head.appendChild(script);
                    }
                });
            }
            return _chartJsLoadingPromise;
        }

        // Warm up Chart.js quietly 3.5s after initial render so the first store modal click opens with 0ms script lag
        setTimeout(() => {
            if ('requestIdleCallback' in window) {
                window.requestIdleCallback(() => loadChartJs(), { timeout: 4000 });
            } else {
                loadChartJs();
            }
        }, 3500);

        // --- Comparison Modal Logic ---
        async function openComparisonModal() {
            const modal = document.getElementById('comparison-modal');
            const summaryContainer = document.getElementById('comparison-brand-summary');
            if (!modal) return;
            modal.classList.remove('hidden');
            activateModalA11y('comparison-modal');

            if (summaryContainer) {
                summaryContainer.innerHTML = '<div style="text-align:center; padding:15px; color:var(--text-secondary);"><div class="spinner" style="margin:0 auto 8px auto;"></div>系列データを集計中...</div>';
            }

            // Ensure we have ranking data
            if (!window.lastData || !window.lastData.ranking || window.lastData.ranking.length === 0) {
                try {
                    const res = await fetch('/api/status');
                    if (res.ok) {
                        window.lastData = await res.json();
                    }
                } catch (e) {
                    console.error('Failed to load status for comparison:', e);
                }
            }

            const ranking = (window.lastData && window.lastData.ranking) ? window.lastData.ranking : [];
            let storesToCompare = ranking;
            if (currentFilter !== 'All') {
                const filtered = storesToCompare.filter(s => matchesRegionOrCityFilter(s, currentFilter));
                if (filtered.length > 0) {
                    storesToCompare = filtered;
                }
            }

            const brandTotals = {};
            storesToCompare.forEach(store => {
                const bInfo = detectBrandInfo(store);
                const rawCode = (bInfo && bInfo.code) ? bInfo.code : (store.source || 'OTHER').toUpperCase();
                const brand = normalizePublicBrandLabel(rawCode, store.name);
                if (!brandTotals[brand]) {
                    brandTotals[brand] = { women: 0, men: 0, count: 0 };
                }
                brandTotals[brand].women += (store.women || 0);
                brandTotals[brand].men += (store.men || 0);
                brandTotals[brand].count += 1;
            });

            const brands = Object.keys(brandTotals).sort((a, b) => brandTotals[b].women - brandTotals[a].women);

            // 1. Instant HTML Brand Summary Cards (Works 100% independently of Chart.js)
            if (summaryContainer) {
                if (brands.length === 0) {
                    summaryContainer.innerHTML = '<p style="text-align:center; color:var(--text-secondary);">該当する店舗データがありません</p>';
                } else {
                    let cardsHtml = '';
                    brands.forEach(b => {
                        const info = brandTotals[b];
                        const total = info.women + info.men;
                        const ratio = total > 0 ? Math.round((info.women / total) * 100) : 0;
                        cardsHtml += `
                            <div class="brand-summary-card">
                                <div class="brand-card-title">
                                    <span>${escapeHtml(b)}</span>
                                    <span class="brand-card-count">(${info.count}店舗)</span>
                                </div>
                                <div class="brand-card-counts">
                                    <span class="w-count">♀ ${info.women}</span>
                                    <span class="m-count">♂ ${info.men}</span>
                                </div>
                                <div class="brand-card-sub">女性比率 ${ratio}% ｜ 計 ${total}名</div>
                            </div>
                        `;
                    });
                    summaryContainer.innerHTML = cardsHtml;
                }
            }

            // 2. Load Chart.js and render bar chart
            try {
                await loadChartJs();
            } catch (err) {
                console.error('Failed to load Chart.js:', err);
            }

            if (!window.Chart) {
                console.warn('Chart.js not available yet for comparison chart');
                return;
            }

            const labels = brands.map(b => [b, `(${brandTotals[b].count}店舗)`]);
            const womenData = brands.map(b => brandTotals[b].women);
            const menData = brands.map(b => brandTotals[b].men);

            if (comparisonChartInstance) {
                comparisonChartInstance.destroy();
                comparisonChartInstance = null;
            }

            const th = getChartThemeColors();
            const canvas = document.getElementById('comparisonChart');
            if (!canvas) return;
            const ctx = canvas.getContext('2d');

            comparisonChartInstance = new Chart(ctx, {
                type: 'bar',
                data: {
                    labels: labels,
                    datasets: [
                        {
                            label: 'Ladies',
                            data: womenData,
                            backgroundColor: th.womenBar,
                            borderRadius: 4
                        },
                        {
                            label: 'Men',
                            data: menData,
                            backgroundColor: th.menBar,
                            borderRadius: 4
                        }
                    ]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    layout: { padding: { left: 6, right: 6, bottom: 4 } },
                    animation: { duration: 250 },
                    scales: {
                        x: {
                            stacked: false,
                            grid: { display: false },
                            ticks: { color: th.textColor, font: { size: 10, weight: '600' }, maxRotation: 35, minRotation: 0 }
                        },
                        y: {
                            stacked: false,
                            grid: { color: th.gridColor },
                            ticks: { color: th.subTextColor }
                        }
                    },
                    plugins: {
                        legend: { display: true, labels: { color: th.textColor, boxWidth: 14 } }
                    }
                }
            });
        }

        function closeComparisonModal() {
            document.getElementById('comparison-modal')?.classList.add('hidden');
            deactivateModalA11y('comparison-modal');
            if (comparisonChartInstance) { comparisonChartInstance.destroy(); comparisonChartInstance = null; }
        }

        // --- Weekly Report Modal Logic ---
        async function openReportModal() {
            const modal = document.getElementById('report-modal');
            const content = document.getElementById('report-content');
            const period = document.getElementById('report-period');
            if (!modal) return;

            modal.classList.remove('hidden');
            activateModalA11y('report-modal');
            content.innerHTML = '<div class="spinner"></div>';
            period.textContent = '集計中...';

            try {
                const response = await fetch('/api/weekly-report');
                if (!response.ok) throw new Error(`HTTP ${response.status}`);
                const data = await response.json();

                if (data.status !== 'success') {
                    content.innerHTML = `<p style="color: var(--accent-red); text-align: center;">Error: ${escapeHtml(data.error)}</p>`;
                    return;
                }

                const report = data.data;
                period.textContent = `集計期間: ${report.period}`;

                let html = `
                    <h3 style="margin-top: 0;">ブランド別サマリー（日別ピーク平均の合計）</h3>
                    <table class="report-table">
                        <tr>
                            <th>Brand</th>
                            <th>店舗数</th>
                            <th>平均 女性</th>
                            <th>平均 男性</th>
                        </tr>
                `;
                const mergedByBrand = {};
                for (const [brand, stats] of Object.entries(report.by_brand || {})) {
                    const dispBrand = normalizePublicBrandLabel(brand);
                    if (!mergedByBrand[dispBrand]) {
                        mergedByBrand[dispBrand] = { store_count: 0, total_avg_women: 0, total_avg_men: 0 };
                    }
                    mergedByBrand[dispBrand].store_count += Number(stats.store_count || 0);
                    mergedByBrand[dispBrand].total_avg_women += Number(stats.total_avg_women || 0);
                    mergedByBrand[dispBrand].total_avg_men += Number(stats.total_avg_men || 0);
                }
                for (const [dispBrand, stats] of Object.entries(mergedByBrand)) {
                    const avgW = Math.round(stats.total_avg_women * 10) / 10;
                    const avgM = Math.round(stats.total_avg_men * 10) / 10;
                    html += `
                        <tr>
                            <td>${escapeHtml(dispBrand)}</td>
                            <td>${Number(stats.store_count)}</td>
                            <td class="rep-val-women">${avgW}</td>
                            <td class="rep-val-men">${avgM}</td>
                        </tr>
                    `;
                }
                html += `</table>
                    <h3 style="margin-top: 20px;">店舗別ピークランキング</h3>
                    <table class="report-table">
                        <tr>
                            <th>店舗名</th>
                            <th>Brand</th>
                            <th>平均 女性</th>
                            <th>平均 男性</th>
                            <th>最高 女性</th>
                            <th>ピーク時間</th>
                            <th>稼働日</th>
                        </tr>
                `;
                (report.stores || []).forEach(store => {
                    const rawName = String(store.name || '').trim();
                    const bInfo = detectBrandInfo({ name: rawName, source: store.brand || '' });
                    const pubName = bInfo.fullDisplayTitle || rawName;
                    const pubBrand = normalizePublicBrandLabel(bInfo.code || store.brand, rawName);
                    html += `
                        <tr>
                            <td>${escapeHtml(pubName)}</td>
                            <td>${escapeHtml(pubBrand)}</td>
                            <td class="rep-val-women">${Number(store.avg_women)}</td>
                            <td class="rep-val-men">${Number(store.total_avg_men !== undefined ? store.total_avg_men : store.avg_men)}</td>
                            <td>${Number(store.max_women)}</td>
                            <td>${escapeHtml(store.peak_hour)}</td>
                            <td>${Number(store.days_with_data)}日</td>
                        </tr>
                    `;
                });
                html += '</table>';
                content.innerHTML = html;

            } catch (e) {
                console.error(e);
                content.innerHTML = '<p style="color: var(--accent-red); text-align: center;">レポートの読み込みに失敗しました</p>';
            }
        }

        function closeReportModal() {
            document.getElementById('report-modal')?.classList.add('hidden');
            deactivateModalA11y('report-modal');
        }

        document.getElementById('report-modal')?.addEventListener('click', (e) => {
            if (e.target.id === ('report-modal')) closeReportModal();
        });

        function renderLiveComparisonBanner(data) {
            const banner = document.getElementById('live-comparison-banner');
            const storeName = data && data.store_name ? data.store_name : currentModalStoreName;
            const liveStore = (window.lastData && window.lastData.ranking)
                ? window.lastData.ranking.find(s => s.name === storeName)
                : null;
            if (!banner) return;
            if (!liveStore) {
                banner.classList.add('hidden');
                return;
            }

            const wDiff15 = Number(liveStore.women_diff || 0);
            const mDiff15 = Number(liveStore.men_diff || 0);
            let momentumBadge = '';
            if (wDiff15 > 0 || mDiff15 > 0) {
                const parts = [];
                if (wDiff15 > 0) parts.push(`女性+${wDiff15}名`);
                if (mDiff15 > 0) parts.push(`男性+${mDiff15}名`);
                momentumBadge = `<span class="diff-badge hot">直近15分: ${UI_SVG_ARROW_NE} ${parts.join(' / ')}</span>`;
            }

            let diffBadgeW = '';
            let diffBadgeM = '';
            {
                // Compute current JST business day and hour, preferring canonical liveStore.usual_* so `/` sheet and `/store/<slug>` always match
                const currentHour = getJstHour();
                const jsDay = getJstBusinessDayIndex(); // 0=Sun, 1=Mon...
                const dayKeys = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
                const dayLabels = ['日曜', '月曜', '火曜', '水曜', '木曜', '金曜', '土曜'];
                const dayKey = dayKeys[jsDay];
                const dayLabel = dayLabels[jsDay];

                const liveUsualW = (typeof liveStore.usual_women === 'number' && Number.isFinite(liveStore.usual_women) && liveStore.usual_women > 0)
                    ? liveStore.usual_women
                    : null;
                const liveUsualM = (typeof liveStore.usual_men === 'number' && Number.isFinite(liveStore.usual_men) && liveStore.usual_men > 0)
                    ? liveStore.usual_men
                    : null;
                const dataAvgW = (data && data.hourly_by_weekday && data.hourly_by_weekday[dayKey] && data.hourly_by_weekday[dayKey][currentHour] !== undefined)
                    ? Number(data.hourly_by_weekday[dayKey][currentHour])
                    : ((data && data.hourly && data.hourly[currentHour] !== undefined) ? Number(data.hourly[currentHour]) : 0);
                const dataAvgM = (data && data.hourly_men_by_weekday && data.hourly_men_by_weekday[dayKey] && data.hourly_men_by_weekday[dayKey][currentHour] !== undefined)
                    ? Number(data.hourly_men_by_weekday[dayKey][currentHour])
                    : ((data && data.hourly_men && data.hourly_men[currentHour] !== undefined) ? Number(data.hourly_men[currentHour]) : 0);

                const avgW = Math.round(liveUsualW !== null ? liveUsualW : (Number.isFinite(dataAvgW) && dataAvgW > 0 ? dataAvgW : 0));
                const avgM = Math.round(liveUsualM !== null ? liveUsualM : (Number.isFinite(dataAvgM) && dataAvgM > 0 ? dataAvgM : 0));
                const rawSlotLabel = (liveUsualW !== null || liveUsualM !== null) && liveStore.usual_slot_label
                    ? liveStore.usual_slot_label
                    : `${dayLabel}${currentHour}時台`;
                const slotLabel = escapeHtml(rawSlotLabel);
                const slotLabelPrefixed = slotLabel.includes('普段') ? slotLabel : `普段の${slotLabel}`;

                const isPreopenZero = _isPreopenZeroStore(liveStore);
                if (isPreopenZero && (avgW > 0 || avgM > 0)) {
                    const preParts = [];
                    if (avgW > 0) preParts.push(`女性${avgW}名`);
                    if (avgM > 0) preParts.push(`男性${avgM}名`);
                    diffBadgeW = `<span class="diff-badge neutral">営業時間外（${slotLabelPrefixed}: ${preParts.join(' / ')}）</span>`;
                } else {
                    const liveWInt = Math.round(Math.max(0, Number(liveStore.women) || 0));
                    const liveMInt = Math.round(Math.max(0, Number(liveStore.men) || 0));
                    const usualParts = [];
                    if (avgW > 0) {
                        const diffW = (liveUsualW !== null && typeof liveStore.usual_w_diff === 'number' && Number.isFinite(liveStore.usual_w_diff))
                            ? Math.round(liveStore.usual_w_diff)
                            : (liveWInt - avgW);
                        const signW = diffW > 0 ? `+${diffW}名` : (diffW < 0 ? `${diffW}名` : '並み');
                        usualParts.push(`女性 <strong>${signW}</strong>（平均${avgW}名）`);
                    }
                    if (avgM > 0) {
                        const diffM = (liveUsualM !== null && typeof liveStore.usual_m_diff === 'number' && Number.isFinite(liveStore.usual_m_diff))
                            ? Math.round(liveStore.usual_m_diff)
                            : (liveMInt - avgM);
                        const signM = diffM > 0 ? `+${diffM}名` : (diffM < 0 ? `${diffM}名` : '並み');
                        usualParts.push(`男性 <strong>${signM}</strong>（平均${avgM}名）`);
                    }
                    if (usualParts.length > 0) {
                        diffBadgeW = `<div class="apple-usual-flat-line">${slotLabelPrefixed}比：${usualParts.join(' ・ ')}</div>`;
                    }
                }
            }

            // Measured values only — moved to deep analysis disclosure so 1st screen stays focused on "Now & +60m"
            const pickNum = (a, b) => {
                const v = (a != null && a !== '') ? a : b;
                const n = Number(v);
                return (v != null && v !== '' && Number.isFinite(n)) ? n : null;
            };
            const coreShort = (data && data.core_time_short) || liveStore.core_time_short || '';
            const coreWpct = pickNum(data && data.core_time_wpct, liveStore.core_time_wpct);
            const midPct = pickNum(data && data.midnight_retention_pct, liveStore.midnight_retention_pct);
            const midLabel = (data && data.midnight_label_short) || liveStore.midnight_label_short || '';
            const deepTraitsEl = document.getElementById('modal-deep-time-traits');
            if (deepTraitsEl) {
                const parts = [];
                if (coreShort) {
                    const wpctPart = coreWpct !== null ? `（平均女性比${Math.round(coreWpct)}%）` : '';
                    parts.push(`<span class="lbm-chip">入りやすい時間帯 <strong>${escapeHtml(coreShort)}</strong>${wpctPart}</span>`);
                }
                if (midPct !== null) {
                    const midLabelPart = midLabel ? `（${escapeHtml(midLabel)}）` : '';
                    parts.push(`<span class="lbm-chip">終電後の人数維持率 <strong>${Math.round(midPct)}%${midLabelPart}</strong></span>`);
                }
                deepTraitsEl.innerHTML = parts.length > 0 ? `<div class="live-banner-metrics">${parts.join('')}</div>` : '';
                deepTraitsEl.classList.toggle('hidden', parts.length === 0);
            }
            const metricsRow = '';

            const liveW = Math.max(0, Number(liveStore.women) || 0);
            const liveM = Math.max(0, Number(liveStore.men) || 0);
            const liveTot = liveW + liveM;
            const liveWPct = liveTot > 0 ? Math.round((liveW / liveTot) * 100) : 0;
            const liveMPct = liveTot > 0 ? (100 - liveWPct) : 0;
            const diffNum = liveW - liveM;
            const diffStr = liveTot === 0 ? '0:0' : (diffNum > 0 ? `女 +${diffNum}名` : (diffNum < 0 ? `男 +${Math.abs(diffNum)}名` : '男女同数'));
            banner.innerHTML = `
                <div class="slim-sheet-live-top">
                    <div class="slim-sheet-counts">
                        <span class="ssl-item"><span class="ssl-lbl">女性</span> <strong class="ladies-text">${liveW}</strong><span class="ssl-unit">名</span></span>
                        <span class="ssl-item"><span class="ssl-lbl">男性</span> <strong class="men-text">${liveM}</strong><span class="ssl-unit">名</span></span>
                    </div>
                    <div class="slim-sheet-ratio">
                        ${liveTot > 0 ? `女性比 <strong>${liveWPct}%</strong> ・ ${diffStr}` : (liveStore.is_suspended ? escapeHtml(liveStore.suspension_badge || '休業・公式配信休止中') : '営業時間外')}
                    </div>
                </div>
                <div class="slim-sheet-bar${liveTot === 0 ? ' is-empty' : ''}">
                    <span class="ssb-w" style="width:${liveWPct}%;"></span>
                    <span class="ssb-m" style="width:${liveMPct}%;"></span>
                </div>
                <div class="live-banner-counts">
                    ${diffBadgeW}
                    ${diffBadgeM}
                    ${momentumBadge}
                </div>
                ${metricsRow}
            `;
            banner.classList.remove('hidden');
        }

        async function renderCharts(data) {
            renderLiveComparisonBanner(data);
            generateDateButtons(data);

            try {
                await loadChartJs();
            } catch (err) {
                console.error('Failed to load Chart.js:', err);
            }

            // Stale guard: another store was opened (or modal closed) while Chart.js was loading
            if (currentAnalysisData !== data) return;

            if (window.Chart) {
                const nextFrame = () => new Promise(r => requestAnimationFrame(() => r()));
                await nextFrame();
                if (currentAnalysisData !== data) return;
                // Render visible 1st-screen Hourly Chart FIRST for instant interactivity
                const dayKeys = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
                selectHourlyWeekday(dayKeys[getJstBusinessDayIndex()]);

                const deepDetails = document.getElementById('modal-deep-logs-disclosure');
                if (!deepDetails || deepDetails.open) {
                    await nextFrame();
                    if (currentAnalysisData !== data) return;
                    renderWeekdayChart(data);
                } else if (!deepDetails.__chartToggleBound) {
                    deepDetails.__chartToggleBound = true;
                    deepDetails.addEventListener('toggle', () => {
                        if (deepDetails.open && currentAnalysisData && window.Chart) {
                            renderWeekdayChart(currentAnalysisData);
                        }
                    });
                }
            }
        }

        function renderWeekdayChart(data) {
            if (!window.Chart) return;
            if (weekdayAnalysisChartInstance) {
                weekdayAnalysisChartInstance.destroy();
            }
            const ctx = document.getElementById('weekdayChart').getContext('2d');
            
            const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
            const displayDays = ['月', '火', '水', '木', '金', '土', '日'];
            
            const womenData = days.map(d => data.weekday[d] || 0);
            const menData = days.map(d => data.weekday_men ? (data.weekday_men[d] || 0) : 0);

            const th = getChartThemeColors();
            weekdayAnalysisChartInstance = new Chart(ctx, {
                type: 'bar',
                data: {
                    labels: displayDays,
                    datasets: [
                        {
                            label: '女性（ピーク平均）',
                            data: womenData,
                            backgroundColor: th.womenBar,
                            borderRadius: 4
                        },
                        {
                            label: '男性（ピーク平均）',
                            data: menData,
                            backgroundColor: th.menBar,
                            borderRadius: 4
                        }
                    ]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    onClick: (evt, elements) => {
                        if (elements && elements.length > 0) {
                            const idx = elements[0].index;
                            selectHourlyWeekday(days[idx]);
                        }
                    },
                    scales: {
                        x: {
                            grid: { display: false },
                            ticks: { color: th.textColor, font: { weight: '600' } }
                        },
                        y: {
                            beginAtZero: true,
                            grid: { color: th.gridColor },
                            ticks: { color: th.subTextColor }
                        }
                    },
                    plugins: {
                        legend: { display: true, labels: { color: th.textColor, boxWidth: 12 } }
                    }
                }
            });
        }

        function selectHourlyWeekday(dayKey) {
            if (!currentAnalysisData) return;

            const weekdayWrap = document.getElementById('weekday-filter-buttons');
            const prevDayBtn = weekdayWrap ? weekdayWrap.querySelector('.chart-filter-btn.active') : null;
            document.querySelectorAll('#weekday-filter-buttons .chart-filter-btn').forEach(btn => {
                btn.classList.toggle('active', btn.dataset.day === dayKey);
            });
            const nextDayBtn = weekdayWrap ? weekdayWrap.querySelector('.chart-filter-btn.active') : null;
            _animatePillGlide(weekdayWrap, prevDayBtn, nextDayBtn);

            if (!window.Chart) return;

            // Business hours order: 18:00 -> 23:00, 00:00 -> 06:00
            const businessHours = [18, 19, 20, 21, 22, 23, 0, 1, 2, 3, 4, 5, 6];
            const labels = businessHours.map(h => `${h}時`);

            let womenSeries = [];
            let menSeries = [];

            if (dayKey === 'ALL') {
                womenSeries = businessHours.map(h => (currentAnalysisData.hourly && currentAnalysisData.hourly[h]) || 0);
                menSeries = businessHours.map(h => (currentAnalysisData.hourly_men && currentAnalysisData.hourly_men[h]) || 0);
            } else {
                const dayW = (currentAnalysisData.hourly_by_weekday && currentAnalysisData.hourly_by_weekday[dayKey]) || {};
                const dayM = (currentAnalysisData.hourly_men_by_weekday && currentAnalysisData.hourly_men_by_weekday[dayKey]) || {};
                womenSeries = businessHours.map(h => dayW[h] || 0);
                menSeries = businessHours.map(h => dayM[h] || 0);
            }

            if (hourlyWeekdayChartInstance) {
                hourlyWeekdayChartInstance.destroy();
            }

            const th = getChartThemeColors();
            const ctx = document.getElementById('hourlyWeekdayChart').getContext('2d');
            hourlyWeekdayChartInstance = new Chart(ctx, {
                type: 'line',
                data: {
                    labels: labels,
                    datasets: [
                        {
                            label: '女性平均',
                            data: womenSeries,
                            backgroundColor: th.womenFill,
                            borderColor: th.womenLine,
                            borderWidth: 2,
                            pointRadius: 2.5,
                            fill: true,
                            tension: 0.25
                        },
                        {
                            label: '男性平均',
                            data: menSeries,
                            backgroundColor: th.menFill,
                            borderColor: th.menLine,
                            borderWidth: 2,
                            pointRadius: 2.5,
                            fill: true,
                            tension: 0.25
                        }
                    ]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    scales: {
                        x: {
                            grid: { display: false },
                            ticks: { color: th.textColor }
                        },
                        y: {
                            beginAtZero: true,
                            grid: { color: th.gridColor },
                            ticks: { color: th.subTextColor }
                        }
                    },
                    plugins: {
                        legend: { display: true, labels: { color: th.textColor, boxWidth: 12 } },
                        tooltip: { mode: 'index', intersect: false }
                    },
                    interaction: { mode: 'nearest', axis: 'x', intersect: false }
                }
            });
        }

        function generateDateButtons(data) {
            currentData = data;
            const container = document.getElementById('date-buttons');
            container.innerHTML = '';

            const dates = new Set();
            (data.recent_trend || []).forEach(d => {
                if (!d || typeof d.x !== 'string') return;
                const dateStr = d.x.split(' ')[0];
                // Only accept YYYY-MM-DD (used in innerHTML / Date parsing below)
                if (/^\d{4}-\d{2}-\d{2}$/.test(dateStr)) dates.add(dateStr);
            });

            allDates = Array.from(dates).sort().reverse();
            visibleDateCount = 7;

            renderDateButtons(true);
        }

        function renderDateButtons(autoSelectFirst = false) {
            const container = document.getElementById('date-buttons');
            container.innerHTML = '';
            const dayNames = ['日', '月', '火', '水', '木', '金', '土'];

            const visibleDates = allDates.slice(0, visibleDateCount);

            visibleDates.forEach((dateStr, idx) => {
                const parts = dateStr.split('-');
                const date = new Date(parseInt(parts[0]), parseInt(parts[1]) - 1, parseInt(parts[2]));
                const dayName = dayNames[date.getDay()];

                const btn = document.createElement('button');
                btn.className = 'date-btn';
                if (autoSelectFirst && idx === 0) btn.classList.add('active');
                btn.innerHTML = `${escapeHtml(parts[1])}/${escapeHtml(parts[2])}<span class="day-name">${dayName}</span>`;
                btn.onclick = (e) => showDailyChart(dateStr, currentData, e);
                container.appendChild(btn);
            });

            if (allDates.length > visibleDateCount) {
                const loadMoreBtn = document.createElement('button');
                loadMoreBtn.className = 'date-btn load-more-btn';
                loadMoreBtn.innerHTML = `もっと見る<span class="day-name">+${allDates.length - visibleDateCount}</span>`;
                loadMoreBtn.onclick = () => {
                    visibleDateCount += 7;
                    renderDateButtons(false);
                };
                container.appendChild(loadMoreBtn);
            }

            if (allDates.length === 0) {
                container.innerHTML = '<span style="font-size:0.8rem; color:var(--text-secondary);">この店舗の日別詳細ログはまだ蓄積されていません</span>';
                document.getElementById('daily-chart-container')?.classList.add('hidden');
                const tableWrap = document.getElementById('daily-log-table-wrap');
                if (tableWrap) { tableWrap.classList.add('hidden'); tableWrap.innerHTML = ''; }
                return;
            }

            if (autoSelectFirst && visibleDates.length > 0) {
                showDailyChart(visibleDates[0], currentData, null);
            }
        }

        function renderDailyLogTable(dateStr, womenData, menData) {
            const wrap = document.getElementById('daily-log-table-wrap');
            if (!wrap) return;
            if (!womenData || womenData.length === 0) {
                wrap.classList.add('hidden');
                wrap.innerHTML = '';
                return;
            }

            const rows = [];
            let peakW = 0, peakM = 0, peakTime = '-';
            for (let i = 0; i < womenData.length; i++) {
                const wObj = womenData[i];
                const mObj = menData[i] || { y: 0 };
                const timeStr = (wObj.x.split(' ')[1] || '').slice(0, 5);
                const w = Number(wObj.y || 0);
                const m = Number(mObj.y || 0);
                const tot = w + m;
                const wPct = tot > 0 ? Math.round((w / tot) * 100) : 0;
                if (w > peakW || (w === peakW && m > peakM)) {
                    peakW = w;
                    peakM = m;
                    peakTime = timeStr;
                }
                rows.push({ timeStr, w, m, tot, wPct });
            }

            // Show latest first for quick inspection
            const reversed = [...rows].reverse();
            let trs = '';
            reversed.forEach(r => {
                const ratioCls = r.w > r.m ? 'daily-col-w' : (r.m > r.w ? 'daily-col-m' : 'daily-col-eq');
                trs += `
                    <tr>
                        <td class="daily-col-time">${escapeHtml(r.timeStr)}</td>
                        <td class="daily-col-w">${r.w}名</td>
                        <td class="daily-col-m">${r.m}名</td>
                        <td class="daily-col-tot">${r.tot}名</td>
                        <td class="${ratioCls}">女性${r.wPct}%</td>
                    </tr>
                `;
            });

            wrap.innerHTML = `
                <div class="daily-log-summary-bar">
                    <span><strong>${escapeHtml(dateStr)}</strong> 営業日ログ（全${rows.length}件）</span>
                    <span>最高ピーク: <strong class="daily-col-w">女性${peakW}名</strong> / <strong class="daily-col-m">男性${peakM}名</strong> (${escapeHtml(peakTime)})</span>
                </div>
                <details class="daily-log-details" ${ IS_STAFF ? 'open' : '' }>
                    <summary>
                        時刻別の詳細数値ログ一覧を表示（${rows.length}回計測）
                    </summary>
                    <div style="max-height:220px; overflow-y:auto; margin-top:8px;">
                        <table class="daily-log-table">
                            <thead>
                                <tr>
                                    <th style="text-align:left;">時刻</th>
                                    <th>女性</th>
                                    <th>男性</th>
                                    <th>合計</th>
                                    <th>比率</th>
                                </tr>
                            </thead>
                            <tbody>${trs}</tbody>
                        </table>
                    </div>
                </details>
            `;
            wrap.classList.remove('hidden');
        }

        async function showDailyChart(dateStr, data, evt) {
            if (evt && evt.target) {
                document.querySelectorAll('.date-btn').forEach(b => b.classList.remove('active'));
                const btnEl = evt.target.closest ? evt.target.closest('.date-btn') : null;
                if (btnEl) btnEl.classList.add('active');
            }

            document.getElementById('daily-chart-container').classList.remove('hidden');

            // Filter data for selected date
            const womenData = (data.recent_trend || []).filter(d => d.x.startsWith(dateStr));
            const menData = (data.recent_trend_men || []).filter(d => d.x.startsWith(dateStr));

            renderDailyLogTable(dateStr, womenData, menData);

            try {
                if (!window.Chart) await loadChartJs();
            } catch (e) {
                console.error(e);
            }
            if (!window.Chart) return;

            // Create labels (time only)
            const labels = womenData.map(d => {
                const timeParts = d.x.split(' ')[1].split(':');
                return `${timeParts[0]}:${timeParts[1]}`;
            });
            const womenValues = womenData.map(d => d.y);
            const menValues = menData.map(d => d.y);

            if (dailyChartInstance) dailyChartInstance.destroy();

            const th = getChartThemeColors();
            const ctx = document.getElementById('dailyChart').getContext('2d');
            dailyChartInstance = new Chart(ctx, {
                type: 'line',
                data: {
                    labels: labels,
                    datasets: [
                        {
                            label: 'Ladies',
                            data: womenValues,
                            backgroundColor: th.womenFill,
                            borderColor: th.womenLine,
                            borderWidth: 1.5,
                            pointRadius: 2,
                            fill: true,
                            tension: 0.1
                        },
                        {
                            label: 'Men',
                            data: menValues,
                            backgroundColor: th.menFill,
                            borderColor: th.menLine,
                            borderWidth: 1.5,
                            pointRadius: 2,
                            fill: true,
                            tension: 0.1
                        }
                    ]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    scales: {
                        y: {
                            beginAtZero: true,
                            grid: { color: th.gridColor },
                            ticks: { color: th.subTextColor }
                        },
                        x: {
                            grid: { display: false },
                            ticks: {
                                color: th.textColor,
                                maxTicksLimit: 12,
                                maxRotation: 0,
                                autoSkip: true
                            }
                        }
                    },
                    plugins: {
                        legend: { display: true, labels: { color: th.textColor, boxWidth: 12 } },
                        tooltip: {
                            mode: 'index',
                            intersect: false,
                        }
                    },
                    interaction: {
                        mode: 'nearest',
                        axis: 'x',
                        intersect: false
                    }
                }
            });
        }

        // Pull to refresh logic
        let touchstartX = 0;
        let touchstartY = 0;
        let touchendY = 0;
        const pullThreshold = 80;
        let isPulling = false;

        const pullIndicator = document.getElementById('pull-indicator');

        function isModalActiveForPull(e) {
            if (document.querySelector('.modal:not(.hidden)')) return true;
            if (e && e.target && e.target.closest && e.target.closest('.portal-global-nav, .filter-bar, .modal')) return true;
            return false;
        }

        document.addEventListener('touchstart', e => {
            if (isModalActiveForPull(e)) {
                isPulling = false;
                return;
            }
            if (window.scrollY === 0 && e.changedTouches && e.changedTouches[0]) {
                touchstartX = e.changedTouches[0].screenX;
                touchstartY = e.changedTouches[0].screenY;
                isPulling = true;
            }
        }, {passive: true});

        document.addEventListener('touchmove', e => {
            if (!isPulling || isModalActiveForPull(e)) {
                isPulling = false;
                pullIndicator?.classList.remove('show');
                return;
            }
            const touch = e.changedTouches && e.changedTouches[0];
            if (!touch) return;
            const dx = Math.abs(touch.screenX - touchstartX);
            const dy = touch.screenY - touchstartY;
            if (dx > 22 && dx > Math.abs(dy) * 0.8) {
                isPulling = false;
                pullIndicator?.classList.remove('show');
                return;
            }
            if (dy > pullThreshold && dy > dx * 1.5) {
                pullIndicator?.classList.add('show');
            } else {
                pullIndicator?.classList.remove('show');
            }
        }, {passive: true});

        document.addEventListener('touchend', e => {
            if (!isPulling || isModalActiveForPull(e)) {
                isPulling = false;
                pullIndicator?.classList.remove('show');
                return;
            }
            const touch = e.changedTouches && e.changedTouches[0];
            const dx = touch ? Math.abs(touch.screenX - touchstartX) : 0;
            touchendY = touch ? touch.screenY : touchstartY;
            const dy = touchendY - touchstartY;
            isPulling = false;
            
            if (dy > pullThreshold && dy > dx * 1.5 && window.scrollY === 0) {
                // Trigger refresh
                manualRefresh();
                setTimeout(() => {
                    pullIndicator?.classList.remove('show');
                }, 1000); // Hide after a bit
            } else {
                pullIndicator?.classList.remove('show');
            }
        });

        // Kick off background events fetch during browser idle time ONLY when events are visible
        if (shouldShowEvents()) {
            if ('requestIdleCallback' in window) {
                window.requestIdleCallback(() => loadEvents(), { timeout: 2800 });
            } else {
                setTimeout(loadEvents, 1600);
            }
        }

        // ==========================================
        // PWA Installation & Add to Home Banner Control
        // ==========================================
        let deferredPwaPrompt = null;
        const PWA_DISMISS_COOLDOWN_MS = 30 * 24 * 60 * 60 * 1000;

        function hidePwaBannerElement() {
            const banner = document.getElementById('pwa-install-banner');
            if (banner) {
                banner.classList.add('hidden');
                banner.hidden = true;
            }
        }

        function isPwaStandalone() {
            if (window.navigator.standalone === true) return true;
            if (window.matchMedia && (
                window.matchMedia('(display-mode: standalone)').matches ||
                window.matchMedia('(display-mode: fullscreen)').matches ||
                window.matchMedia('(display-mode: minimal-ui)').matches ||
                window.matchMedia('(display-mode: window-controls-overlay)').matches
            )) {
                return true;
            }
            if (typeof document.referrer === 'string' && document.referrer.startsWith('android-app://')) {
                return true;
            }
            try {
                const qs = new URLSearchParams(window.location.search || '');
                if (qs.get('v') === 'pwa') {
                    sessionStorage.setItem('aiseki_pwa_session', '1');
                    return true;
                }
                if (sessionStorage.getItem('aiseki_pwa_session') === '1') return true;
                if (localStorage.getItem('pwa_installed') === '1') return true;
            } catch (e) {}
            return document.documentElement.classList.contains('is-pwa-standalone');
        }

        function isIosDevice() {
            const ua = window.navigator.userAgent.toLowerCase();
            return /iphone|ipad|ipod/.test(ua) ||
                   (window.navigator.platform === 'MacIntel' && window.navigator.maxTouchPoints > 1);
        }

        function isMobileInstallTarget() {
            if (isIosDevice()) return true;
            const ua = window.navigator.userAgent.toLowerCase();
            return /android/.test(ua);
        }

        window.addEventListener('beforeinstallprompt', (e) => {
            // Prevent Chrome mini-infobar on mobile and store prompt for the install button
            e.preventDefault();
            deferredPwaPrompt = e;
            if (isPwaStandalone()) {
                hidePwaBannerElement();
            }
        });

        window.addEventListener('appinstalled', () => {
            deferredPwaPrompt = null;
            document.documentElement.classList.add('is-pwa-standalone');
            try {
                localStorage.setItem('pwa_installed', '1');
                sessionStorage.setItem('aiseki_pwa_session', '1');
            } catch (e) {}
            dismissPwaBanner();
        });

        if (window.matchMedia) {
            const standaloneMql = window.matchMedia('(display-mode: standalone)');
            const onDisplayModeChange = (ev) => {
                if (ev && ev.matches) {
                    document.documentElement.classList.add('is-pwa-standalone');
                    hidePwaBannerElement();
                }
            };
            if (typeof standaloneMql.addEventListener === 'function') {
                standaloneMql.addEventListener('change', onDisplayModeChange);
            } else if (typeof standaloneMql.addListener === 'function') {
                standaloneMql.addListener(onDisplayModeChange);
            }
        }

        function checkPwaBannerVisibility() {
            if (IS_STAFF || isPwaStandalone() || !isMobileInstallTarget()) {
                if (isPwaStandalone()) {
                    document.documentElement.classList.add('is-pwa-standalone');
                }
                hidePwaBannerElement();
                return;
            }

            const banner = document.getElementById('pwa-install-banner');
            if (!banner) return;

            let eligibleVisit = false;
            try {
                const dismissedAt = localStorage.getItem('pwa_dismissed_at');
                if (dismissedAt) {
                    const elapsed = Date.now() - parseInt(dismissedAt, 10);
                    if (elapsed < PWA_DISMISS_COOLDOWN_MS) {
                        hidePwaBannerElement();
                        return;
                    }
                }
                const visitCount = parseInt(localStorage.getItem('aiseki_visit_count') || '1', 10) || 1;
                const conciergeDone = localStorage.getItem('aiseki_concierge_done') === '1';
                const highIntentNow = (pinnedStores && pinnedStores.length > 0 && lastPinnedStoreName !== '') || (_openedDistinctStores && _openedDistinctStores.size >= 2);
                eligibleVisit = (visitCount >= 2) || conciergeDone || highIntentNow;
            } catch (e) {
                eligibleVisit = false;
            }

            if (!eligibleVisit) {
                hidePwaBannerElement();
                return;
            }

            banner.hidden = false;
            banner.classList.remove('hidden');
        }

        function triggerPwaInstall() {
            if (deferredPwaPrompt) {
                deferredPwaPrompt.prompt();
                deferredPwaPrompt.userChoice.then((choiceResult) => {
                    if (choiceResult.outcome === 'accepted') {
                        try { localStorage.setItem('pwa_installed', '1'); } catch (e) {}
                        dismissPwaBanner();
                    }
                    deferredPwaPrompt = null;
                });
            } else if (isIosDevice()) {
                openPwaGuideModal();
            } else {
                openPwaGuideModal();
            }
        }

        function dismissPwaBanner() {
            hidePwaBannerElement();
            try {
                localStorage.setItem('pwa_dismissed_at', Date.now().toString());
            } catch (e) {}
        }

        function openPwaGuideModal() {
            const modal = document.getElementById('pwa-guide-modal');
            if (modal) {
                modal.classList.remove('hidden');
                activateModalA11y('pwa-guide-modal');
            }
        }

        function closePwaGuideModal() {
            const modal = document.getElementById('pwa-guide-modal');
            if (modal) modal.classList.add('hidden');
            deactivateModalA11y('pwa-guide-modal');
        }

        // Hydrate SSR / cached status AFTER all top-level const/let declarations (avoids TDZ ReferenceError in detectBrandInfo/syncPcInspector)
        restoreCachedStatus();

        // Initial fetch (if already rendered from fresh server-embedded data, skip redundant initial /api/status roundtrip)
        if (!_renderedFromSSR) {
            fetchData();
        }

        // Poll every 30 seconds while tab is visible (pause background polling to save battery & server CPU)
        // (Skip while a retry chain is active — the retry timer owns the next request.)
        setInterval(() => {
            if (document.visibilityState !== 'hidden' && !_retryTimer) {
                fetchData();
            }
        }, 30000);

        // PWA / mobile: timers are frozen while the app is in the background.
        // Refresh immediately when the user returns if the shown data is older than 30s (or a retry was deferred while hidden).
        document.addEventListener('visibilitychange', () => {
            if (document.visibilityState !== 'visible') return;
            if (_retryPendingWhileHidden) {
                _retryPendingWhileHidden = false;
                fetchData();
                return;
            }
            if (getStatusAgeSec(window.lastData) > 30) {
                fetchData();
            }
        });

        // Synchronously reconcile PWA banner state without 2s post-load layout shift
        checkPwaBannerVisibility();

        // Unified pageshow handler: bfcache restore cleanup (modals / nav spinners / scroll lock) + silent data refresh
        window.addEventListener('pageshow', (e) => {
            const persisted = Boolean(e && e.persisted);
            document.querySelectorAll('.nav-loading').forEach(el => el.classList.remove('nav-loading'));
            if (persisted) {
                document.querySelectorAll('.modal:not(.hidden)').forEach(m => m.classList.add('hidden'));
                if (document.body) document.body.style.overflow = '';
                const bfContainer = document.querySelector('.container');
                if (bfContainer) bfContainer.inert = false;
                _lastModalInvoker = null;
                if (_modalAbort) {
                    try { _modalAbort.abort(); } catch (err) {}
                    _modalAbort = null;
                }
                if (getStatusAgeSec(window.lastData) > 15) {
                    fetchData();
                }
            } else if (!document.querySelector('.modal:not(.hidden)') && document.body && document.body.style.overflow === 'hidden') {
                document.body.style.overflow = '';
            }
        });

        // =========================================================================
        // v69 Functional UI Micro-Interactions:
        // 1) 1:1 Thumb Swipe Drag-to-Dismiss for Mobile Bottom Sheets (#analysis-modal / #menu-modal)
        // 4) Cross-Document View Transition shared-element pairing (/ <-> /store/<slug>)
        // 6) Horizontal scroller fade-hint fallback for non-scroll-timeline browsers
        // =========================================================================
        (function initFunctionalMicroInteractions() {
            function bindBottomSheetSwipe(modalId, closeFn) {
                const modal = document.getElementById(modalId);
                if (!modal) return;
                const mc = modal.querySelector('.modal-content');
                if (!mc) return;

                let startX = 0;
                let startY = 0;
                let startTime = 0;
                let dragDy = 0;
                let tracking = false;
                let dragging = false;
                let startedOnHandleOrHeader = false;

                function canBeginTrack(target) {
                    if (window.innerWidth > 768) return false;
                    if (modal.classList.contains('hidden') || modal.classList.contains('is-sheet-closing')) return false;
                    if (!target || !target.closest) return false;
                    if (target.closest('button, a, input, select, textarea, summary, canvas, .chart-filters, .mqs-rival-hop-row')) {
                        return false;
                    }
                    const onHeaderOrHandle = Boolean(target.closest('.sheet-drag-handle, .modal-header'));
                    if (!onHeaderOrHandle && mc.scrollTop > 2) return false;
                    startedOnHandleOrHeader = onHeaderOrHandle;
                    return true;
                }

                mc.addEventListener('touchstart', (e) => {
                    if (!e.touches || e.touches.length !== 1) return;
                    if (!canBeginTrack(e.target)) {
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

                mc.addEventListener('touchmove', (e) => {
                    if (!tracking || !e.touches || e.touches.length !== 1) return;
                    const curX = e.touches[0].clientX;
                    const curY = e.touches[0].clientY;
                    const dx = Math.abs(curX - startX);
                    const dy = curY - startY;

                    if (!dragging) {
                        if (dy < 0 || dx > 16 && dx > dy * 0.9) {
                            tracking = false;
                            return;
                        }
                        if (!startedOnHandleOrHeader && mc.scrollTop > 2) {
                            tracking = false;
                            return;
                        }
                        if (dy > 8 && dy > dx * 1.25) {
                            dragging = true;
                            modal.classList.add('is-sheet-dragging');
                        } else {
                            return;
                        }
                    }

                    if (e.cancelable) e.preventDefault();
                    dragDy = Math.max(0, dy);
                    mc.style.transform = `translate3d(0, ${dragDy}px, 0)`;
                    const isLight = document.body.classList.contains('theme-light');
                    const baseAlpha = isLight ? 0.48 : 0.86;
                    const nextAlpha = Math.max(0.08, baseAlpha * (1 - Math.min(0.85, dragDy / 280)));
                    modal.style.backgroundColor = `rgba(0, 0, 0, ${nextAlpha.toFixed(3)})`;
                }, { passive: false });

                function finishTouch() {
                    if (!tracking) return;
                    const wasDragging = dragging;
                    const elapsed = Math.max(1, performance.now() - startTime);
                    const vy = dragDy / elapsed;
                    tracking = false;
                    dragging = false;
                    if (!wasDragging) return;

                    modal.classList.remove('is-sheet-dragging');
                    if (dragDy > 78 || (dragDy > 28 && vy > 0.55)) {
                        closeFn();
                    } else {
                        mc.style.transform = '';
                        modal.style.backgroundColor = '';
                    }
                }

                mc.addEventListener('touchend', finishTouch, { passive: true });
                mc.addEventListener('touchcancel', finishTouch, { passive: true });

                // Also support pointer/mouse drag on .sheet-drag-handle (responsive DevTools & hybrid touch/pen devices)
                const dragHandle = mc.querySelector('.sheet-drag-handle');
                if (dragHandle) {
                    let pActive = false;
                    let pStartY = 0;
                    let pStartTime = 0;
                    let pDy = 0;
                    dragHandle.addEventListener('pointerdown', (e) => {
                        if (e.pointerType === 'touch') return; // handled by touch events above
                        if (window.innerWidth > 768 || modal.classList.contains('hidden') || modal.classList.contains('is-sheet-closing')) return;
                        pActive = true;
                        pStartY = e.clientY;
                        pStartTime = performance.now();
                        pDy = 0;
                        modal.classList.add('is-sheet-dragging');
                        try { dragHandle.setPointerCapture(e.pointerId); } catch (err) {}
                    });
                    dragHandle.addEventListener('pointermove', (e) => {
                        if (!pActive) return;
                        pDy = Math.max(0, e.clientY - pStartY);
                        mc.style.transform = `translate3d(0, ${pDy}px, 0)`;
                    });
                    const endPointer = () => {
                        if (!pActive) return;
                        pActive = false;
                        const vy = pDy / Math.max(1, performance.now() - pStartTime);
                        modal.classList.remove('is-sheet-dragging');
                        if (pDy > 78 || (pDy > 28 && vy > 0.55)) {
                            closeFn();
                        } else {
                            mc.style.transform = '';
                            modal.style.backgroundColor = '';
                        }
                    };
                    dragHandle.addEventListener('pointerup', endPointer);
                    dragHandle.addEventListener('pointercancel', endPointer);
                }
            }

            bindBottomSheetSwipe('analysis-modal', () => closeModal());
            bindBottomSheetSwipe('menu-modal', () => closeMenuModal());

            // 4) Cross-Document View Transitions shared hero pairing (/ <-> /store/<slug>)
            function clearAllStoreVtNames() {
                document.querySelectorAll('[data-an-vt-active="1"]').forEach(el => {
                    el.style.viewTransitionName = '';
                    el.removeAttribute('data-an-vt-active');
                });
            }

            function findCardBySlug(slug) {
                if (!slug || typeof getStoreSlug !== 'function') return null;
                const cards = document.querySelectorAll('#pinned-list > .ranking-item[data-store], #ranking-list > .ranking-item[data-store]');
                for (let i = 0; i < cards.length; i++) {
                    const sName = cards[i].getAttribute('data-store') || '';
                    if (sName && getStoreSlug(sName) === slug) {
                        return cards[i];
                    }
                }
                return null;
            }

            document.addEventListener('click', (e) => {
                if (_prefersReducedMotion()) return;
                const link = e.target && e.target.closest ? e.target.closest('a[href*="/store/"]') : null;
                if (!link) return;
                if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || link.target === '_blank') return;
                const href = link.getAttribute('href') || '';
                const m = href.match(/\/store\/([a-z0-9_-]+)/i);
                if (!m) return;
                const slug = m[1].toLowerCase();
                try { sessionStorage.setItem('an_vt_store_slug', slug); } catch (err) {}

                clearAllStoreVtNames();
                let morphSource = link.closest('.ranking-item[data-store]');
                if (!morphSource) {
                    const openModalEl = document.getElementById('analysis-modal');
                    if (openModalEl && !openModalEl.classList.contains('hidden') && link.closest('#analysis-modal')) {
                        morphSource = openModalEl.querySelector('.modal-content');
                    } else if (link.closest('#pc-store-inspector')) {
                        morphSource = document.getElementById('pc-store-inspector');
                    } else {
                        morphSource = findCardBySlug(slug);
                    }
                }
                if (morphSource) {
                    morphSource.style.viewTransitionName = 'an-store-hero';
                    morphSource.setAttribute('data-an-vt-active', '1');
                    setTimeout(clearAllStoreVtNames, 600);
                }
            }, { capture: true });

            window.addEventListener('pagereveal', (e) => {
                if (!e || !e.viewTransition || _prefersReducedMotion()) return;
                let slug = '';
                try { slug = sessionStorage.getItem('an_vt_store_slug') || ''; } catch (err) {}
                if (!slug) return;
                const card = findCardBySlug(slug);
                if (!card) return;
                clearAllStoreVtNames();
                card.style.viewTransitionName = 'an-store-hero';
                card.setAttribute('data-an-vt-active', '1');
                if (e.viewTransition.finished && typeof e.viewTransition.finished.finally === 'function') {
                    e.viewTransition.finished.finally(() => {
                        clearAllStoreVtNames();
                    });
                }
            });

            // 6) Horizontal scroller fade-hint fallback when CSS scroll-driven animations are unavailable
            const supportsScrollTimeline = Boolean(
                window.CSS &&
                typeof window.CSS.supports === 'function' &&
                window.CSS.supports('(animation-timeline: scroll()) and (animation-range: 0% 100%)')
            );
            if (!supportsScrollTimeline) {
                const scrollers = document.querySelectorAll('.area-quick-chips, .hero-nearby-links, .area-tabs');
                scrollers.forEach(sc => {
                    sc.classList.add('an-hscroll-fade');
                    const syncFade = () => {
                        const maxSc = sc.scrollWidth - sc.clientWidth;
                        sc.classList.toggle('is-fade-left', sc.scrollLeft > 6);
                        sc.classList.toggle('is-fade-right', maxSc > 6 && sc.scrollLeft < maxSc - 6);
                    };
                    sc.addEventListener('scroll', syncFade, { passive: true });
                    window.addEventListener('resize', syncFade, { passive: true });
                    requestAnimationFrame(syncFade);
                });
            }
        })();
