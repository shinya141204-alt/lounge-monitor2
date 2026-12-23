"""
sns_workflows.py - SNS copy generation and scheduled X auto-post workflows.
Extracted from app.py (Step 5 modularization) to separate SNS orchestration from Flask HTTP routes.
"""

import datetime
import logging

import job_state
import monitor
import x_poster


def build_sns_post_payload(post_type, base_url, latest_data):
    """Build ready-to-post viral X/SNS text payload for `/api/sns-post`."""
    post_type = (post_type or 'all').lower()
    base_url = (base_url or 'https://aiseki-navi.com').rstrip('/')
    stores = [s for s in (latest_data.get('full_data') or []) if s.get('region') != 'Korea']
    ts = latest_data.get('last_updated') or ''
    time_part = ts.split(' ')[1] if ' ' in ts else '現在'

    if not stores:
        return {'status': 'loading', 'text': f'全国の相席ラウンジ人数ランキング「相席ナビ」\n{base_url}/'}

    if post_type == 'kanto':
        filtered = sorted(
            [s for s in stores if s.get('region') == 'Kanto'],
            key=lambda x: (int(x.get('women') or 0), int(x.get('men') or 0), str(x.get('name') or '')),
            reverse=True,
        )
        header = f"{time_part}時点、関東でいま女性が多く入っている上位5店舗"
        tags = "#相席ナビ #相席ラウンジ #新宿 #渋谷 #オリエンタルラウンジ"
    elif post_type == 'kansai':
        filtered = sorted(
            [s for s in stores if s.get('region') == 'Kinki'],
            key=lambda x: (int(x.get('women') or 0), int(x.get('men') or 0), str(x.get('name') or '')),
            reverse=True,
        )
        header = f"{time_part}時点、関西でいま女性が多く入っている上位5店舗"
        tags = "#相席ナビ #相席ラウンジ #梅田 #難波 #心斎橋"
    elif post_type == 'anaba':
        candidates = [s for s in stores if int(s.get('women') or 0) >= 10]
        candidates.sort(key=lambda x: (int(x.get('women') or 0) / max(1, int(x.get('women') or 0) + int(x.get('men') or 0)), int(x.get('women') or 0)), reverse=True)
        filtered = candidates
        header = f"{time_part}時点、いま女性比率が高めで入りやすい穴場店舗✨"
        tags = "#相席ナビ #相席ラウンジ #オリエンタルラウンジ #JIS"
    elif post_type == 'threads':
        import threads_poster
        threads_text = threads_poster.build_threads_live_post(stores, slot_label=time_part)
        return {
            'status': 'success',
            'type': post_type,
            'timestamp': ts,
            'text': threads_text,
        }
    elif post_type == 'threads_conv':
        import threads_poster
        conv_text, seed_key = threads_poster.build_threads_conversational_post(stores=stores, use_ai=False)
        return {
            'status': 'success',
            'type': post_type,
            'timestamp': ts,
            'seed_key': seed_key,
            'text': conv_text,
        }
    elif post_type == 'x_data_law':
        law_bundle = x_poster.build_x_data_law_post(attach_eyecatch=False)
        return {
            'status': 'success',
            'type': post_type,
            'timestamp': ts,
            'law_key': law_bundle['law_key'],
            'text': law_bundle['text'],
        }
    elif post_type == 'x_search':
        main_txt, rep_txt = x_poster.build_x_search_catcher_post(stores, app_url=base_url)
        return {
            'status': 'success',
            'type': post_type,
            'timestamp': ts,
            'text': main_txt,
            'reply_text': rep_txt,
        }
    elif post_type == 'price':
        announce_lines = [
            "【新機能】相席ラウンジ全国60店舗超「料金・イベント・現在人数」横並び比較ボードを公開しました📊",
            "",
            "✅ 単独（待機）料金（220〜330円/10分 or 定額パス）",
            "✅ 4つの時間帯別（〜20時/20〜22時/22〜24時/24時〜）の相席10分単価",
            "✅ 男性1名（ソロ）入店可否＆店舗別の開催中イベント",
            "✅ 席替え余地を考慮した「女性10名以上（約5組）」基準のエリア推奨判定",
            "✅ 公式営業時間に基づくオープン中の「0 : 0」表記",
            "",
            "👇全国60店舗超の比較ボードはこちら",
            f"{base_url}/price-comparison",
            "",
            "📖 比較ボードの詳しい見方・活用ガイド",
            f"{base_url}/guide/price-event-comparison",
            "",
            "#相席ナビ #相席ラウンジ #オリエンタルラウンジ #JIS #ag",
        ]
        return {
            'status': 'success',
            'type': post_type,
            'timestamp': ts,
            'text': "\n".join(announce_lines),
        }
    else:
        filtered = list(stores)
        header = f"{time_part}時点、全国でいま人が集まっている相席ラウンジTOP5🍻"
        tags = "#相席ナビ #相席ラウンジ #オリエンタルラウンジ #JIS #ag"

    limit = 5
    medals = ['🥇', '🥈', '🥉', '4️⃣', '5️⃣']
    lines = [header, ""]
    for i, s in enumerate(filtered[:limit]):
        w = int(s.get('women') or 0)
        m = int(s.get('men') or 0)
        tot = w + m
        pct = round((w / tot) * 100) if tot > 0 else 0
        ja_name = x_poster.format_ja_store_name(s.get('name') or '')
        if post_type == 'anaba':
            lines.append(f"{medals[i]} {ja_name}（女性比{pct}% ｜ 女性{w}名 / 男性{m}名）")
        else:
            lines.append(f"{medals[i]} {ja_name}（女性{w}名 / 男性{m}名・女性比{pct}%）")

    lines.extend([
        "",
        "💡 ひとことメモ",
        "1店舗目で男性待ちが長そうなときは、近くの女性比率が高めの店舗に回る方がスムーズに座れます。",
        "",
        "📖 オリエンタルラウンジ・ag・JISの違いまとめ：",
        f"{base_url}/guide/brand-comparison",
        "",
        "👇全店舗の現在人数・男女比グラフ",
        f"{base_url}/",
        "",
        tags,
    ])
    return {
        'status': 'success',
        'type': post_type,
        'timestamp': ts,
        'text': "\n".join(lines),
    }


