"""Public portal pages, store/brand/area directories, concierge APIs, legal pages, and editorial guides Blueprint."""

import csv
import datetime as _dt_portal
import gzip
import hashlib
import io
import logging
import math
import re
import threading
import time
import urllib.parse

from flask import Blueprint, Response, abort, jsonify, make_response, redirect, render_template, request, session, url_for

import request_guards
from portal_guides import AREA_GUIDES, BRAND_GUIDES, get_stores_for_area
from routes._bridge import core

portal_bp = Blueprint('portal_bp', __name__)

_ANY_EMOJI_RE = re.compile(r'[\U0001F300-\U0001FAFF\u2600-\u27BF\u200D\uFE0E\uFE0F]+')
_KNOWN_BRAND_REDIRECT_SLUGS = frozenset({
    'oriental-lounge', 'ag', 'jis', 'asobibar',
    'xix', 'yatakoi', 'clovers', 'alfa',
})


@portal_bp.app_template_filter('strip_emoji')
def _jinja_strip_emoji(val):
    if val is None:
        return ''
    return re.sub(r'\s{2,}', ' ', _ANY_EMOJI_RE.sub('', str(val))).strip()

STORE_PAGE_NEARBY_LIMIT = 6
STORE_PAGE_COMPARE_LIMIT = 4

_MONTHLY_CSV_CACHE = {}
_MONTHLY_CSV_LOCK = threading.Lock()
_MONTHLY_CSV_ROWS_LOCKS = {}
_MONTHLY_CSV_LAST_GOOD = {}
_MONTHLY_CSV_TTL = 900.0

_STATS_PAGE_LOCKS = {'monthly': threading.Lock(), 'year_end': threading.Lock()}
_STATS_NEG_MEMO = {}  # key -> (mono_ts, payload)
_STATS_NEG_TTL_SEC = 10.0

# Public-request forecast backfill debounce (15 min) so cold /stats or /api/forecast-accuracy
# traffic cannot continuously re-spawn heavy history scans on the 512MB Fly Postgres VM.
_last_public_backfill_mono = 0.0
_PUBLIC_BACKFILL_DEBOUNCE_SEC = 900.0
_public_backfill_lock = threading.Lock()


def _maybe_trigger_public_backfill(rep) -> None:
    """Trigger async forecast backfill from public traffic at most once per 15 minutes (never in testing)."""
    global _last_public_backfill_mono
    if core.app.testing or not isinstance(rep, dict):
        return
    try:
        if int((rep.get('summary') or {}).get('resolved_count', 0) or 0) != 0:
            return
    except (TypeError, ValueError):
        return
    now_mono = time.monotonic()
    with _public_backfill_lock:
        if now_mono - _last_public_backfill_mono < _PUBLIC_BACKFILL_DEBOUNCE_SEC:
            return
        _last_public_backfill_mono = now_mono
    try:
        core.local_db.trigger_forecast_backfill_async(days=30, min_existing=80, max_rows=4500)
    except Exception as err:
        logging.getLogger(__name__).warning('public forecast backfill trigger failed: %s', err)


def _gov_hidden_sets() -> tuple:
    """Fetch governance hidden brand/store sets once (never raises)."""
    try:
        import ops_governance
        return set(ops_governance.get_hidden_brands() or ()), set(ops_governance.get_hidden_stores() or ())
    except Exception:
        return set(), set()


def _is_hidden_with(store_name: str, hb: set, hs: set) -> bool:
    """Signature-independent hidden check using pre-fetched sets (avoids N× job_state reads in loops)."""
    if not store_name or (not hb and not hs):
        return False
    try:
        import ops_governance
        import store_master
        canon = store_master.to_internal_store_name(store_name) or store_name
        if canon in hs or store_name in hs:
            return True
        return ops_governance.ops_brand_key_of(canon) in hb
    except Exception:
        return False


def clear_monthly_csv_cache():
    with _MONTHLY_CSV_LOCK:
        _MONTHLY_CSV_CACHE.clear()
        _MONTHLY_CSV_LAST_GOOD.clear()
    with _STATS_PAGE_LOCKS['monthly']:
        _STATS_NEG_MEMO.clear()


def _nearest_stores_with_km(sname, candidates, limit):
    """Return [(store_name, km_or_None), ...] ordered by straight-line distance from `sname`."""
    import store_master
    base = store_master.get(sname) or {}
    blat, blng = base.get('lat'), base.get('lng')
    cands = [c for c in candidates if c and c != sname]
    if blat is None or blng is None:
        return [(c, None) for c in cands[:limit]]

    def _dist(name):
        meta = store_master.get(name) or {}
        lat, lng = meta.get('lat'), meta.get('lng')
        if lat is None or lng is None:
            return float('inf')
        p1, p2 = math.radians(blat), math.radians(lat)
        dp, dl = p2 - p1, math.radians(lng - blng)
        a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
        return 6371.0 * 2 * math.asin(math.sqrt(min(1.0, a)))

    scored = sorted(((c, _dist(c)) for c in cands), key=lambda t: t[1])
    return [(c, (None if d == float('inf') else d)) for c, d in scored[:limit]]


def _nearest_store_names(sname, candidates, limit):
    """Order candidate store names by straight-line distance from `sname` (store_master lat/lng)."""
    return [n for n, _ in core._nearest_stores_with_km(sname, candidates, limit)]


def _trim_nearby_comparison(sname, comparison, limit):
    """Keep the current store and its nearest rivals (max `limit` columns).
    The full cluster board stays available on /price-comparison."""
    if not comparison or not comparison.get('stores'):
        return comparison
    stores = list(comparison['stores'])
    if len(stores) <= limit:
        return comparison
    by_name = {st.get('name') or st.get('store_name'): st for st in stores}
    keep = [st for st in stores if st.get('is_current_store')]
    rest_names = [n for n, st in by_name.items() if n and st not in keep]
    for n in core._nearest_store_names(sname, rest_names, len(rest_names)):
        if len(keep) >= limit:
            break
        keep.append(by_name[n])
    trimmed = dict(comparison)
    trimmed['stores'] = keep[:limit]
    trimmed['total_cluster_stores'] = len(stores)
    return trimmed


@portal_bp.route('/oriental-lounge')
def brand_oriental_lounge():
    return _render_brand_page('oriental-lounge')


@portal_bp.route('/ag')
def brand_ag():
    return _render_brand_page('ag')


@portal_bp.route('/jis')
def brand_jis():
    return _render_brand_page('jis')


@portal_bp.route('/asobibar')
def brand_asobibar():
    return _render_brand_page('asobibar')


@portal_bp.route('/xix')
def brand_xix_redirect():
    return core._redirect_preserving_query('/store/xix-okayama', code=301)


@portal_bp.route('/yatakoi')
def brand_yatakoi_redirect():
    return core._redirect_preserving_query('/store/yatakoi-umeda', code=301)


@portal_bp.route('/clovers')
def brand_clovers_redirect():
    return core._redirect_preserving_query('/store/clovers-hiroshima', code=301)


@portal_bp.route('/alfa')
def brand_alfa_redirect():
    return core._redirect_preserving_query('/store/alfa-hiroshima', code=301)


@portal_bp.route('/brand/<slug>', methods=['GET'])
def brand_legacy_prefix_redirect(slug):
    """P3 canonical redirect: /brand/<slug> -> /<slug> (301 preserving query string) for known brands."""
    norm_slug = (slug or '').strip().lower()
    if norm_slug in _KNOWN_BRAND_REDIRECT_SLUGS:
        return core._redirect_preserving_query(f'/{norm_slug}', code=301)
    abort(404)


@portal_bp.route('/price', methods=['GET'])
def price_legacy_redirect():
    """P3 canonical redirect: /price -> /price-comparison (301 preserving query string)."""
    return core._redirect_preserving_query('/price-comparison', code=301)


def _render_brand_page(brand_slug):
    import ops_governance
    import store_hours
    import store_master
    if ops_governance.is_brand_hidden(brand_slug):
        resp = make_response(
            render_template(
                'error.html',
                code=410,
                title='このページの掲載は終了しました',
                message='運営方針に基づき、対象ブランドの掲載を取り下げています。',
            ),
            410,
        )
        resp.headers['X-Robots-Tag'] = 'noindex, nofollow'
        return resp
    core.restore_latest_data_if_empty()
    core.trigger_background_fetch_if_needed()
    brand = BRAND_GUIDES.get(brand_slug)
    if not brand:
        return redirect(url_for('index'))

    try:
        wf_map_30d = core.local_db.get_all_stores_hourly_waveforms(allow_blocking=False) or {}
    except Exception:
        wf_map_30d = {}

    def _safe_wf_slot(pt):
        if not isinstance(pt, dict):
            return None
        if pt.get('w') is None or pt.get('m') is None:
            return None
        if int(pt.get('n') or 0) < 5 or float(pt.get('total') or 0.0) < 1.0:
            return None
        return pt

    def _render():
        with core.data_lock:
            raw_copy = list(core.latest_data.get('full_data') or [])
            last_updated = core.latest_data.get('last_updated') or '--:--'
        raw_stores = ops_governance.filter_visible_stores(raw_copy)

        master = store_master.load() or {}
        live_map = {s.get('name'): s for s in raw_stores}
        hb, hs = _gov_hidden_sets()
        all_names = [
            n for n in dict.fromkeys(list(live_map.keys()) + list(master.keys()))
            if n and not _is_hidden_with(n, hb, hs)
        ]

        matched = []
        import price_comparison
        for sname in all_names:
            if store_master.brand_key_of(sname) == brand_slug:
                s_live = live_map.get(sname, {})
                info = master.get(sname, {})
                reg = info.get('region') or s_live.get('region') or core.detect_region(sname)
                w_cnt = int(s_live.get('women', 0) or 0)
                m_cnt = int(s_live.get('men', 0) or 0)
                h_info = store_hours.get_business_hours_status(sname, total_guests=(w_cnt + m_cnt))
                p_prof = None
                try:
                    p_prof = price_comparison.get_store_price_profile(sname, live_store=s_live)
                except Exception:
                    p_prof = None
                wf_st = wf_map_30d.get(sname) if isinstance(wf_map_30d, dict) else None
                wf_h22 = _safe_wf_slot(wf_st.get('h22') if isinstance(wf_st, dict) else None)
                wf_h00 = _safe_wf_slot(wf_st.get('h00') if isinstance(wf_st, dict) else None)
                matched.append({
                    'name': sname,
                    'seo_name': store_master.seo_name(sname),
                    'slug': store_master.slug_of(sname),
                    'region': reg,
                    'area_label': info.get('area_label') or s_live.get('area') or '全国',
                    'women': w_cnt,
                    'men': m_cnt,
                    'women_diff': int(s_live.get('women_diff', 0) or 0),
                    'men_diff': int(s_live.get('men_diff', 0) or 0),
                    'is_open_now': h_info['is_open_now'],
                    'is_suspended': bool(h_info.get('is_suspended')),
                    'suspension_badge': h_info.get('suspension_badge'),
                    'suspension_short': h_info.get('suspension_short'),
                    'today_hours_label': h_info['today_hours_label'],
                    'hours_label': h_info['hours_label'],
                    'solo_rule': (p_prof or {}).get('solo_rule') or '',
                    'est_weekday_label': (p_prof or {}).get('est_60m_weekday_label') or '',
                    'est_weekend_label': (p_prof or {}).get('est_60m_weekend_label') or '',
                    'vibe_short': (p_prof or {}).get('vibe_short') or '',
                    'wf_h22': wf_h22,
                    'wf_h00': wf_h00,
                })

        matched.sort(
            key=lambda x: (
                x.get('region') != 'Korea',
                not bool(x.get('is_suspended')),
                x['women'],
                x['men'],
                bool(x.get('is_open_now')),
            ),
            reverse=True,
        )
        dom_rank = 0
        for item in matched:
            if item.get('region') != 'Korea':
                dom_rank += 1
                item['rank_num'] = dom_rank
            else:
                item['rank_num'] = None
        total_w = sum(x['women'] for x in matched)
        total_m = sum(x['men'] for x in matched)
        open_dom_cnt = sum(
            1 for x in matched
            if x.get('region') != 'Korea' and (bool(x.get('is_open_now')) or (x['women'] + x['men']) > 0)
        )
        top_live_stores = [
            x for x in matched
            if x.get('region') != 'Korea' and (x['women'] + x['men']) > 0
        ][:3]
        import affiliate_manager
        brand_code_map = {
            'oriental-lounge': 'OLG',
            'ag': 'ag',
            'jis': 'JIS',
            'asobibar': 'ASOBIBAR',
        }
        brand_spec = price_comparison.BRAND_PRICE_SPECS.get(brand_code_map.get(brand_slug, ''))
        surface_smart_cta = affiliate_manager.build_surface_smart_cta(
            matched,
            source_path=f"/{brand_slug}",
            surface_label=f"{brand['name']}全店",
            allow_blocking=False,
        )

        return render_template(
            'brand_page.html',
            brand=brand,
            brand_spec=brand_spec,
            stores=matched,
            store_count=len(matched),
            domestic_store_count=dom_rank,
            open_store_count=open_dom_cnt,
            top_live_stores=top_live_stores,
            total_women=total_w,
            total_men=total_m,
            last_updated=last_updated,
            surface_smart_cta=surface_smart_cta,
            is_staff=bool(session.get('is_staff')),
        )
    import affiliate_manager as _am_brand
    _has_brand_wf = bool(wf_map_30d)
    brand_cache_sig = (
        'brand',
        brand_slug,
        _has_brand_wf,
        _am_brand.are_slots_sharing_url('dating_bachelor', 'dating_instant', allow_blocking=False),
        _am_brand.is_slot_monetized('women_beauty_clinic', allow_blocking=False),
        _am_brand.is_slot_monetized('women_dating_bachelor', allow_blocking=False),
    )
    return core._get_cached_html_or_render(brand_cache_sig, _render)


