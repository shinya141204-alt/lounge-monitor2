"""Dynamic OGP/Reel media endpoints, async SNS job queue engine, and master SNS trigger endpoints Blueprint."""

import datetime
import logging
import re
import threading
import time

from flask import Blueprint, Response, abort, jsonify, request, send_from_directory, session
from werkzeug.exceptions import HTTPException

import request_guards
from routes._bridge import core

sns_jobs_bp = Blueprint('sns_jobs_bp', __name__)

_INLINE_SNS_CONSUMER_MAX_HANG_SEC = 180.0


def _is_cross_site_fetch() -> bool:
    sec_fetch = (request.headers.get('Sec-Fetch-Site') or '').strip().lower()
    return bool(sec_fetch and sec_fetch not in ('same-origin', 'none'))


def _get_visible_live_stores() -> list:
    import ops_governance
    with core.data_lock:
        raw_stores = list(core.latest_data.get('full_data') or [])
    return ops_governance.filter_visible_stores(raw_stores)


def _get_visible_latest_data_snapshot() -> dict:
    import ops_governance
    with core.data_lock:
        snap = dict(core.latest_data or {})
        raw_stores = list(snap.get('full_data') or [])
    snap['full_data'] = ops_governance.filter_visible_stores(raw_stores)
    return snap


@sns_jobs_bp.route('/ogp/live.png')
def dynamic_live_ogp_image():
    """Dynamically render a 1200x630 live TOP3 ranking OGP card image (memoized in RAM by normalized slot)."""
    import ogp_generator
    core.restore_latest_data_if_empty()
    core.trigger_background_fetch_if_needed()
    s_param = (request.args.get('s') or '').strip()[:40]
    now_jst = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    resolved_slot = ogp_generator.resolve_slot_from_param(s_param, now_jst=now_jst)
    bucket_10m = f"{now_jst.strftime('%Y%m%d%H')}_{(now_jst.minute // 10) * 10:02d}"
    import ops_governance
    with core.data_lock:
        raw_copy = list(core.latest_data.get('full_data') or [])
        last_u = core.latest_data.get('last_updated')
        is_s = bool(core.latest_data.get('is_seed'))
    stores = ops_governance.filter_visible_stores(raw_copy)
    # Key by resolved_slot (3 fixed slots) rather than raw `s` query param so random `?s=<uuid>` cannot bust cache
    ogp_key = ('live', resolved_slot, bucket_10m, core._live_data_signature(stores, last_u, is_s))
    now_mono = time.monotonic()
    ogp_cache = core._ogp_bytes_cache
    with core._ogp_bytes_cache_lock:
        hit = ogp_cache.get(ogp_key)
        if hit is not None and (now_mono - hit[0] < 120.0):
            ogp_cache.move_to_end(ogp_key)
            resp = Response(hit[1], mimetype='image/png')
            resp.headers['Cache-Control'] = 'public, max-age=300'
            return resp
    try:
        png_bytes = ogp_generator.generate_live_ogp_png(stores, s_param=resolved_slot, now_jst=now_jst)
        with core._ogp_bytes_cache_lock:
            ogp_cache[ogp_key] = (now_mono, png_bytes)
            ogp_cache.move_to_end(ogp_key)
            while len(ogp_cache) > core._OGP_BYTES_CACHE_MAX:
                ogp_cache.popitem(last=False)
        resp = Response(png_bytes, mimetype='image/png')
        resp.headers['Cache-Control'] = 'public, max-age=300'
        return resp
    except Exception as e:
        logging.error(f"Dynamic OGP generation failed, falling back to static image: {e}")
        return send_from_directory(core.app.static_folder, 'note-eyecatch.jpg', mimetype='image/jpeg')


@sns_jobs_bp.route('/ogp/top3.png')
def dynamic_clean_top3_ogp_image():
    """Render a clean PR-free, jargon-free '今夜のおすすめ3店' 1200x630 PNG for LINE sharing."""
    import ogp_generator
    import ops_governance
    core.restore_latest_data_if_empty()
    core.trigger_background_fetch_if_needed()
    raw_area = (request.args.get('area') or '').strip().lower()
    safe_area = raw_area if raw_area in ('shinjuku', 'shibuya', 'umeda', 'namba', 'nagoya', 'fukuoka') else ''
    now_jst = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    bucket_5m = f"{now_jst.strftime('%Y%m%d%H')}_{(now_jst.minute // 5) * 5:02d}"
    with core.data_lock:
        raw_copy = list(core.latest_data.get('full_data') or [])
        last_u = core.latest_data.get('last_updated')
        is_s = bool(core.latest_data.get('is_seed'))
    stores = ops_governance.filter_visible_stores(raw_copy)
    ogp_key = ('top3_clean', safe_area, bucket_5m, core._live_data_signature(stores, last_u, is_s))
    now_mono = time.monotonic()
    ogp_cache = core._ogp_bytes_cache
    with core._ogp_bytes_cache_lock:
        hit = ogp_cache.get(ogp_key)
        if hit is not None and (now_mono - hit[0] < 120.0):
            ogp_cache.move_to_end(ogp_key)
            resp = Response(hit[1], mimetype='image/png')
            resp.headers['Cache-Control'] = 'public, max-age=180'
            return resp
    try:
        png_bytes = ogp_generator.generate_clean_top3_share_png(
            stores, area_code=safe_area, last_updated=last_u, now_jst=now_jst
        )
        with core._ogp_bytes_cache_lock:
            ogp_cache[ogp_key] = (now_mono, png_bytes)
            ogp_cache.move_to_end(ogp_key)
            while len(ogp_cache) > core._OGP_BYTES_CACHE_MAX:
                ogp_cache.popitem(last=False)
        resp = Response(png_bytes, mimetype='image/png')
        resp.headers['Cache-Control'] = 'public, max-age=180'
        return resp
    except Exception as e:
        logging.error(f"Clean Top3 OGP generation failed: {e}")
        import io
        from PIL import Image
        fb_buf = io.BytesIO()
        Image.new('RGB', (1200, 630), (17, 17, 19)).save(fb_buf, format='PNG')
        resp = Response(fb_buf.getvalue(), mimetype='image/png')
        resp.headers['Cache-Control'] = 'no-store'
        return resp


