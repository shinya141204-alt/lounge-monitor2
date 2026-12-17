#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
audit_interactions_3ai.py - 相席ナビ「クリック無反応・2重発火・状態遷移バグ」Playwright自動操作トレース ＆ 3社AI並列監査ツール

使い方:
  1) Playwright実ブラウザ自動操作監査のみ（高速・CI/デプロイ前ゲート用）:
     python3 .agents/skills/editorial-ui-ux/scripts/audit_interactions_3ai.py
  2) Playwright自動操作トレース ＋ GPT-6.3 Astra × Claude 3社並列クロス監査（--cross）:
     python3 .agents/skills/editorial-ui-ux/scripts/audit_interactions_3ai.py --cross
"""

import argparse
import copy
import datetime
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

os.environ.setdefault("DISABLE_SHEETS", "1")
os.environ.setdefault("DISABLE_SCHEDULER", "1")

REPO_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO_ROOT))


def run_playwright_interaction_probe() -> dict:
    import app as app_module
    import store_master
    from playwright.sync_api import sync_playwright

    jst = datetime.timezone(datetime.timedelta(hours=9))
    now_str = datetime.datetime.now(jst).strftime("%Y-%m-%d %H:%M:%S")
    next_str = (datetime.datetime.now(jst) + datetime.timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M:%S")

    pairs = list(store_master.STORE_SLUGS.items())[:24]
    stores = []
    for idx, (raw_nm, sl) in enumerate(pairs):
        is_preopen = idx == 23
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

    app_module.app.config["TESTING"] = True
    client = app_module.app.test_client()
    with app_module.data_lock:
        app_module.latest_data["full_data"] = copy.deepcopy(stores)
        app_module.latest_data["top5"] = copy.deepcopy(stores[:5])
        app_module.latest_data["last_updated"] = now_str
        app_module.latest_data["status"] = "ok"
    app_module.clear_fast_http_caches()

    track_events = []
    steps = []
    dead_clicks = []
    js_errors = []
    base = "http://aiseki.local"

    def attach_router(context):
        def handle(route):
            u = urlsplit(route.request.url)
            if u.netloc != "aiseki.local":
                route.abort()
                return
            if u.path == "/api/track":
                try:
                    body = json.loads(route.request.post_data or "{}")
                except Exception:
                    body = {}
                track_events.append(body)
                route.fulfill(status=204, body=b"")
                return
            if u.path.startswith("/api/analysis/"):
                payload = {
                    "hourly": {str(h): 12 for h in range(24)},
                    "hourly_men": {str(h): 10 for h in range(24)},
                    "hourly_by_weekday": {d: {str(h): 12 for h in range(24)} for d in ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")},
                    "hourly_men_by_weekday": {d: {str(h): 10 for h in range(24)} for d in ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")},
                    "weekday": {},
                    "weekday_men": {},
                    "recent_trend": [],
                }
                route.fulfill(status=200, headers={"Content-Type": "application/json"}, body=json.dumps(payload))
                return
            path_qs = u.path + (("?" + u.query) if u.query else "")
            resp = client.open(path_qs, method=route.request.method)
            try:
                headers = {k: v for k, v in resp.headers.items() if k.lower() not in ("transfer-encoding", "content-encoding", "content-length")}
                route.fulfill(status=resp.status_code, headers=headers, body=resp.get_data())
            finally:
                resp.close()

        context.route("**/*", handle)

    def record_step(name: str, ok: bool, detail: dict):
        entry = {"step": name, "ok": bool(ok), "detail": detail}
        steps.append(entry)
        if not ok:
            dead_clicks.append(entry)

    with patch.object(app_module, "trigger_background_fetch_if_needed", lambda *a, **kw: None), \
         patch("logger.get_client", return_value=None):
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                # 1. PC 1440x900
                ctx = browser.new_context(viewport={"width": 1440, "height": 900}, service_workers="block")
                attach_router(ctx)
                page = ctx.new_page()
                page.on("pageerror", lambda err: js_errors.append(f"PC pageerror: {err}"))
                page.goto(base + "/", wait_until="domcontentloaded")
                page.add_style_tag(content="*, *::before, *::after { transition: none !important; animation: none !important; }")
                page.wait_for_timeout(180)

                cards = page.locator("#ranking-list .ranking-item[data-store]")
                s1 = cards.nth(1).get_attribute("data-store")
                s2 = cards.nth(2).get_attribute("data-store")
                s_deferred = page.evaluate("window.lastData.ranking[21].name")

                page.locator(f'#ranking-list .ranking-item[data-store="{s1}"] .pin-btn').click()
                page.locator(f'#ranking-list .ranking-item[data-store="{s2}"] .pin-btn').click()
                pin_cnt = page.locator("#pinned-list .ranking-item[data-store]").count()
                record_step("pc_pin_register_2_stores", pin_cnt == 2, {"pinned_count": pin_cnt, "s1": s1, "s2": s2})

                track_events.clear()
                page.wait_for_timeout(60)
                page.locator(f'#pinned-list .ranking-item[data-store="{s1}"]').click()
                page.wait_for_timeout(80)
                s1_sel = page.locator(f'#pinned-list .ranking-item[data-store="{s1}"]').evaluate("el => el.classList.contains('is-inspector-selected')")
                open_hits = len([e for e in track_events if e.get("event") == "store_open"])
                record_step("pc_click_favorite_switches_inspector_once", s1_sel and open_hits == 1, {"selected": s1_sel, "store_open_hits": open_hits})

                page.evaluate(f"""() => {{
                    const nextData = JSON.parse(JSON.stringify(window.lastData));
                    nextData.timestamp = {json.dumps(next_str)};
                    window.lastData = nextData;
                    updateUI(nextData);
                }}""")
                s1_still = page.locator(f'#pinned-list .ranking-item[data-store="{s1}"]').evaluate("el => el.classList.contains('is-inspector-selected')")
                record_step("pc_favorite_selection_survives_60s_poll", s1_still, {"selected_after_poll": s1_still})

                page.wait_for_timeout(60)
                page.locator(f'#pinned-list .ranking-item[data-store="{s1}"]').click()
                page.wait_for_timeout(80)
                modal_open = not page.locator("#analysis-modal").evaluate("el => el.classList.contains('hidden')")
                record_step("pc_second_click_selected_favorite_opens_modal", modal_open, {"modal_open": modal_open})
                if modal_open:
                    page.locator("#analysis-modal .close-btn-pill").click()
                    page.wait_for_timeout(60)

                page.locator('.audience-pill-btn[data-audience="women"]').click()
                women_on = page.evaluate("document.body.classList.contains('audience-women')")
                page.locator('.audience-pill-btn[data-audience="men"]').click()
                record_step("pc_audience_toggle_responds", women_on, {"women_mode_activated": women_on})

                page.evaluate(f"localStorage.setItem('olg_pinned_stores', JSON.stringify([{json.dumps(s1)}, {json.dumps(s_deferred)}]))")
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(180)
                track_events.clear()
                page.locator(f'#pinned-list .ranking-item[data-store="{s_deferred}"]').click()
                page.wait_for_timeout(80)
                def_sel = page.locator(f'#pinned-list .ranking-item[data-store="{s_deferred}"]').evaluate("el => el.classList.contains('is-inspector-selected')")
                def_hits = len([e for e in track_events if e.get("event") == "store_open"])
                record_step("pc_ssr_deferred_favorite_click_once", def_sel and def_hits == 1, {"selected": def_sel, "store_open_hits": def_hits})
                ctx.close()

                # 2. Mobile 390x844
                ctx_m = browser.new_context(viewport={"width": 390, "height": 844}, service_workers="block")
                attach_router(ctx_m)
                mp = ctx_m.new_page()
                mp.on("pageerror", lambda err: js_errors.append(f"Mobile pageerror: {err}"))
                mp.goto(base + "/", wait_until="domcontentloaded")
                mp.add_style_tag(content="*, *::before, *::after { transition: none !important; animation: none !important; }")
                mp.wait_for_timeout(150)
                ms1 = mp.locator("#ranking-list .ranking-item[data-store]").nth(1).get_attribute("data-store")
                mp.locator(f'#ranking-list .ranking-item[data-store="{ms1}"] .pin-btn').click()
                mp.wait_for_timeout(60)
                mp.locator(f'#pinned-list .ranking-item[data-store="{ms1}"]').click()
                mp.wait_for_timeout(100)
                m_open = not mp.locator("#analysis-modal").evaluate("el => el.classList.contains('hidden')")
                record_step("mobile_favorite_tap_opens_bottom_sheet", m_open, {"modal_open": m_open})
                ctx_m.close()
            finally:
                browser.close()

    return {
        "checked_at": now_str,
        "all_ok": len(dead_clicks) == 0 and len(js_errors) == 0,
        "steps_total": len(steps),
        "dead_clicks": dead_clicks,
        "js_errors": js_errors,
        "steps": steps,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Playwright stateful UI interaction probe + optional 3-company cross-audit")
    parser.add_argument("--cross", action="store_true", help="Also run GPT-6.3 Astra || Claude cross-audit on the interaction trace & handlers")
    parser.add_argument("--out", default=str(REPO_ROOT / ".agents" / "reports" / "ui_interactions_latest.json"))
    args = parser.parse_args()

    report = run_playwright_interaction_probe()
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[audit_interactions_3ai] steps={report['steps_total']} all_ok={report['all_ok']} saved={out_path}")
    for st in report["steps"]:
        mark = "OK" if st["ok"] else "NG"
        print(f"  [{mark}] {st['step']}: {st['detail']}")
    if report["js_errors"]:
        print(f"  [NG] js_errors: {report['js_errors']}")

    if not report["all_ok"]:
        return 1

    if args.cross:
        gpt_script = REPO_ROOT / ".agents" / "skills" / "gpt-review" / "scripts" / "run_gpt_review.py"
        cmd = [
            sys.executable,
            str(gpt_script),
            "--mode", "code",
            "--cross", "--fast",
            "--git-diff",
            "--files", str(out_path),
            "--prompt", "Playwright自動操作プローブ結果JSONと直近Git差分から、PC/スマホのクリック無反応・2重発火・状態巻き戻りの残存リスクがないか3社クロス点検してください。",
        ]
        rc = subprocess.call(cmd, cwd=str(REPO_ROOT))
        return rc

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