@portal_bp.route('/store/<store_slug>')
def store_detail_page(store_slug):
    import ops_governance
    import store_hours
    import store_master
    legacy_target = store_master.legacy_redirect_for_slug(store_slug)
    if legacy_target:
        return core._redirect_preserving_query(legacy_target, code=301)

    core.restore_latest_data_if_empty()
    core.trigger_background_fetch_if_needed()
    with core.data_lock:
        raw_copy = list(core.latest_data.get('full_data') or [])
        last_updated = core.latest_data.get('last_updated') or '--:--'
        is_seed_live = bool(core.latest_data.get('is_seed'))
    raw_stores = ops_governance.filter_visible_stores(raw_copy)

    sname = store_master.store_by_slug(store_slug, live_stores=raw_stores)
    if not sname:
        abort(404)
    if ops_governance.is_store_hidden(sname):
        resp = make_response(
            render_template(
                'error.html',
                code=410,
                title='この店舗ページの掲載は終了しました',
                message='運営方針に基づき、当該店舗の掲載を取り下げています。',
            ),
            410,
        )
        resp.headers['X-Robots-Tag'] = 'noindex, nofollow'
        return resp

    def _render():
        store_analytics = None
        try:
            store_analytics = core.local_db.get_store_7day_analytics(sname)
        except Exception:
            pass
        info = store_master.get(sname) or {}
        live_map = {s.get('name'): s for s in raw_stores}
        live_data_missing = sname not in live_map
        s_live = live_map.get(sname) or {}

        women = int(s_live.get('women', 0) or 0)
        men = int(s_live.get('men', 0) or 0)
        tot = women + men
        wpct = round((women / tot) * 100) if tot > 0 else 50
        hours_info = store_hours.get_business_hours_status(sname, total_guests=tot)

        bkey = store_master.brand_key_of(sname)
        raw_brand = info.get('brand') or ''
        if bkey == 'oriental-lounge':
            brand_label = 'オリエンタルラウンジ'
            brand_slug = 'oriental-lounge'
            official_url = 'https://oriental-lounge.com/'
        elif bkey == 'ag':
            brand_label = 'ag（アグ）'
            brand_slug = 'ag'
            official_url = 'https://ag-ree.jp/'
        elif bkey == 'jis':
            brand_label = 'JIS（ジス）'
            brand_slug = 'jis'
            official_url = 'https://jis.bar/'
        elif bkey == 'asobibar':
            brand_label = 'ASOBIBAR（アソビバー）'
            brand_slug = 'asobibar'
            official_url = 'https://asobibar.net/'
        else:
            brand_label = {
                'ALFA': '相席ラウンジALFA（アルファ）',
                'CLOVERS': '相席CLOVERS（クローバーズ）',
                'XIX': '相席ラウンジXIX（ジックス）',
                'YATAKOI': 'ヤタコイ',
                'ヤタコイ': 'ヤタコイ',
            }.get(raw_brand, raw_brand or '相席ラウンジ')
            brand_slug = ''
            official_url = {
                'ALFA': 'https://aiseki-hiroshima.com/',
                'CLOVERS': 'https://bar-clovers.com/',
                'XIX': 'https://xix-thelounge.com/',
                'YATAKOI': 'https://yatakoi.com/',
                'ヤタコイ': 'https://yatakoi.com/',
            }.get(raw_brand, 'https://oriental-lounge.com/')

        susp_info = store_master.suspension_info(sname) if tot == 0 else None

        if susp_info:
            crowd_comment = susp_info['suspension_badge']
        elif live_data_missing:
            if hours_info['is_open_now']:
                crowd_comment = f"ライブデータ取得待機中（本日 {hours_info['today_hours_label']}）"
            else:
                crowd_comment = f"営業時間外（本日 {hours_info['today_hours_label']}）"
        elif tot == 0:
            if hours_info['is_open_now']:
                crowd_comment = f"営業中｜現在 0 : 0（本日 {hours_info['today_hours_label']}）"
            else:
                crowd_comment = f"営業時間外（本日 {hours_info['today_hours_label']}）"
        elif women < 10:
            if women >= men:
                crowd_comment = f'少人数・立ち上がり中（女性{women}名｜基準10名未満）'
            else:
                crowd_comment = f'少人数・男性先行（女性{women}名 / 男性{men}名）'
        elif women > men:
            crowd_comment = f'女性優位・好バランス（女性+{women - men}名）'
        elif women == men:
            crowd_comment = '男女比1:1 バランス良好'
        else:
            crowd_comment = '男性先行・近隣店舗との比較推奨'

        map_anchor = info.get('map_anchor') or store_master.seo_name(sname)
        map_url = f"https://www.google.com/maps/search/?api=1&query={urllib.parse.quote(map_anchor)}"

        area_slug = info.get('area_slug')
        area_info = AREA_GUIDES.get(area_slug) if area_slug else None

        nearby_limit = core.STORE_PAGE_NEARBY_LIMIT
        nearby_stores = []
        if area_slug:
            area_live = [
                o for o in get_stores_for_area(area_slug, raw_stores)
                if o.get('name')
                and o.get('name') != sname
                and not (
                    store_master.is_temporarily_closed(o.get('name'))
                    and (int(o.get('women') or 0) + int(o.get('men') or 0)) == 0
                )
            ]
            nearest_with_km = core._nearest_stores_with_km(sname, [o.get('name') for o in area_live], nearby_limit)
            nearest_names = [n for n, _ in nearest_with_km]
            km_map = {n: km for n, km in nearest_with_km}
            area_live.sort(key=lambda o: nearest_names.index(o.get('name')) if o.get('name') in nearest_names else 999)
            for other_s in area_live[:nearby_limit]:
                oname = other_s.get('name')
                if oname and oname != sname:
                    ow = int(other_s.get('women', 0))
                    om = int(other_s.get('men', 0))
                    otot = ow + om
                    oh_info = store_hours.get_business_hours_status(oname, total_guests=otot)
                    dkm = km_map.get(oname)
                    walk_min = int(max(1, round(dkm * 1.3 / 0.08))) if (dkm is not None and dkm <= 1.0) else None
                    o_disp = (store_master.get(oname) or {}).get('display_name') or store_master.seo_name(oname)
                    o_bkey = store_master.brand_key_of(oname)
                    o_short_brand = {
                        'oriental-lounge': 'オリエンタルラウンジ',
                        'ag': 'ag（アグ）',
                        'jis': 'JIS（ジス）',
                        'asobibar': 'ASOBIBAR（アソビバー）',
                    }.get(o_bkey, '')
                    o_compact_name = store_master.seo_name(oname)
                    if o_short_brand and o_disp and not o_disp.startswith(o_short_brand):
                        sep = '' if o_short_brand.endswith('）') else ' '
                        o_compact_name = f"{o_short_brand}{sep}{o_disp}"
                    nearby_stores.append({
                        'name': oname,
                        'seo_name': store_master.seo_name(oname),
                        'compact_name': o_compact_name,
                        'slug': store_master.slug_of(oname),
                        'women': ow,
                        'men': om,
                        'women_diff': int(other_s.get('women_diff', 0) or 0),
                        'men_diff': int(other_s.get('men_diff', 0) or 0),
                        'wpct': round((ow / otot) * 100) if otot > 0 else 0,
                        'is_open_now': oh_info['is_open_now'],
                        'today_hours_label': oh_info['today_hours_label'],
                        'hours_label': oh_info['hours_label'],
                        'hours_spec': oh_info['schedule_spec'],
                        'dist_km': round(dkm, 2) if dkm is not None else None,
                        'walk_min': walk_min,
                    })

        hero_nearby_stores = nearby_stores[:3]
        hero_nearby_is_walkable = any(ns.get('walk_min') is not None for ns in hero_nearby_stores)
        hero_nearby_gap_pt = None
        if tot >= 10 and hero_nearby_stores:
            _gaps = [
                abs(wpct - ns['wpct'])
                for ns in hero_nearby_stores
                if (ns['women'] + ns['men']) >= 10 and (ns.get('walk_min') is not None or not hero_nearby_is_walkable)
            ]
            if _gaps:
                hero_nearby_gap_pt = max(_gaps)

        store_obj = {
            'name': sname,
            'seo_name': store_master.seo_name(sname),
            'slug': store_master.slug_of(sname),
            'area_label': info.get('area_label') or s_live.get('area') or '全国',
            'brand_label': brand_label,
            'brand_slug': brand_slug,
            'official_url': official_url,
            'women': women,
            'men': men,
            'women_diff': int(s_live.get('women_diff', 0) or 0),
            'men_diff': int(s_live.get('men_diff', 0) or 0),
            'total': tot,
            'wpct': wpct if tot > 0 else 0,
            'live_data_missing': live_data_missing,
            'crowd_comment': crowd_comment,
            'map_url': map_url,
            'is_open_now': hours_info['is_open_now'],
            'is_suspended': bool(susp_info),
            'suspension_info': susp_info,
            'today_hours_label': hours_info['today_hours_label'],
            'hours_label': hours_info['hours_label'],
            'hours_spec': hours_info['schedule_spec'],
            'opening_hours_specification': hours_info.get('opening_hours_specification') or store_hours.get_store_opening_hours_specification(sname),
            'lat': info.get('lat'),
            'lng': info.get('lng'),
            'map_anchor': map_anchor,
            'pos_telemetry': s_live.get('pos_telemetry'),
            'price_range': '女性 無料 / 男性 時間制' if ('ソウル' in sname) else '女性 無料 / 男性 店舗別料金',
            'romanized_name': store_master.romanized_name(sname),
            'title_alias': store_master.title_romanized_alias(sname),
            'search_aliases': store_master.search_aliases(sname),
        }
        try:
            core._attach_store_benchmarks(store_obj, sname, women, men, core.local_db.get_all_stores_live_benchmarks(allow_blocking=False))
        except Exception:
            core._attach_store_benchmarks(store_obj, sname, women, men, {})
        try:
            import moat_intelligence
            moat_intelligence.enrich_stores_with_moat_signals(
                [store_obj], allow_weather_blocking=False, context_stores=raw_stores
            )
        except Exception:
            pass

        hb, hs = _gov_hidden_sets()
        nearby_comparison = None
        self_prof = None
        try:
            import price_comparison
            nearby_comparison = price_comparison.get_nearby_comparison_for_store(sname, live_stores=raw_stores)
            if isinstance(nearby_comparison, dict) and isinstance(nearby_comparison.get('stores'), list) and (hb or hs):
                nearby_comparison = dict(nearby_comparison)
                nearby_comparison['stores'] = [
                    st for st in nearby_comparison['stores']
                    if not _is_hidden_with((st or {}).get('name') or (st or {}).get('store_name') or '', hb, hs)
                ]
            nearby_comparison = core._trim_nearby_comparison(sname, nearby_comparison, core.STORE_PAGE_COMPARE_LIMIT)
            self_prof = (nearby_comparison or {}).get('self_profile') if isinstance(nearby_comparison, dict) else None
            if not isinstance(self_prof, dict):
                self_prof = price_comparison.get_store_price_profile(sname, live_store=s_live)
            if 'ソウル' not in sname and isinstance(self_prof, dict):
                est_lbl = str(self_prof.get('est_60m_weekday_label') or '')
                m_yen = re.search(r'([0-9,]+円)', est_lbl)
                if m_yen:
                    flat_sfx = '（定額）' if self_prof.get('is_flat_rate') else ''
                    store_obj['price_range'] = f"男性 {m_yen.group(1)}〜{flat_sfx} / 女性 無料"
        except Exception:
            pass

        store_insight = None
        try:
            import store_insights
            all_master = store_master.load() or {}
            area_peer_names = [
                n for n, meta in all_master.items()
                if area_slug and (meta or {}).get('area_slug') == area_slug and not _is_hidden_with(n, hb, hs)
            ]
            store_insight = store_insights.build_store_insight(
                sname,
                store_master.seo_name(sname),
                area_label=(area_info or {}).get('short_name') or store_obj['area_label'],
                area_store_names=area_peer_names,
                seo_name_fn=store_master.seo_name,
                nearest=core._nearest_stores_with_km(
                    sname,
                    [n for n in all_master.keys() if 'ソウル' not in n and not _is_hidden_with(n, hb, hs)],
                    3,
                ),
            )
        except Exception as e:
            logging.warning(f"[store_insight] {sname}: {e}")

        import store_dossiers
        store_dossier = store_dossiers.get_store_dossier(sname)

        has_sufficient_store_data = bool(
            tot > 0
            or store_insight
            or store_dossier
            or (store_analytics and int(store_analytics.get('max_7d_women') or 0) > 0)
        )

        store_smart_cta = None
        if 'ソウル' not in sname:
            try:
                import affiliate_manager
                store_smart_cta = affiliate_manager.build_store_smart_cta(
                    store_obj,
                    nearby_stores=nearby_stores,
                    area_slug=area_slug,
                )
            except Exception as e:
                logging.warning(f"[store_smart_cta] {sname}: {e}")

        store_votes = {'smooth': 0, 'waiting': 0, 'lively': 0, 'reported_wait_avg': None, 'reported_wait_samples': 0}
        watch_counts = {'store_name': sname, 'watching_count': 0}
        store_offhours_brief = None
        if 'ソウル' not in sname:
            try:
                store_votes = core.local_db.get_recent_votes(store_name=sname, hours=4) or store_votes
            except Exception:
                pass
            try:
                watch_counts = core.local_db.get_watch_intent_counts(store_name=sname, hours=6) or watch_counts
            except Exception:
                pass
            try:
                if hasattr(core.local_db, 'get_daytime_briefing_summary'):
                    dbrief = core.local_db.get_daytime_briefing_summary(allow_blocking=False) or {}
                    y_rec = (dbrief.get('per_store_yesterday') or {}).get(sname)
                    w_rec = (dbrief.get('per_store_tonight_wd') or {}).get(sname)
                    a2c = dbrief.get('area_to_city_map') or {}
                    ckey = '' if '仙台' in sname else a2c.get(area_slug or '', '')
                    city_evs = [
                        e for e in (dbrief.get('today_arena_events') or [])
                        if ckey and e.get('city_key') == ckey
                    ]
                    if y_rec or w_rec or city_evs:
                        store_offhours_brief = {
                            'today_wd_ja': dbrief.get('today_wd_ja') or '',
                            'yesterday_wd_ja': dbrief.get('yesterday_wd_ja') or '',
                            'yesterday': y_rec,
                            'tonight_wd': w_rec,
                            'city_arena_today': city_evs[:2],
                        }
            except Exception:
                store_offhours_brief = None

        related_guides = []
        if brand_slug:
            related_guides.append({
                'href': f'/{brand_slug}',
                'title': f'{brand_label}全店の現在人数・料金早見一覧',
            })
        if area_slug == 'shinjuku' or '新宿' in sname:
            related_guides.append({
                'href': '/guide/shinjuku',
                'title': '新宿の相席ラウンジ3店舗データ比較｜東口2店と西新宿の使い分け',
            })
        elif area_slug == 'shibuya':
            related_guides.append({
                'href': '/guide/shibuya-ebisu-comparison',
                'title': '渋谷・恵比寿5店舗の時間波形と山手線1駅比較',
            })
        elif area_slug == 'tokyo-east':
            related_guides.append({
                'href': '/guide/ueno-kinshicho-machida',
                'title': '上野・錦糸町・町田・柏 沿線5店舗の実測データ比較',
            })
        elif area_slug in ('kanto', 'yokohama', 'omiya'):
            related_guides.append({
                'href': '/guide/yokohama-omiya-kanto',
                'title': '横浜・大宮・宇都宮・高崎 関東5店舗の時間波形・料金比較',
            })
        elif area_slug in ('osaka', 'umeda', 'namba'):
            try:
                _osaka_item = core.scheduled_articles.get_article_by_slug('osaka-kita-vs-minami')
                if _osaka_item and core.scheduled_articles.is_published(_osaka_item):
                    related_guides.append({
                        'href': '/guide/osaka-kita-vs-minami',
                        'title': '大阪キタ（梅田）vsミナミ（難波・心斎橋）実測データ比較',
                    })
            except Exception:
                pass
        elif area_slug == 'nagoya':
            related_guides.append({
                'href': '/guide/nagoya-sakae-nishiki',
                'title': '名古屋（栄・錦・住吉）5店舗の時間波形と料金比較',
            })
        elif area_slug == 'fukuoka':
            related_guides.append({
                'href': '/guide/fukuoka-tenjin-kyushu',
                'title': '福岡・天神と九州・沖縄11店舗の3ブランド使い分け・実測比較',
            })
        elif area_slug in ('chugoku-shikoku', 'hiroshima'):
            related_guides.append({
                'href': '/guide/hiroshima-okayama-matsuyama',
                'title': '広島・岡山・松山の6店舗比較｜新天地3店競合と料金構造',
            })
        elif area_slug in ('hokkaido-tohoku', 'sapporo', 'sendai'):
            related_guides.append({
                'href': '/guide/sapporo-sendai-north',
                'title': '札幌すすきの・仙台国分町｜JIS札幌・ag仙台の時間波形と曜日ルール',
            })

        _single_hub_keywords = (
            '金沢', '静岡', '浜松', '新潟', '熊本', '鹿児島', '宮崎', '長崎', '大分',
            '小倉', '沖縄', '松山', '岡山', '高崎', '宇都宮', '柏', '町田',
        )
        _adult_keywords = ('恵比寿', '銀座', '西新宿', '京都', '神戸', '大阪駅前', '梅田')
        if any(k in sname for k in _single_hub_keywords):
            try:
                _loc_item = core.scheduled_articles.get_article_by_slug('local-vs-urban')
                if _loc_item and core.scheduled_articles.is_published(_loc_item):
                    related_guides.append({
                        'href': '/guide/local-vs-urban',
                        'title': '地方1店舗都市と都心大型店の違い｜深夜0時に女性が121%へ増える理由',
                    })
            except Exception:
                pass
        if any(k in sname for k in _adult_keywords):
            try:
                _th_item = core.scheduled_articles.get_article_by_slug('thirties-lounge-guide')
                if _th_item and core.scheduled_articles.is_published(_th_item):
                    related_guides.append({
                        'href': '/guide/thirties-lounge-guide',
                        'title': '30代・アラサーの相席ラウンジ店選び｜落ち着いて話せる店舗と時間帯',
                    })
            except Exception:
                pass

        related_guides.extend([
            {
                'href': '/guide/brand-waveform-asymmetry',
                'title': '5大ブランドの時間波形と男女で真逆になる最適店舗選択',
            },
            {
                'href': '/guide/brand-comparison',
                'title': 'オリエンタルラウンジ・ag（アグ）・JIS（ジス）比較ガイド',
            },
            {
                'href': '/guide/solo-vs-pair',
                'title': '男性1人（ソロ）入店vs2人組の料金・相席率データ検証',
            },
            {
                'href': '/guide/dress-code-cleanliness',
                'title': '服装規定（ドレスコード）と距離70cmの清潔感チェック',
            },
            {
                'href': '/guide/lounge-vs-screened-date',
                'title': '相席ラウンジvs審査制1対1デート 時間帯・予算別の期待値比較',
            },
        ])
        related_guides = related_guides[:6]

        import second_venues
        store_second_venues = None
        try:
            store_second_venues = second_venues.get_second_venues_for_store(sname)
        except Exception as e:
            logging.warning(f"[second_venues] {sname}: {e}")

        # Derive verified operating status, waveform summary & visible FAQ strictly from real measured logs & schedule (AGENTS.md §1)
        store_waveform_summary = None
        store_faq_items = []
        try:
            last_updated_safe = str(last_updated or '').strip()
            if last_updated_safe in ('', '--:--', 'None'):
                last_updated_safe = ''
            today_hours_safe = str(hours_info.get('today_hours_label') or '').strip()
            if today_hours_safe in ('', 'None'):
                today_hours_safe = '公式サイト要確認'
            hours_safe = str(hours_info.get('hours_label') or '').strip()
            if hours_safe in ('', 'None'):
                hours_safe = today_hours_safe
            import time as _time
            _fetched_at = s_live.get('fetched_at')
            is_stale_store = bool(
                is_seed_live
                or s_live.get('is_stale')
                or s_live.get('stale')
                or (
                    isinstance(_fetched_at, (int, float))
                    and (_fetched_at <= 0.0 or (_time.time() - float(_fetched_at) > 1800))
                )
            )
            live_fresh_guests = (not is_stale_store) and (tot > 0)
            has_recent_7d_activity = bool(
                live_fresh_guests
                or (
                    isinstance(store_analytics, dict)
                    and (
                        int(store_analytics.get('max_7d_women') or 0) > 0
                        or int(store_analytics.get('max_7d_men') or 0) > 0
                    )
                )
            )
            if susp_info:
                op_status_code = 'temporarily_closed'
                op_badge = susp_info['suspension_badge']
                op_summary = susp_info['suspension_notice'] or f"{store_obj['seo_name']}は現在営業休止・リアルタイム配信対象外となっています（最新の再開予定は公式サイトをご確認ください）"
            elif live_fresh_guests and hours_info['is_open_now']:
                ts_note = f"{last_updated_safe}時点・" if last_updated_safe else ""
                op_status_code = 'active_open'
                op_badge = '計測中（営業時間内）'
                op_summary = f"直近計測（{ts_note}本日 {today_hours_safe}）で女性{women}名・男性{men}名を記録しています（通常 {hours_safe}）"
            elif live_fresh_guests:
                ts_note = f"{last_updated_safe}時点" if last_updated_safe else "直近"
                op_status_code = 'active_off_hours_stale'
                op_badge = '直近計測あり（通常時間外）'
                op_summary = f"{ts_note}の取得データでは女性{women}名・男性{men}名ですが、現在は通常営業時間外（本日 {today_hours_safe}）のため最新状況は公式サイトをご確認ください"
            elif (live_data_missing or is_stale_store) and hours_info['is_open_now']:
                op_status_code = 'open_pending'
                op_badge = '公式営業時間内（取得待機中）'
                op_summary = f"公式営業時間内（本日 {today_hours_safe}）ですが、現在リアルタイム人数を取得待機中です"
            elif hours_info['is_open_now']:
                op_status_code = 'open_zero'
                op_badge = '公式営業時間内（現在 0 : 0）'
                op_summary = f"公式営業時間内（本日 {today_hours_safe}）で現在の表示人数は 0 : 0 です（開店直後や臨時休業の可能性もあるため最新状況は公式サイトをご確認ください）"
            elif has_recent_7d_activity:
                op_status_code = 'active_off_hours'
                op_badge = '直近7日稼働ログ確認済（現在は時間外）'
                op_summary = f"直近7日間の集計期間内に稼働ログを確認しています（現在は営業時間外｜本日 {today_hours_safe}・通常 {hours_safe}）"
            else:
                op_status_code = 'unverified'
                op_badge = '営業状況確認中（現在は時間外）'
                op_summary = f"現在は通常営業時間外（本日 {today_hours_safe}・通常 {hours_safe}）です。直近7日間の稼働ログが未確認のため、最新の営業状況は公式サイトをご確認ください"
            store_obj['operating_status'] = {
                'status': op_status_code,
                'has_recent_activity': has_recent_7d_activity,
                'is_open_now': bool(hours_info['is_open_now']),
                'badge': op_badge,
                'summary': op_summary,
            }

            if (
                isinstance(store_insight, dict)
                and int(store_insight.get('n_days') or 0) >= 3
                and store_insight.get('hourly_rows')
            ):
                wf_rows = [
                    r for r in store_insight['hourly_rows']
                    if isinstance(r, dict)
                    and isinstance(r.get('avg_w'), (int, float))
                    and isinstance(r.get('avg_m'), (int, float))
                    and (r.get('n') is None or (isinstance(r.get('n'), (int, float)) and int(r.get('n')) >= 2))
                ]
                if wf_rows:
                    peak_row = max(
                        wf_rows,
                        key=lambda r: (float(r['avg_w']) + float(r['avg_m']), float(r['avg_w'])),
                    )
                    store_waveform_summary = {
                        'peak_label': str(peak_row.get('label') or '').strip(),
                        'peak_avg_w': peak_row['avg_w'],
                        'peak_avg_m': peak_row['avg_m'],
                        'peak_wpct': peak_row.get('wpct') if isinstance(peak_row.get('wpct'), (int, float)) else None,
                        'n_days': int(store_insight.get('n_days') or 0),
                    }

            _faq_alias = f"（{store_obj['title_alias']}）" if store_obj.get('title_alias') else ''
            _faq_name = f"{store_obj['seo_name']}{_faq_alias}"
            _faq_op_ans = (
                f"{store_obj['operating_status']['summary']}。"
                "臨時休業や特別営業・最新の入店条件は来店前に公式サイトでご確認ください。"
            )
            _faq_crowd_parts = []
            if live_fresh_guests:
                _ts_pfx = f"{last_updated_safe}時点の" if last_updated_safe else "直近取得時点の"
                if op_status_code == 'active_off_hours_stale':
                    _faq_crowd_parts.append(
                        f"{_ts_pfx}取得データ（現在は通常時間外）では女性{women}名・男性{men}名（女性比{wpct}%）です。"
                    )
                else:
                    _faq_crowd_parts.append(
                        f"{_ts_pfx}現在人数は女性{women}名・男性{men}名（女性比{wpct}%）です。"
                    )
            if store_waveform_summary and store_waveform_summary.get('peak_label'):
                _pw = store_waveform_summary['peak_avg_w']
                _pm = store_waveform_summary['peak_avg_m']
                _pp = store_waveform_summary.get('peak_wpct')
                _pp_txt = f"女性比{_pp}%" if _pp is not None else "実測集計"
                _faq_crowd_parts.append(
                    f"直近の実測{store_waveform_summary['n_days']}日分のデータでは{store_waveform_summary['peak_label']}が最も人数が集まりやすく、平均女性{_pw}名・男性{_pm}名（{_pp_txt}）の傾向があります。"
                )
            elif isinstance(store_analytics, dict) and int(store_analytics.get('max_7d_women') or 0) > 0:
                _bs_name = str(store_analytics.get('best_slot_name') or '').strip()
                _bs_pct = store_analytics.get('best_slot_pct')
                _bs_txt = f"（平均女性比{_bs_pct}%）" if isinstance(_bs_pct, (int, float)) else ""
                if _bs_name and _bs_name != 'None':
                    _faq_crowd_parts.append(
                        f"直近7日間の最高女性数は{store_analytics['max_7d_women']}名で、狙い目は{_bs_name}{_bs_txt}です。"
                    )
                else:
                    _faq_crowd_parts.append(
                        f"直近7日間の最高女性数は{store_analytics['max_7d_women']}名です。"
                    )
            if isinstance(store_dossier, dict) and store_dossier.get('catch'):
                _faq_crowd_parts.append(f"客層・評判傾向：{store_dossier['catch']}")
            if not _faq_crowd_parts:
                _faq_crowd_parts.append(
                    f"{_faq_name}の店内人数は営業時間中1分ごとに自動更新しています。曜日・時間帯別の詳細波形は本ページの統計セクションをご確認ください。"
                )

            if 'ソウル' in sname:
                _faq_price_ans = (
                    f"{_faq_name}は韓国・ソウル所在店舗のため、料金体系やパスポート等の顔写真付き身分証ルールが日本国内店と異なります。"
                    "最新の料金・入店規定は公式サイトでご確認ください。"
                )
            elif isinstance(self_prof, dict):
                _solo_r = str(self_prof.get('solo_rule') or '').strip()
                _wait_s = str(self_prof.get('wait_fee_str') or '').strip()
                _s2022 = str(self_prof.get('slot_20_22') or '').strip()
                _price_parts = [f"料金目安は「{store_obj['price_range']}」です。"]
                if _s2022:
                    _rate_unit = '' if (self_prof.get('is_flat_rate') or '10分' in _s2022) else '/10分'
                    _price_parts.append(f"男性20〜22時枠は{_s2022}{_rate_unit}。")
                if _wait_s:
                    _price_parts.append(f"単独待機は{_wait_s}。")
                if _solo_r:
                    _price_parts.append(f"男性1名（ソロ）入店は「{_solo_r}」です。")
                _price_parts.append("特別料金日や最新規定は公式サイトをご確認ください。")
                _faq_price_ans = ''.join(_price_parts)
            else:
                _faq_price_ans = (
                    f"料金目安は「{store_obj['price_range']}」です。"
                    "時間帯別の詳細料金や1名入店規定は、本ページの料金比較セクションおよび公式サイトでご確認ください。"
                )

            _q1_text = (
                f"{_faq_name}の最新営業状況（休業・閉店確認）と通常営業時間は？"
                if (susp_info or store_obj['slug'] in ('jis-matsuyama', 'jis-kumamoto'))
                else f"{_faq_name}の営業時間・本日の営業状況は？"
            )
            store_faq_items = [
                {
                    'q': _q1_text,
                    'a': _faq_op_ans,
                },
                {
                    'q': f"{_faq_name}の現在人数・混みやすい時間帯やレビュー・評判傾向は？",
                    'a': ' '.join(_faq_crowd_parts),
                },
                {
                    'q': f"{_faq_name}の料金や男性1人（ソロ）入店の可否は？",
                    'a': _faq_price_ans,
                },
            ]
        except Exception as _faq_err:
            logging.warning(f"[store_faq] {sname}: {_faq_err}")
            store_obj.setdefault('operating_status', {
                'status': 'unverified',
                'has_recent_activity': False,
                'is_open_now': bool(hours_info.get('is_open_now')),
                'badge': '営業状況確認中',
                'summary': '最新の営業状況は公式サイトをご確認ください',
            })

        _eng_alias = store_obj.get('title_alias') or ''
        _seo_n = store_obj['seo_name']
        _slug_v = store_obj['slug']
        _area_lbl = store_obj['area_label']
        if _slug_v == 'oriental-lounge-seoul-gangnam':
            store_seo_title = f"{_seo_n}（韓国ソウル江南・カンナム）現在人数・男女比｜客層・日本の店舗との違い｜相席ナビ"
            if tot > 0:
                store_meta_description = (
                    f"{_seo_n}（韓国・ソウル江南／カンナム）のいまの人数・男女比を会員登録なしで毎分更新（現在女性{women}名・男性{men}名／女性比{wpct}%）。"
                    "日本のオリエンタルラウンジとの料金・システムの違い、パスポート等の身分証ルール、ソウル弘大（ホンデ）店との比較も解説。"
                )
            else:
                store_meta_description = (
                    f"{_seo_n}（韓国・ソウル江南／カンナム）のいまの人数・男女比を会員登録なしで毎分更新。"
                    "日本のオリエンタルラウンジとの料金・システムの違い、パスポート等の顔写真付き身分証ルール、江南（カンナム）・弘大（ホンデ）2店舗の客層比較を実測データで解説します。"
                )
        elif 'ソウル' in sname:
            store_seo_title = f"{_seo_n}（韓国ソウル弘大・ホンデ）現在人数・男女比｜営業時間・客層・韓国ソウルの入店条件｜相席ナビ"
            if tot > 0:
                store_meta_description = (
                    f"{_seo_n}（{_area_lbl}・ホンデ）のリアルタイム男女人数・男女比を会員登録なしで毎分更新（現在女性{women}名・男性{men}名／女性比{wpct}%）。"
                    "営業時間・定休日・客層（年齢層）・パスポート等の入店条件や江南（カンナム）店との比較も掲載。"
                )
            else:
                store_meta_description = (
                    f"{_seo_n}（{_area_lbl}・ホンデ）のリアルタイム男女人数・男女比を会員登録なしで毎分更新。"
                    "営業時間・定休日・客層（年齢層）・パスポート等の顔写真付き身分証ルールや、江南（カンナム）・弘大2店舗の使い分けも実測データで解説。"
                )
        else:
            if _eng_alias:
                _title_alias_sfx = f"（{_eng_alias}）"
            elif _slug_v == 'xix-okayama':
                _title_alias_sfx = '（ジックス）'
            elif _slug_v == 'clovers-hiroshima':
                _title_alias_sfx = '（クローバーズ）'
            elif _slug_v == 'alfa-hiroshima':
                _title_alias_sfx = '（アルファ）'
            else:
                _title_alias_sfx = ''
            _title_base = f"{_seo_n}{_title_alias_sfx}"
            if susp_info and _slug_v == 'jis-matsuyama':
                store_seo_title = f"{_title_base} 現在人数・レビュー評判｜休業・閉店確認・客層・料金｜相席ナビ"
            elif susp_info and _slug_v == 'jis-kumamoto':
                store_seo_title = f"{_title_base} 現在人数・レビュー評判｜臨時休業・客層・料金｜相席ナビ"
            elif _slug_v == 'oriental-lounge-fukuoka':
                store_seo_title = f"{_title_base} 現在人数・レビュー評判｜客層・JIS比較・料金｜相席ナビ"
            elif _slug_v == 'asobibar-shinjuku':
                store_seo_title = f"{_title_base} 現在人数・レビュー評判｜客層・料金・新宿比較｜相席ナビ"
            else:
                store_seo_title = f"{_title_base} 現在人数・レビュー評判｜客層・料金・1人入店｜相席ナビ"
            if len(store_seo_title) > 68:
                store_seo_title = f"{_title_base} 現在人数・レビュー評判｜客層・料金｜相席ナビ"
            if len(store_seo_title) > 68:
                store_seo_title = f"{_title_base} 現在人数・レビュー評判｜相席ナビ"
            import seo_store_experiment
            store_seo_title = seo_store_experiment.resolve_experiment_seo_title(
                _slug_v,
                store_seo_title,
                is_suspended=bool(susp_info),
            )

            if _eng_alias:
                _desc_alias = _eng_alias
            elif _slug_v == 'xix-okayama':
                _desc_alias = 'ジックス岡山'
            elif _slug_v == 'clovers-hiroshima':
                _desc_alias = 'クローバーズ広島'
            elif _slug_v == 'alfa-hiroshima':
                _desc_alias = 'アルファ広島'
            else:
                _rom = str(store_obj.get('romanized_name') or '').strip()
                _desc_alias = _rom if (_rom and _rom != _seo_n) else ''
            _desc_head = f"{_seo_n}{'（' + _desc_alias + '）' if _desc_alias else ''}（{_area_lbl}）"
            _solo_rule_txt = (
                str(self_prof.get('solo_rule') or '').strip()
                if isinstance(self_prof, dict) else ''
            )
            if _solo_rule_txt and _solo_rule_txt != 'None':
                _solo_desc_part = f"・{_solo_rule_txt}" if _solo_rule_txt.startswith(('1名', '男性1名')) else f"・1名入店{_solo_rule_txt}"
            else:
                _solo_desc_part = ''

            def _safe_num_int(val, default=0):
                try:
                    if isinstance(val, bool) or val is None:
                        return default
                    import math as _m
                    fv = float(val)
                    return int(fv) if _m.isfinite(fv) else default
                except (TypeError, ValueError):
                    return default

            def _is_finite_num(val):
                if isinstance(val, bool) or not isinstance(val, (int, float)):
                    return False
                import math as _m
                return _m.isfinite(float(val))

            _m7w = _safe_num_int(store_analytics.get('max_7d_women')) if isinstance(store_analytics, dict) else 0
            if _slug_v == 'oriental-lounge-oita':
                _tail_focus = "現場レポートや大分・都町の客層・口コミ・レビュー評判傾向、時間帯別料金・単独待機料・1名入店可否も掲載。"
            elif _slug_v == 'oriental-lounge-utsunomiya':
                _tail_focus = "宇都宮・オリオン通り周辺の客層・口コミ・レビュー評判傾向、水曜定休ルール・早割料金・1名入店可否も掲載。"
            elif _slug_v == 'ag-hiroshima':
                _tail_focus = "広島・流川／新天地3店舗（ALFA・CLOVERS）との客層・レビュー評判比較、20代中心の料金・1名入店可否も掲載。"
            elif _slug_v == 'ag-shibuya':
                _tail_focus = "渋谷本店・ASOBIBAR渋谷との客層・年齢層・レビュー評判比較、早割440円からの料金・入店ルールも掲載。"
            elif _slug_v == 'ag-umeda':
                _tail_focus = "梅田・阪急東通りの客層・レビュー評判傾向、大阪駅前・JIS梅田との男女比比較・料金・1名入店可否も掲載。"
            elif _slug_v == 'oriental-lounge-kumamoto':
                _tail_focus = "熊本・下通で現在稼働中の主力ラウンジの実測客層・レビュー評判傾向、時間帯別料金・1名入店可否も掲載。"
            elif _slug_v == 'oriental-lounge-fukuoka':
                _tail_focus = "福岡・天神のJIS（ジス）福岡・ASOBIBAR（アソビバー）福岡天神との料金・客層・レビュー評判比較を掲載。"
            elif _slug_v == 'asobibar-shinjuku':
                _tail_focus = "歌舞伎町の10分課金なしカラーバンド制料金・1人入店・レビュー評判・新宿他店比較を掲載。"
            else:
                _tail_focus = f"実測データに基づく客層・レビュー評判傾向、料金{_solo_desc_part}・近隣店比較を掲載。"

            if susp_info and _slug_v == 'jis-matsuyama':
                store_meta_description = (
                    f"{_desc_head}の最新営業・休業状況（閉店確認）。現在JIS公式サイトの店舗一覧およびリアルタイム人数配信から除外（営業休止・店舗ページ非公開、直近30日稼働0件）されています。"
                    "休業前の公式料金仕様と中国・四国エリアで現在稼働中の相席ラウンジ5店舗も案内。"
                )
            elif susp_info and _slug_v == 'jis-kumamoto':
                store_meta_description = (
                    f"{_desc_head}はJIS公式発表により2026年8月2日から当面の間臨時休業中です（リアルタイム人数配信も休止中）。"
                    "熊本・下通で徒歩約2分の現役営業店「オリエンタルラウンジ 熊本」の現在人数比較と、JIS熊本の公式料金仕様を掲載。"
                )
            elif susp_info:
                store_meta_description = f"{_desc_head}は現在{susp_info['suspension_badge']}です。{susp_info['suspension_notice']}"
            elif tot > 0:
                store_meta_description = (
                    f"{_desc_head}のいまの人数・男女比を毎分更新（ただいま女性{women}名・男性{men}名／女性比{wpct}%）。"
                    f"{_tail_focus}"
                )
            elif _m7w > 0:
                _bs_n = str(store_analytics.get('best_slot_name') or '').strip()
                _bs_p = store_analytics.get('best_slot_pct')
                if _bs_n and _bs_n != 'None' and _is_finite_num(_bs_p):
                    _bs_seg = f"（狙い目{_bs_n}・平均女性比{_bs_p}%）"
                elif _bs_n and _bs_n != 'None':
                    _bs_seg = f"（狙い目{_bs_n}）"
                else:
                    _bs_seg = ''
                store_meta_description = (
                    f"{_desc_head}の営業状況・いまの人数を毎分更新。直近7日ピーク女性{_m7w}名{_bs_seg}。"
                    f"{_tail_focus}"
                )
            else:
                store_meta_description = (
                    f"{_desc_head}の営業状況・いまの人数・男女比を毎分更新。"
                    f"{_tail_focus}"
                )
            if len(store_meta_description) > 168:
                _desc_head_short = f"{_seo_n}（{_area_lbl}）"
                store_meta_description = store_meta_description.replace(_desc_head, _desc_head_short, 1)
            if len(store_meta_description) > 168:
                store_meta_description = store_meta_description[:166].rstrip('、。 ') + '。'

        # Build verified 3-axis Review / Reputation Digest (AGENTS.md §1: measured data only)
        def _dig_finite(val):
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                return False
            import math as _m
            return _m.isfinite(float(val))

        def _dig_int(val, default=0):
            try:
                if isinstance(val, bool) or val is None:
                    return default
                import math as _m
                fv = float(val)
                return int(fv) if _m.isfinite(fv) else default
            except (TypeError, ValueError):
                return default

        _wf_s = store_waveform_summary if isinstance(store_waveform_summary, dict) else None
        _wf_days = _dig_int((_wf_s or {}).get('n_days'))
        _wf_valid = bool(
            _wf_s
            and _wf_s.get('peak_label')
            and str(_wf_s.get('peak_label')).strip() != 'None'
            and _dig_finite(_wf_s.get('peak_avg_w'))
            and _dig_finite(_wf_s.get('peak_avg_m'))
            and _wf_days >= 3
        )
        _m7w_dig = _dig_int(store_analytics.get('max_7d_women')) if isinstance(store_analytics, dict) else 0
        if _wf_valid:
            _pw = _wf_s['peak_avg_w']
            _pm = _wf_s['peak_avg_m']
            _pp = _wf_s.get('peak_wpct')
            _pp_s = f"（女性比{_pp}%）" if _dig_finite(_pp) else ""
            _rd_peak_badge = f"実測{_wf_days}日集計"
            _rd_peak_val = f"最多帯 {_wf_s['peak_label']}（平均 女性{_pw}名・男性{_pm}名）"
            _rd_peak_sub = f"直近実測{_wf_days}営業日で最も人数が集まりやすい時間帯{_pp_s}です。"
        elif _m7w_dig > 0:
            _rd_peak_badge = "直近7日実測"
            _rd_peak_val = f"直近7日ピーク 女性{_m7w_dig}名"
            _bs_nd = str(store_analytics.get('best_slot_name') or '').strip()
            _bs_pd = store_analytics.get('best_slot_pct')
            if _bs_nd and _bs_nd != 'None' and _dig_finite(_bs_pd):
                _rd_peak_sub = f"女性比率の狙い目帯は{_bs_nd}（平均女性比{_bs_pd}%）です。"
            elif _bs_nd and _bs_nd != 'None':
                _rd_peak_sub = f"狙い目の時間帯は{_bs_nd}です。"
            else:
                _rd_peak_sub = "営業時間中1分単位で男女人数・比率を計測しています。"
        elif tot > 0:
            _rd_peak_badge = "現在ライブ実測"
            _rd_peak_val = f"現在 女性{women}名・男性{men}名（女性比{wpct}%）"
            _rd_peak_sub = "リアルタイムの店舗在店人数を毎分更新で表示しています。"
        elif susp_info:
            _rd_peak_badge = susp_info['suspension_badge']
            _rd_peak_val = susp_info['suspension_short']
            _rd_peak_sub = "公式リアルタイム人数配信が再開され次第、毎分自動計測に復帰します。"
        else:
            _rd_peak_badge = "統計蓄積中"
            _rd_peak_val = "リアルタイム計測蓄積中"
            _thl = str(store_obj.get('today_hours_label') or '').strip()
            if '休' in _thl or not _thl or _thl == 'None':
                _rd_peak_sub = "営業開始後の人数ログを1分単位で収集し、推移データを集計しています。"
            else:
                _rd_peak_sub = f"公式案内時間（{_thl}）の人数ログを1分単位で収集しています。"

        _v_sm = _dig_int((store_votes or {}).get('smooth'))
        _v_wt = _dig_int((store_votes or {}).get('waiting'))
        _v_lv = _dig_int((store_votes or {}).get('lively'))
        _v_tot = _v_sm + _v_wt + _v_lv
        _dos_catch = (
            str(store_dossier.get('catch') or '').strip()
            if isinstance(store_dossier, dict) else ''
        )
        _dos_vibe = (
            str(store_dossier.get('street_vibe') or '').strip()
            if isinstance(store_dossier, dict) else ''
        )
        _rd_vibe_val = _dos_catch if (_dos_catch and _dos_catch != 'None') else f"{_area_lbl}・{brand_label}"
        _first_sentence = ''
        if _dos_vibe and _dos_vibe != 'None':
            _first_sentence = _dos_vibe.split('。')[0].strip().rstrip('。')
        if _v_tot >= 3 and 'ソウル' not in sname:
            _rd_vibe_badge = f"現場レポート {_v_tot}件"
            _rd_vibe_sub = f"直近4時間レポート：待ちなし{_v_sm} / 男性待ち{_v_wt} / 盛り上がり{_v_lv}。"
            if _first_sentence:
                _rd_vibe_sub = f"{_rd_vibe_sub} {_first_sentence}。"
        elif _first_sentence:
            _rd_vibe_badge = "立地・客層カラー"
            _rd_vibe_sub = f"{_first_sentence}。"
        elif 'ソウル' in sname:
            _rd_vibe_badge = "客層モニタリング"
            _rd_vibe_sub = "リアルタイムの男女人数推移とエリア立地から店内の雰囲気を把握できます。"
        else:
            _rd_vibe_badge = "客層モニタリング"
            _rd_vibe_sub = "男女比率の推移と現場ワンタップレポートから店内の雰囲気を把握できます。"

        _pr_val = str(store_obj.get('price_range') or '公式案内要確認').strip().rstrip('。')
        if 'ソウル' in sname:
            _rd_price_badge = "海外店舗規定"
            _rd_price_val = _pr_val
            _rd_price_sub = "韓国・ソウル所在店舗のため日本国内店と料金体系・パスポート等の身分証規定が異なります。公式サイトをご確認ください。"
        elif isinstance(self_prof, dict):
            _sr = str(self_prof.get('solo_rule') or '').strip().rstrip('。')
            _wf_str = str(self_prof.get('wait_fee_str') or '').strip().rstrip('。')
            _rd_price_badge = "公式・比較基準"
            _rd_price_val = f"男性1名：{_sr}" if (_sr and _sr != 'None') else _pr_val
            _wait_note = f"／単独待機 {_wf_str}" if (_wf_str and _wf_str != 'None') else ''
            _rd_price_sub = f"{_pr_val}{_wait_note}。時間帯別の相席単価は下記比較表に掲載。"
        else:
            _rd_price_badge = "公式料金目安"
            _rd_price_val = _pr_val
            _rd_price_sub = "曜日・時間帯や特別営業日の料金は公式サイトをご確認ください。"

        store_review_digest = {
            'heading': f"{_seo_n}の実測レビュー・評判サマリー（統計・客層・料金）",
            'lead': "相席ナビの毎分実測ログ・公式料金表・現場レポートをもとに、来店前に確認したい体験面のポイントを3軸で整理しています。",
            'cards': [
                {'label': '実測ピーク・男女比', 'badge': _rd_peak_badge, 'value': _rd_peak_val, 'sub': _rd_peak_sub},
                {'label': '客層・評判の傾向', 'badge': _rd_vibe_badge, 'value': _rd_vibe_val, 'sub': _rd_vibe_sub},
                {'label': '料金コスパ・1名入店', 'badge': _rd_price_badge, 'value': _rd_price_val, 'sub': _rd_price_sub},
            ],
        }

        import seo_store_experiment
        store_seo_cohort = seo_store_experiment.get_store_cohort(store_obj.get('slug') or '')
        store_previsit_matrix = None
        if store_seo_cohort == 'treatment_v1' and 'ソウル' not in sname:
            _wf30_store = None
            if not (isinstance(store_insight, dict) and store_insight.get('hourly_rows')):
                try:
                    _wf30_all = core.local_db.get_all_stores_hourly_waveforms(allow_blocking=False) or {}
                    _wf30_store = _wf30_all.get(sname) if isinstance(_wf30_all, dict) else None
                except Exception:
                    _wf30_store = None
            try:
                store_previsit_matrix = seo_store_experiment.build_previsit_decision_matrix(
                    store_obj=store_obj,
                    self_prof=self_prof,
                    store_insight=store_insight,
                    store_waveform_summary=store_waveform_summary,
                    store_waveform_30d=_wf30_store,
                    nearby_comparison=nearby_comparison,
                    hero_nearby_stores=hero_nearby_stores,
                    area_slug=area_slug,
                )
            except Exception as _exp_err:
                logging.warning(f"[seo_store_experiment] {sname}: {_exp_err}")

        import datetime as _dt
        now_og_jst = _dt.datetime.now(_dt.timezone(_dt.timedelta(hours=9)))
        og_bucket = f"{now_og_jst.strftime('%Y%m%d_%H')}{(now_og_jst.minute // 10) * 10:02d}"
        og_image_url = f"https://aiseki-navi.com/ogp/store/{store_slug}.png?s={og_bucket}"

        return render_template(
            'store_detail.html',
            store=store_obj,
            store_seo_title=store_seo_title,
            store_meta_description=store_meta_description,
            store_seo_cohort=store_seo_cohort,
            store_previsit_matrix=store_previsit_matrix,
            store_review_digest=store_review_digest,
            store_analytics=store_analytics,
            store_insight=store_insight,
            store_dossier=store_dossier,
            store_waveform_summary=store_waveform_summary,
            store_faq_items=store_faq_items,
            has_sufficient_store_data=has_sufficient_store_data,
            store_smart_cta=store_smart_cta,
            store_second_venues=store_second_venues,
            store_votes=store_votes,
            watch_counts=watch_counts,
            store_offhours_brief=store_offhours_brief,
            area_info=area_info,
            area_slug=area_slug,
            nearby_stores=nearby_stores,
            hero_nearby_stores=hero_nearby_stores,
            hero_nearby_is_walkable=hero_nearby_is_walkable,
            hero_nearby_gap_pt=hero_nearby_gap_pt,
            nearby_comparison=nearby_comparison,
            related_guides=related_guides,
            jp_holidays=sorted(store_hours.JP_HOLIDAYS),
            last_updated=last_updated,
            og_image_url=og_image_url,
            is_staff=bool(session.get('is_staff')),
        )
    import affiliate_manager
    import datetime as _dt_cache
    now_cache_jst = _dt_cache.datetime.now(_dt_cache.timezone(_dt_cache.timedelta(hours=9)))
    og_cache_bucket = f"{now_cache_jst.strftime('%Y%m%d_%H')}{(now_cache_jst.minute // 15) * 15:02d}"
    store_mon_sig = (
        affiliate_manager.is_slot_monetized('women_beauty_clinic', allow_blocking=False),
        affiliate_manager.is_slot_monetized('women_dating_bachelor', allow_blocking=False),
        affiliate_manager.are_slots_sharing_url('dating_bachelor', 'dating_instant', allow_blocking=False),
    )
    return core._get_cached_html_or_render(('store', store_slug, store_mon_sig, og_cache_bucket), _render)