@sns_jobs_bp.route('/ogp/store/<slug>.png')
def dynamic_store_ogp_image(slug: str):
    """Render a store-specific 1200x630 live OGP PNG card (`/ogp/store/<slug>.png`) for all 63 stores."""
    import ogp_generator
    import ops_governance
    import store_master

    safe_slug = re.sub(r'[^a-z0-9\-]', '', (slug or '').strip().lower())[:64]
    if not safe_slug:
        return Response('Not Found', status=404)

    core.restore_latest_data_if_empty()
    core.trigger_background_fetch_if_needed()
    with core.data_lock:
        raw_copy = list(core.latest_data.get('full_data') or [])
        last_u = core.latest_data.get('last_updated')
        is_s = bool(core.latest_data.get('is_seed'))
    visible_stores = ops_governance.filter_visible_stores(raw_copy)

    # Resolve target store from canonical or legacy slug via store_master.store_by_slug
    lookup_slug = safe_slug
    legacy_path = store_master.legacy_redirect_for_slug(safe_slug)
    if legacy_path and '/store/' in legacy_path:
        lookup_slug = legacy_path.split('/store/', 1)[1].split('?', 1)[0].strip().lower()

    canonical_sname = store_master.store_by_slug(lookup_slug, live_stores=visible_stores)
    target_store = None
    if canonical_sname:
        for st in visible_stores:
            if str(st.get('name') or '') == canonical_sname or store_master.slug_of(str(st.get('name') or '')) == lookup_slug:
                target_store = dict(st)
                break
        if target_store is None:
            meta = (store_master.load() or {}).get(canonical_sname) or {}
            target_store = {
                'name': canonical_sname,
                'women': None,
                'men': None,
                'is_open_now': False,
                'region': meta.get('region') or '',
                'area_ja': meta.get('area_ja') or '',
            }

    if target_store is None:
        return Response('Store Not Found', status=404)

    now_jst = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    bucket_10m = f"{now_jst.strftime('%Y%m%d%H')}_{(now_jst.minute // 10) * 10:02d}"
    st_sig = (
        target_store.get('name'),
        target_store.get('women'),
        target_store.get('men'),
        bool(target_store.get('is_open_now')),
        is_s,
    )
    ogp_key = ('store_live', safe_slug, bucket_10m, st_sig)
    now_mono = time.monotonic()
    ogp_cache = core._ogp_bytes_cache
    with core._ogp_bytes_cache_lock:
        hit = ogp_cache.get(ogp_key)
        if hit is not None and (now_mono - hit[0] < 120.0):
            ogp_cache.move_to_end(ogp_key)
            resp = Response(hit[1], mimetype='image/png')
            resp.headers['Cache-Control'] = 'public, max-age=180'
            return resp

    try:
        png_bytes = ogp_generator.generate_store_live_ogp_png(
            target_store,
            all_stores=([] if is_s else visible_stores),
            last_updated=last_u,
            now_jst=now_jst,
        )
        with core._ogp_bytes_cache_lock:
            ogp_cache[ogp_key] = (now_mono, png_bytes)
            ogp_cache.move_to_end(ogp_key)
            while len(ogp_cache) > core._OGP_BYTES_CACHE_MAX:
                ogp_cache.popitem(last=False)
        resp = Response(png_bytes, mimetype='image/png')
        resp.headers['Cache-Control'] = 'public, max-age=180'
        return resp
    except Exception as e:
        logging.error(f"Store OGP generation failed for {safe_slug}: {e}")
        import io
        from PIL import Image
        fb_buf = io.BytesIO()
        Image.new('RGB', (1200, 630), (17, 17, 19)).save(fb_buf, format='PNG')
        resp = Response(fb_buf.getvalue(), mimetype='image/png')
        resp.headers['Cache-Control'] = 'no-store'
        return resp


@sns_jobs_bp.route('/ogp/weekly.png')
def dynamic_weekly_ogp_image():
    """Dynamically render a 1200x630 weekly ranking & open-data infographic OGP card image (memoized in RAM)."""
    try:
        import ogp_generator
        import weekly_report
        report = weekly_report.generate_weekly_report()
        has_valid_rep = isinstance(report, dict) and 'error' not in report and bool(report.get('stores'))
        valid_rep = report if has_valid_rep else {}
        ogp_key = (
            'weekly',
            valid_rep.get('generated_at'),
            len(valid_rep.get('stores') or []),
            core.local_db.DB_PATH,
        )
        now_mono = time.monotonic()
        ogp_cache = core._ogp_bytes_cache
        if has_valid_rep:
            with core._ogp_bytes_cache_lock:
                hit = ogp_cache.get(ogp_key)
                if hit is not None and (now_mono - hit[0] < 600.0):
                    ogp_cache.move_to_end(ogp_key)
                    resp = Response(hit[1], mimetype='image/png')
                    resp.headers['Cache-Control'] = 'public, max-age=1800'
                    return resp
        png_bytes = ogp_generator.generate_weekly_ogp_png(valid_rep)
        if has_valid_rep:
            with core._ogp_bytes_cache_lock:
                ogp_cache[ogp_key] = (now_mono, png_bytes)
                ogp_cache.move_to_end(ogp_key)
                while len(ogp_cache) > core._OGP_BYTES_CACHE_MAX:
                    ogp_cache.popitem(last=False)
        resp = Response(png_bytes, mimetype='image/png')
        resp.headers['Cache-Control'] = 'public, max-age=1800' if has_valid_rep else 'no-store'
        return resp
    except Exception as e:
        logging.error(f"Weekly OGP generation failed, falling back to static image: {e}")
        return send_from_directory(core.app.static_folder, 'note-eyecatch.jpg', mimetype='image/jpeg')


@sns_jobs_bp.route('/ogp/ig-slide/<int:slide_num>.png')
@sns_jobs_bp.route('/ogp/ig-slide/<int:slide_num>.jpg')
def public_ig_slide_png(slide_num):
    """Publicly accessible 1080x1350 JPEG/PNG slide endpoint so Meta Instagram Graph API servers can fetch carousel images."""
    core.restore_latest_data_if_empty()
    core.trigger_background_fetch_if_needed()
    clamped = max(1, min(5, slide_num))
    is_jpg = request.path.endswith('.jpg')
    try:
        # Public fetchers (Meta Graph API crawlers, anonymous visitors) must never trigger a full
        # weekly-report regeneration; only master-authorized requests may take the slow path.
        is_privileged = bool(core.is_master_authorized())
        ctx = core._get_sns_kit_context(fast=not is_privileged)
        img_bytes = core._render_cached_ig_slide_bytes(clamped, is_jpg=is_jpg, ctx=ctx)
        resp = Response(img_bytes, mimetype='image/jpeg' if is_jpg else 'image/png')
        resp.headers['Cache-Control'] = 'public, max-age=300'
        return resp
    except Exception as e:
        logging.error(f"Public IG slide generation failed: {e}")
        abort(503)


