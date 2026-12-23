"""
threads_poster.py - Meta Threads automated posting & editorial copy generator for Aiseki Navi.

Features:
1. Build 400-500 char editorial-style Threads posts (East vs West live comparison + major city breakdown + actionable strategy).
2. Official Meta Threads Graph API integration (`POST /{user_id}/threads` -> `POST /{user_id}/threads_publish`).
3. Graceful skip when `THREADS_USER_ID` or `THREADS_ACCESS_TOKEN` is not configured, while keeping 1-tap copy generation always available on `/staff` and `/api/sns-post?type=threads`.
"""

import datetime
import logging
import os
import re
import sys
import threading
import time
from urllib.parse import urlparse, parse_qs

import requests

import job_state
import x_poster

THREADS_API_BASE = "https://graph.threads.net/v1.0"
DEFAULT_THREADS_USER_ID = "28848531981469633"  # @aiseki_navi1
SITE_URL = "https://aiseki-navi.com"
_cached_user_id = None
_threads_post_lock = threading.Lock()


def _warm_threads_image_inprocess(image_url: str, stores: list = None) -> None:
    """
    Pre-warm dynamic OGP/slide images in-process without making a loopback HTTP `requests.get`
    to our own single-worker server (preventing thread-pool self-deadlock).
    """
    if not image_url:
        return
    try:
        app_mod = sys.modules.get("app")
        if "/ogp/ig-slide/" in image_url:
            import ig_carousel_generator
            m = re.search(r"/ogp/ig-slide/(\d+)\.(jpg|jpeg|png)", image_url, re.IGNORECASE)
            if m:
                slide_num = max(1, min(5, int(m.group(1))))
                is_jpg = m.group(2).lower() in ("jpg", "jpeg")
                render_cached_fn = getattr(app_mod, "_render_cached_ig_slide_bytes", None) if app_mod else None
                warm_fn = getattr(app_mod, "warm_ig_slide_cache", None) if app_mod else None
                ctx = None
                if app_mod and hasattr(app_mod, "_get_sns_kit_context"):
                    try:
                        ctx = app_mod._get_sns_kit_context(fast=False)
                    except Exception:
                        ctx = None
                if ctx is None:
                    ctx = ig_carousel_generator.build_forecast_context(live_stores=stores)
                if callable(warm_fn):
                    warm_fn(slide_num, is_jpg=is_jpg, ctx=ctx)
                elif callable(render_cached_fn):
                    render_cached_fn(slide_num, is_jpg, ctx)
                elif is_jpg:
                    ig_carousel_generator.render_slide_jpeg(slide_num, ctx=ctx, quality=90)
                else:
                    ig_carousel_generator.render_slide_png(slide_num, ctx=ctx)
        elif "/ogp/live.png" in image_url:
            import ogp_generator
            parsed = urlparse(image_url)
            s_param = ((parse_qs(parsed.query).get("s") or [""])[0] or "").strip()[:40]
            live_stores = stores
            if live_stores is None and app_mod and hasattr(app_mod, "latest_data"):
                live_stores = list((app_mod.latest_data or {}).get("full_data") or [])
            ogp_generator.generate_live_ogp_png(live_stores or [], s_param=s_param)
    except Exception as e:
        logging.debug(f"In-process Threads image warm skipped: {e}")


def _filter_domestic_stores(stores: list) -> list:
    korea_keywords = ("カンナム", "ホンデ", "ソウル", "GANGNAM", "HONGDAE", "SEOUL")
    return [
        s for s in (stores or [])
        if s.get("region") != "Korea"
        and not any(k in (s.get("name") or "").upper() for k in korea_keywords)
    ]


def _pick_city_top(stores: list, keywords: tuple):
    matched = [
        s for s in stores
        if any(k in (s.get("name") or "").upper() or k in x_poster.format_ja_store_name(s.get("name", "")) for k in keywords)
    ]
    if not matched:
        return None
    matched.sort(key=lambda s: (int(s.get("women") or 0), int(s.get("men") or 0)), reverse=True)
    return matched[0] if int(matched[0].get("women") or 0) > 0 else None