@portal_bp.route('/columns')
def columns_index():
    """Portal page listing all editorial guides, comparisons, and area features."""
    is_staff = bool(session.get('is_staff'))
    is_master = bool(session.get('is_master'))
    pub_items = core.scheduled_articles.get_published_articles()
    up_items = core.scheduled_articles.get_upcoming_articles() if is_staff else []
    cache_sig = (
        'columns',
        is_staff,
        is_master,
        tuple(it.get('slug') for it in pub_items),
        tuple(it.get('slug') for it in up_items),
    )
    return core._get_cached_html_or_render(
        cache_sig,
        lambda: render_template(
            'columns.html',
            area_guides=AREA_GUIDES,
            published_scheduled=pub_items,
            upcoming_scheduled=up_items,
            is_staff=is_staff,
            is_master=is_master,
        ),
    )


@portal_bp.route('/api/forecast-accuracy')
def api_forecast_accuracy():
    """Public JSON report of 60-minute AI crowd forecast vs. actual outcome verification."""
    import ops_governance
    import store_master
    raw_days = max(1, min(120, request.args.get('days', 90, type=int) or 90))
    days = min((7, 14, 21, 30, 60, 90, 120), key=lambda d: abs(d - raw_days))
    store_q = (request.args.get('store') or '').strip() or None
    if store_q is not None and (len(store_q) > 80 or any(ord(c) < 32 or ord(c) == 127 for c in store_q)):
        return jsonify({'ok': False, 'error': 'Invalid store parameter'}), 400
    raw_lim = max(5, min(100, request.args.get('limit', 30, type=int) or 30))
    limit_q = min((10, 30, 100), key=lambda x: abs(x - raw_lim))

    internal_store = None
    if store_q is not None:
        internal_store = store_master.to_internal_store_name(store_q)
        master = store_master.load() or {}
        if not internal_store or internal_store not in master or ops_governance.is_store_hidden(internal_store):
            return jsonify({
                'ok': True,
                'window_days': days,
                'store_filter': None,
                'summary': {
                    'resolved_count': 0,
                    'pending_count': 0,
                    'total_logged': 0,
                    'wpct_mae': None,
                    'wpct_rmse': None,
                    'wpct_within_5pt_pct': None,
                    'wpct_within_10pt_pct': None,
                    'baseline_mae': None,
                    'direction_accuracy_pct': None,
                },
                'by_store': [],
                'recent_resolved': [],
                'pending_forecasts': [],
                'bias_adjustments': [],
            })

    if not core.app.testing and not core.is_admin_authorized():
        if not core.turbo_store.check_sliding_rate_limit('fc_acc_ip', core.get_client_ip(), limit=60, window_sec=60):
            resp_rl = jsonify({'ok': False, 'error': 'Too many requests'})
            resp_rl.status_code = 429
            resp_rl.headers['Retry-After'] = '60'
            resp_rl.headers['Cache-Control'] = 'no-store'
            return resp_rl

    gov_sig = (tuple(sorted(ops_governance.get_hidden_brands())), tuple(sorted(ops_governance.get_hidden_stores())))
    fc_epoch = getattr(core.local_db, '_forecast_cache_epoch', 0)
    cache_key = (
        'forecast_accuracy',
        core.local_db._active_db_key(),
        fc_epoch,
        days,
        internal_store or '',
        limit_q,
        gov_sig,
    )

    def _clean_forecast_rep(d):
        if not isinstance(d, dict):
            return d
        out = dict(d)
        if 'store_filter' in out and out['store_filter']:
            out['store_filter'] = store_master.seo_name(out['store_filter'])
        for list_key in ('by_store', 'recent_resolved', 'pending_forecasts', 'bias_adjustments'):
            if list_key in out and isinstance(out[list_key], list):
                new_l = []
                for it in out[list_key]:
                    if isinstance(it, dict):
                        it_copy = dict(it)
                        if 'store_name' in it_copy:
                            it_copy['store_name'] = store_master.seo_name(it_copy['store_name'])
                        new_l.append(it_copy)
                    else:
                        new_l.append(it)
                out[list_key] = new_l
        if 'summary' in out and isinstance(out['summary'], dict):
            s_copy = dict(out['summary'])
            for sk in ('top_underperforming', 'top_overperforming', 'best_store', 'worst_store'):
                if sk in s_copy and s_copy[sk]:
                    s_copy[sk] = store_master.seo_name(str(s_copy[sk]))
            out['summary'] = s_copy
        return out

    def _build_forecast_payload():
        try:
            rep = core.local_db.get_forecast_accuracy_report(
                days=days,
                store_name=internal_store,
                limit_recent=limit_q,
                allow_blocking=True,
                auto_backfill=False,
            )
            if store_q is None:
                _maybe_trigger_public_backfill(rep)
            clean_rep = _clean_forecast_rep(rep)
            return {'ok': True, **clean_rep}, 200
        except Exception as err:
            # Never echo raw DB/driver exception text (schema, DSN fragments) to public clients.
            logging.getLogger(__name__).exception('api_forecast_accuracy failed: %s', err)
            return {'ok': False, 'error': 'Forecast accuracy report temporarily unavailable'}, 500

    return core._cached_json_response(cache_key, _build_forecast_payload, ttl_sec=300.0)