@sns_jobs_bp.route('/ogp/reel/<reel_type>.mp4')
def public_reel_mp4(reel_type):
    """Publicly accessible 720x1280 9:16 H.264+AAC MP4 endpoint for Meta Instagram Reels API & TikTok/Shorts download."""
    import reel_generator
    core.restore_latest_data_if_empty()
    core.trigger_background_fetch_if_needed()
    rt = reel_generator.normalize_reel_type(reel_type)
    has_range = bool(request.range and request.range.ranges)
    first_start = request.range.ranges[0][0] if has_range else None
    is_cont_range = bool(
        has_range
        and (
            (first_start is not None and first_start != 0)
            or bool(request.headers.get('If-Range'))
        )
    )
    # Security guard: only Master-authorized requests can force ffmpeg re-render (`?refresh=1`) or write new Redis/disk slots.
    # Unauthenticated visitors (and Meta Graph API crawlers) can only read pre-pinned slots (`?s=<ts_code>`) or cached default MP4.
    can_mutate_reel = core.is_master_authorized() and (core._secret_header_ok() or not _is_cross_site_fetch())
    wants_refresh = can_mutate_reel and (request.args.get('refresh') == '1')
    preview_tok = re.sub(r'[^A-Za-z0-9_.-]', '', (request.args.get('t') or '').strip())[:32]
    force_refresh = wants_refresh and not is_cont_range
    slot_token = re.sub(r'[^A-Za-z0-9_.-]', '', (request.args.get('s') or '').strip())[:32]
    import ops_governance
    with core.data_lock:
        raw_copy = list(core.latest_data.get('full_data') or [])
    live_s = ops_governance.filter_visible_stores(raw_copy)
    try:
        mp4_bytes = None
        if wants_refresh and preview_tok and preview_tok != 'init':
            mp4_bytes = reel_generator.get_pinned_reel_mp4_slot(rt, f"prev_{preview_tok}")
            if mp4_bytes:
                force_refresh = False
        if not mp4_bytes and slot_token and not force_refresh:
            mp4_bytes = reel_generator.get_pinned_reel_mp4_slot(rt, slot_token)
        if not mp4_bytes and not force_refresh:
            mp4_bytes = reel_generator.get_cached_reel_mp4_bytes(rt, stores=live_s)
        if not mp4_bytes:
            # CPU DoS guard: anonymous callers may only enter the (potentially FFmpeg-bound) render path
            # 12×/10min per IP. Cached MP4 hits (pinned slot / RAM / disk / blob) return above before
            # this gate; uncached Range/If-Range requests cannot bypass FFmpeg throttling.
            if (
                not core.app.testing
                and not session.get('is_staff')
                and not core.is_master_authorized()
                and not core._secret_header_ok()
            ):
                if not core.turbo_store.check_sliding_rate_limit(
                    'media_render_ip', core.get_client_ip(), limit=12, window_sec=600
                ):
                    resp_rl = jsonify({'ok': False, 'error': 'Media rendering temporarily throttled'})
                    resp_rl.status_code = 429
                    resp_rl.headers['Retry-After'] = '60'
                    resp_rl.headers['Cache-Control'] = 'no-store'
                    return resp_rl
            mp4_bytes = reel_generator.render_reel_mp4_bytes(live_s, reel_type=rt, force_refresh=force_refresh)
            if can_mutate_reel:
                if wants_refresh and preview_tok and preview_tok != 'init':
                    reel_generator.pin_shared_reel_mp4_slot(rt, f"prev_{preview_tok}", mp4_bytes, ttl_sec=300)
                if slot_token:
                    reel_generator.pin_shared_reel_mp4_slot(rt, slot_token, mp4_bytes)
        headers = {
            'Cache-Control': 'public, max-age=300',
            'Accept-Ranges': 'bytes',
        }
        if request.args.get('download') == '1':
            today_s = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).strftime('%Y%m%d_%H%M')
            headers['Content-Disposition'] = f'attachment; filename="aiseki_navi_reel_{rt}_{today_s}.mp4"'
            return Response(mp4_bytes, mimetype='video/mp4', headers=headers)
        total_len = len(mp4_bytes)
        resp = Response(mp4_bytes, mimetype='video/mp4', headers=headers)
        resp.add_etag()
        # RFC 9110 §14.2: Werkzeug does not pack multipart/byteranges and raises 416 on any multi-range header.
        # Serve 200 OK when at least one requested range is satisfiable; return 416 only when all ranges are out-of-bounds.
        if has_range and len(request.range.ranges) > 1:
            any_satisfiable = any(
                (total_len > 0) if r_start < 0 else (r_start < total_len and (r_end is None or r_end > r_start))
                for r_start, r_end in request.range.ranges
            )
            if any_satisfiable:
                return resp.make_conditional(request, accept_ranges=False)
        return resp.make_conditional(request, accept_ranges=True, complete_length=total_len)
    except HTTPException:
        raise
    except RuntimeError as re_err:
        logging.warning(f"Reel MP4 unavailable ({rt}): {re_err}")
        return jsonify({'ok': False, 'error': 'reel_unavailable'}), 503
    except Exception as e:
        logging.error(f"Public Reel MP4 generation failed ({rt}): {e}")
        abort(503)


@sns_jobs_bp.route('/ogp/reel/<reel_type>.jpg')
def public_reel_preview_jpg(reel_type):
    """Pure-Pillow 720x1280 9:16 JPEG poster frame for `<video poster=...>` and instant preview (memoized 60s)."""
    import reel_generator
    core.restore_latest_data_if_empty()
    core.trigger_background_fetch_if_needed()
    rt = reel_generator.normalize_reel_type(reel_type)
    can_refresh = (
        core.is_master_authorized()
        and (core._secret_header_ok() or not _is_cross_site_fetch())
        and (request.args.get('refresh') == '1')
    )
    import ops_governance
    with core.data_lock:
        raw_copy = list(core.latest_data.get('full_data') or [])
        last_u = core.latest_data.get('last_updated')
        is_s = bool(core.latest_data.get('is_seed'))
    live_s = ops_governance.filter_visible_stores(raw_copy)
    jpg_key = ('reel_jpg', rt, core._live_data_signature(live_s, last_u, is_s))
    now_mono = time.monotonic()
    ogp_cache = core._ogp_bytes_cache
    if not can_refresh:
        with core._ogp_bytes_cache_lock:
            hit = ogp_cache.get(jpg_key)
            if hit is not None and (now_mono - hit[0] < 60.0):
                ogp_cache.move_to_end(jpg_key)
                return Response(hit[1], mimetype='image/jpeg', headers={'Cache-Control': 'public, max-age=120'})
    try:
        jpg_bytes = reel_generator.render_reel_preview_frame_jpeg(live_s, reel_type=rt, sec=6.0)
        with core._ogp_bytes_cache_lock:
            ogp_cache[jpg_key] = (now_mono, jpg_bytes)
            ogp_cache.move_to_end(jpg_key)
            while len(ogp_cache) > core._OGP_BYTES_CACHE_MAX:
                ogp_cache.popitem(last=False)
        return Response(jpg_bytes, mimetype='image/jpeg', headers={'Cache-Control': 'public, max-age=120'})
    except Exception as e:
        logging.error(f"Public Reel preview JPEG failed ({rt}): {e}")
        abort(503)


@sns_jobs_bp.route('/api/sns-post')
def generate_sns_post_api():
    """Returns ready-to-post viral X/SNS text from current live data."""
    import sns_workflows
    post_type = request.args.get('type', 'all')
    base_url = request.url_root.rstrip('/')
    return jsonify(sns_workflows.build_sns_post_payload(post_type, base_url, _get_visible_latest_data_snapshot()))


def run_scheduled_x_post(slot_label="20:00", force=False):
    """Execute scheduled X auto-post with duplicate prevention that survives restarts/redeploys."""
    import sns_workflows
    return sns_workflows.execute_scheduled_x_post(_get_visible_latest_data_snapshot(), slot_label=slot_label, force=force)


def run_scheduled_x_data_law_post(slot_label="19:15", force=False):
    """Execute Pillar A standalone 1-tweet Data-Law X post (zero URL, zero self-reply)."""
    import sns_workflows
    return sns_workflows.execute_scheduled_x_data_law_post(slot_label=slot_label, force=force)


def run_scheduled_x_search_catcher_post(slot_label="22:00", force=False):
    """Execute Pillar B Fri/Sat 22:00 Weekend Peak Store-Search Catcher X post."""
    import sns_workflows
    return sns_workflows.execute_scheduled_x_search_catcher_post(
        _get_visible_latest_data_snapshot(),
        slot_label=slot_label,
        force=force,
    )


def run_scheduled_weekly_x_post(force=False):
    """Execute weekly summary X auto-post (with dynamic /ogp/weekly.png card attached to 1st post)."""
    import sns_workflows
    return sns_workflows.execute_scheduled_weekly_x_post(force=force)