def execute_scheduled_x_post(latest_data, slot_label="20:00", force=False, include_meta=False, now_jst=None):
    """Execute scheduled X auto-post with duplicate prevention, anti-bot cooldown/budget, and standalone mix."""
    now_jst = now_jst or datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    biz_dt = now_jst - datetime.timedelta(hours=7)
    biz_date = biz_dt.strftime('%Y-%m-%d')
    dedup_key = f"x_post:{biz_date}_{slot_label}"

    if not force and job_state.is_done(dedup_key):
        logging.info(f"X auto-post already sent for {dedup_key}, skipping.")
        return {"status": "skipped", "reason": "Already posted for this slot"}

    if not force:
        in_cd, cd_reason = x_poster.check_x_auto_post_cooldown(min_interval_minutes=48, now_jst=now_jst)
        if in_cd:
            logging.info(f"Deferring X auto-post ({slot_label}): {cd_reason}")
            return {"status": "skipped", "reason": cd_reason}
        is_peak_slot = (slot_label == "22:00") or (slot_label == "00:00" and biz_dt.weekday() in (4, 5))
        over_b, b_reason = x_poster.check_x_daily_post_budget(
            now_jst=now_jst,
            is_primary_peak=is_peak_slot,
        )
        if over_b:
            logging.info(f"Skipping X auto-post ({slot_label}): {b_reason}")
            return {"status": "skipped", "reason": b_reason}

    latest_data = latest_data or {}
    is_seed = bool(latest_data.get('is_seed'))
    stores = [] if is_seed else (latest_data.get('full_data') or [])
    if not stores:
        try:
            stores = monitor.get_all_data() or []
        except Exception as e:
            logging.error(f"Failed to fetch stores for X post: {e}")
            return {"status": "error", "detail": str(e)}

    korea_keywords = ("カンナム", "ホンデ", "ソウル", "GANGNAM", "HONGDAE", "SEOUL")
    dom_stores = [
        s for s in (stores or [])
        if s.get("region") != "Korea"
        and not any(k in (s.get("name") or "").upper() for k in korea_keywords)
    ]
    if not force:
        total_dom_women = sum(int(s.get("women") or 0) for s in dom_stores)
        top1_dom_women = max((int(s.get("women") or 0) for s in dom_stores), default=0)
        if total_dom_women < 15 or top1_dom_women < 5:
            logging.info(
                f"Skipping X auto-post ({slot_label}): insufficient live headcount "
                f"(total_women={total_dom_women}, top1_women={top1_dom_women})."
            )
            return {"status": "skipped", "reason": "Insufficient live headcount"}

    # Run 4-role SNS Editorial Room pipeline (Researcher -> Planner -> Writer -> Evaluator)
    editorial_winner = None
    ed_session_record = None
    selected_arch_key = ""
    try:
        import sns_editorial
        recent_x = sns_editorial.get_recent_cross_channel_texts(channel="x", limit=3, allow_blocking=False)
        selected_arch_key = (sns_editorial.select_x_post_archetype(slot_label, now_jst, recent_texts=recent_x) or {}).get("key") or ""
        editorial_res = sns_editorial.run_editorial_pipeline(
            stores,
            slot_label=slot_label,
            now_jst=now_jst,
            record_history=False,
            use_ai=True,
            force_ai_refresh=True,
        )
        editorial_winner = editorial_res.get("winner")
        ed_session_record = editorial_res.get("session_record")
    except Exception as e:
        logging.warning(f"SNS editorial pipeline fallback to legacy builder ({slot_label}): {e}")

    standalone_no_reply = False
    skip_media_card = False
    if editorial_winner and editorial_winner.get("main_text"):
        text = editorial_winner["main_text"]
        is_ai_win = bool(editorial_winner.get("is_ai_generated") or editorial_winner.get("style") == "ai_live_adlib")
        eff_arch_key = (
            editorial_winner.get("archetype_key")
            or (selected_arch_key if is_ai_win else "")
            or ""
        ).strip()
        if (
            not force
            and eff_arch_key in ("minimal_snap", "question_linger")
            and "👇" not in text
            and "リプ" not in text
            and "下に置" not in text
        ):
            standalone_no_reply = True
            reply_text = None
            if eff_arch_key == "minimal_snap":
                skip_media_card = True
        else:
            reply_text = editorial_winner.get("reply_text") or x_poster.build_scheduled_reply_text(slot_label=slot_label)
    else:
        text = x_poster.build_scheduled_tweet_text(stores, slot_label=slot_label)
        if not text:
            return {"status": "error", "detail": "Empty tweet text"}
        reply_text = x_poster.build_scheduled_reply_text(slot_label=slot_label)

    png_bytes = None
    if not skip_media_card:
        try:
            import inspect
            import ogp_generator
            slot_code = (slot_label or "20:00").replace(":", "")
            ogp_kwargs = {
                "s_param": f"{now_jst.strftime('%Y%m%d')}_{slot_code}",
                "now_jst": now_jst,
            }
            if "focus_text" in inspect.signature(ogp_generator.generate_live_ogp_png).parameters:
                ogp_kwargs["focus_text"] = text
            png_bytes = ogp_generator.generate_live_ogp_png(stores, **ogp_kwargs)
        except Exception as e:
            logging.warning(f"Failed to generate live OGP PNG for X post ({slot_label}): {e}")

    result = x_poster.post_to_x(
        text,
        reply_text=reply_text,
        media_bytes=png_bytes,
        media_mime_type="image/png",
    )
    if result.get("status") == "success":
        tweet_id = ((result.get("data") or {}).get("data") or {}).get("id") or ""
        try:
            import sns_editorial
            sns_editorial.record_sns_delivery_status(
                "x",
                "success",
                slot_label=slot_label,
                post_id=tweet_id,
                now_jst=now_jst,
            )
            try:
                import sns_insights_loop
                sns_insights_loop.register_published_post(
                    channel="x",
                    post_id=str(tweet_id or ""),
                    text=text,
                    style=(ed_session_record or {}).get("selected_style") or "x_live",
                    slot_label=slot_label,
                    s_param=sns_insights_loop._extract_s_param_from_text(reply_text or ""),
                    now_jst=now_jst,
                )
            except Exception:
                pass
            if not force and ed_session_record:
                ed_session_record["post_id"] = str(tweet_id or "")
                sns_editorial.persist_editorial_session_record("x", ed_session_record)
        except Exception:
            pass
        if not force:
            job_state.mark_done(dedup_key)
            x_poster.record_x_auto_post_timestamp(now_jst)
    elif result.get("status") == "error":
        err_msg = str(result.get("detail") or result)[:220]
        try:
            import sns_editorial
            sns_editorial.record_sns_delivery_status(
                "x",
                "error",
                slot_label=slot_label,
                detail=err_msg,
                now_jst=now_jst,
            )
        except Exception:
            pass
        try:
            import health
            health.send_alert(f"xpost:{dedup_key}", f"⚠️ X自動投稿（{slot_label}）に失敗しました: {err_msg[:200]}")
        except Exception:
            pass
    elif result.get("status") == "skipped":
        try:
            import sns_editorial
            sns_editorial.record_sns_delivery_status(
                "x",
                "skipped",
                slot_label=slot_label,
                detail=str(result.get("reason") or ""),
                now_jst=now_jst,
            )
        except Exception:
            pass
    result["tweet_text"] = text
    result["reply_text"] = reply_text or ""
    result["standalone_no_reply"] = standalone_no_reply
    if editorial_winner:
        result["editorial_style"] = editorial_winner.get("style")
        result["editorial_score"] = editorial_winner.get("total_score")

    # Optional fallback Meta hooks (never fire on `force=True` X manual tests; normally scheduled independently in app.py)
    if include_meta and slot_label == "22:00" and not force:
        try:
            import threads_poster
            threads_res = threads_poster.execute_scheduled_threads_post(stores, slot_label=slot_label, force=False)
            result["threads_status"] = threads_res.get("status")
        except Exception as e:
            logging.warning(f"Threads auto-post skipped/failed during {slot_label}: {e}")

        if now_jst.weekday() in (1, 4, 6):
            try:
                import instagram_poster
                ig_res = instagram_poster.execute_scheduled_instagram_post(stores, mode="carousel", slot_label=slot_label, force=False)
                result["instagram_status"] = ig_res.get("status")
            except Exception as e:
                logging.warning(f"Instagram auto-post skipped/failed during {slot_label}: {e}")

    return result


