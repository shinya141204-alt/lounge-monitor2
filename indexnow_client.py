"""
indexnow_client.py - Bing / ChatGPT Search (OAI-SearchBot) 向け IndexNow 安全通知ヘルパー

設計原則（3社合意・スパム防止）:
1. 1分ごとの人数更新では絶対に呼び出さない（新規記事公開・月次/年末一次統計確定・重要構造改修時のみ明示実行）。
2. 許可リスト正規表現により公開インデックス対象URL（`https://aiseki-navi.com/...`）のみ受け付け、`/link/`・`/staff`・`/api/`・ドットセグメント・クエリ付きURLは物理遮断する。
3. テスト環境（`TESTING` / `DISABLE_SHEETS` / `DISABLE_SCHEDULER`）や `DISABLE_INDEXNOW=1` では外部通信を自動スキップし、送信成功（HTTP 200/202）後のURLのみ6時間重複送信を抑止する。
"""

import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

CANONICAL_HOST = "aiseki-navi.com"
CANONICAL_ORIGIN = f"https://{CANONICAL_HOST}"
DEFAULT_INDEXNOW_KEY = "9f4c2a8e71b54d30a6c1e8927b5f304d"
INDEXNOW_ENDPOINT = "https://api.indexnow.org/indexnow"

KEY_RE = re.compile(r"^[A-Za-z0-9-]{8,128}$")
_PUBLIC_PATH_RE = re.compile(
    r"^/(?:"
    r"$"
    r"|stats(?:/year-end-2026|/weekend-index|/monthly/[0-9]{4}-(?:0[1-9]|1[0-2]))?"
    r"|(?:store|guide|area)/[a-z0-9]+(?:-[a-z0-9]+)*"
    r"|columns|guide|areas|concierge|price-comparison|for-women|about"
    r"|oriental-lounge|ag|jis|asobibar"
    r")$"
)
_DEDUP_TTL_SEC = 6 * 3600.0
_MIN_BATCH_INTERVAL_SEC = 60.0

_lock = threading.Lock()
_recent_url_ts = {}  # url -> monotonic ts (recorded ONLY after HTTP 200/202)
_inflight_urls = set()
_last_batch_mono = 0.0


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_NO_REDIRECT_OPENER = urllib.request.build_opener(_NoRedirectHandler)


def is_valid_indexnow_key(cand: str) -> bool:
    return bool(cand and KEY_RE.fullmatch(cand))


def get_indexnow_key() -> str:
    """Return active IndexNow verification key (env INDEXNOW_KEY if valid, else DEFAULT_INDEXNOW_KEY)."""
    cand = (os.environ.get("INDEXNOW_KEY") or "").strip()
    if is_valid_indexnow_key(cand):
        return cand
    return DEFAULT_INDEXNOW_KEY


def get_indexnow_key_location() -> str:
    return f"{CANONICAL_ORIGIN}/{get_indexnow_key()}.txt"


def _is_testing_or_disabled() -> bool:
    for env_k in ("DISABLE_INDEXNOW", "TESTING", "DISABLE_SHEETS", "DISABLE_SCHEDULER"):
        if (os.environ.get(env_k) or "").strip().lower() in ("1", "true", "yes"):
            return True
    try:
        from flask import current_app, has_app_context
        if has_app_context() and bool(current_app.config.get("TESTING")):
            return True
    except Exception:
        pass
    return False


def sanitize_indexnow_urls(urls) -> list:
    """Filter and canonicalize public indexable URLs on aiseki-navi.com via strict allowlist (max 100 per batch)."""
    if not urls:
        return []
    if isinstance(urls, str):
        urls = [urls]
    cleaned = []
    seen = set()
    for raw in urls:
        u = str(raw or "").strip()
        if not u:
            continue
        if u.startswith("/"):
            u = f"{CANONICAL_ORIGIN}{u}"
        try:
            parsed = urllib.parse.urlsplit(u)
        except ValueError:
            continue
        if parsed.scheme != "https" or parsed.netloc != CANONICAL_HOST:
            continue
        if parsed.query or parsed.fragment:
            continue
        path = parsed.path or "/"
        if len(path) > 1 and path.endswith("/"):
            path = path.rstrip("/")
        if not _PUBLIC_PATH_RE.fullmatch(path):
            continue
        canon = f"{CANONICAL_ORIGIN}{path}"
        if canon not in seen:
            seen.add(canon)
            cleaned.append(canon)
        if len(cleaned) >= 100:
            break
    return cleaned