def precompute_editorial_and_media_bundle(
    channels=('x', 'threads'),
    slot_labels=None,
    include_column: bool = False,
    include_pdca: bool = False,
    include_ig_slides: bool = False,
) -> dict:
    """Pre-generate AI editorial drafts and 5-slide IG carousel images on `worker` so `web` & SNS APIs respond in 0ms."""
    import sns_editorial
    started_m = time.monotonic()
    core.restore_latest_data_if_empty()
    import ops_governance
    with core.data_lock:
        raw_copy = list(core.latest_data.get('full_data') or [])
        is_seed = bool(core.latest_data.get('is_seed'))
    live_s = ops_governance.filter_visible_stores(raw_copy)

    summary = {
        'ok': True,
        'store_count': len(live_s),
        'is_seed': is_seed,
        'ig_slides_rendered': 0,
        'editorial_warmed': [],
        'column_warmed': False,
        'pdca_warmed': False,
        'errors': [],
    }
    if not live_s:
        summary['ok'] = False
        summary['errors'].append('no_live_stores')
        return summary

    ig_ctx = None
    if include_ig_slides or ('instagram' in (channels or ())):
        try:
            ig_ctx = core._get_sns_kit_context(fast=False)
            if include_ig_slides and isinstance(ig_ctx, dict):
                for s_num in range(1, 6):
                    core._render_cached_ig_slide_bytes(s_num, is_jpg=True, ctx=ig_ctx)
                    core._render_cached_ig_slide_bytes(s_num, is_jpg=False, ctx=ig_ctx)
                    summary['ig_slides_rendered'] += 1
                try:
                    import ig_carousel_generator
                    ctx_sig = core._sns_context_sig(ig_ctx)
                    zip_blob_key = f"ig_zip:{core.turbo_store.make_cache_hash(ctx_sig)}"
                    if not core.turbo_store.get_media_blob(zip_blob_key):
                        z_bytes = ig_carousel_generator.render_all_slides_zip(ctx=ig_ctx)
                        core.turbo_store.set_media_blob(zip_blob_key, z_bytes, mime_type='application/zip', ttl_sec=3600)
                except Exception as z_err:
                    summary['errors'].append(f"ig_zip:{z_err}")
        except Exception as ig_err:
            summary['errors'].append(f"ig_ctx:{ig_err}")

    now_jst = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    if not slot_labels:
        hr = now_jst.hour
        if hr < 20:
            default_slots = ('20:00',)
        elif hr < 22:
            default_slots = ('22:00',)
        else:
            default_slots = ('00:00', '22:00')
    else:
        default_slots = tuple(slot_labels)

    try:
        sns_editorial.fetch_live_weather_context(allow_blocking=True)
    except Exception:
        pass

    for ch in (channels or ()):
        ch_clean = str(ch or '').strip().lower()
        if ch_clean not in ('x', 'threads', 'instagram'):
            continue
        ch_slots = ('21:45',) if ch_clean == 'instagram' and not slot_labels else default_slots
        for sl in ch_slots:
            try:
                ed = sns_editorial.run_editorial_pipeline(
                    live_s,
                    slot_label=sl,
                    channel=ch_clean,
                    ig_ctx=ig_ctx if ch_clean == 'instagram' else None,
                    record_history=False,
                    use_ai=True,
                    force_ai_refresh=False,
                    ai_cache_only=False,
                )
                winner_style = ((ed or {}).get('winner') or {}).get('style', '')
                summary['editorial_warmed'].append(f"{ch_clean}:{sl}:{winner_style}")
            except Exception as ed_err:
                summary['errors'].append(f"editorial:{ch_clean}:{sl}:{ed_err}")

    if include_column:
        try:
            import column_editorial
            column_editorial.run_column_editorial_pipeline(
                live_s,
                theme_key='area_hopping',
                use_ai=True,
                force_ai_refresh=False,
                ai_cache_only=False,
            )
            summary['column_warmed'] = True
        except Exception as col_err:
            summary['errors'].append(f"column:{col_err}")

    if include_pdca:
        try:
            import pdca_engine
            pdca_engine.run_pdca_cycle(
                live_stores=live_s,
                days=14,
                apply_actions=False,
                use_ai=True,
                ai_cache_only=False,
                force_ai_refresh=False,
                record_log=False,
            )
            summary['pdca_warmed'] = True
        except Exception as pdca_err:
            summary['errors'].append(f"pdca:{pdca_err}")

    summary['elapsed_ms'] = int((time.monotonic() - started_m) * 1000)
    return summary


SUPPORTED_SNS_JOB_TYPES = (
    'x_post',
    'x_data_law',
    'x_search',
    'x_tip',
    'note_share',
    'x_pinned',
    'x_column',
    'x_weekly',
    'x_bonus',
    'threads_post',
    'threads_conv',
    'ig_post',
    'ig_reel',
    'tiktok_inbox',
    'ladies_sns',
    'ig_moshimo_reel',
    'yt_moshimo_short',
    'prewarm_bundle',
)