@portal_bp.route('/stats')
def stats_whitepaper():
    """SEO-indexed primary statistical data whitepaper & weekly ranking page."""
    import weekly_report
    core.trigger_background_fetch_if_needed()
    raw_fc_days = request.args.get('days', 90, type=int) or 90
    fc_days = min((30, 60, 90), key=lambda d: abs(d - raw_fc_days))
    cached_rep = (getattr(weekly_report, '_report_cache', None) or {}).get('data')
    rep_sig = cached_rep.get('generated_at') if isinstance(cached_rep, dict) else None
    # Signature probe is strictly non-blocking (memory cache only) so /stats cache hits never touch the DB.
    try:
        fc_probe = core.local_db.get_forecast_accuracy_report(
            days=fc_days,
            limit_recent=20,
            allow_blocking=False,
            auto_backfill=False,
        )
    except Exception:
        fc_probe = None
    fc_probe_summary = (fc_probe.get('summary') or {}) if isinstance(fc_probe, dict) else {}
    fc_sig = (fc_days, fc_probe_summary.get('resolved_count', 0), fc_probe_summary.get('pending_count', 0))

    def _render():
        import ops_governance
        try:
            fc_acc = core.local_db.get_forecast_accuracy_report(
                days=fc_days,
                limit_recent=20,
                allow_blocking=True,
                auto_backfill=False,
            )
            _maybe_trigger_public_backfill(fc_acc)
        except Exception:
            fc_acc = None
        try:
            fc_acc_30 = (
                fc_acc
                if fc_days == 30
                else core.local_db.get_forecast_accuracy_report(
                    days=30,
                    limit_recent=5,
                    allow_blocking=True,
                    auto_backfill=False,
                )
            )
        except Exception:
            fc_acc_30 = None
        hb, hs = _gov_hidden_sets()
        report_data = None
        try:
            res = weekly_report.generate_weekly_report()
            if res and 'error' not in res:
                report_data = dict(res)
                if isinstance(report_data.get('anaba_stores'), list):
                    report_data['anaba_stores'] = [
                        s for s in report_data['anaba_stores']
                        if not _is_hidden_with((s or {}).get('name', ''), hb, hs)
                    ]
                if isinstance(report_data.get('stores'), list):
                    report_data['stores'] = [
                        s for s in report_data['stores']
                        if not _is_hidden_with((s or {}).get('name', ''), hb, hs)
                    ]
        except Exception:
            report_data = None
        try:
            moat_coverage = core.local_db.get_moat_coverage_summary()
        except Exception:
            moat_coverage = {}
        with core.data_lock:
            raw_live = list(core.latest_data.get('full_data') or [])
            last_updated = core.latest_data.get('last_updated') or '--:--'
        import store_master
        master = store_master.load() or {}
        live_stores = []
        for s_raw in ops_governance.filter_visible_stores(raw_live):
            s_copy = dict(s_raw)
            sname = s_copy.get('name') or ''
            try:
                w_cnt = max(0, int(float(s_copy.get('women', 0) or 0)))
            except Exception:
                w_cnt = 0
            try:
                m_cnt = max(0, int(float(s_copy.get('men', 0) or 0)))
            except Exception:
                m_cnt = 0
            if s_copy.get('total') is None:
                s_copy['total'] = w_cnt + m_cnt
            if sname:
                if not s_copy.get('slug'):
                    s_copy['slug'] = store_master.slug_of(sname)
                if not s_copy.get('seo_name'):
                    s_copy['seo_name'] = store_master.seo_name(sname)
                if not s_copy.get('area_label'):
                    info = master.get(sname) or {}
                    s_copy['area_label'] = info.get('area_label') or s_copy.get('area') or ''
            live_stores.append(s_copy)
        import affiliate_manager
        surface_smart_cta = affiliate_manager.build_surface_smart_cta(
            live_stores,
            source_path='/stats',
            surface_label='全国主要店',
            allow_blocking=False,
        )
        import embed_widgets
        import cross_site_bridge
        try:
            heatmap_initial = embed_widgets.get_heatmap_payload(scope='all', days=90, metric='ratio', theme='dark')
        except Exception as err:
            logging.getLogger(__name__).warning('stats heatmap payload failed: %s', err)
            heatmap_initial = None
        try:
            heatmap_scopes = embed_widgets.list_heatmap_scopes()
        except Exception as err:
            logging.getLogger(__name__).warning('stats heatmap scopes failed: %s', err)
            heatmap_scopes = []
        try:
            monthly_archives = cross_site_bridge.list_measured_monthly_snapshots(limit=24)
        except Exception:
            monthly_archives = []
        return render_template(
            'stats_report.html',
            report=report_data,
            forecast_accuracy=fc_acc,
            forecast_accuracy_30d=fc_acc_30,
            forecast_days=fc_days,
            moat_coverage=moat_coverage,
            live_stores=live_stores,
            last_updated=last_updated,
            surface_smart_cta=surface_smart_cta,
            is_staff=bool(session.get('is_staff')),
            heatmap_initial=heatmap_initial,
            heatmap_scopes=heatmap_scopes,
            monthly_archives=monthly_archives,
        )
    import affiliate_manager as _am_stats
    import embed_widgets as _ew_stats
    # Memory-only probe (never touches DB): None until first compute, then total bucket count,
    # so the /stats HTML cache re-renders once heatmap data appears or changes.
    try:
        heatmap_sig = _ew_stats.peek_cached_total_buckets(90)
    except Exception:
        heatmap_sig = None
    stats_cache_sig = (
        'stats',
        rep_sig,
        fc_sig,
        heatmap_sig,
        _am_stats.are_slots_sharing_url('dating_bachelor', 'dating_instant', allow_blocking=False),
        _am_stats.is_slot_monetized('women_beauty_clinic', allow_blocking=False),
        _am_stats.is_slot_monetized('women_dating_bachelor', allow_blocking=False),
    )
    return core._get_cached_html_or_render(stats_cache_sig, _render)