def build_threads_live_post(stores: list, slot_label: str = "20:00", now_jst: datetime.datetime = None) -> str:
    """
    Build a 350-480 character conversational/editorial Threads post comparing
    Nationwide TOP 3 + Major City leaders (Shinjuku, Shibuya, Umeda, Namba, Nagoya, Fukuoka).
    Meta Threads limit is 500 characters per post.
    """
    now_jst = now_jst or datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    weekdays_ja = ["月", "火", "水", "木", "金", "土", "日"]
    wd = weekdays_ja[now_jst.weekday()]
    dom = _filter_domestic_stores(stores)

    if not dom:
        return (
            f"【{now_jst.month}/{now_jst.day}({wd}) {slot_label}】相席ラウンジ リアルタイム速報🥂\n\n"
            "現在、全国60店舗超（オリエンタルラウンジ・ag・JIS等）の男女人数と時間帯別料金を比較できます。\n\n"
            f"▼ 全店舗の現在人数＆料金比較はこちら\n{SITE_URL}/price-comparison\n"
            "#相席ナビ #相席ラウンジ"
        )

    total_w = sum(int(s.get("women") or 0) for s in dom)
    total_m = sum(int(s.get("men") or 0) for s in dom)
    ranked = sorted(dom, key=lambda s: (int(s.get("women") or 0), int(s.get("men") or 0)), reverse=True)
    top3 = ranked[:3]

    slot_intros = {
        "20:00": [
            f"【{now_jst.month}/{now_jst.day}({wd}) 20時すぎ】1軒目ピーク前の立ち上がりチェック🥂",
            f"{now_jst.month}/{now_jst.day}({wd}) 20時台、早めの時間から人が集まってる店舗メモ📝",
        ],
        "22:00": [
            f"【{now_jst.month}/{now_jst.day}({wd}) 22時台】ゴールデンタイムの全国＆主要エリア状況🔥",
            f"{now_jst.month}/{now_jst.day}({wd}) 22時すぎ、いま盛り上がってるラウンジまとめ🥂",
            f"今夜（{now_jst.month}/{now_jst.day} {wd}曜）22時台の相席ラウンジ稼働トップ速報📊",
        ],
        "00:00": [
            f"【{now_jst.month}/{now_jst.day}({wd}) 24時すぎ】終電後の第2波・深夜穴場チェック🌙",
        ],
        "02:00": [
            f"【{now_jst.month}/{now_jst.day}({wd}) 深夜2時台】コアタイム稼働トップ速報🍸",
        ],
    }
    intro_candidates = slot_intros.get(slot_label) or [f"【{now_jst.month}/{now_jst.day}({wd}) {slot_label}】全国ラウンジ現在人数メモ🥂"]
    slot_intro = intro_candidates[now_jst.day % len(intro_candidates)]

    lines = [
        slot_intro,
        f"現在 全国{len(dom)}店舗合計：女性{total_w:,}名 ／ 男性{total_m:,}名",
        "",
        "🏆 全国リアルタイムTOP3",
    ]
    medals = ["🥇", "🥈", "🥉"]
    for i, s in enumerate(top3):
        w = int(s.get("women") or 0)
        m = int(s.get("men") or 0)
        tot = w + m
        pct = round((w / tot) * 100) if tot > 0 else 0
        ja = x_poster.format_ja_store_name(s.get("name", ""))
        lines.append(f"{medals[i]} {ja}（女性{w}名 / 男性{m}名・女性比{pct}%）")

    # Major city snapshot (East / West / Regional)
    city_defs = [
        ("新宿", ("新宿", "西新宿", "SHINJUKU")),
        ("渋谷・恵比寿", ("渋谷", "恵比寿", "SHIBUYA", "EBISU")),
        ("梅田・茶屋町", ("梅田", "茶屋町", "天満", "UMEDA", "CHAYAMACHI")),
        ("難波・心斎橋", ("難波", "なんば", "心斎橋", "NAMBA", "SHINSAIBASHI")),
        ("名古屋・福岡", ("名古屋", "栄", "名古屋 錦", "名古屋錦", "福岡", "天神", "NAGOYA", "FUKUOKA")),
    ]
    city_lines = []
    for label, keys in city_defs:
        leader = _pick_city_top(dom, keys)
        if leader:
            ja = x_poster.format_ja_store_name(leader.get("name", ""))
            w = int(leader.get("women") or 0)
            m = int(leader.get("men") or 0)
            city_lines.append(f"・{label}：{ja}（女性{w}・男性{m}）")

    if city_lines:
        lines.append("")
        lines.append("📍 主要街の現在トップ")
        lines.extend(city_lines[:4])

    tips_rot = [
        "💡 席替えが回る「女性10名以上（約5組）」かつ女性比率55%以上の店舗を狙うのが鉄則です。",
        "💡 1店舗目で男性待ちが出ていたら、徒歩3〜4分の別ブランドへ回るとスムーズに座れます。",
        "💡 女性グループは逆に「男性が先行して盛り上がっている大型店」を選ぶと待ち0分で即乾杯しやすいです🥂",
    ]
    chosen_tip = tips_rot[now_jst.day % len(tips_rot)]

    # Rotate direct URL (1-in-3 nights) vs Bio-link guidance so Meta's algorithm never flags external link spam
    slot_hh = (slot_label or "22:00")[:2]
    biz_dt = now_jst - datetime.timedelta(hours=7)
    if biz_dt.day % 3 == 1:
        cta_line = f"▼ 全国60店舗超の現在人数＆料金・イベント比較\n{SITE_URL}/price-comparison?s=th{slot_hh}_live"
        tag_line = "#相席ナビ"
    else:
        cta_line = "🔍 全国60店舗超の現在人数＆料金・イベント比較はプロフィールのリンク（相席ナビ）から見られます"
        tag_line = "#相席ナビ #相席ラウンジ"

    lines.extend([
        "",
        chosen_tip,
        cta_line,
        tag_line,
    ])

    text = "\n".join(lines)
    if len(text) > 495:
        text = text[:492] + "..."
    return text


def _get_active_threads_token() -> str:
    """Return the latest refreshed Threads token from job_state, falling back to THREADS_ACCESS_TOKEN env var."""
    stored = (job_state.get_value("token:threads") or "").strip()
    if stored:
        return stored
    return (os.environ.get("THREADS_ACCESS_TOKEN") or "").strip()


def _format_threads_api_error(prefix: str, status_code: int, body_text: str) -> str:
    """Build a clear, actionable Japanese error message when a short-lived or expired Threads token fails."""
    snippet = (body_text or "").strip()
    low = snippet.lower()
    is_token_expired = (
        status_code == 401
        or '"code":190' in low
        or '"code": 190' in low
        or "session has expired" in low
        or "error validating access token" in low
        or "invalid oauth access token" in low
        or "access token has expired" in low
    )
    if is_token_expired:
        has_saved = bool((job_state.get_value("token:threads", allow_blocking=False) or "").strip())
        src_label = "保存済みThreadsトークン" if has_saved else "環境変数 THREADS_ACCESS_TOKEN の短期トークン"
        head = f"{prefix} HTTP {status_code}" if prefix else f"HTTP {status_code}"
        return (
            f"{head}: {src_label}が失効しています。"
            "管理画面 `/staff/sns-editorial` で長期トークン（または短期トークン＋App Secret）を貼り付けて保存すれば再デプロイ不要で即復旧できます。"
            f" ({snippet[:85]})"
        )
    head = f"{prefix} HTTP {status_code}" if prefix else f"HTTP {status_code}"
    return f"{head}: {snippet[:200]}"


def verify_threads_token(access_token: str = None) -> dict:
    """Verify a Threads access token via `GET /v1.0/me` without creating any post."""
    tok = (access_token if access_token is not None else _get_active_threads_token()).strip()
    if not tok:
        return {
            "ok": False,
            "status": "unconfigured",
            "error": "THREADS_ACCESS_TOKEN が未設定です（管理画面 /staff/sns-editorial から再デプロイ不要で登録できます）",
        }
    try:
        r = requests.get(
            f"{THREADS_API_BASE}/me",
            params={"fields": "id,username", "access_token": tok},
            timeout=12,
        )
        if r.status_code == 200:
            data = r.json() or {}
            uid = str(data.get("id") or "").strip()
            uname = str(data.get("username") or "").strip()
            if uid:
                global _cached_user_id
                _cached_user_id = uid
            return {"ok": True, "status": "active", "id": uid, "username": uname}
        detail = _format_threads_api_error("", r.status_code, r.text)
        return {"ok": False, "status": "error", "error": detail}
    except Exception as e:
        return {"ok": False, "status": "error", "error": str(e)}