def execute_sns_job_payload(job_type: str, params: dict = None) -> dict:
    """Execute a single SNS / prewarm job synchronously (invoked by `worker.py` queue consumer or inline fallback)."""
    p = dict(params or {})
    jtype = str(job_type or '').strip().lower()
    force = bool(p.get('force')) if isinstance(p.get('force'), bool) else (str(p.get('force', '0')) == '1')
    core.restore_latest_data_if_empty()

    if jtype == 'x_post':
        slot = str(p.get('slot') or '20:00').strip()
        return core.run_scheduled_x_post(slot_label=slot, force=force)

    if jtype == 'x_data_law':
        slot = str(p.get('slot') or '19:15').strip()
        return core.run_scheduled_x_data_law_post(slot_label=slot, force=force)

    if jtype == 'x_search':
        slot = str(p.get('slot') or '22:00').strip()
        return core.run_scheduled_x_search_catcher_post(slot_label=slot, force=force)

    if jtype == 'x_tip':
        import tips_poster
        slot = str(p.get('slot') or '12:00').strip()
        idx_raw = p.get('idx')
        try:
            idx = int(idx_raw) if idx_raw is not None and str(idx_raw).strip() != '' else None
        except (TypeError, ValueError):
            idx = None
        return tips_poster.run_scheduled_tip_post(slot_label=slot, force=force, tip_index=idx)

    if jtype == 'note_share':
        import note_poster
        try:
            idx = int(p.get('idx') or 0)
        except (TypeError, ValueError):
            idx = 0
        return note_poster.check_and_post_new_note(force=force, article_index=idx)

    if jtype == 'x_pinned':
        import x_poster
        main_text, reply_text = x_poster.build_pinned_tweet_thread()
        res = x_poster.post_to_x(main_text, reply_text=reply_text)
        res['tweet_text'] = main_text
        res['reply_text'] = reply_text
        return res

    if jtype == 'x_column':
        import x_poster
        try:
            idx = int(p.get('idx') or 0)
        except (TypeError, ValueError):
            idx = 0
        main_text, reply_text, item = x_poster.build_column_tweet_thread(col_index=idx)
        media_bytes, media_mime = x_poster.load_column_eyecatch_bytes(item)
        res = x_poster.post_to_x(
            main_text,
            reply_text=reply_text,
            media_bytes=media_bytes,
            media_mime_type=media_mime,
        )
        res['column'] = item
        res['tweet_text'] = main_text
        res['reply_text'] = reply_text
        return res

    if jtype == 'x_weekly':
        return core.run_scheduled_weekly_x_post(force=force)

    if jtype == 'x_bonus':
        import bonus_alert
        stores = _get_visible_live_stores()
        return bonus_alert.check_and_post_bonus_alert(stores, force=force)

    if jtype == 'threads_post':
        import threads_poster
        slot = str(p.get('slot') or '20:00').strip()
        stores = _get_visible_live_stores()
        return threads_poster.execute_scheduled_threads_post(stores, slot_label=slot, force=force)

    if jtype == 'threads_conv':
        import threads_poster
        slot = str(p.get('slot') or '21:15').strip()
        stores = _get_visible_live_stores()
        return threads_poster.execute_scheduled_conversational_threads_post(stores, slot_label=slot, force=force)

    if jtype == 'ig_post':
        import instagram_poster
        mode = str(p.get('mode') or 'carousel').strip()
        slot = str(p.get('slot') or '22:00').strip()
        stores = _get_visible_live_stores()
        return instagram_poster.execute_scheduled_instagram_post(stores, mode=mode, slot_label=slot, force=force)

    if jtype == 'ig_reel':
        import instagram_poster
        import reel_generator
        rt = reel_generator.normalize_reel_type(p.get('reel_type', 'live_top5'))
        cap = str(p.get('caption') or '').strip()
        nar_txt = str(p.get('narration_text') or '').strip()
        share_feed = bool(p.get('share_to_feed', True))
        slot = str(p.get('slot') or 'manual_reel').strip()
        stores = _get_visible_live_stores()
        return instagram_poster.publish_live_reel_to_instagram(
            stores,
            reel_type=rt,
            custom_caption=cap,
            share_to_feed=share_feed,
            slot_label=slot,
            force=force,
            custom_narration_text=nar_txt,
        )

    if jtype == 'tiktok_inbox':
        import reel_generator
        import tiktok_poster
        rt = reel_generator.normalize_reel_type(p.get('reel_type', 'tiktok_gap_shock'))
        cap = str(p.get('caption') or '').strip()
        nar_txt = str(p.get('narration_text') or '').strip()
        slot = str(p.get('slot') or 'manual_tiktok').strip()
        stores = _get_visible_live_stores()
        return tiktok_poster.publish_live_reel_to_tiktok_inbox(
            stores,
            reel_type=rt,
            custom_caption=cap,
            slot_label=slot,
            force=force,
            custom_narration_text=nar_txt,
        )

    if jtype == 'ladies_sns':
        channel = str(p.get('channel') or 'threads').strip().lower()
        stores = _get_visible_live_stores()
        if channel in ('ig', 'instagram'):
            import instagram_poster
            slot = str(p.get('slot') or '19:45').strip()
            return instagram_poster.execute_scheduled_ladies_instagram_post(stores, slot_label=slot, force=force)
        import threads_poster
        slot = str(p.get('slot') or '19:30').strip()
        return threads_poster.execute_scheduled_ladies_threads_post(stores, slot_label=slot, force=force)

    if jtype == 'ig_moshimo_reel':
        import moshimo_reel_queue
        ep_id = str(p.get('ep_id') or '').strip() or None
        cap = str(p.get('caption') or '').strip()
        share_feed = bool(p.get('share_to_feed', True))
        slot = str(p.get('slot') or '20:00').strip()
        return moshimo_reel_queue.publish_moshimo_episode_to_instagram(
            ep_id=ep_id,
            slot_label=slot,
            share_to_feed=share_feed,
            custom_caption=cap,
            force=force,
        )

    if jtype == 'yt_moshimo_short':
        import youtube_poster
        ep_id = str(p.get('ep_id') or '').strip() or None
        title = str(p.get('title') or '').strip()
        desc = str(p.get('description') or '').strip()
        priv = str(p.get('privacy_status') or '').strip() or None
        slot = str(p.get('slot') or '20:00').strip()
        return youtube_poster.publish_moshimo_episode_to_youtube(
            ep_id=ep_id,
            slot_label=slot,
            custom_title=title,
            custom_description=desc,
            privacy_status=priv,
            force=force,
        )

    if jtype == 'prewarm_bundle':
        channels = p.get('channels') or ('x', 'threads')
        slot_labels = p.get('slot_labels')
        return core.precompute_editorial_and_media_bundle(
            channels=channels,
            slot_labels=slot_labels,
            include_column=bool(p.get('include_column')),
            include_pdca=bool(p.get('include_pdca')),
            include_ig_slides=bool(p.get('include_ig_slides', False)),
        )

    raise ValueError(f"Unsupported SNS job_type: {jtype}")


_inline_sns_consumer_lock = threading.Lock()
_inline_sns_consumer_running = False
_inline_sns_consumer_started_at = 0.0
_inline_sns_consumer_thread = None


def _sanitize_sns_text(raw: str) -> str:
    txt = str(raw or '')
    txt = re.sub(r'(?i)(access_token|refresh_token|client_secret|token|key|secret|password|authorization)=([^&\s]+)', r'\1=[REDACTED]', txt)
    txt = re.sub(r'(?i)("(?:access_token|refresh_token|client_secret|api_key|secret|password|authorization)"\s*:\s*")([^"]+)(")', r'\1[REDACTED]\3', txt)
    txt = re.sub(r'(?i)\bBearer\s+[A-Za-z0-9._\-+/=]{8,}', 'Bearer [REDACTED]', txt)
    return txt[:240]


def drain_sns_job_queue_once(timeout_sec: float = 0.05) -> dict:
    """Claim and execute a single queued SNS job, updating its final record in `turbo_store`."""
    claimed = core.turbo_store.claim_next_sns_job(timeout_sec=timeout_sec)
    if not claimed:
        return None
    jid = claimed.get('job_id')
    jtype = claimed.get('job_type')
    jparams = claimed.get('params') or {}
    try:
        res = core.execute_sns_job_payload(jtype, jparams)
        err_msg = ''
        safe_res = res if isinstance(res, dict) else {'result': res}
        if isinstance(res, dict):
            st = str(res.get('status') or '').lower()
            if st in ('error', 'failed') or res.get('ok') is False:
                raw_err = str(res.get('error') or res.get('reason') or res.get('detail') or 'delivery_error')
                err_msg = _sanitize_sns_text(raw_err)
                safe_res = {'status': res.get('status') or 'error', 'ok': False, 'error': err_msg}
        return core.turbo_store.complete_sns_job(jid, result=safe_res, error=err_msg)
    except Exception as exc:
        logging.exception(f"Async SNS job {jid} ({jtype}) failed: {_sanitize_sns_text(str(exc))}")
        err_code = f"{type(exc).__name__}"
        try:
            return core.turbo_store.complete_sns_job(jid, result={'status': 'error', 'error': err_code}, error=err_code)
        except Exception as comp_exc:
            logging.error(f"Async SNS job {jid} completion failed: {comp_exc}")
            return None


def _has_pending_sns_jobs() -> bool:
    try:
        ts = core.turbo_store
        if getattr(ts, '_mem_bus_enabled', False):
            with ts._mem_lock:
                return bool(ts._mem_sns_queue)
        rc = ts.get_redis_client()
        if rc is not None:
            return int(rc.llen(ts.SNS_QUEUE_KEY) or 0) > 0
        with ts._mem_lock:
            return bool(ts._mem_sns_queue)
    except Exception:
        return False