_MONTHLY_CSV_FIELDNAMES = (
    'store_slug',
    'store_name',
    'brand_name',
    'area_label',
    'window_days',
    'sample_count',
    'avg_women',
    'peak_women',
    'avg_men',
    'peak_men',
    'avg_female_ratio_pct',
    'store_url',
)


@portal_bp.route('/stats/monthly.csv')
def stats_monthly_csv():
    """CC BY 4.0 open primary statistical CSV per domestic store for researchers, journalists & AI grounding."""
    import ops_governance
    raw_days = request.args.get('days', 30, type=int) or 30
    days = min((7, 30, 90), key=lambda d: abs(d - raw_days))
    db_key = core.local_db._active_db_key()
    try:
        hb_set = set(ops_governance.get_hidden_brands() or ())
        hs_set = set(ops_governance.get_hidden_stores() or ())
    except Exception as err:
        logging.getLogger(__name__).warning('stats_monthly_csv governance lookup failed: %s', err)
        resp_err = Response('Monthly stats CSV temporarily unavailable\n', status=503, mimetype='text/plain')
        resp_err.headers['Retry-After'] = '30'
        resp_err.headers['Cache-Control'] = 'no-store'
        return resp_err
    hidden_sig = (tuple(sorted(hb_set)), tuple(sorted(hs_set)))
    rows_key = ('rows', days, db_key)
    bundle_key = ('bundle', days, hidden_sig, db_key)
    now_m = time.monotonic()

    with _MONTHLY_CSV_LOCK:
        rows_lock = _MONTHLY_CSV_ROWS_LOCKS.setdefault(days, threading.Lock())
        b_hit = _MONTHLY_CSV_CACHE.get(bundle_key)
        if b_hit and (now_m - b_hit[0]) < _MONTHLY_CSV_TTL:
            bundle = b_hit[1]
        else:
            bundle = None

    if bundle is None:
        with rows_lock:
            now_in = time.monotonic()
            with _MONTHLY_CSV_LOCK:
                b_hit2 = _MONTHLY_CSV_CACHE.get(bundle_key)
                if b_hit2 and (now_in - b_hit2[0]) < _MONTHLY_CSV_TTL:
                    bundle = b_hit2[1]
            if bundle is None:
                with _MONTHLY_CSV_LOCK:
                    r_hit = _MONTHLY_CSV_CACHE.get(rows_key)
                    rows = r_hit[1] if (r_hit and (now_in - r_hit[0]) < _MONTHLY_CSV_TTL) else None
                fetch_failed = False
                if rows is None:
                    try:
                        rows = core.local_db.get_monthly_store_stats_rows(days=days, raise_on_error=True)
                    except Exception as err:
                        logging.getLogger(__name__).warning('stats_monthly_csv query failed (%dd): %s', days, err)
                        rows = None
                        fetch_failed = True
                if rows is None:
                    with _MONTHLY_CSV_LOCK:
                        last_good = _MONTHLY_CSV_LAST_GOOD.get(bundle_key)
                    if last_good is not None:
                        bundle = last_good
                    else:
                        if not fetch_failed:
                            logging.getLogger(__name__).warning('stats_monthly_csv returned None without last_good (%dd)', days)
                        resp_err = Response('Monthly stats CSV temporarily unavailable\n', status=503, mimetype='text/plain')
                        resp_err.headers['Retry-After'] = '30'
                        resp_err.headers['Cache-Control'] = 'no-store'
                        return resp_err

                if bundle is None:
                    hidden_slugs = set()
                    try:
                        import store_master
                        master_map = store_master.load() or {}
                        for st_name in master_map.keys():
                            if _is_hidden_with(st_name, hb_set, hs_set):
                                sl = store_master.slug_of(st_name)
                                if sl:
                                    hidden_slugs.add(sl)
                        for hs_name in hs_set:
                            sl = store_master.slug_of(hs_name)
                            if sl:
                                hidden_slugs.add(sl)
                    except Exception as err:
                        logging.getLogger(__name__).warning('stats_monthly_csv hidden slug resolution failed: %s', err)
                        resp_err = Response('Monthly stats CSV temporarily unavailable\n', status=503, mimetype='text/plain')
                        resp_err.headers['Retry-After'] = '30'
                        resp_err.headers['Cache-Control'] = 'no-store'
                        return resp_err
                    buf = io.StringIO()
                    writer = csv.DictWriter(buf, fieldnames=_MONTHLY_CSV_FIELDNAMES, extrasaction='ignore', lineterminator='\n')
                    writer.writeheader()
                    row_cnt = 0
                    for r in rows:
                        r_slug = r.get('store_slug')
                        r_name = r.get('store_name') or ''
                        if (r_slug and r_slug in hidden_slugs) or (r_name and _is_hidden_with(r_name, hb_set, hs_set)):
                            continue
                        writer.writerow(r)
                        row_cnt += 1
                    raw_bytes = buf.getvalue().encode('utf-8')
                    gz_bytes = gzip.compress(raw_bytes, compresslevel=6, mtime=0) if len(raw_bytes) > 256 else None
                    etag = f'W/"{hashlib.sha256(raw_bytes).hexdigest()[:16]}"'
                    bundle = (raw_bytes, gz_bytes, etag, row_cnt > 0)
                    done_m = time.monotonic()
                    ttl_offset = 0.0 if row_cnt > 0 else (_MONTHLY_CSV_TTL - 5.0)
                    with _MONTHLY_CSV_LOCK:
                        if len(_MONTHLY_CSV_CACHE) >= 24:
                            _MONTHLY_CSV_CACHE.clear()
                        _MONTHLY_CSV_CACHE[rows_key] = (done_m - ttl_offset, rows)
                        _MONTHLY_CSV_CACHE[bundle_key] = (done_m - ttl_offset, bundle)
                        if row_cnt > 0:
                            if len(_MONTHLY_CSV_LAST_GOOD) >= 12:
                                _MONTHLY_CSV_LAST_GOOD.clear()
                            _MONTHLY_CSV_LAST_GOOD[bundle_key] = bundle

    raw_bytes, gz_bytes, etag, has_data_rows = bundle
    is_priv = bool(session.get('is_staff') or session.get('is_master') or request.cookies.get('an_src'))
    cc_hdr = 'private, no-cache, max-age=0' if is_priv else ('public, max-age=900' if has_data_rows else 'no-cache, max-age=0')

    inm = (request.headers.get('If-None-Match') or '').strip()
    if inm and (inm == etag or inm == '*'):
        resp304 = Response(b'', status=304, mimetype='text/csv')
        resp304.headers['ETag'] = etag
        resp304.headers['Cache-Control'] = cc_hdr
        resp304.vary.add('Accept-Encoding')
        resp304.headers['Access-Control-Allow-Origin'] = '*'
        resp304.headers['Access-Control-Expose-Headers'] = 'ETag, Last-Modified, Link'
        resp304.headers['X-Content-Type-Options'] = 'nosniff'
        resp304.headers['Link'] = '<https://creativecommons.org/licenses/by/4.0/>; rel="license"'
        return resp304

    wants_gzip = (gz_bytes is not None) and ('gzip' in request.headers.get('Accept-Encoding', '').lower())
    body = gz_bytes if wants_gzip else raw_bytes
    resp = Response(body, mimetype='text/csv')
    if wants_gzip:
        resp.headers['Content-Encoding'] = 'gzip'
        resp.headers['Content-Length'] = len(gz_bytes)
    resp.headers['ETag'] = etag
    resp.headers['Cache-Control'] = cc_hdr
    resp.vary.add('Accept-Encoding')
    resp.headers['Content-Disposition'] = 'inline; filename="aiseki_navi_monthly_store_stats.csv"'
    resp.headers['Access-Control-Allow-Origin'] = '*'
    resp.headers['Access-Control-Expose-Headers'] = 'ETag, Last-Modified, Link'
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    resp.headers['Link'] = '<https://creativecommons.org/licenses/by/4.0/>; rel="license"'
    return resp