def save_and_prepare_threads_token(raw_token: str, app_secret: str = "") -> dict:
    """
    Validate, optionally exchange short-lived -> 60-day long-lived token (when `app_secret` or `THREADS_APP_SECRET` is provided),
    and persist the Threads token in obfuscated `job_state` ('token:threads') with zero Render redeploy needed.
    """
    global _cached_user_id
    cleaned = (raw_token or "").strip()
    if not cleaned:
        job_state.set_value("token:threads", "")
        _cached_user_id = None
        return {"ok": True, "cleared": True, "message": "管理画面のThreadsトークンを削除しました。"}

    eff_secret = (app_secret or os.environ.get("THREADS_APP_SECRET") or "").strip()
    best_token = cleaned
    exchanged = False
    expires_in = None

    # 1. If Threads App Secret is provided, attempt short-lived -> 60-day long-lived exchange first
    if eff_secret:
        try:
            rx = requests.get(
                "https://graph.threads.net/access_token",
                params={
                    "grant_type": "th_exchange_token",
                    "client_secret": eff_secret,
                    "access_token": best_token,
                },
                timeout=15,
            )
            if rx.status_code == 200:
                xdata = rx.json() or {}
                cand_tok = (xdata.get("access_token") or "").strip()
                if cand_tok:
                    best_token = cand_tok
                    exchanged = True
                    expires_in = xdata.get("expires_in")
        except Exception as e:
            logging.warning(f"Threads short->long token exchange skipped: {e}")

    # 2. If not just exchanged, try refreshing an existing >=24h long-lived token
    if not exchanged:
        try:
            rr = requests.get(
                "https://graph.threads.net/refresh_access_token",
                params={"grant_type": "th_refresh_token", "access_token": best_token},
                timeout=15,
            )
            if rr.status_code == 200:
                rdata = rr.json() or {}
                cand_tok = (rdata.get("access_token") or "").strip()
                if cand_tok:
                    best_token = cand_tok
                    exchanged = True
                    expires_in = rdata.get("expires_in")
        except Exception:
            pass

    # 3. Verify live connectivity via GET /me before saving
    ver = verify_threads_token(best_token)
    if not ver.get("ok"):
        return {
            "ok": False,
            "error": f"トークンの疎通確認に失敗しました（期限切れ・権限不足の可能性があります）：{ver.get('error')}",
        }

    job_state.set_value("token:threads", best_token)
    os.environ["THREADS_ACCESS_TOKEN"] = best_token
    if exchanged:
        now_jst = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
        iso_year, iso_week, _ = now_jst.isocalendar()
        job_state.mark_done(f"token_refresh:threads:{iso_year}-W{iso_week:02d}")
    try:
        import sns_editorial
        sns_editorial.record_sns_delivery_status("threads", "token_refreshed", detail="verified")
    except Exception:
        pass

    uname = ver.get("username") or ver.get("id") or "Threads"
    suffix = "（60日長期トークンへ変換・更新済）" if exchanged else "（疎通確認OK ※短期トークンの場合はApp Secretも入力すると60日化できます）"
    return {
        "ok": True,
        "username": uname,
        "id": ver.get("id"),
        "exchanged_long_lived": exchanged,
        "expires_in": expires_in,
        "message": f"@{uname} のThreadsトークンを暗号化保存しました！{suffix}",
    }


def refresh_threads_token_if_needed(force: bool = False) -> dict:
    """
    Meta Threads long-lived tokens expire after 60 days.
    Automatically refresh once per ISO week via:
      GET https://graph.threads.net/refresh_access_token?grant_type=th_refresh_token&access_token=<current_token>
    and persist the renewed token in job_state ('token:threads') so manual env var updates are never needed.
    """
    token = _get_active_threads_token()
    if not token:
        return {"status": "skipped", "reason": "No THREADS_ACCESS_TOKEN to refresh"}

    now_jst = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    iso_year, iso_week, _ = now_jst.isocalendar()
    week_key = f"token_refresh:threads:{iso_year}-W{iso_week:02d}"
    if not force and job_state.is_done(week_key):
        return {"status": "skipped", "reason": f"Already refreshed in {iso_year}-W{iso_week:02d}"}

    try:
        r = requests.get(
            "https://graph.threads.net/refresh_access_token",
            params={
                "grant_type": "th_refresh_token",
                "access_token": token,
            },
            timeout=15,
        )
        if r.status_code == 200:
            data = r.json() or {}
            new_tok = (data.get("access_token") or "").strip()
            if new_tok:
                job_state.set_value("token:threads", new_tok)
                job_state.mark_done(week_key)
                os.environ["THREADS_ACCESS_TOKEN"] = new_tok
                logging.info("Successfully refreshed Threads long-lived access token.")
                try:
                    import sns_editorial
                    sns_editorial.record_sns_delivery_status("threads", "token_refreshed", now_jst=now_jst)
                except Exception:
                    pass
                return {"status": "refreshed", "expires_in": data.get("expires_in")}
        err_detail = _format_threads_api_error("Refresh", r.status_code, r.text)
        # Note: Long-lived tokens <24h old cannot be refreshed yet; only mark token_error if /me also fails
        ver = verify_threads_token(token)
        if not ver.get("ok"):
            try:
                import sns_editorial
                sns_editorial.record_sns_delivery_status("threads", "token_error", detail=ver.get("error") or err_detail, now_jst=now_jst)
            except Exception:
                pass
        return {"status": "error", "detail": err_detail}
    except Exception as e:
        logging.warning(f"Threads token refresh exception: {e}")
        return {"status": "error", "detail": str(e)}


def maybe_refresh_threads_token(force: bool = False) -> dict:
    """Alias kept for worker/scheduler daily maintenance callers."""
    return refresh_threads_token_if_needed(force=force)


def _resolve_threads_user_id(access_token: str) -> str:
    """Resolve Threads user_id from environment variable, cached lookup, or @aiseki_navi1 default."""
    global _cached_user_id
    env_uid = (os.environ.get("THREADS_USER_ID") or "").strip()
    if env_uid:
        return env_uid
    if _cached_user_id:
        return _cached_user_id
    try:
        resp = requests.get(
            f"{THREADS_API_BASE}/me",
            params={"fields": "id,username", "access_token": access_token},
            timeout=10,
        )
        if resp.status_code == 200:
            uid = str((resp.json() or {}).get("id") or "").strip()
            if uid:
                _cached_user_id = uid
                return uid
    except Exception:
        pass
    return DEFAULT_THREADS_USER_ID


def _is_threads_publish_not_ready(resp) -> bool:
    """Detect transient Threads container processing errors (e.g. HTTP 400 'not ready' / '4279009') on publish."""
    if getattr(resp, "status_code", None) != 400:
        return False
    body_low = (getattr(resp, "text", "") or "").lower()
    return (
        "not ready" in body_low
        or "4279009" in body_low
        or "media id is not available" in body_low
        or "not finished" in body_low
        or "in_progress" in body_low
        or "processing" in body_low
    )


def _wait_for_threads_container_ready(
    creation_id: str,
    access_token: str,
    max_checks: int = 10,
    interval_sec: float = 2.5,
) -> tuple:
    """
    Poll `GET /{creation_id}?fields=status,error_message` until `FINISHED` (especially needed for IMAGE containers).
    Exits immediately on mocks or 4xx responses without `status` field so unit tests never stall,
    while continuing across transient 5xx or network exceptions.
    """
    if not creation_id:
        return False, "Missing creation_id"
    wait_s = 0.05 if os.environ.get("DISABLE_SCHEDULER") == "1" else interval_sec

    for attempt in range(max_checks):
        try:
            r = requests.get(
                f"{THREADS_API_BASE}/{creation_id}",
                params={"fields": "status,error_message", "access_token": access_token},
                timeout=10,
            )
            sc = getattr(r, "status_code", None)
            if not isinstance(sc, int) or (400 <= sc < 500):
                return True, "status_check_unsupported"
            if sc >= 500:
                logging.warning(
                    f"Threads container status check HTTP {sc} for {creation_id} (attempt {attempt + 1}/{max_checks})"
                )
            else:
                data = r.json() if hasattr(r, "json") else {}
                if not isinstance(data, dict) or "status" not in data:
                    return True, "no_status_field"
                st = str(data.get("status") or "").upper()
                if st in ("FINISHED", "PUBLISHED"):
                    return True, st
                if st in ("ERROR", "EXPIRED"):
                    return False, f"Threads container status={st}: {data.get('error_message') or data}"
        except Exception as e:
            logging.warning(
                f"Threads container status check transient exception (attempt {attempt + 1}/{max_checks}): {e}"
            )

        if attempt < max_checks - 1:
            time.sleep(wait_s)

    return True, "timeout_proceed"