def _ensure_inline_sns_consumer_started():
    """Fallback background consumer when no external Redis-connected `worker.py` process is active."""
    global _inline_sns_consumer_running, _inline_sns_consumer_started_at, _inline_sns_consumer_thread
    now_mono = time.monotonic()
    with _inline_sns_consumer_lock:
        if _inline_sns_consumer_running:
            alive = _inline_sns_consumer_thread is not None and _inline_sns_consumer_thread.is_alive()
            hung = (_inline_sns_consumer_started_at > 0.0) and ((now_mono - _inline_sns_consumer_started_at) > _INLINE_SNS_CONSUMER_MAX_HANG_SEC)
            if alive and not hung:
                return
            if hung:
                logging.warning("[sns_jobs_bp] Inline SNS consumer exceeded 180s watchdog; spawning fresh consumer thread.")
        _inline_sns_consumer_running = True
        _inline_sns_consumer_started_at = now_mono

        def _runner(my_started_at: float):
            global _inline_sns_consumer_running, _inline_sns_consumer_started_at
            try:
                while True:
                    for _ in range(32):
                        with _inline_sns_consumer_lock:
                            if _inline_sns_consumer_thread is threading.current_thread():
                                _inline_sns_consumer_started_at = time.monotonic()
                        done = core.drain_sns_job_queue_once(timeout_sec=0.05)
                        if done is None:
                            break
                    with _inline_sns_consumer_lock:
                        if _inline_sns_consumer_thread is not threading.current_thread():
                            return
                        if _has_pending_sns_jobs():
                            _inline_sns_consumer_started_at = time.monotonic()
                            continue
                        _inline_sns_consumer_running = False
                        return
            except Exception as err:
                logging.error(f"[sns_jobs_bp] Inline SNS consumer exited on error: {err}")
                with _inline_sns_consumer_lock:
                    if _inline_sns_consumer_thread is threading.current_thread():
                        _inline_sns_consumer_running = False

        t = threading.Thread(target=_runner, args=(now_mono,), daemon=True)
        _inline_sns_consumer_thread = t
        t.start()


def _enqueue_sns_job_and_maybe_dispatch(job_type: str, params: dict = None, worker_only: bool = False):
    job = core.turbo_store.enqueue_sns_job(job_type, params=params or {}, requested_by='master')
    if not job:
        return None
    dedicated_redis_worker = core.is_web_only_role() and (core.turbo_store.get_redis_client() is not None)
    if not worker_only and not dedicated_redis_worker:
        core._ensure_inline_sns_consumer_started()
    return job


_ALLOWED_MOSHIMO_ACTIONS = frozenset({
    'publish', 'publish_instagram', 'toggle', 'backfill_youtube_comments', 'publish_youtube',
})


def _require_master_post_csrf():
    """Enforce Master auth + POST method + Strict Same-Origin CSRF guard on all side-effecting SNS trigger routes."""
    if not core.is_master_authorized():
        return jsonify({'error': 'Unauthorized'}), 401
    if request.method != 'POST':
        resp = jsonify({'error': 'Method Not Allowed: use POST to trigger SNS actions'}), 405
        return resp
    # Machine-to-machine requests with verified X-Admin-Secret header are inherently CSRF-immune
    if core._secret_header_ok():
        return None
    sec_fetch = (request.headers.get('Sec-Fetch-Site') or '').strip().lower()
    if sec_fetch and sec_fetch not in ('same-origin', 'none'):
        return jsonify({'error': 'Cross-site request blocked'}), 403
    import contact_form
    if not contact_form.is_same_origin(
        request.headers.get('Origin'),
        request.headers.get('Referer'),
        request.host,
        strict=True,
    ):
        return jsonify({'error': 'Origin mismatch'}), 403
    return None


def _maybe_enqueue_async_sns_trigger(job_type: str, params: dict = None):
    # Default to async background queue on production `APP_ROLE=web` (with Redis) unless `?sync=1` is requested,
    # preventing 60s Gunicorn timeouts from causing partial/duplicate SNS posts.
    dedicated_redis_web = core.is_web_only_role() and (core.turbo_store.get_redis_client() is not None)
    wants_async = (request.args.get('async') == '1') or (dedicated_redis_web and request.args.get('sync') != '1')
    if not wants_async:
        return None
    worker_only = request.args.get('worker_only') == '1'
    job = core._enqueue_sns_job_and_maybe_dispatch(job_type, params=params, worker_only=worker_only)
    if not job:
        return jsonify({'ok': False, 'error': 'Async job queue unavailable (Redis required)'}), 503
    return jsonify({
        'ok': True,
        'queued': True,
        'job_id': job['job_id'],
        'job_type': job['job_type'],
        'status': job['status'],
        'poll_url': f"/api/sns-jobs/{job['job_id']}",
    }), 202


@sns_jobs_bp.route('/api/sns-jobs/enqueue', methods=['POST'])
def api_sns_jobs_enqueue():
    """Master-only endpoint to enqueue an SNS posting task or prewarm bundle onto the background worker in <1ms."""
    guard_err = _require_master_post_csrf()
    if guard_err is not None:
        return guard_err
    payload, json_err = request_guards.parse_strict_json_dict()
    if json_err is not None:
        return json_err
    job_type = str(payload.get('job_type') or '').strip().lower()
    if job_type not in core.SUPPORTED_SNS_JOB_TYPES:
        return jsonify({'ok': False, 'error': f'Unsupported job_type: {job_type}'}), 400
    params = payload.get('params') if isinstance(payload.get('params'), dict) else {}
    worker_only = bool(payload.get('worker_only')) or (request.args.get('worker_only') == '1')
    job = core._enqueue_sns_job_and_maybe_dispatch(job_type, params=params, worker_only=worker_only)
    if not job:
        return jsonify({'ok': False, 'error': 'Async job queue unavailable (Redis required)'}), 503
    return jsonify({
        'ok': True,
        'queued': True,
        'job': job,
        'job_id': job['job_id'],
        'poll_url': f"/api/sns-jobs/{job['job_id']}",
    }), 202


@sns_jobs_bp.route('/api/sns-jobs/<job_id>')
def api_sns_job_detail(job_id):
    """Master-only status polling endpoint for async SNS jobs."""
    if not core.is_master_authorized():
        return jsonify({'error': 'Unauthorized'}), 401
    job = core.turbo_store.get_sns_job(str(job_id or '').strip()[:64])
    if not job:
        return jsonify({'ok': False, 'error': 'Job not found'}), 404
    return jsonify({'ok': True, 'job': job})


@sns_jobs_bp.route('/api/sns-jobs')
def api_sns_jobs_list():
    """Master-only list of recent async SNS jobs."""
    if not core.is_master_authorized():
        return jsonify({'error': 'Unauthorized'}), 401
    limit = request.args.get('limit', 12, type=int)
    jobs = core.turbo_store.list_recent_sns_jobs(limit=limit)
    return jsonify({'ok': True, 'jobs': jobs, 'turbo': core.turbo_store.get_backend_status()})


@sns_jobs_bp.route('/api/trigger-prewarm', methods=['GET', 'POST'])
def trigger_prewarm_endpoint():
    """Master-only endpoint to precompute AI editorial drafts on demand (POST required)."""
    guard_err = _require_master_post_csrf()
    if guard_err is not None:
        return guard_err
    include_col = request.args.get('column', '0') == '1'
    include_pdca = request.args.get('pdca', '0') == '1'
    include_ig = request.args.get('ig_slides', '0') == '1'
    queued_resp = _maybe_enqueue_async_sns_trigger(
        'prewarm_bundle',
        {'include_column': include_col, 'include_pdca': include_pdca, 'include_ig_slides': include_ig},
    )
    if queued_resp is not None:
        return queued_resp
    res = core.precompute_editorial_and_media_bundle(include_column=include_col, include_pdca=include_pdca, include_ig_slides=include_ig)
    return jsonify(res)