@portal_bp.route('/stats/weekend-index')
def stats_weekend_index_page():
    """Canonical HTML whitepaper for the 2-Axis Weekend Supply-Demand DI Index (CC BY 4.0, zero /link/)."""
    import cross_site_bridge
    raw_input = request.args.get('days', 28, type=int) or 28
    clamped = max(7, min(90, int(raw_input)))
    raw_days = min((7, 14, 28, 90), key=lambda d: abs(d - clamped))
    cross_site_bridge.maybe_trigger_partner_pull_async(testing=bool(core.app.testing))
    state = {'ok': False}

    def _render():
        di_report = cross_site_bridge.build_weekend_supply_demand_di(days=raw_days)
        measured_cnt = int(((di_report or {}).get('summary') or {}).get('measured_walkin_areas') or 0)
        state['ok'] = measured_cnt > 0
        with core.data_lock:
            last_updated = core.latest_data.get('last_updated') or '--:--'
        return render_template(
            'stats_weekend_index.html',
            di_report=di_report,
            last_updated=last_updated,
            is_staff=bool(session.get('is_staff')),
        )

    is_staff = bool(session.get('is_staff'))
    return core._get_cached_html_or_render(
        ('stats_weekend_index', raw_days, is_staff),
        _render,
        ttl_sec=900.0,
        cache_if=lambda: bool(state['ok']),
    )


@portal_bp.route('/stats/monthly/<yyyy_mm>')
def stats_monthly_snapshot_page(yyyy_mm: str):
    """Frozen monthly statistical archive page for AI search grounding & academic/media citation."""
    ym = (yyyy_mm or '').strip()
    if not re.fullmatch(r'202[5-9]-(?:0[1-9]|1[0-2])', ym):
        abort(404)
    jst = _dt_portal.timezone(_dt_portal.timedelta(hours=9))
    now_jst = _dt_portal.datetime.now(jst)
    cur_ym = now_jst.strftime('%Y-%m')
    prev_ym = (now_jst.replace(day=1) - _dt_portal.timedelta(days=1)).strftime('%Y-%m')
    if ym > cur_ym:
        abort(404)
    import cross_site_bridge
    state = {'ok': False}

    def _render():
        neg_k = ('monthly', ym)
        now_m = time.monotonic()
        with _STATS_PAGE_LOCKS['monthly']:
            neg_hit = _STATS_NEG_MEMO.get(neg_k)
            if neg_hit and (now_m - neg_hit[0] < _STATS_NEG_TTL_SEC):
                snap = neg_hit[1]
            else:
                snap = cross_site_bridge.build_monthly_frozen_snapshot(ym)
                if snap is not None and not (snap.get('status') == 'measured' or (snap.get('summary') or {}).get('measured_stores')):
                    _STATS_NEG_MEMO[neg_k] = (time.monotonic(), snap)
                elif snap is not None:
                    _STATS_NEG_MEMO.pop(neg_k, None)
        if snap is None:
            abort(404)
        state['ok'] = bool(snap.get('status') == 'measured' or (snap.get('summary') or {}).get('measured_stores'))
        with core.data_lock:
            last_updated = core.latest_data.get('last_updated') or '--:--'
        try:
            monthly_archives = cross_site_bridge.list_measured_monthly_snapshots(limit=24)
        except Exception:
            monthly_archives = []
        dataset_distribution = []
        return render_template(
            'stats_monthly_snapshot.html',
            snap=snap,
            last_updated=last_updated,
            is_staff=bool(session.get('is_staff')),
            monthly_archives=monthly_archives,
            dataset_distribution=dataset_distribution,
        )

    is_staff = bool(session.get('is_staff'))
    is_finalized = (ym < cur_ym) and not (ym == prev_ym and now_jst.day == 1 and now_jst.hour < 5)
    ttl = 86400.0 if is_finalized else 900.0
    return core._get_cached_html_or_render(
        ('stats_monthly_snapshot', ym, is_staff),
        _render,
        ttl_sec=ttl,
        cache_if=lambda: bool(state['ok']),
    )


@portal_bp.route('/stats/year-end-2026')
def stats_year_end_2026():
    """2026 Year-End (Bounenkai, Bonus Window, Christmas & Dome Post-Show) primary statistical whitepaper."""
    core.trigger_background_fetch_if_needed()
    state = {'ok': False}

    def _render():
        neg_k = ('year_end', core.local_db._active_db_key())
        now_m = time.monotonic()
        with _STATS_PAGE_LOCKS['year_end']:
            neg_hit = _STATS_NEG_MEMO.get(neg_k)
            if neg_hit and (now_m - neg_hit[0] < _STATS_NEG_TTL_SEC):
                wp_data = neg_hit[1]
            else:
                try:
                    wp_data = core.local_db.get_year_end_whitepaper_data() or {}
                except Exception:
                    wp_data = {}
                if not (wp_data.get('has_data') or wp_data.get('total_rows') or wp_data.get('top_peak_stores')):
                    _STATS_NEG_MEMO[neg_k] = (time.monotonic(), wp_data)
                else:
                    _STATS_NEG_MEMO.pop(neg_k, None)
        if isinstance(wp_data.get('top_peak_stores'), list):
            wp_data = dict(wp_data)
            wp_data['top_peak_stores'] = [
                s for s in wp_data['top_peak_stores']
                if s.get('store_slug')
            ]
        state['ok'] = bool(wp_data.get('has_data') or wp_data.get('total_rows') or wp_data.get('top_peak_stores'))
        try:
            fc_acc = core.local_db.get_forecast_accuracy_report(
                days=90,
                limit_recent=8,
                allow_blocking=True,
                auto_backfill=False,
            )
        except Exception:
            fc_acc = None
        with core.data_lock:
            last_updated = core.latest_data.get('last_updated') or '--:--'
        return render_template(
            'stats_year_end_2026.html',
            wp=wp_data,
            forecast_accuracy=fc_acc,
            last_updated=last_updated,
            is_staff=bool(session.get('is_staff')),
        )

    is_staff = bool(session.get('is_staff'))
    return core._get_cached_html_or_render(
        ('stats_year_end_2026', is_staff),
        _render,
        ttl_sec=900.0,
        cache_if=lambda: bool(state['ok']),
    )


_CC_BY_LINK_HEADER = '<https://creativecommons.org/licenses/by/4.0/>; rel="license"'


def _heatmap_query_params():
    """Normalize embed heatmap query params (scope/store slugs are validated again inside embed_widgets)."""
    import embed_widgets
    scope = (request.args.get('scope') or 'all').strip()[:80] or 'all'
    store = (request.args.get('store') or '').strip()[:80] or None
    metric = embed_widgets.normalize_metric(request.args.get('metric'))
    theme = embed_widgets.normalize_theme(request.args.get('theme'))
    days = embed_widgets.clamp_days(request.args.get('days', embed_widgets.DEFAULT_DAYS, type=int))
    return scope, store, metric, theme, days


def _is_embed_rate_limited() -> bool:
    if core.is_admin_authorized():
        return False
    try:
        return not core.turbo_store.check_sliding_rate_limit('embed_heatmap_ip', core.get_client_ip(), limit=120, window_sec=60)
    except Exception:
        return False


def _apply_embed_cache_control(resp, has_data: bool) -> None:
    if session.get('is_staff') or session.get('is_master') or 'Set-Cookie' in resp.headers:
        resp.headers['Cache-Control'] = 'private, no-cache, max-age=0'
    else:
        resp.headers['Cache-Control'] = 'public, max-age=900' if has_data else 'no-cache, max-age=0'


@portal_bp.route('/embed/heatmap')
def embed_heatmap():
    """CC BY 4.0 曜日×時間帯別 実測男女比ヒートマップ（外部 iframe 埋め込み＆単体公開ページ）。"""
    if _is_embed_rate_limited():
        resp = make_response('Too Many Requests', 429)
        resp.headers['Content-Security-Policy'] = request_guards.build_csp_header(request.path, is_embed=True)
        resp.headers['Cache-Control'] = 'no-store'
        resp.headers['Retry-After'] = '60'
        return resp
    import embed_widgets
    scope, store, metric, theme, days = _heatmap_query_params()
    try:
        payload = embed_widgets.get_heatmap_payload(scope=scope, store=store, days=days, metric=metric, theme=theme)
    except LookupError:
        abort(404)
    resp = make_response(render_template('embed_heatmap.html', heatmap=payload, metric=metric, theme=theme))
    # Set before app.after_request `setdefault` so third-party sites may frame this page (CSP L2
    # frame-ancestors supersedes the default X-Frame-Options: SAMEORIGIN in all modern browsers).
    resp.headers['Content-Security-Policy'] = request_guards.build_csp_header(request.path, is_embed=True)
    _apply_embed_cache_control(resp, payload['meta']['total_buckets'] > 0)
    resp.headers['Link'] = _CC_BY_LINK_HEADER
    return resp


@portal_bp.route('/api/embed/heatmap.json')
def api_embed_heatmap_json():
    """CORS-open CC BY 4.0 JSON for the weekday x hour heatmap (no affiliate links, no internal store keys)."""
    if _is_embed_rate_limited():
        resp = jsonify({'error': 'rate_limited'})
        resp.status_code = 429
        resp.headers['Access-Control-Allow-Origin'] = '*'
        resp.headers['Cache-Control'] = 'no-store'
        resp.headers['Retry-After'] = '60'
        resp.headers['X-Content-Type-Options'] = 'nosniff'
        return resp
    import embed_widgets
    scope, store, metric, theme, days = _heatmap_query_params()
    try:
        payload = embed_widgets.get_heatmap_payload(scope=scope, store=store, days=days, metric=metric, theme=theme)
    except LookupError:
        resp = jsonify({'error': 'unknown_scope_or_store'})
        resp.status_code = 404
        resp.headers['Access-Control-Allow-Origin'] = '*'
        resp.headers['Cache-Control'] = 'no-cache, max-age=0'
        resp.headers['X-Content-Type-Options'] = 'nosniff'
        return resp
    resp = jsonify(payload)
    resp.headers['Access-Control-Allow-Origin'] = '*'
    _apply_embed_cache_control(resp, payload['meta']['total_buckets'] > 0)
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    resp.headers['Link'] = _CC_BY_LINK_HEADER
    return resp