def post_to_threads(text: str, image_url: str = None, prewarmed: bool = False) -> dict:
    """
    Publish a text or image post to Meta Threads using the official 2-step Graph API:
      1. POST /{threads_user_id}/threads (media_type=TEXT or IMAGE, text=...)
      2. Poll container status when needed, then POST /{threads_user_id}/threads_publish (creation_id=...)
    `prewarmed=True` skips the in-process image warm when the caller already warmed `image_url`.
    """
    access_token = _get_active_threads_token()

    if not access_token:
        return {
            "status": "skipped",
            "reason": "THREADS_ACCESS_TOKEN not configured",
        }

    user_id = _resolve_threads_user_id(access_token)
    pub_retry_wait = 0.05 if os.environ.get("DISABLE_SCHEDULER") == "1" else 2.5

    try:
        if image_url and not prewarmed:
            _warm_threads_image_inprocess(image_url)

        create_url = f"{THREADS_API_BASE}/{user_id}/threads"
        create_data = {
            "media_type": "IMAGE" if image_url else "TEXT",
            "text": text[:500],
            "access_token": access_token,
        }
        if image_url:
            create_data["image_url"] = image_url

        r1 = requests.post(
            create_url,
            data=create_data,
            timeout=20,
        )
        if r1.status_code >= 400:
            logging.error(f"Threads container creation failed ({r1.status_code}): {r1.text}")
            return {"status": "error", "detail": _format_threads_api_error("Step1", r1.status_code, r1.text)}

        creation_id = (r1.json() or {}).get("id")
        if not creation_id:
            return {"status": "error", "detail": f"Missing creation_id in response: {r1.text[:200]}"}

        if image_url:
            ok_ready, ready_detail = _wait_for_threads_container_ready(creation_id, access_token)
            if not ok_ready:
                logging.error(f"Threads image container failed processing: {ready_detail}")
                return {"status": "error", "detail": ready_detail}
        else:
            _wait_for_threads_container_ready(creation_id, access_token, max_checks=3, interval_sec=1.0)

        publish_url = f"{THREADS_API_BASE}/{user_id}/threads_publish"
        r2 = None
        for pub_attempt in range(3):
            r2 = requests.post(
                publish_url,
                data={
                    "creation_id": creation_id,
                    "access_token": access_token,
                },
                timeout=20,
            )
            if r2.status_code < 400:
                break
            if pub_attempt < 2 and _is_threads_publish_not_ready(r2):
                logging.warning(
                    f"Threads publish not ready yet (attempt {pub_attempt + 1}/3); retrying in {pub_retry_wait}s: {r2.text[:160]}"
                )
                time.sleep(pub_retry_wait)
                continue
            break
        if r2.status_code >= 400:
            logging.error(f"Threads publish failed ({r2.status_code}): {r2.text}")
            return {"status": "error", "detail": _format_threads_api_error("Step2", r2.status_code, r2.text)}

        post_id = (r2.json() or {}).get("id")
        logging.info(f"Successfully published to Threads: id={post_id}")
        return {"status": "success", "id": post_id}
    except Exception as e:
        logging.error(f"Threads API exception: {e}")
        return {"status": "error", "detail": str(e)}


LAST_THREADS_AUTO_POST_KEY = "last_threads_auto_post_ts"
_JST_TH = datetime.timezone(datetime.timedelta(hours=9))


def _coerce_threads_jst_naive(dt: datetime.datetime = None) -> datetime.datetime:
    if dt is None:
        return datetime.datetime.now(_JST_TH).replace(tzinfo=None)
    if dt.tzinfo is not None:
        return dt.astimezone(_JST_TH).replace(tzinfo=None)
    return dt


def record_threads_auto_post_timestamp(now_jst: datetime.datetime = None):
    """Record timestamp of the latest automated Threads post to prevent back-to-back slot clustering."""
    try:
        ts_naive = _coerce_threads_jst_naive(now_jst)
        job_state.set_value(LAST_THREADS_AUTO_POST_KEY, ts_naive.strftime("%Y-%m-%d %H:%M:%S"))
    except Exception as e:
        logging.warning(f"Failed to record Threads auto-post timestamp: {e}")


def check_threads_auto_post_cooldown(min_interval_minutes: int = 90, now_jst: datetime.datetime = None) -> tuple:
    """Return `(in_cooldown: bool, reason: str)` if an automated Threads post fired within `min_interval_minutes`."""
    try:
        raw = (job_state.get_value(LAST_THREADS_AUTO_POST_KEY, allow_blocking=False) or "").strip()
        if not raw:
            return False, "ok"
        last_naive = datetime.datetime.strptime(raw, "%Y-%m-%d %H:%M:%S")
        cur_naive = _coerce_threads_jst_naive(now_jst)
        diff_min = (cur_naive - last_naive).total_seconds() / 60.0
        if 0 <= diff_min < float(min_interval_minutes):
            return True, f"Threads auto-post cooldown active ({int(diff_min)}m < {min_interval_minutes}m)"
    except Exception:
        pass
    return False, "ok"


def select_scheduled_threads_image_url(now_jst: datetime.datetime = None) -> str:
    """
    Attach a live visual OGP summary card on ~1-in-3 nights (`biz_dt.day % 3 == 2`, always a URL-free night)
    so Threads posts naturally mix text-only monologues with visual live snapshots.
    """
    now_jst = now_jst or datetime.datetime.now(_JST_TH)
    biz_dt = _coerce_threads_jst_naive(now_jst) - datetime.timedelta(hours=7)
    if biz_dt.day % 3 == 2:
        ts_code = _coerce_threads_jst_naive(now_jst).strftime("%Y%m%d_%H")
        return f"{SITE_URL}/ogp/live.png?s={ts_code}"
    return None