@sns_jobs_bp.route('/api/trigger-x-post', methods=['GET', 'POST'])
def trigger_x_post_endpoint():
    """Endpoint to test or externally trigger X auto-posting (master POST only)."""
    guard_err = _require_master_post_csrf()
    if guard_err is not None:
        return guard_err
    mode = (request.args.get('mode') or '').strip().lower()
    force = request.args.get('force', '0') == '1'
    if mode == 'data_law':
        slot = request.args.get('slot', '19:15')
        queued_resp = _maybe_enqueue_async_sns_trigger('x_data_law', {'slot': slot, 'force': force})
        if queued_resp is not None:
            return queued_resp
        return jsonify(core.run_scheduled_x_data_law_post(slot_label=slot, force=force))
    if mode == 'search_catcher':
        slot = request.args.get('slot', '22:00')
        queued_resp = _maybe_enqueue_async_sns_trigger('x_search', {'slot': slot, 'force': force})
        if queued_resp is not None:
            return queued_resp
        return jsonify(core.run_scheduled_x_search_catcher_post(slot_label=slot, force=force))
    slot = request.args.get('slot', '20:00')
    queued_resp = _maybe_enqueue_async_sns_trigger('x_post', {'slot': slot, 'force': force})
    if queued_resp is not None:
        return queued_resp
    res = core.run_scheduled_x_post(slot_label=slot, force=force)
    return jsonify(res)


@sns_jobs_bp.route('/api/trigger-x-tip', methods=['GET', 'POST'])
def trigger_x_tip_endpoint():
    """Endpoint to test or externally trigger X human-like tips posting (master POST only)."""
    guard_err = _require_master_post_csrf()
    if guard_err is not None:
        return guard_err
    slot = request.args.get('slot', '12:00')
    force = request.args.get('force', '0') == '1'
    idx = request.args.get('idx', type=int)
    queued_resp = _maybe_enqueue_async_sns_trigger('x_tip', {'slot': slot, 'force': force, 'idx': idx})
    if queued_resp is not None:
        return queued_resp
    import tips_poster
    res = tips_poster.run_scheduled_tip_post(slot_label=slot, force=force, tip_index=idx)
    return jsonify(res)


@sns_jobs_bp.route('/api/trigger-note-share', methods=['GET', 'POST'])
def trigger_note_share_endpoint():
    """Endpoint to test or externally trigger note promotion posting (master POST only)."""
    guard_err = _require_master_post_csrf()
    if guard_err is not None:
        return guard_err
    force = request.args.get('force', '0') == '1'
    idx = request.args.get('idx', 0, type=int)
    queued_resp = _maybe_enqueue_async_sns_trigger('note_share', {'force': force, 'idx': idx})
    if queued_resp is not None:
        return queued_resp
    import note_poster
    res = note_poster.check_and_post_new_note(force=force, article_index=idx)
    return jsonify(res)


@sns_jobs_bp.route('/api/trigger-x-pinned', methods=['GET', 'POST'])
def trigger_x_pinned_endpoint():
    """Endpoint to post the 2-post Pinned Tweet thread (master POST only)."""
    guard_err = _require_master_post_csrf()
    if guard_err is not None:
        return guard_err
    queued_resp = _maybe_enqueue_async_sns_trigger('x_pinned', {})
    if queued_resp is not None:
        return queued_resp
    import x_poster
    main_text, reply_text = x_poster.build_pinned_tweet_thread()
    res = x_poster.post_to_x(main_text, reply_text=reply_text)
    res["tweet_text"] = main_text
    res["reply_text"] = reply_text
    return jsonify(res)


@sns_jobs_bp.route('/api/trigger-x-column', methods=['GET', 'POST'])
def trigger_x_column_endpoint():
    """Endpoint to post a 2-post Column Promotion thread (master POST only)."""
    guard_err = _require_master_post_csrf()
    if guard_err is not None:
        return guard_err
    idx = request.args.get('idx', 0, type=int)
    queued_resp = _maybe_enqueue_async_sns_trigger('x_column', {'idx': idx})
    if queued_resp is not None:
        return queued_resp
    import x_poster
    main_text, reply_text, item = x_poster.build_column_tweet_thread(col_index=idx)
    media_bytes, media_mime = x_poster.load_column_eyecatch_bytes(item)
    res = x_poster.post_to_x(
        main_text,
        reply_text=reply_text,
        media_bytes=media_bytes,
        media_mime_type=media_mime,
    )
    res["column"] = item
    res["tweet_text"] = main_text
    res["reply_text"] = reply_text
    return jsonify(res)


@sns_jobs_bp.route('/api/trigger-x-weekly', methods=['GET', 'POST'])
def trigger_x_weekly_endpoint():
    """Endpoint to test or externally trigger the Weekly Summary X post (master POST only)."""
    guard_err = _require_master_post_csrf()
    if guard_err is not None:
        return guard_err
    force = request.args.get('force', '0') == '1'
    queued_resp = _maybe_enqueue_async_sns_trigger('x_weekly', {'force': force})
    if queued_resp is not None:
        return queued_resp
    res = core.run_scheduled_weekly_x_post(force=force)
    return jsonify(res)


@sns_jobs_bp.route('/api/trigger-x-bonus', methods=['GET', 'POST'])
def trigger_x_bonus_endpoint():
    """Endpoint to test or externally trigger the Bonus-Time Guerrilla Alert X post (master POST only)."""
    guard_err = _require_master_post_csrf()
    if guard_err is not None:
        return guard_err
    force = request.args.get('force', '0') == '1'
    queued_resp = _maybe_enqueue_async_sns_trigger('x_bonus', {'force': force})
    if queued_resp is not None:
        return queued_resp
    import bonus_alert
    stores = _get_visible_live_stores()
    res = bonus_alert.check_and_post_bonus_alert(stores, force=force)
    return jsonify(res)


@sns_jobs_bp.route('/api/trigger-threads-post', methods=['GET', 'POST'])
def trigger_threads_post_endpoint():
    """Endpoint to test or externally trigger Meta Threads auto-post (master POST only)."""
    guard_err = _require_master_post_csrf()
    if guard_err is not None:
        return guard_err
    mode = (request.args.get('mode') or '').strip().lower()
    force = request.args.get('force', '0') == '1'
    if mode in ('conversational', 'conv'):
        slot = request.args.get('slot', '21:15')
        queued_resp = _maybe_enqueue_async_sns_trigger('threads_conv', {'slot': slot, 'force': force})
        if queued_resp is not None:
            return queued_resp
        import threads_poster
        stores = _get_visible_live_stores()
        return jsonify(threads_poster.execute_scheduled_conversational_threads_post(stores, slot_label=slot, force=force))
    slot = request.args.get('slot', '20:00')
    queued_resp = _maybe_enqueue_async_sns_trigger('threads_post', {'slot': slot, 'force': force})
    if queued_resp is not None:
        return queued_resp
    import threads_poster
    stores = _get_visible_live_stores()
    res = threads_poster.execute_scheduled_threads_post(stores, slot_label=slot, force=force)
    return jsonify(res)