def reset_rate_limit_state_for_tests():
    global _last_batch_mono
    with _lock:
        _recent_url_ts.clear()
        _inflight_urls.clear()
        _last_batch_mono = 0.0


def notify_indexnow_urls(urls, *, dry_run: bool = False, force_network: bool = False, timeout: float = 4.0) -> dict:
    """Submit newly published or structurally updated canonical URLs to IndexNow safely."""
    global _last_batch_mono
    clean_urls = sanitize_indexnow_urls(urls)
    key = get_indexnow_key()
    key_loc = f"{CANONICAL_ORIGIN}/{key}.txt"
    if not clean_urls:
        return {"status": "skipped_empty", "url_count": 0, "urls": [], "key_location": key_loc}

    if dry_run:
        return {
            "status": "dry_run",
            "url_count": len(clean_urls),
            "urls": clean_urls,
            "key_location": key_loc,
        }

    if not force_network and _is_testing_or_disabled():
        return {
            "status": "disabled",
            "url_count": 0,
            "urls": [],
            "key_location": key_loc,
        }

    now_m = time.monotonic()
    with _lock:
        expired = [u for u, ts in _recent_url_ts.items() if (now_m - ts) >= _DEDUP_TTL_SEC]
        for u in expired:
            _recent_url_ts.pop(u, None)
        fresh_urls = [u for u in clean_urls if u not in _recent_url_ts and u not in _inflight_urls]
        if not fresh_urls:
            return {"status": "skipped_dedup", "url_count": 0, "urls": [], "key_location": key_loc}
        if _last_batch_mono > 0.0 and (now_m - _last_batch_mono) < _MIN_BATCH_INTERVAL_SEC:
            return {"status": "rate_limited", "url_count": 0, "urls": fresh_urls, "key_location": key_loc}
        _inflight_urls.update(fresh_urls)

    payload = {
        "host": CANONICAL_HOST,
        "key": key,
        "keyLocation": key_loc,
        "urlList": fresh_urls,
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        INDEXNOW_ENDPOINT,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "AisekiNavi-IndexNow/1.0 (+https://aiseki-navi.com)",
        },
    )
    try:
        with _NO_REDIRECT_OPENER.open(req, timeout=max(1.0, float(timeout))) as resp:
            code = int(getattr(resp, "status", 200) or 200)
        if code in (200, 202):
            sent_m = time.monotonic()
            with _lock:
                _last_batch_mono = sent_m
                for u in fresh_urls:
                    _recent_url_ts[u] = sent_m
        return {
            "status": "submitted" if code in (200, 202) else f"http_{code}",
            "http_status": code,
            "url_count": len(fresh_urls) if code in (200, 202) else 0,
            "urls": fresh_urls,
            "key_location": key_loc,
        }
    except urllib.error.HTTPError as err:
        logging.warning(f"[indexnow] HTTP {err.code} on batch ({len(fresh_urls)} urls)")
        return {
            "status": f"http_{err.code}",
            "http_status": int(err.code),
            "url_count": 0,
            "urls": fresh_urls,
            "key_location": key_loc,
        }
    except Exception as exc:
        logging.warning(f"[indexnow] submission error: {exc}")
        return {
            "status": "error",
            "error": str(exc),
            "url_count": 0,
            "urls": fresh_urls,
            "key_location": key_loc,
        }
    finally:
        with _lock:
            _inflight_urls.difference_update(fresh_urls)