def execute_scheduled_threads_post(stores: list, slot_label: str = "20:00", force: bool = False, image_url: str = None) -> dict:
    """Execute scheduled Threads post with persistent job_state deduplication, 90m cooldown, headcount guard, and weekly token auto-refresh."""
    if not _threads_post_lock.acquire(blocking=False):
        return {"status": "skipped", "ok": False, "skipped": True, "reason": "already_running"}

    try:
        now_jst = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
        biz_date = (now_jst - datetime.timedelta(hours=7)).strftime("%Y-%m-%d")
        dedup_key = f"threads_post:{biz_date}_{slot_label}"

        if not force and job_state.is_done(dedup_key):
            return {"status": "skipped", "reason": "Already posted to Threads for this slot"}

        if not force:
            in_cd, cd_reason = check_threads_auto_post_cooldown(min_interval_minutes=90, now_jst=now_jst)
            if in_cd:
                return {"status": "skipped", "reason": cd_reason}

        dom = _filter_domestic_stores(stores)
        if not force:
            total_dom_women = sum(int(s.get("women") or 0) for s in dom)
            if total_dom_women < 15:
                logging.info(f"Skipping Threads auto-post ({slot_label}): insufficient live headcount (women={total_dom_women}).")
                return {"status": "skipped", "reason": "Insufficient live headcount"}

        refresh_threads_token_if_needed(force=False)
        editorial_winner = None
        ed_session_record = None
        try:
            import sns_editorial
            ed_res = sns_editorial.run_editorial_pipeline(
                stores,
                slot_label=slot_label,
                channel="threads",
                now_jst=now_jst,
                record_history=False,
                use_ai=True,
                force_ai_refresh=True,
            )
            editorial_winner = ed_res.get("winner")
            ed_session_record = ed_res.get("session_record")
        except Exception as e:
            logging.warning(f"Threads editorial pipeline fallback ({slot_label}): {e}")

        if editorial_winner and editorial_winner.get("main_text"):
            text = editorial_winner["main_text"]
        else:
            text = build_threads_live_post(stores, slot_label=slot_label, now_jst=now_jst)

        if image_url:
            _warm_threads_image_inprocess(image_url, stores=stores)
            res = post_to_threads(text, image_url=image_url, prewarmed=True)
        else:
            res = post_to_threads(text)
        try:
            import sns_editorial
            if res.get("status") == "success":
                sns_editorial.record_sns_delivery_status(
                    "threads",
                    "success",
                    slot_label=slot_label,
                    post_id=res.get("id") or "",
                    now_jst=now_jst,
                )
                try:
                    import sns_insights_loop
                    sns_insights_loop.register_published_post(
                        channel="threads",
                        post_id=str(res.get("id") or ""),
                        text=text,
                        style=(editorial_winner or {}).get("style") or "threads_live",
                        slot_label=slot_label,
                        now_jst=now_jst,
                    )
                except Exception:
                    pass
                if not force:
                    job_state.mark_done(dedup_key)
                    record_threads_auto_post_timestamp(now_jst)
                    if ed_session_record:
                        ed_session_record["post_id"] = str(res.get("id") or "")
                        sns_editorial.persist_editorial_session_record("threads", ed_session_record)
            else:
                sns_editorial.record_sns_delivery_status(
                    "threads",
                    res.get("status") or "error",
                    slot_label=slot_label,
                    detail=res.get("detail") or res.get("reason") or "",
                    now_jst=now_jst,
                )
        except Exception as e:
            logging.warning(f"Threads post state persistence warning: {e}")
            if res.get("status") == "success" and not force:
                job_state.mark_done(dedup_key)
                record_threads_auto_post_timestamp(now_jst)

        res["threads_text"] = text
        if editorial_winner:
            res["editorial_style"] = editorial_winner.get("style")
            res["editorial_score"] = editorial_winner.get("total_score")
        return res
    finally:
        _threads_post_lock.release()


def execute_scheduled_ladies_threads_post(
    stores: list,
    slot_label: str = "19:30",
    force: bool = False,
) -> dict:
    """
    Execute scheduled women-perspective Threads alert ('🎁 今夜の女子得＆待ちゼロ速報', Plan E).
    Guarded by persistent job_state deduplication, 90m cooldown, and domestic live male headcount (`men >= 12`).
    """
    if not _threads_post_lock.acquire(blocking=False):
        return {"status": "skipped", "ok": False, "skipped": True, "reason": "already_running"}

    try:
        import ladies_guide

        now_jst = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
        biz_date = (now_jst - datetime.timedelta(hours=7)).strftime("%Y-%m-%d")
        dedup_key = f"threads_ladies:{biz_date}_{slot_label}"

        if not force and job_state.is_done(dedup_key):
            return {"status": "skipped", "reason": "Already posted ladies alert to Threads for this slot"}

        if not force:
            in_cd, cd_reason = check_threads_auto_post_cooldown(min_interval_minutes=90, now_jst=now_jst)
            if in_cd:
                return {"status": "skipped", "reason": cd_reason}

        dom = _filter_domestic_stores(stores)
        total_dom_men = sum(int(s.get("men") or 0) for s in dom)
        if not force and total_dom_men < 12:
            logging.info(
                f"Skipping Threads ladies auto-post ({slot_label}): insufficient live male headcount (men={total_dom_men})."
            )
            return {"status": "skipped", "reason": "Insufficient live male headcount for ladies alert"}

        refresh_threads_token_if_needed(force=False)
        text = ladies_guide.build_threads_ladies_post(stores, slot_label=slot_label, now_jst=now_jst, use_ai=True)
        res = post_to_threads(text)
        try:
            import sns_editorial
            if res.get("status") == "success":
                sns_editorial.record_sns_delivery_status(
                    "threads",
                    "success",
                    slot_label=slot_label,
                    post_id=res.get("id") or "",
                    now_jst=now_jst,
                )
                try:
                    import sns_insights_loop
                    sns_insights_loop.register_published_post(
                        channel="threads",
                        post_id=str(res.get("id") or ""),
                        text=text,
                        style="threads_ladies_zero_wait",
                        slot_label=slot_label,
                        now_jst=now_jst,
                    )
                except Exception:
                    pass
                if not force:
                    sns_editorial.persist_editorial_session_record(
                        "threads",
                        {
                            "post_id": str(res.get("id") or ""),
                            "slot_label": slot_label,
                            "style": "threads_ladies_zero_wait",
                            "selected_text": text[:360],
                            "opener": (text.splitlines() or [""])[0][:80],
                            "timestamp": now_jst.strftime("%Y-%m-%d %H:%M:%S"),
                        },
                    )
            else:
                sns_editorial.record_sns_delivery_status(
                    "threads",
                    res.get("status") or "error",
                    slot_label=slot_label,
                    detail=res.get("detail") or res.get("reason") or "",
                    now_jst=now_jst,
                )
        except Exception:
            pass
        if res.get("status") == "success" and not force:
            job_state.mark_done(dedup_key)
            record_threads_auto_post_timestamp(now_jst)
        res["threads_text"] = text
        res["editorial_style"] = "threads_ladies_zero_wait"
        return res
    finally:
        _threads_post_lock.release()


# ==============================================================================
# Option-1 Pivot (2026-11): Conversational & Empathy-First Threads Engine
#   - Zero external URLs, zero promo lines ("プロフのリンク..."), zero hashtags
#   - Relatable 1st-meeting / 2nd-venue / male-vs-female psychology scenes
#   - Always ends with a low-social-cost open question ("？") anyone can reply to
# ==============================================================================

THREADS_CONV_RECENT_KEY = "threads_conv_recent_seeds"