@sns_jobs_bp.route('/api/trigger-ig-post', methods=['GET', 'POST'])
def trigger_ig_post_endpoint():
    """Endpoint to test or externally trigger Meta Instagram Graph API auto-post (master POST only)."""
    guard_err = _require_master_post_csrf()
    if guard_err is not None:
        return guard_err
    mode = request.args.get('mode', 'carousel')
    slot = request.args.get('slot', '22:00')
    force = request.args.get('force', '0') == '1'
    queued_resp = _maybe_enqueue_async_sns_trigger('ig_post', {'mode': mode, 'slot': slot, 'force': force})
    if queued_resp is not None:
        return queued_resp
    import instagram_poster
    stores = _get_visible_live_stores()
    res = instagram_poster.execute_scheduled_instagram_post(stores, mode=mode, slot_label=slot, force=force)
    return jsonify(res)


@sns_jobs_bp.route('/api/trigger-ladies-sns', methods=['GET', 'POST'])
def trigger_ladies_sns_endpoint():
    """Endpoint to test or externally trigger Plan E Women-Perspective Zero-Wait & Perks SNS alerts (master POST only)."""
    guard_err = _require_master_post_csrf()
    if guard_err is not None:
        return guard_err
    channel = (request.args.get('channel') or 'threads').strip().lower()
    force = request.args.get('force', '0') == '1'
    slot_arg = request.args.get('slot') or ('19:45' if channel in ('ig', 'instagram') else '19:30')
    queued_resp = _maybe_enqueue_async_sns_trigger('ladies_sns', {'channel': channel, 'slot': slot_arg, 'force': force})
    if queued_resp is not None:
        return queued_resp
    stores = _get_visible_live_stores()
    if channel in ('ig', 'instagram'):
        import instagram_poster
        res = instagram_poster.execute_scheduled_ladies_instagram_post(stores, slot_label=slot_arg, force=force)
    else:
        import threads_poster
        res = threads_poster.execute_scheduled_ladies_threads_post(stores, slot_label=slot_arg, force=force)
    return jsonify(res)


@sns_jobs_bp.route('/api/moshimo-reel-queue', methods=['GET', 'POST'])
def api_moshimo_reel_queue():
    """Master-only endpoint to inspect or control the 3D Voxel Moshimo Instagram Reel auto-post queue."""
    if request.method == 'GET':
        if not core.is_master_authorized():
            return jsonify({'error': 'Unauthorized'}), 401
        import moshimo_reel_queue
        return jsonify({'ok': True, **moshimo_reel_queue.get_moshimo_queue_status()})

    guard_err = _require_master_post_csrf()
    if guard_err is not None:
        return guard_err

    import moshimo_reel_queue
    payload, json_err = request_guards.parse_strict_json_dict()
    if json_err is not None:
        return json_err
    action = str(payload.get('action') or request.args.get('action') or '').strip().lower()
    if action not in _ALLOWED_MOSHIMO_ACTIONS:
        return jsonify({'ok': False, 'error': f'Unsupported action: {action}'}), 400
    if action == 'toggle':
        if 'enabled' in payload or 'enabled' in request.args:
            raw_en = payload.get('enabled', request.args.get('enabled', '1'))
            enabled = bool(raw_en) if isinstance(raw_en, bool) else (str(raw_en).strip().lower() in ('1', 'true', 'on', 'yes'))
            moshimo_reel_queue.set_moshimo_queue_enabled(enabled)
        if 'evergreen_recycle' in payload or 'evergreen_recycle' in request.args:
            raw_ev = payload.get('evergreen_recycle', request.args.get('evergreen_recycle', '0'))
            ev_on = bool(raw_ev) if isinstance(raw_ev, bool) else (str(raw_ev).strip().lower() in ('1', 'true', 'on', 'yes'))
            moshimo_reel_queue.set_evergreen_recycle_enabled(ev_on)
        if 'live_reel_fallback' in payload or 'live_reel_fallback' in request.args:
            raw_lf = payload.get('live_reel_fallback', request.args.get('live_reel_fallback', '0'))
            lf_on = bool(raw_lf) if isinstance(raw_lf, bool) else (str(raw_lf).strip().lower() in ('1', 'true', 'on', 'yes'))
            moshimo_reel_queue.set_live_reel_fallback_enabled(lf_on)
        if 'youtube_enabled' in payload or 'youtube_privacy' in payload or 'youtube_live_reels' in payload:
            import youtube_poster
            if 'youtube_enabled' in payload:
                raw_yt = payload.get('youtube_enabled')
                yt_on = bool(raw_yt) if isinstance(raw_yt, bool) else (str(raw_yt).strip().lower() in ('1', 'true', 'on', 'yes'))
                youtube_poster.set_youtube_auto_post_enabled(yt_on)
            if 'youtube_privacy' in payload:
                youtube_poster.set_youtube_upload_privacy(str(payload.get('youtube_privacy') or 'public'))
            if 'youtube_live_reels' in payload:
                raw_lr = payload.get('youtube_live_reels')
                lr_on = bool(raw_lr) if isinstance(raw_lr, bool) else (str(raw_lr).strip().lower() in ('1', 'true', 'on', 'yes'))
                youtube_poster.set_youtube_live_reels_enabled(lr_on)
        st = moshimo_reel_queue.get_moshimo_queue_status(allow_blocking=True)
        st['youtube_enabled'] = bool((st.get('youtube_auto_post') or {}).get('enabled'))
        return jsonify({'ok': True, **st})

    if action == 'backfill_youtube_comments':
        import youtube_poster
        bf_res = youtube_poster.backfill_published_moshimo_comments()
        return jsonify(bf_res), (200 if bf_res.get('ok') else 400)

    if action == 'publish_youtube':
        import youtube_poster
        ep_id = str(payload.get('ep_id') or request.args.get('ep_id') or '').strip() or None
        slot = str(payload.get('slot') or request.args.get('slot') or '20:00').strip()
        title = str(payload.get('title') or '').strip()
        desc = str(payload.get('description') or '').strip()
        priv = str(payload.get('privacy_status') or '').strip() or None
        force = bool(payload.get('force')) if isinstance(payload.get('force'), bool) else (str(payload.get('force', request.args.get('force', '0'))) == '1')
        queued_resp = _maybe_enqueue_async_sns_trigger(
            'yt_moshimo_short',
            {'ep_id': ep_id, 'slot': slot, 'title': title, 'description': desc, 'privacy_status': priv, 'force': force},
        )
        if queued_resp is not None:
            return queued_resp
        res = youtube_poster.publish_moshimo_episode_to_youtube(
            ep_id=ep_id,
            slot_label=slot,
            custom_title=title,
            custom_description=desc,
            privacy_status=priv,
            force=force,
        )
        status_code = 200 if res.get('ok') else 400
        return jsonify(res), status_code

    ep_id = str(payload.get('ep_id') or request.args.get('ep_id') or '').strip() or None
    slot = str(payload.get('slot') or request.args.get('slot') or '20:00').strip()
    force = bool(payload.get('force')) if isinstance(payload.get('force'), bool) else (str(payload.get('force', request.args.get('force', '0'))) == '1')
    queued_resp = _maybe_enqueue_async_sns_trigger('ig_moshimo_reel', {'ep_id': ep_id, 'slot': slot, 'force': force})
    if queued_resp is not None:
        return queued_resp
    res = moshimo_reel_queue.publish_moshimo_episode_to_instagram(ep_id=ep_id, slot_label=slot, force=force)
    return jsonify(res)