def execute_scheduled_weekly_x_post(force=False):
    """Execute weekly summary X auto-post (with dynamic /ogp/weekly.png card attached to 1st post)."""
    import weekly_report
    now_jst = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    iso_year, iso_week, _ = now_jst.isocalendar()
    dedup_key = f"x_weekly:{iso_year}-W{iso_week:02d}"

    def _rec_weekly(status: str, detail: str = "", post_id: str = ""):
        try:
            import sns_editorial
            sns_editorial.record_sns_delivery_status(
                "x",
                status,
                slot_label="weekly_20:05",
                detail=detail,
                post_id=post_id,
                now_jst=now_jst,
            )
        except Exception:
            pass

    if not force and job_state.is_done(dedup_key):
        logging.info(f"Weekly X auto-post already sent for {dedup_key}, skipping.")
        _rec_weekly("skipped", "Already posted for this week")
        return {"status": "skipped", "reason": "Already posted for this week"}

    if not force:
        in_cd, cd_reason = x_poster.check_x_auto_post_cooldown(min_interval_minutes=48, now_jst=now_jst)
        if in_cd:
            logging.info(f"Deferring weekly X auto-post: {cd_reason}")
            _rec_weekly("skipped", cd_reason)
            return {"status": "skipped", "reason": cd_reason}
        over_b, b_reason = x_poster.check_x_daily_post_budget(now_jst=now_jst, is_primary_peak=True)
        if over_b:
            logging.info(f"Skipping weekly X auto-post: {b_reason}")
            _rec_weekly("skipped", b_reason)
            return {"status": "skipped", "reason": b_reason}

    try:
        report = weekly_report.generate_weekly_report()
    except Exception as e:
        logging.error(f"Failed to generate weekly report for X post: {e}")
        _rec_weekly("error", str(e))
        return {"status": "error", "detail": str(e)}

    if not report or "error" in report:
        err_d = str(report.get("error") if report else "Empty report")
        _rec_weekly("error", err_d)
        return {"status": "error", "detail": err_d}

    main_text, reply_text = x_poster.build_weekly_report_tweet_thread(report, use_ai=True)
    if not main_text:
        _rec_weekly("error", "Empty weekly tweet text")
        return {"status": "error", "detail": "Empty weekly tweet text"}

    png_bytes = None
    try:
        import ogp_generator
        png_bytes = ogp_generator.generate_weekly_ogp_png(report)
    except Exception as e:
        logging.warning(f"Failed to generate weekly OGP PNG for X post: {e}")

    result = x_poster.post_to_x(
        main_text,
        reply_text=reply_text,
        media_bytes=png_bytes,
        media_mime_type="image/png",
    )
    if result.get("status") == "success":
        tweet_id = ((result.get("data") or {}).get("data") or {}).get("id") or ""
        _rec_weekly("success", post_id=tweet_id)
        try:
            import sns_editorial
            sns_editorial.record_recent_x_text(main_text)
        except Exception as e:
            logging.warning(f"Weekly X recent text record warning: {e}")
        try:
            import sns_insights_loop
            sns_insights_loop.register_published_post(
                channel="x",
                post_id=str(tweet_id or ""),
                text=main_text,
                style="x_weekly_report",
                slot_label="20:05",
                s_param=sns_insights_loop._extract_s_param_from_text(reply_text or "") or "x_wk",
                now_jst=now_jst,
            )
        except Exception as e:
            logging.warning(f"Weekly X insights registration warning: {e}")
        if not force:
            job_state.mark_done(dedup_key)
            x_poster.record_x_auto_post_timestamp(now_jst)
    elif result.get("status") == "error":
        err_msg = str(result.get("detail") or result)[:220]
        _rec_weekly("error", err_msg)
        try:
            import health
            health.send_alert(f"xweekly:{dedup_key}", f"⚠️ 週次X自動投稿に失敗しました: {err_msg}")
        except Exception:
            pass
    else:
        _rec_weekly("skipped", str(result.get("reason") or ""))
    result["tweet_text"] = main_text
    result["reply_text"] = reply_text
    return result