THREADS_CONVERSATION_SEEDS = (
    {
        "key": "powder_room_15m",
        "text": (
            "初対面の飲み会で開始15分くらい経ったころ、女性2人が同時に「ちょっとお手洗い行ってくるね」って席を立つ瞬間。\n\n"
            "あれ、本当にただのお手洗いのときと、無言の作戦会議のときで空気が全然違いますよね。\n\n"
            "戻ってきたあと急に会話が弾む席と、そのままお会計に向かう席、何が一番の分かれ目だと思いますか？"
        ),
    },
    {
        "key": "second_venue_parfait",
        "text": (
            "1軒目でいい感じに話が弾んだあと、「もう1軒飲み直そう」って誘うより「甘いものか夜カフェ寄らない？」って聞いた方がすっと頷いてもらえることが多い気がする。\n\n"
            "夜22時半すぎの2軒目なら、静かなバーと夜パフェ・カフェ、どっちに誘われる方が嬉しいですか？"
        ),
    },
    {
        "key": "first_10m_questions",
        "text": (
            "初めましての席で「お仕事は？」「どこ住み？」「何歳？」って面接みたいに順番に聞かれるより、最初に頼んだ一杯とか今日その街にいた理由からゆるく話せる人の方が、帰り道になぜか印象に残ってる。\n\n"
            "初対面の最初の10分、どんな話題から入る人が一番話しやすいですか？"
        ),
    },
    {
        "key": "cut_at_40m_kindness",
        "text": (
            "正直ちょっと噛み合わないなって空気になった飲み会で、気まずくて遠慮しながら90分粘るより、40分くらいで「明日早いからこのへんで！」って明るく切り上げられる人の方がお互い救われる気がする。\n\n"
            "微妙な空気の席、どのタイミングで切り上げるのが一番スマートだと思いますか？"
        ),
    },
    {
        "key": "line_30m_vs_next_day",
        "text": (
            "その場ではすごく盛り上がって連絡先交換したのに、翌日の昼にお礼LINEが来ると「あれ、どんな話したっけ…」って急に温度が戻っちゃう現象。\n\n"
            "解散して帰りの電車に乗ってる30分以内に一言届くのと、翌日の落ち着いた時間に届くの、ぶっちゃけどっちが返しやすいですか？"
        ),
    },
    {
        "key": "last_train_2320_split",
        "text": (
            "夜の街って23時20分を過ぎたあたりで、「終電あるから帰るね」ってピタッと切り上げる組と、「あと1杯だけ行こう」って急に本音モードになる組にきれいに入れ替わる。\n\n"
            "金曜の夜でもきっちり終電で帰る派ですか、それとも楽しい席なら1本見送っちゃう派ですか？"
        ),
    },
    {
        "key": "distance_70cm_lighting",
        "text": (
            "照明が少し暗めのソファ席っていろいろ誤魔化せると思いきや、距離70cmで真上から暖色のライトが当たると、服のブランドより肌とか髪とか口元の清潔感の方が昼間よりくっきり目に入る。\n\n"
            "初対面の席で向かい合ったとき、無意識に一番最初に目が行くパーツってどこですか？"
        ),
    },
    {
        "key": "app_1on1_vs_2on2",
        "text": (
            "アプリで2週間メッセージやり取りしてから1対1でカフェに会いにいく緊張感と、気心の知れた友達と2人組で最初から乾杯する気楽さ。\n\n"
            "最近「1対1の面接っぽさに疲れた」って声をよく聞くんだけど、素の自分で話しやすいのって1対1と2対2どっちですか？"
        ),
    },
    {
        "key": "rainy_night_bangs",
        "text": (
            "雨が降ってる日の夜、どれだけ評判がいい路面店でも「傘さして駅から5分歩く」って聞いた瞬間にちょっとテンション下がって、結局駅直結のビルの中で完結したくなる。\n\n"
            "雨の夜の店選び、味や雰囲気と「駅から濡れずに入れるか」、どっちを優先しますか？"
        ),
    },
    {
        "key": "gender_gap_good_store",
        "text": (
            "お店選びで面白いなと思うのが、男性側は「女性がたくさん入ってる店」を当たりだと思って向かうのに、女性側は「待たずにすぐ乾杯できて落ち着いて話せる店」の方を当たりだと感じてるところ。\n\n"
            "飲みに行くお店で「ここ当たりだな」って思う一番の基準って何ですか？"
        ),
    },
    {
        "key": "solo_vs_buddy_night",
        "text": (
            "ふらっと1人で身軽に飲みに出て自分のペースで帰れる夜と、気心の知れた友達と2人で役割分担しながらワイワイ飲む夜。\n\n"
            "どっちにも良さがあるけど、仕事終わりに気分転換したい夜は1人行動と友達と2人、どっちが多いですか？"
        ),
    },
    {
        "key": "sunday_20_early_drink",
        "text": (
            "金曜・土曜のガヤガヤした22時台より、日曜の19時〜21時くらいにサクッと飲んで早めに帰る夜の方が、相手も肩の力が抜けていて意外と深い話ができたりする。\n\n"
            "週末に誰かと飲みに行くなら、華金の夜更かし派ですか、日曜の早め解散派ですか？"
        ),
    },
    {
        "key": "salon_day_evening",
        "text": (
            "土日の夕方に美容院が終わって、鏡見て「今日ちょっと髪いい感じかも」ってなった日ほど、このまま真っ直ぐ家に帰ってメイク落とすのがなんだかもったいなくなる。\n\n"
            "美容院やネイル帰りの夕方、予定なくても誰か誘って外でご飯食べたくなりませんか？"
        ),
    },
    {
        "key": "thirties_calm_table",
        "text": (
            "20代前半のころは音楽が大きくて賑やかなお店が楽しかったのに、ある時期から「声を張らなくても普通のトーンで会話が聞こえる店」が一番ありがたくなる。\n\n"
            "お店選びで賑やかさより落ち着きを重視するようになったのって、何歳くらいからでしたか？"
        ),
    },
    {
        "key": "group_line_silence",
        "text": (
            "2対2で楽しく飲んだ帰り際に「4人のグループLINE作ろう！」ってなると、その晩にお礼スタンプが並んだっきり誰も次に発言しづらくなって自然消滅しがち説。\n\n"
            "みんなで飲んだあとの連絡先交換、グループLINEと個別、どっちが次に繋がりやすいと思いますか？"
        ),
    },
    {
        "key": "local_vs_metro_clock",
        "text": (
            "東京や大阪だと20時くらいから1軒目として人が集まり始めるのに、地方の繁華街だと1軒目は地元の居酒屋で、23時を過ぎてから急に夜の店が賑わい始めるあの時間差が好き。\n\n"
            "あなたの住んでる街だと、夜の飲み会が一番盛り上がるピークって何時ごろですか？"
        ),
    },
)

_THREADS_PROMO_OR_BOT_RE = re.compile(
    r"(?:プロフ|プロフィール|リンク|リプ欄|相席ナビ|比較ボード|詳細は|👇|🔗)",
    re.IGNORECASE,
)
_THREADS_URL_STRIP_RE = re.compile(
    r"https?://\S+|(?<![A-Za-z0-9_@./-])aiseki-navi\.com\S*",
    re.IGNORECASE,
)
_THREADS_BANNED_BRAND_RE = re.compile(
    r"オリエンタル(?!ラウンジ)|(?<![A-Za-z])OLG(?![A-Za-z])|(?<![A-Za-z])YATAKOI(?![A-Za-z])|オリラジ",
    re.IGNORECASE,
)