@portal_bp.route('/areas')
@portal_bp.route('/area/<area_slug>')
def area_portal(area_slug=None):
    """Area portal page showing live crowd stats and local lounge guides."""
    if area_slug is not None and area_slug not in AREA_GUIDES:
        abort(404)
    core.trigger_background_fetch_if_needed()

    def _render():
        import ops_governance
        with core.data_lock:
            raw_stores = list(core.latest_data.get('full_data') or [])
            last_updated = core.latest_data.get('last_updated') or '--:--'
        stores = ops_governance.filter_visible_stores(raw_stores)

        area_summaries = []
        for slug, info in AREA_GUIDES.items():
            matched = get_stores_for_area(slug, stores)
            total_w = sum(s.get('women', 0) for s in matched)
            total_m = sum(s.get('men', 0) for s in matched)
            area_summaries.append({
                'slug': slug,
                'info': info,
                'stores': matched,
                'store_count': len(matched),
                'total_women': total_w,
                'total_men': total_m,
            })

        selected_area = None
        if area_slug and area_slug in AREA_GUIDES:
            for item in area_summaries:
                if item['slug'] == area_slug:
                    selected_area = item
                    break

        return render_template(
            'areas.html',
            area_summaries=area_summaries,
            selected_area=selected_area,
            last_updated=last_updated,
        )
    return core._get_cached_html_or_render(('areas', area_slug), _render)


@portal_bp.route('/price-comparison')
def price_comparison_page():
    """Urban cluster cross-brand price, men's event & live cost-performance comparison board."""
    import price_comparison
    core.restore_latest_data_if_empty()
    core.trigger_background_fetch_if_needed()
    raw_area_param = (request.args.get('area') or '').strip().lower()
    _price_area_aliases = {
        'umeda': 'osaka-kita',
        'osaka_kita': 'osaka-kita',
        'namba': 'osaka-minami',
        'namba_kansai': 'osaka-minami',
        'osaka_minami': 'osaka-minami',
        'kyoto': 'osaka-minami',
        'kobe': 'osaka-minami',
        'ueno': 'ueno-east',
        'ueno_east': 'ueno-east',
        'yokohama': 'omiya-yokohama',
        'yokohama_omiya': 'omiya-yokohama',
        'omiya': 'omiya-yokohama',
        'hiroshima': 'hiroshima-okayama',
        'hiroshima_okayama': 'hiroshima-okayama',
        'okayama': 'hiroshima-okayama',
        'sapporo': 'sapporo-regional',
        'sapporo_sendai': 'sapporo-regional',
        'sendai': 'sapporo-regional',
    }
    raw_area_param = _price_area_aliases.get(raw_area_param, raw_area_param)
    valid_ids = {c['id'] for c in price_comparison.COMPARISON_CLUSTERS}
    has_explicit_valid_area = bool(raw_area_param and raw_area_param in valid_ids)
    selected_area = raw_area_param if has_explicit_valid_area else 'shinjuku'

    def _render():
        import ops_governance
        import ssr_payload
        with core.data_lock:
            raw_live = list(core.latest_data.get('full_data') or [])
            last_updated = core.latest_data.get('last_updated') or '--:--'
        live_stores = ops_governance.filter_visible_stores(raw_live)
        try:
            sensor_state = ssr_payload.compute_global_sensor_state(live_stores, last_updated)
        except Exception:
            sensor_state = None

        data = price_comparison.build_area_comparison_clusters(live_stores=live_stores)
        import affiliate_manager
        sel_cluster = next((c for c in (data.get('clusters') or []) if c.get('id') == selected_area), None)
        cluster_stores = (sel_cluster.get('stores') if isinstance(sel_cluster, dict) else None) or live_stores
        cluster_label = (sel_cluster.get('label') if isinstance(sel_cluster, dict) else None) or '対象エリア'
        surface_smart_cta = affiliate_manager.build_surface_smart_cta(
            cluster_stores,
            source_path='/price-comparison',
            surface_label=cluster_label,
            area_slug=selected_area,
            allow_blocking=False,
        )

        return render_template(
            'price_comparison.html',
            data=data,
            selected_area=selected_area,
            last_updated=last_updated,
            sensor_state=sensor_state,
            surface_smart_cta=surface_smart_cta,
            is_staff=bool(session.get('is_staff')),
        )
    import affiliate_manager as _am_pc
    pc_cache_sig = (
        f"price_comp_{raw_area_param if has_explicit_valid_area else '_root'}",
        _am_pc.are_slots_sharing_url('dating_bachelor', 'dating_instant', allow_blocking=False),
        _am_pc.is_slot_monetized('women_beauty_clinic', allow_blocking=False),
        _am_pc.is_slot_monetized('women_dating_bachelor', allow_blocking=False),
    )
    return core._get_cached_html_or_render(pc_cache_sig, _render)


@portal_bp.route('/for-women')
def for_women_guide():
    """Dedicated SEO & real-time zero-wait lounge guide for female pairs (Plan C & D)."""
    import affiliate_manager
    import ladies_guide
    core.restore_latest_data_if_empty()
    core.trigger_background_fetch_if_needed()
    monetized_women_clinic = affiliate_manager.is_slot_monetized('women_beauty_clinic', allow_blocking=False)
    monetized_women_dating = affiliate_manager.is_slot_monetized('women_dating_bachelor', allow_blocking=False)

    def _render():
        import ops_governance
        import ssr_payload
        with core.data_lock:
            raw_live = list(core.latest_data.get('full_data') or [])
            last_updated = core.latest_data.get('last_updated') or '--:--'
        live_stores = ops_governance.filter_visible_stores(raw_live)
        try:
            sensor_state = ssr_payload.compute_global_sensor_state(live_stores, last_updated)
        except Exception:
            sensor_state = None
        board = ladies_guide.build_ladies_live_board(live_stores=live_stores)
        top_pr_cards = affiliate_manager.build_for_women_top_picks(allow_blocking=False)
        return render_template(
            'for_women.html',
            board=board,
            top_pr_cards=top_pr_cards,
            monetized_women_clinic=monetized_women_clinic,
            monetized_women_dating=monetized_women_dating,
            last_updated=last_updated,
            sensor_state=sensor_state,
            is_staff=bool(session.get('is_staff')),
        )

    cache_sig = (
        'for_women',
        monetized_women_clinic,
        monetized_women_dating,
    )
    return core._get_cached_html_or_render(cache_sig, _render)


@portal_bp.route('/ladies')
def ladies_legacy_redirect():
    """301 Permanent redirect from short alias /ladies to canonical /for-women."""
    return core._redirect_preserving_query('/for-women', code=301)


def _normalize_concierge_params(concierge_matcher):
    area = concierge_matcher.normalize_concierge_area(request.args.get('area', 'shinjuku'))
    raw_aud = (request.args.get('audience') or 'men').strip().lower()
    audience = 'women' if raw_aud == 'women' else 'men'
    raw_tim = (request.args.get('timing') or 'now').strip().lower()
    timing = raw_tim if raw_tim in ('now', 'prime_21', 'late_23') else 'now'
    raw_ps = (request.args.get('party_size') or 'pair').strip().lower()
    party_size = raw_ps if raw_ps in ('solo', 'pair', 'group') else 'pair'
    raw_vb = (request.args.get('vibe') or 'any').strip().lower()
    vibe = raw_vb if raw_vb in ('any', 'lively', 'calm') else 'any'
    return area, audience, timing, party_size, vibe


@portal_bp.route('/concierge')
def concierge_page():
    """Interactive tonight's lounge & walking-distance hopping concierge (cached 60s)."""
    import concierge_matcher
    core.restore_latest_data_if_empty()
    core.trigger_background_fetch_if_needed()

    area, audience, timing, party_size, vibe = _normalize_concierge_params(concierge_matcher)
    cache_extra = f"concierge_{area}_{audience}_{timing}_{party_size}_{vibe}"

    def _render():
        import ops_governance
        import ssr_payload
        with core.data_lock:
            raw_stores = list(core.latest_data.get('full_data') or [])
            last_upd = core.latest_data.get('last_updated') or '--:--'
        stores = [dict(s) for s in ops_governance.filter_visible_stores(raw_stores)]
        try:
            sensor_state = ssr_payload.compute_global_sensor_state(stores, last_upd)
        except Exception:
            sensor_state = None
        res = concierge_matcher.diagnose_tonight_plan(
            stores,
            area=area,
            audience=audience,
            timing=timing,
            party_size=party_size,
            vibe=vibe,
        )
        return render_template(
            'concierge.html',
            initial_result=res,
            concierge_areas=res.get('available_areas', []),
            last_updated=last_upd,
            sensor_state=sensor_state,
            is_staff=bool(session.get('is_staff')),
        )

    return core._get_cached_html_or_render(cache_extra, _render, ttl_sec=60.0)


@portal_bp.route('/api/concierge')
def api_concierge():
    """Ultra-fast (<5ms) JSON endpoint for interactive lounge & hopping diagnosis (cached 30s)."""
    import concierge_matcher
    import ops_governance
    core.restore_latest_data_if_empty()
    core.trigger_background_fetch_if_needed()

    area, audience, timing, party_size, vibe = _normalize_concierge_params(concierge_matcher)

    with core.data_lock:
        last_upd = core.latest_data.get('last_updated') or ''

    gov_sig = (tuple(sorted(ops_governance.get_hidden_brands())), tuple(sorted(ops_governance.get_hidden_stores())))
    cache_key = ('api_concierge', area, audience, timing, party_size, vibe, last_upd, gov_sig)

    def _build_concierge_dict():
        import store_master
        with core.data_lock:
            raw_stores = list(core.latest_data.get('full_data') or [])
            cur_last_upd = core.latest_data.get('last_updated') or ''
        stores = [dict(s) for s in ops_governance.filter_visible_stores(raw_stores)]
        res = concierge_matcher.diagnose_tonight_plan(
            stores,
            area=area,
            audience=audience,
            timing=timing,
            party_size=party_size,
            vibe=vibe,
        )

        def _sanitize_cand(c):
            if isinstance(c, dict):
                c_copy = dict(c)
                if 'raw_name' in c_copy:
                    c_copy['raw_name'] = store_master.seo_name(c_copy['raw_name'])
                return c_copy
            return c

        if 'primary' in res and res['primary']:
            res['primary'] = _sanitize_cand(res['primary'])
        if 'backup' in res and res['backup']:
            res['backup'] = _sanitize_cand(res['backup'])
        if 'other_candidates' in res and isinstance(res['other_candidates'], list):
            res['other_candidates'] = [_sanitize_cand(c) for c in res['other_candidates']]

        res['last_updated'] = cur_last_upd
        return res, 200

    return core._cached_json_response(cache_key, _build_concierge_dict, ttl_sec=30.0)


@portal_bp.route('/grooming')
def grooming_guide():
    """Dedicated editorial guide for men's grooming, fashion, and backup dating apps."""
    raw_mode = (request.args.get('mode') or '').strip().lower()
    mode = raw_mode if raw_mode in ('prep', 'waiting', 'second') else 'prep'
    return core._get_cached_html_or_render(
        ('grooming', mode),
        lambda: render_template('grooming.html', active_mode=mode),
    )


@portal_bp.route('/privacy')
def privacy_page():
    """Dedicated legal, privacy policy, and operator information page."""
    return core._get_cached_html_or_render('privacy', lambda: render_template('privacy.html'))


@portal_bp.route('/about')
def about_page():
    """Operator information, data collection method, update frequency and editorial policy."""
    about_state = {'ok': False}

    def _render_about():
        import store_master
        master_map = store_master.load() or {}
        total_st = len(master_map)
        dom_st = sum(1 for m in master_map.values() if (m or {}).get('region') != 'Korea')
        kr_st = max(0, total_st - dom_st)
        total_rows = None
        try:
            db_stats = core.local_db.get_db_stats() or {}
            if 'error' not in db_stats:
                total_rows = int(db_stats.get('count') or db_stats.get('total_rows') or 0)
                about_state['ok'] = True
        except Exception:
            total_rows = None
        return render_template(
            'about.html',
            total_stores=total_st,
            domestic_stores=dom_st,
            overseas_stores=kr_st,
            historical_rows=total_rows,
        )
    return core._get_cached_html_or_render(
        'about',
        _render_about,
        cache_if=lambda: bool(about_state['ok']),
    )


def _render_contact_page(form_values=None, errors=None, sent=False, status=200):
    import contact_form
    html = render_template(
        'contact.html',
        csrf_token=contact_form.issue_token(core.app.secret_key),
        categories=contact_form.CATEGORIES,
        form_values=form_values or {},
        errors=errors or [],
        sent=sent,
        max_message_len=contact_form.MAX_MESSAGE_LEN,
        max_name_len=contact_form.MAX_NAME_LEN,
        max_email_len=contact_form.MAX_EMAIL_LEN,
    )
    resp = make_response(html, status)
    resp.headers['Cache-Control'] = 'private, no-store'
    return resp


@portal_bp.route('/contact', methods=['GET', 'POST'])
def contact_page():
    """Contact form (stateless HMAC CSRF token, honeypot, rate limit, length limits; stored via Sheets + webhook)."""
    import contact_form
    if request.method == 'GET':
        return _render_contact_page(sent=request.args.get('sent') == '1')

    if (request.content_length or 0) > contact_form.MAX_REQUEST_BYTES:
        return _render_contact_page(errors=['送信内容が大きすぎます。'], status=413)
    if not contact_form.is_same_origin(request.headers.get('Origin'), request.headers.get('Referer'), request.host):
        return _render_contact_page(errors=['不正な送信元です。ページを再読み込みしてから送信してください。'], status=400)

    form = request.form
    token_err = contact_form.verify_token(core.app.secret_key, form.get('csrf_token'))
    data, errors = contact_form.validate(form)
    if token_err == 'too_fast':
        token_err = 'invalid'
    if token_err:
        return _render_contact_page(
            form_values=data,
            errors=['フォームの有効期限が切れました。お手数ですが内容を確認して再度送信してください。'],
            status=400,
        )
    # Honeypot: bots fill the hidden field. Pretend success without storing anything.
    if (form.get('website') or '').strip():
        return redirect('/contact?sent=1', code=303)
    if errors:
        return _render_contact_page(form_values=data, errors=errors, status=400)

    client_ip = core.get_client_ip()
    if not contact_form.check_rate_limit(client_ip, category=data.get('category', '')):
        return _render_contact_page(
            form_values=data,
            errors=['短時間に送信が集中しています。10分ほど時間をおいてから再度お試しください。'],
            status=429,
        )
    spam_reason = contact_form.detect_spam_reason(data)
    if spam_reason:
        logging.info(
            "[contact] silently dropped automated spam reason=%s ip_hash=%s",
            spam_reason,
            contact_form.hash_ip(core.app.secret_key, client_ip)[:12],
        )
        return redirect('/contact?sent=1', code=303)
    contact_form.store_inquiry(
        data,
        contact_form.hash_ip(core.app.secret_key, client_ip),
        user_agent=request.headers.get('User-Agent', ''),
    )
    return redirect('/contact?sent=1', code=303)


@portal_bp.route('/guide')
def guide_article():
    """Official comprehensive lounge strategy editorial manual."""
    return core._get_cached_html_or_render('guide_article', lambda: render_template('guide_article.html'))


@portal_bp.route('/guide/strategy')
def guide_strategy_legacy_redirect():
    """301 Permanent redirect from legacy /guide/strategy to canonical /guide."""
    return core._redirect_preserving_query('/guide', code=301)


@portal_bp.route('/guide/weekday-strategy')
def guide_weekday_strategy():
    """Editorial guide for weekday lounge strategy."""
    return core._get_cached_html_or_render('guide_weekday', lambda: render_template('guide_weekday.html'))


@portal_bp.route('/guide/brand-comparison')
def guide_brand_comparison():
    """Editorial guide comparing Oriental Lounge, ag, and JIS."""
    return core._get_cached_html_or_render('guide_comparison', lambda: render_template('guide_comparison.html'))