# ==============================================================================
# Option-1 Pivot (2026-11):
#   - `execute_scheduled_x_data_law_post`: Standalone 1-Tweet Data-Law / Insight
#     (`mon,tue,wed,thu,fri` ~19:15 JST, zero URL, zero self-reply, zero `リプ欄`)
#   - `execute_scheduled_x_search_catcher_post`: Weekend Peak Store-Search Catcher
#     (`fri,sat` ~22:00 JST ONLY, searchable store names, zero `👇` bait)
# ==============================================================================


def execute_scheduled_x_data_law_post(slot_label: str = "19:15", force: bool = False, now_jst=None) -> dict:
    """Execute Pillar A standalone 1-tweet Data-Law / Counter-Intuitive Nightlife Insight on X."""
    now_jst = now_jst or datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    biz_dt = now_jst - datetime.timedelta(hours=7)
    biz_date = biz_dt.strftime("%Y-%m-%d")
    dedup_key = f"x_data_law:{biz_date}_{slot_label}"

    if not force and job_state.is_done(dedup_key):
        logging.info(f"X data-law post already sent for {dedup_key}, skipping.")
        return {"status": "skipped", "reason": "Already posted data-law for this slot"}

    if not force:
        import peak_calendar
        if peak_calendar.should_pause_x_data_law(now_jst):
            reason = f"Paused on special peak night ({biz_date})"
            try:
                import sns_editorial
                sns_editorial.record_sns_delivery_status("x", "skipped", slot_label=slot_label, detail=reason, now_jst=now_jst)
            except Exception:
                pass
            return {"status": "skipped", "reason": reason}
        in_cd, cd_reason = x_poster.check_x_auto_post_cooldown(min_interval_minutes=90, now_jst=now_jst)
        if in_cd:
            logging.info(f"Deferring X data-law post ({slot_label}): {cd_reason}")
            return {"status": "skipped", "reason": cd_reason}
        over_b, b_reason = x_poster.check_x_daily_post_budget(max_daily=2, now_jst=now_jst)
        if over_b:
            logging.info(f"Skipping X data-law post ({slot_label}): {b_reason}")
            return {"status": "skipped", "reason": b_reason}

    bundle = x_poster.build_x_data_law_post(now_jst=now_jst, attach_eyecatch=True)
    text = bundle.get("text") or ""
    law_key = bundle.get("law_key") or ""
    if not text:
        return {"status": "error", "detail": "Empty X data-law text"}

    result = x_poster.post_to_x(
        text,
        reply_text=None,
        media_bytes=bundle.get("media_bytes"),
        media_mime_type=bundle.get("media_mime_type") or "image/jpeg",
    )
    if result.get("status") == "success":
        tweet_id = ((result.get("data") or {}).get("data") or {}).get("id") or ""
        try:
            import sns_editorial
            sns_editorial.record_sns_delivery_status(
                "x",
                "success",
                slot_label=slot_label,
                post_id=tweet_id,
                now_jst=now_jst,
            )
            sns_editorial.record_recent_x_text(text)
            try:
                import sns_insights_loop
                sns_insights_loop.register_published_post(
                    channel="x",
                    post_id=str(tweet_id or ""),
                    text=text,
                    style=f"x_data_law:{law_key}",
                    slot_label=slot_label,
                    s_param="",
                    now_jst=now_jst,
                )
            except Exception:
                pass
        except Exception:
            pass
        if not force:
            job_state.mark_done(dedup_key)
            x_poster.record_x_auto_post_timestamp(now_jst)
            x_poster.record_x_data_law_key(law_key)
    elif result.get("status") == "error":
        err_msg = str(result.get("detail") or result)[:220]
        try:
            import sns_editorial
            sns_editorial.record_sns_delivery_status(
                "x",
                "error",
                slot_label=slot_label,
                detail=err_msg,
                now_jst=now_jst,
            )
        except Exception:
            pass
        try:
            import health
            health.send_alert(f"xdatalaw:{dedup_key}", f"⚠️ X一次統計法則投稿（{slot_label}）に失敗しました: {err_msg}")
        except Exception:
            pass
    elif result.get("status") == "skipped":
        try:
            import sns_editorial
            sns_editorial.record_sns_delivery_status(
                "x",
                "skipped",
                slot_label=slot_label,
                detail=str(result.get("reason") or ""),
                now_jst=now_jst,
            )
        except Exception:
            pass

    result["tweet_text"] = text
    result["reply_text"] = ""
    result["law_key"] = law_key
    result["standalone_no_reply"] = True
    result["editorial_style"] = f"x_data_law:{law_key}"
    return result