def _sanitize_threads_conversational_text(raw_text: str) -> str:
    """
    Enforce Threads Option-1 Pivot invariants:
      - Strip any URLs, `#hashtags`, promo/link-bait lines, and banned brand shorthand.
      - Normalize spacing and guarantee the final line ends with `？`.
    """
    if not raw_text:
        return ""
    cleaned_lines = []
    for raw_ln in str(raw_text).splitlines():
        ln = _THREADS_URL_STRIP_RE.sub("", raw_ln)
        ln = re.sub(r"#[^\s#]+", "", ln)
        ln = re.sub(r"オリエンタル(?!ラウンジ)", "オリエンタルラウンジ", ln)
        ln = re.sub(r"(?<![A-Za-z])OLG(?![A-Za-z])", "オリエンタルラウンジ", ln, flags=re.IGNORECASE)
        ln = re.sub(r"(?<![A-Za-z])YATAKOI(?![A-Za-z])", "ヤタコイ", ln, flags=re.IGNORECASE)
        ln = ln.replace("オリラジ", "オリエンタルラウンジ").replace("👇", "").strip()
        if not ln:
            if cleaned_lines and cleaned_lines[-1] != "":
                cleaned_lines.append("")
            continue
        if _THREADS_PROMO_OR_BOT_RE.search(ln):
            continue
        cleaned_lines.append(ln)

    while cleaned_lines and cleaned_lines[-1] == "":
        cleaned_lines.pop()
    if not cleaned_lines:
        return ""

    last_ln = cleaned_lines[-1]
    last_ln = last_ln.replace("?", "？")
    if not last_ln.endswith("？"):
        last_ln = re.sub(r"[。！!…]+$", "", last_ln).strip()
        last_ln = f"{last_ln}？"
    cleaned_lines[-1] = last_ln

    out = "\n".join(cleaned_lines).strip()
    if len(out) > 420:
        out = out[:418].rstrip("。、 \n") + "？"
    return out


def _get_recent_threads_conv_keys() -> list:
    try:
        raw = (job_state.get_value(THREADS_CONV_RECENT_KEY, allow_blocking=False) or "").strip()
        if not raw:
            return []
        return [x.strip() for x in raw.split(",") if x.strip()]
    except Exception:
        return []


def _record_threads_conv_key(seed_key: str) -> None:
    if not seed_key:
        return
    try:
        cur = [k for k in _get_recent_threads_conv_keys() if k != seed_key]
        cur.insert(0, seed_key)
        job_state.set_value(THREADS_CONV_RECENT_KEY, ",".join(cur[:10]))
    except Exception as e:
        logging.warning(f"Failed to record Threads conversational seed key: {e}")


def select_threads_conversation_seed(now_jst: datetime.datetime = None, recent_keys: list = None) -> dict:
    """Deterministically pick a non-repeating conversational seed for `biz_date`."""
    now_jst = now_jst or datetime.datetime.now(_JST_TH)
    biz_dt = _coerce_threads_jst_naive(now_jst) - datetime.timedelta(hours=7)
    recent = set(recent_keys if recent_keys is not None else _get_recent_threads_conv_keys())
    available = [s for s in THREADS_CONVERSATION_SEEDS if s["key"] not in recent]
    pool = available if available else list(THREADS_CONVERSATION_SEEDS)
    idx = (biz_dt.date().toordinal() * 7 + biz_dt.weekday()) % len(pool)
    return dict(pool[idx])


def _build_live_same_hub_threads_observation(stores: list) -> tuple:
    """
    When live domestic stores show a genuine same-city gender-ratio split (`|p1 - p2| >= 0.14`, both `w+m >= 10`),
    build a concrete store-named conversational Threads post (`(text, style_key)`) with zero URLs and zero hashtags.
    """
    dom = _filter_domestic_stores(stores)
    if len(dom) < 2:
        return "", ""
    hubs = (
        ("新宿", ("新宿", "西新宿", "SHINJUKU")),
        ("渋谷・恵比寿", ("渋谷", "恵比寿", "SHIBUYA", "EBISU")),
        ("梅田", ("梅田", "茶屋町", "天満", "UMEDA", "CHAYAMACHI")),
        ("難波・心斎橋", ("難波", "なんば", "心斎橋", "NAMBA", "SHINSAIBASHI")),
        ("名古屋", ("名古屋", "栄", "錦", "NAGOYA")),
        ("福岡", ("福岡", "天神", "FUKUOKA")),
    )
    best_pair = None
    best_score = 0.0
    for hub_ja, kws in hubs:
        cands = [
            s for s in dom
            if any(k in (s.get("name") or "").upper() or k in x_poster.format_ja_store_name(s.get("name", "")) for k in kws)
            and (int(s.get("women") or 0) + int(s.get("men") or 0)) >= 10
        ]
        if len(cands) < 2:
            continue
        for i in range(len(cands)):
            for j in range(i + 1, len(cands)):
                a, b = cands[i], cands[j]
                wa, ma = int(a.get("women") or 0), int(a.get("men") or 0)
                wb, mb = int(b.get("women") or 0), int(b.get("men") or 0)
                na, nb = wa + ma, wb + mb
                pa, pb = wa / float(na), wb / float(nb)
                diff = abs(pa - pb)
                if diff < 0.14 or max(wa, wb) < 6:
                    continue
                hi, lo = (a, b) if pa >= pb else (b, a)
                reversed_bonus = 1.25 if (int(hi.get("women") or 0) > int(hi.get("men") or 0) and int(lo.get("men") or 0) > int(lo.get("women") or 0)) else 1.0
                sc = diff * ((na * nb / float(na + nb)) ** 0.5) * reversed_bonus
                if sc > best_score:
                    best_score = sc
                    best_pair = (hub_ja, hi, lo)
    if not best_pair:
        return "", ""
    hub_ja, hi, lo = best_pair
    hi_name = x_poster.format_official_searchable_store_name(hi.get("name", ""))
    lo_name = x_poster.format_official_searchable_store_name(lo.get("name", ""))
    hw, hm = int(hi.get("women") or 0), int(hi.get("men") or 0)
    lw, lm = int(lo.get("women") or 0), int(lo.get("men") or 0)
    raw = (
        f"同じ{hub_ja}でも、すぐ近くの店同士で男女のバランスがここまで裏返るのが夜の面白いところ。\n\n"
        f"{hi_name}は女性{hw}名・男性{hm}名で落ち着いて話しやすい空気、同じ{hub_ja}の{lo_name}は女性{lw}名・男性{lm}名で女子組が待たずにすぐ乾杯しやすい空気。\n\n"
        f"友達と2人で夜のお店を選ぶとき、にぎわってる大型店と待たずに入れる穴場、どっちを優先しますか？"
    )
    return _sanitize_threads_conversational_text(raw), f"live_hub_split_{hub_ja}"