@portal_bp.route('/guide/compare')
def guide_compare_legacy_redirect():
    """301 Permanent redirect from legacy /guide/compare to canonical /guide/brand-comparison."""
    return core._redirect_preserving_query('/guide/brand-comparison', code=301)


@portal_bp.route('/guide/shinjuku')
def guide_shinjuku():
    """Editorial guide comparing the 3 Shinjuku lounge stores."""
    return core._get_cached_html_or_render('guide_shinjuku', lambda: render_template('guide_shinjuku.html'))


@portal_bp.route('/guide/solo-vs-pair')
def guide_solo_vs_pair():
    """Editorial guide comparing solo vs 2-person lounge visits."""
    return core._get_cached_html_or_render('guide_solo_pair', lambda: render_template('guide_solo_pair.html'))


@portal_bp.route('/guide/second-venue')
def guide_second_venue():
    """Editorial guide on inviting to a second venue smoothly."""
    return core._get_cached_html_or_render('guide_second_venue', lambda: render_template('guide_second_venue.html'))


@portal_bp.route('/guide/first-10-minutes')
def guide_first_10min():
    """Editorial guide on first 10 minutes conversation and grooming."""
    return core._get_cached_html_or_render('guide_first_10min', lambda: render_template('guide_first_10min.html'))


@portal_bp.route('/guide/club-area-midnight')
def guide_club_area_midnight():
    """Editorial data study on dance club proximity and midnight 2nd-wave female inflows."""
    return core._get_cached_html_or_render('guide_club_midnight', lambda: render_template('guide_club_midnight.html'))


@portal_bp.route('/guide/weekend-strategy')
def guide_weekend_strategy():
    """Editorial data study guide for Friday/Saturday peak hours."""
    return core._get_cached_html_or_render('guide_weekend', lambda: render_template('guide_weekend.html'))


@portal_bp.route('/guide/beauty-area-stage')
def guide_beauty_area_stage():
    """Editorial data study on beauty salon districts, early-evening surges, and men's grooming."""
    return core._get_cached_html_or_render('guide_beauty_stage', lambda: render_template('guide_beauty_stage.html'))


@portal_bp.route('/guide/male-lead-mechanics')
def guide_male_lead_mechanics():
    """Editorial data study on why male-leading stores attract more women and why women no longer wait."""
    return core._get_cached_html_or_render('guide_male_lead', lambda: render_template('guide_male_lead.html'))


@portal_bp.route('/guide/price-event-comparison')
def guide_price_event_comparison():
    """Editorial guide explaining the 51-store price, 4-time-slot, solo rule, event & minimum 10-women comparison board."""
    return core._get_cached_html_or_render('guide_price_comparison', lambda: render_template('guide_price_comparison.html'))


@portal_bp.route('/guide/last-train-cliff')
def guide_last_train_cliff():
    """Editorial story & 9.6-million-point data study on the 23:20 last-train cliff, 00:30 second wave, and post-23:00 brand reversal."""
    return core._get_cached_html_or_render('guide_last_train_cliff', lambda: render_template('guide_last_train_cliff.html'))


@portal_bp.route('/guide/crowd-rush-paradox')
def guide_crowd_rush_paradox():
    """Editorial data study on the Friday/Saturday 22:00 crowd-rush paradox (29.8% flip risk) and the 70% buffer law."""
    return core._get_cached_html_or_render('guide_crowd_rush_paradox', lambda: render_template('guide_crowd_rush_paradox.html'))


@portal_bp.route('/guide/brand-waveform-asymmetry')
def guide_brand_waveform_asymmetry():
    """Editorial data study on 5-brand hourly crowd waveforms (20:00-01:00 crossover) and male/female asymmetric venue fit."""
    return core._get_cached_html_or_render('guide_brand_waveform_asymmetry', lambda: render_template('guide_brand_waveform_asymmetry.html'))


@portal_bp.route('/guide/lounge-vs-screened-date')
def guide_lounge_vs_screened_date():
    """Editorial data comparison between multi-person lounges and 1-on-1 screened dating apps across time slots and budgets."""
    return core._get_cached_html_or_render('guide_lounge_vs_screened_date', lambda: render_template('guide_lounge_vs_screened_date.html'))


@portal_bp.route('/guide/dress-code-cleanliness')
def guide_dress_code_cleanliness():
    """Editorial practical guide on 5-brand dress codes and 70cm sofa spotlight cleanliness checks."""
    return core._get_cached_html_or_render('guide_dress_code_cleanliness', lambda: render_template('guide_dress_code_cleanliness.html'))


@portal_bp.route('/guide/oriental-lounge-vip-app')
def guide_oriental_lounge_vip_app():
    """Editorial guide on Oriental Lounge VIP room inquiry points, SOLOTTE! official app perks, and cross-brand comparison."""
    return core._get_cached_html_or_render('guide_oriental_lounge_vip_app', lambda: render_template('guide_oriental_lounge_vip_app.html'))


@portal_bp.route('/guide/shibuya-ebisu-comparison')
def guide_shibuya_ebisu_comparison():
    """Editorial area pillar comparing 5 Shibuya & Ebisu lounges/bars across waveforms, age demographics, and solo rules."""
    return core._get_cached_html_or_render('guide_shibuya_ebisu_comparison', lambda: render_template('guide_shibuya_ebisu_comparison.html'))


@portal_bp.route('/guide/ueno-kinshicho-machida')
def guide_ueno_kinshicho_machida():
    """Editorial area pillar comparing 5 East Tokyo & suburban terminal lounges (Ueno x2, Kinshicho, Machida, Kashiwa)."""
    return core._get_cached_html_or_render('guide_ueno_kinshicho_machida', lambda: render_template('guide_ueno_kinshicho_machida.html'))


@portal_bp.route('/guide/yokohama-omiya-kanto')
def guide_yokohama_omiya_kanto():
    """Editorial area pillar comparing 5 Greater Kanto mega-terminal lounges (Yokohama, Omiya x2, Utsunomiya, Takasaki)."""
    return core._get_cached_html_or_render('guide_yokohama_omiya_kanto', lambda: render_template('guide_yokohama_omiya_kanto.html'))


@portal_bp.route('/guide/nagoya-sakae-nishiki')
def guide_nagoya_sakae_nishiki():
    """Editorial area pillar comparing 5 Nagoya Sakae, Nishiki & Sumiyoshi lounges/bars along the 700m north-south axis."""
    return core._get_cached_html_or_render('guide_nagoya_sakae_nishiki', lambda: render_template('guide_nagoya_sakae_nishiki.html'))


@portal_bp.route('/guide/fukuoka-tenjin-kyushu')
def guide_fukuoka_tenjin_kyushu():
    """Editorial area pillar comparing all 11 Fukuoka Tenjin, Kyushu & Okinawa lounges across 3 brands and solo-entry rules."""
    return core._get_cached_html_or_render('guide_fukuoka_tenjin_kyushu', lambda: render_template('guide_fukuoka_tenjin_kyushu.html'))


@portal_bp.route('/guide/hiroshima-okayama-matsuyama')
def guide_hiroshima_okayama_matsuyama():
    """Editorial area pillar comparing 6 Chugoku & Shikoku lounges (Hiroshima 3-store 185m cluster, Okayama x2, Matsuyama)."""
    return core._get_cached_html_or_render('guide_hiroshima_okayama_matsuyama', lambda: render_template('guide_hiroshima_okayama_matsuyama.html'))


@portal_bp.route('/guide/sapporo-sendai-north')
def guide_sapporo_sendai_north():
    """Editorial area pillar comparing JIS Sapporo (Susukino) and ag Sendai (Kokubuncho) single-hub waveforms and solo rules."""
    return core._get_cached_html_or_render('guide_sapporo_sendai_north', lambda: render_template('guide_sapporo_sendai_north.html'))


def _render_scheduled_guide(slug: str):
    """Render a scheduled editorial guide if published, or allow noindex preview for authenticated staff."""
    item = core.scheduled_articles.get_article_by_slug(slug)
    if not item:
        abort(404)
    if core.scheduled_articles.is_published(item):
        return core._get_cached_html_or_render(
            ('sched_guide', slug, item.get('created_at') or item.get('publish_at')),
            lambda: render_template(item['template'], is_scheduled_preview=False, scheduled_item=item),
        )
    if core.is_admin_authorized():
        resp = make_response(render_template(item['template'], is_scheduled_preview=True, scheduled_item=item))
        resp.headers['X-Robots-Tag'] = 'noindex, nofollow'
        return resp
    abort(404)


@portal_bp.route('/guide/local-vs-urban')
def guide_local_vs_urban():
    """Scheduled editorial data study comparing local 1-store cities vs urban flagship clusters."""
    return _render_scheduled_guide('local-vs-urban')


@portal_bp.route('/guide/cost-break-even')
def guide_cost_break_even():
    """Scheduled editorial data study on stay-duration cost break-even and store-hopping."""
    return _render_scheduled_guide('cost-break-even')


@portal_bp.route('/guide/rain-payday')
def guide_rain_payday():
    """Scheduled editorial data study on rainy nights, pre-payday windows, and 3-day-weekend Sundays."""
    return _render_scheduled_guide('rain-payday')


@portal_bp.route('/guide/osaka-kita-vs-minami')
def guide_osaka_kita_vs_minami():
    """Scheduled editorial data study comparing all 9 Osaka Kita vs Minami lounges across 276k logs."""
    return _render_scheduled_guide('osaka-kita-vs-minami')


@portal_bp.route('/guide/table-change-protocol')
def guide_table_change_protocol():
    """Scheduled editorial data study on table change / change protocols and optimal store conditions."""
    return _render_scheduled_guide('table-change-protocol')


@portal_bp.route('/guide/thirties-lounge-guide')
def guide_thirties_lounge_guide():
    """Scheduled editorial data study on thirties & around-30 demographic strategy and venue selection."""
    return _render_scheduled_guide('thirties-lounge-guide')


@portal_bp.route('/guide/sunday-lounge-strategy')
def guide_sunday_lounge_strategy():
    """Scheduled editorial data study on Sunday crowd drop-off at 21:30 and Monday-off salon/apparel demographics."""
    return _render_scheduled_guide('sunday-lounge-strategy')


@portal_bp.route('/guide/line-exchange-reality')
def guide_line_exchange_reality():
    """Scheduled editorial data study on post-lounge LINE ghosting mechanics and contact protocols."""
    return _render_scheduled_guide('line-exchange-reality')


@portal_bp.route('/guide/free-food-reality')
def guide_free_food_reality():
    """Scheduled editorial data study on free-food motives vs romantic intent and lounge dining mechanics."""
    return _render_scheduled_guide('free-food-reality')


@portal_bp.route('/guide/dome-live-after-surge')
def guide_dome_live_after_surge():
    """Scheduled editorial data study on post-dome/arena concert crowd surges at major terminal lounges."""
    return _render_scheduled_guide('dome-live-after-surge')


@portal_bp.route('/guide/lounge-vs-aisekiya-bar')
def guide_lounge_vs_aisekiya_bar():
    """Scheduled editorial data study comparing seated lounges, Aisekiya, THE SINGLE, and standing bars."""
    return _render_scheduled_guide('lounge-vs-aisekiya-bar')


@portal_bp.route('/guide/app-fatigue-vs-lounge')
def guide_app_fatigue_vs_lounge():
    """Scheduled editorial data study comparing matching-app messaging fatigue with 0-second face-to-face lounge seating."""
    return _render_scheduled_guide('app-fatigue-vs-lounge')


@portal_bp.route('/guide/non-alcohol-lounge-guide')
def guide_non_alcohol_lounge_guide():
    """Scheduled editorial data study on non-alcohol / low-tolerance guests across 19:00 and 23:00 hourly waveforms."""
    return _render_scheduled_guide('non-alcohol-lounge-guide')


@portal_bp.route('/guide/even-ratio-wait-trap')
def guide_even_ratio_wait_trap():
    """Scheduled editorial data study on why near-even 50-54% gender ratios still cause 30-minute waits."""
    return _render_scheduled_guide('even-ratio-wait-trap')


@portal_bp.route('/guide/early-bird-timing')
def guide_early_bird_timing():
    """Scheduled editorial data study on 18:00-19:50 early-bird arrival curves and waiting-fee traps."""
    return _render_scheduled_guide('early-bird-timing')


@portal_bp.route('/guide/large-vs-small-lounge')
def guide_large_vs_small_lounge():
    """Scheduled editorial data study comparing large flagship lounges (200+ peak) vs compact/medium stores (<120 peak)."""
    return _render_scheduled_guide('large-vs-small-lounge')


@portal_bp.route('/guide/friday-vs-saturday-lounge')
def guide_friday_vs_saturday_lounge():
    """Scheduled editorial data study comparing Friday night vs Saturday night ramp-up, gender ratios, and midnight reversal."""
    return _render_scheduled_guide('friday-vs-saturday-lounge')


@portal_bp.route('/guide/monday-tuesday-lounge')
def guide_monday_tuesday_lounge():
    """Scheduled editorial data study testing whether Monday/Tuesday lounges are truly empty across 25,027 non-holiday weekday logs."""
    return _render_scheduled_guide('monday-tuesday-lounge')


@portal_bp.route('/guide/late-night-first-train')
def guide_late_night_first_train():
    """Scheduled editorial data study analyzing midnight 02:00-05:00 headcount reversal, closing times, and store differences."""
    return _render_scheduled_guide('late-night-first-train')


@portal_bp.route('/guide/kyoto-kobe-sannomiya')
def guide_kyoto_kobe_sannomiya():
    """Scheduled editorial area comparison for Kyoto and Kobe Sannomiya (3 local venues vs Osaka Umeda)."""
    return _render_scheduled_guide('kyoto-kobe-sannomiya')


@portal_bp.route('/guide/holiday-lounge-strategy')
def guide_holiday_lounge_strategy():
    """Scheduled editorial data study comparing pre-holiday Sunday nights and public holiday nights across 49 seated lounges."""
    return _render_scheduled_guide('holiday-lounge-strategy')


@portal_bp.route('/guide/oriental-lounge-vs-jis')
def guide_oriental_lounge_vs_jis():
    """Scheduled editorial comparison of Oriental Lounge vs JIS across 5 competing cities (12 stores)."""
    return _render_scheduled_guide('oriental-lounge-vs-jis')


@portal_bp.route('/guide/oriental-lounge-vs-ag')
def guide_oriental_lounge_vs_ag():
    """Scheduled editorial comparison of Oriental Lounge vs ag across 4 competing cities and 4 solo cities (13 stores)."""
    return _render_scheduled_guide('oriental-lounge-vs-ag')


@portal_bp.route('/guide/oriental-lounge-vs-asobibar')
def guide_oriental_lounge_vs_asobibar():
    """Scheduled editorial comparison of Oriental Lounge (9 stores) vs ASOBIBAR (10 stores) across 8 competing areas."""
    return _render_scheduled_guide('oriental-lounge-vs-asobibar')


@portal_bp.route('/guide/aiseki-sushi-shari')
def guide_aiseki_sushi_shari():
    """Official partner feature comparing pre-matched Aiseki Sushi SHARI (Tokyu Kabukicho Tower 5F) with Shinjuku lounges."""
    return core._get_cached_html_or_render(
        'guide_aiseki_sushi_shari',
        lambda: render_template('guide_aiseki_sushi_shari.html'),
    )


@portal_bp.route('/guide/<slug>')
def guide_dynamic_scheduled(slug):
    """Dynamic route serving scheduled or live columns published from the Column Editorial Room."""
    item = core.scheduled_articles.get_article_by_slug(slug)
    if not item:
        abort(404)
    return _render_scheduled_guide(slug)