def execute_scheduled_x_search_catcher_post(
    latest_data,
    slot_label: str = "22:00",
    force: bool = False,
    now_jst=None,
) -> dict:
    """Execute Pillar B Fri/Sat 22:00 Weekend Peak Store-Search Catcher on X."""
    now_jst = now_jst or datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    biz_dt = now_jst - datetime.timedelta(hours=7)
    biz_date = biz_dt.strftime("%Y-%m-%d")
    dedup_key = f"x_search:{biz_date}_{slot_label}"

    def _rec_x_search(status: str, detail: str = "", post_id: str = ""):
        try:
            import sns_editorial
            sns_editorial.record_sns_delivery_status(
                "x",
                status,
                slot_label=slot_label,
                detail=detail,
                post_id=post_id,
                now_jst=now_jst,
            )
        except Exception:
            pass

    if not force and job_state.is_done(dedup_key):
        logging.info(f"X search-catcher post already sent for {dedup_key}, skipping.")
        _rec_x_search("skipped", "Already posted search-catcher for this slot")
        return {"status": "skipped", "reason": "Already posted search-catcher for this slot"}

    if not force:
        in_cd, cd_reason = x_poster.check_x_auto_post_cooldown(min_interval_minutes=55, now_jst=now_jst)
        if in_cd:
            logging.info(f"Deferring X search-catcher post ({slot_label}): {cd_reason}")
            _rec_x_search("skipped", cd_reason)
            return {"status": "skipped", "reason": cd_reason}
        over_b, b_reason = x_poster.check_x_daily_post_budget(max_daily=4, now_jst=now_jst, is_primary_peak=True)
        if over_b:
            logging.info(f"Skipping X search-catcher post ({slot_label}): {b_reason}")
            _rec_x_search("skipped", b_reason)
            return {"status": "skipped", "reason": b_reason}

    latest_data = latest_data or {}
    is_seed = bool(latest_data.get("is_seed"))
    stores = [] if is_seed else (latest_data.get("full_data") or [])
    if not stores:
        try:
            stores = monitor.get_all_data() or []
        except Exception as e:
            logging.error(f"Failed to fetch stores for X search-catcher post: {e}")
            return {"status": "error", "detail": str(e)}

    korea_keywords = ("カンナム", "ホンデ", "ソウル", "GANGNAM", "HONGDAE", "SEOUL")
    dom_stores = [
        s for s in (stores or [])
        if s.get("region") != "Korea"
        and not any(k in (s.get("name") or "").upper() for k in korea_keywords)
    ]
    if not force:
        total_dom_women = sum(int(s.get("women") or 0) for s in dom_stores)
        top1_dom_women = max((int(s.get("women") or 0) for s in dom_stores), default=0)
        if total_dom_women < 15 or top1_dom_women < 5:
            logging.info(
                f"Skipping X search-catcher ({slot_label}): insufficient live headcount "
                f"(total_women={total_dom_women}, top1_women={top1_dom_women})."
            )
            _rec_x_search("skipped", "Insufficient live headcount")
            return {"status": "skipped", "reason": "Insufficient live headcount"}

    main_text, reply_text = x_poster.build_x_search_catcher_post(
        dom_stores,
        slot_label=slot_label,
        now_jst=now_jst,
        record_rotation=(not force),
    )
    if not main_text:
        _rec_x_search("error", "Empty search-catcher tweet text")
        return {"status": "error", "detail": "Empty search-catcher tweet text"}

    png_bytes = None
    try:
        import inspect
        import re as _re
        import ogp_generator
        _hh_m = _re.search(r"(\d{1,2})", str(slot_label or ""))
        slot_hh = (_hh_m.group(1) if _hh_m else "22").zfill(2)
        ogp_kwargs = {
            "s_param": f"x{slot_hh}_search_{biz_dt.strftime('%Y%m%d')}",
            "now_jst": now_jst,
        }
        if "focus_text" in inspect.signature(ogp_generator.generate_live_ogp_png).parameters:
            ogp_kwargs["focus_text"] = main_text
        png_bytes = ogp_generator.generate_live_ogp_png(dom_stores, **ogp_kwargs)
    except Exception as e:
        logging.warning(f"Failed to generate live OGP PNG for X search-catcher ({slot_label}): {e}")

    result = x_poster.post_to_x(
        main_text,
        reply_text=reply_text,
        media_bytes=png_bytes,
        media_mime_type="image/png",
    )
    if result.get("status") == "success":
        tweet_id = ((result.get("data") or {}).get("data") or {}).get("id") or ""
        try:
            import sns_editorial
            sns_editorial.record_sns_delivery_status(
                "x",
                "success",
                slot_label=slot_label,
                post_id=tweet_id,
                now_jst=now_jst,
            )
            sns_editorial.record_recent_x_text(main_text)
            try:
                import sns_insights_loop
                sns_insights_loop.register_published_post(
                    channel="x",
                    post_id=str(tweet_id or ""),
                    text=main_text,
                    style="x_search_catcher",
                    slot_label=slot_label,
                    s_param=sns_insights_loop._extract_s_param_from_text(reply_text or ""),
                    now_jst=now_jst,
                )
            except Exception:
                pass
        except Exception:
            pass
        if not force:
            job_state.mark_done(dedup_key)
            x_poster.record_x_auto_post_timestamp(now_jst)
    elif result.get("status") == "error":
        err_msg = str(result.get("detail") or result)[:220]
        _rec_x_search("error", err_msg)
        try:
            import health
            health.send_alert(f"xsearch:{dedup_key}", f"⚠️ X検索実況投稿（{slot_label}）に失敗しました: {err_msg}")
        except Exception:
            pass
    elif result.get("status") == "skipped":
        _rec_x_search("skipped", str(result.get("reason") or ""))

    result["tweet_text"] = main_text
    result["reply_text"] = reply_text or ""
    result["standalone_no_reply"] = False
    result["editorial_style"] = "x_search_catcher"
    return result