def build_threads_conversational_post(
    stores: list = None,
    slot_label: str = "21:15",
    now_jst: datetime.datetime = None,
    use_ai: bool = True,
) -> tuple:
    """
    Build a link-free, hashtag-free, promo-free conversational Threads post (`(text, seed_key)`).
    Prefers real live same-city store gender-split observations when active stores are supplied,
    falling back deterministically to `THREADS_CONVERSATION_SEEDS`.
    """
    now_jst = now_jst or datetime.datetime.now(_JST_TH)
    if stores:
        live_obs_txt, live_obs_key = _build_live_same_hub_threads_observation(stores)
        if live_obs_txt:
            return live_obs_txt, live_obs_key
    seed = select_threads_conversation_seed(now_jst=now_jst)
    base_text = _sanitize_threads_conversational_text(seed["text"])

    if use_ai:
        try:
            import json as _json
            import sns_editorial
            if sns_editorial.has_any_ai_key(allow_blocking=True):
                weekdays_ja = ["月", "火", "水", "木", "金", "土", "日"]
                wd_ja = weekdays_ja[_coerce_threads_jst_naive(now_jst).weekday()]
                prompt = (
                    "あなたは夜の街の人間模様や男女の温度差を観察している、落ち着いた語り口のコラムニストです。\n"
                    f"今夜（{wd_ja}曜の夜）のThreads向けに、下の【種テーマ】をベースに、タイムラインで思わず自分の意見をリプライしたくなる自然な独り言＋問いかけ投稿（130〜260文字）を1本書いてください。\n\n"
                    "【絶対ルール】\n"
                    "1. URL・外部リンク誘導（「プロフ見て」「リンクは〜」「相席ナビ」等）・ハッシュタグ（#）・👇絵文字は一切入れないこと。\n"
                    "2. 「相席ラウンジに行っている人」と白状しなくても誰でも気軽にリプライできるよう、初対面の飲み会・2軒目・男女の本音として普遍的に書くこと。\n"
                    "3. 架空の統計数値や未検証の%は絶対に作らないこと（種テーマにある時間・距離などの日常表現のみ可）。\n"
                    "4. 最後の1行は必ず読者が2択または一言で答えやすい自然な疑問文（「〜ですか？」「〜どっち派ですか？」等、『？』終わり）で締めること。\n\n"
                    f"【種テーマ】\n{base_text}\n\n"
                    '出力はJSON形式のみ：{"main_text": "投稿本文"}'
                )
                parsed, _, _ = sns_editorial.call_editorial_ai_json(
                    prompt=prompt,
                    max_output_tokens=1200,
                    thinking_budget=768,
                    total_deadline_sec=22.0,
                    per_call_timeout_sec=16.0,
                    now_jst=now_jst,
                )
                if isinstance(parsed, dict) and parsed.get("main_text"):
                    cand = _sanitize_threads_conversational_text(parsed["main_text"])
                    # Reject if AI invented fake percentages/sample counts not in base_text
                    base_nums = set(re.findall(r"\d+", base_text))
                    cand_nums = set(re.findall(r"\d+", cand))
                    if (
                        95 <= len(cand) <= 340
                        and cand.endswith("？")
                        and not _THREADS_BANNED_BRAND_RE.search(cand)
                        and cand_nums.issubset(base_nums | {"1", "2", "3", "10", "15", "20", "30", "40"})
                    ):
                        return cand, seed["key"]
        except Exception as e:
            logging.debug(f"Threads conversational AI variation fallback ({seed['key']}): {e}")

    return base_text, seed["key"]


def execute_scheduled_conversational_threads_post(
    stores: list = None,
    slot_label: str = "21:15",
    force: bool = False,
    now_jst: datetime.datetime = None,
    use_ai: bool = True,
) -> dict:
    """
    Execute Option-1 Pivot conversational Threads post (`tue,thu,fri,sun` evening, 4x/week).
    Pure TEXT post (no OGP promo card, no external URL, no hashtags) designed to maximize replies & algorithmic reach.
    """
    if not _threads_post_lock.acquire(blocking=False):
        return {"status": "skipped", "ok": False, "skipped": True, "reason": "already_running"}

    try:
        now_jst = now_jst or datetime.datetime.now(_JST_TH)
        biz_date = (_coerce_threads_jst_naive(now_jst) - datetime.timedelta(hours=7)).strftime("%Y-%m-%d")
        dedup_key = f"threads_conv:{biz_date}_{slot_label}"

        if not force and job_state.is_done(dedup_key):
            try:
                import sns_editorial
                sns_editorial.record_sns_delivery_status("threads", "skipped", slot_label=slot_label, detail="Already posted conversational Threads for this slot", now_jst=now_jst)
            except Exception:
                pass
            return {"status": "skipped", "reason": "Already posted conversational Threads for this slot"}

        if not force:
            in_cd, cd_reason = check_threads_auto_post_cooldown(min_interval_minutes=90, now_jst=now_jst)
            if in_cd:
                try:
                    import sns_editorial
                    sns_editorial.record_sns_delivery_status("threads", "skipped", slot_label=slot_label, detail=cd_reason, now_jst=now_jst)
                except Exception:
                    pass
                return {"status": "skipped", "reason": cd_reason}

        refresh_threads_token_if_needed(force=False)
        text, seed_key = build_threads_conversational_post(
            stores=stores,
            slot_label=slot_label,
            now_jst=now_jst,
            use_ai=use_ai,
        )
        if not text:
            return {"status": "error", "detail": "Empty conversational Threads text"}

        res = post_to_threads(text, image_url=None)
        try:
            import sns_editorial
            if res.get("status") == "success":
                sns_editorial.record_sns_delivery_status(
                    "threads",
                    "success",
                    slot_label=slot_label,
                    post_id=res.get("id") or "",
                    now_jst=now_jst,
                )
                try:
                    import sns_insights_loop
                    sns_insights_loop.register_published_post(
                        channel="threads",
                        post_id=str(res.get("id") or ""),
                        text=text,
                        style=f"threads_conv:{seed_key}",
                        slot_label=slot_label,
                        now_jst=now_jst,
                    )
                except Exception:
                    pass
                if not force:
                    sns_editorial.persist_editorial_session_record(
                        "threads",
                        {
                            "post_id": str(res.get("id") or ""),
                            "slot_label": slot_label,
                            "style": f"threads_conv:{seed_key}",
                            "selected_text": text[:360],
                            "opener": (text.splitlines() or [""])[0][:80],
                            "timestamp": _coerce_threads_jst_naive(now_jst).strftime("%Y-%m-%d %H:%M:%S"),
                        },
                    )
            else:
                sns_editorial.record_sns_delivery_status(
                    "threads",
                    res.get("status") or "error",
                    slot_label=slot_label,
                    detail=res.get("detail") or res.get("reason") or "",
                    now_jst=now_jst,
                )
        except Exception as e:
            logging.warning(f"Conversational Threads state persistence warning: {e}")

        if res.get("status") == "success" and not force:
            job_state.mark_done(dedup_key)
            record_threads_auto_post_timestamp(now_jst)
            _record_threads_conv_key(seed_key)

        res["threads_text"] = text
        res["seed_key"] = seed_key
        res["editorial_style"] = f"threads_conv:{seed_key}"
        return res
    finally:
        _threads_post_lock.release()
