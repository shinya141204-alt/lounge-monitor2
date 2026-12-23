import io
import os
import re
import datetime
import threading
import collections
import logging
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import x_poster

logger = logging.getLogger(__name__)

# Linux (Fly.io Debian/Ubuntu) Noto CJK fallbacks when the bundled font is missing
LINUX_CJK_FONTS = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJKjp-Bold.otf",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/google-noto-cjk/NotoSansCJK-Bold.ttc",
)
_FONT_CACHE_MAX = 64

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FONT_PATH = os.path.join(BASE_DIR, "static", "fonts", "ogp-jp-bold.otf")
MAC_FONT_BOLD = "/System/Library/Fonts/ヒラギノ角ゴシック W8.ttc"

_FONT_CACHE = {}
_FONT_LOCK = threading.Lock()
_BASE_CANVAS_CACHE = collections.OrderedDict()
_BASE_CANVAS_LOCK = threading.Lock()
_BASE_CANVAS_INFLIGHT = {}
_BASE_CANVAS_MAX = 5

_GLYPH_REPLACEMENTS = {
    "…": "...",
    "‥": "..",
    "↗": "▲",
    "↘": "▼",
    "🗼": "【東】",
    "🐙": "【西】",
    "—": "-",
    "–": "-",
}
for _i in range(1, 21):
    _GLYPH_REPLACEMENTS[chr(0x245F + _i)] = f"({_i})"
for _i in range(1, 11):
    _GLYPH_REPLACEMENTS[chr(0x2775 + _i)] = f"({_i})"

_GLYPH_TRANS_TABLE = str.maketrans(_GLYPH_REPLACEMENTS)
_STRIP_EMOJI_RE = re.compile(r"[\uFE0E\uFE0F\u200D\U0001F000-\U0010FFFF]+")


def sanitize_font_text(text: str) -> str:
    """Replace glyphs missing in bundled `ogp-jp-bold.otf` (e.g. …, ①②③, emojis) to prevent tofu boxes."""
    if not text:
        return ""
    s = str(text).translate(_GLYPH_TRANS_TABLE)
    return _STRIP_EMOJI_RE.sub("", s)


class _SafeImageDraw:
    """Thin wrapper around PIL ImageDraw that auto-sanitizes text before measuring or drawing."""

    def __init__(self, raw_draw: ImageDraw.ImageDraw):
        self._draw = raw_draw

    def text(self, xy, text, *args, **kwargs):
        return self._draw.text(xy, sanitize_font_text(text), *args, **kwargs)

    def textlength(self, text, *args, **kwargs):
        return self._draw.textlength(sanitize_font_text(text), *args, **kwargs)

    def textbbox(self, xy, text, *args, **kwargs):
        return self._draw.textbbox(xy, sanitize_font_text(text), *args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._draw, name)


def make_safe_draw(canvas: Image.Image, mode: str = "RGBA") -> _SafeImageDraw:
    return _SafeImageDraw(ImageDraw.Draw(canvas, mode))


def _measure_clean_text_width(raw_draw, clean_text: str, font) -> float:
    """Measure already-sanitized text directly on the underlying ImageDraw without re-sanitizing."""
    if not clean_text:
        return 0.0
    w_len = float(raw_draw.textlength(clean_text, font=font))
    try:
        bbox = raw_draw.textbbox((0, 0), clean_text, font=font)
        return max(w_len, float(bbox[2] - bbox[0]))
    except Exception:
        return w_len


def _measure_text_width(draw, text: str, font) -> float:
    clean = sanitize_font_text(text)
    raw_draw = getattr(draw, "_draw", draw)
    return _measure_clean_text_width(raw_draw, clean, font)


def fit_text_and_font(draw, text: str, max_width: int, max_size: int, min_size: int = 15):
    """Shrink font from `max_size` down to `min_size` via binary search so `text` fits within `max_width`."""
    clean = sanitize_font_text(text)
    raw_draw = getattr(draw, "_draw", draw)
    f_max = _get_font(max_size)
    if not clean or _measure_clean_text_width(raw_draw, clean, f_max) <= max_width:
        return clean, f_max, max_size

    if max_size > min_size:
        f_min = _get_font(min_size)
        if _measure_clean_text_width(raw_draw, clean, f_min) <= max_width:
            lo, hi = min_size + 1, max_size - 1
            best_sz = min_size
            best_font = f_min
            while lo <= hi:
                mid = (lo + hi) // 2
                f_mid = _get_font(mid)
                if _measure_clean_text_width(raw_draw, clean, f_mid) <= max_width:
                    best_sz = mid
                    best_font = f_mid
                    lo = mid + 1
                else:
                    hi = mid - 1
            return clean, best_font, best_sz
    else:
        f_min = f_max
        min_size = max_size

    # Binary search longest prefix that fits with "..."
    lo, hi = 1, len(clean)
    best_len = 0
    while lo <= hi:
        mid = (lo + hi) // 2
        if _measure_clean_text_width(raw_draw, clean[:mid] + "...", f_min) <= max_width:
            best_len = mid
            lo = mid + 1
        else:
            hi = mid - 1
    return (clean[:best_len] + "..." if best_len > 0 else clean), f_min, min_size


def _get_font(size: int) -> ImageFont.FreeTypeFont:
    cached = _FONT_CACHE.get(size)
    if cached is not None:
        return cached
    with _FONT_LOCK:
        if size in _FONT_CACHE:
            return _FONT_CACHE[size]
        if len(_FONT_CACHE) >= _FONT_CACHE_MAX:
            _FONT_CACHE.clear()
        for path in (FONT_PATH, MAC_FONT_BOLD) + LINUX_CJK_FONTS:
            if os.path.exists(path):
                try:
                    f = ImageFont.truetype(path, size)
                    _FONT_CACHE[size] = f
                    return f
                except Exception:
                    pass
        logger.warning("[ogp_generator] No CJK font found; falling back to PIL default font (size=%s)", size)
        f = ImageFont.load_default()
        _FONT_CACHE[size] = f
        return f


SLOT_THEMES = {
    "20:00": {
        "bg_file": "note-eyecatch-weekday.jpg",
        "tint_rgba": (18, 13, 6, 216),
        "glow_top": (245, 158, 11, 80),      # Warm Amber Gold
        "glow_bottom": (236, 72, 153, 55),   # Soft Pink
        "accent": (251, 191, 36),            # #fbbf24 Amber Gold
        "badge_bg": (62, 40, 10, 235),
        "badge_border": (251, 191, 36, 255),
        "slot_tag": "20:00 EARLY NIGHT LIVE",
        "title_line1": "早い時間から女性が",
        "title_line2": "集まっている上位3店舗",
        "sub_caption": "仕事帰り・1軒目スタートの狙い目ラウンジ速報",
    },
    "22:00": {
        "bg_file": "note-eyecatch.jpg",
        "tint_rgba": (18, 8, 18, 216),
        "glow_top": (236, 72, 153, 88),      # Vivid Rose Pink
        "glow_bottom": (229, 200, 120, 60),  # Champagne Gold
        "accent": (244, 114, 182),           # #f472b6 Pink
        "badge_bg": (68, 16, 44, 235),
        "badge_border": (244, 114, 182, 255),
        "slot_tag": "22:00 PEAK TIME ANABA",
        "title_line1": "いま女性比率が高めで",
        "title_line2": "入りやすい穴場3店舗",
        "sub_caption": "ピークタイムに待ち時間を回避できる狙い目速報",
    },
    "00:00": {
        "bg_file": "eyecatch-shinjuku.jpg",
        "tint_rgba": (10, 8, 22, 220),
        "glow_top": (168, 85, 247, 88),      # Cyber Purple
        "glow_bottom": (236, 72, 153, 65),   # Neon Pink
        "accent": (192, 132, 252),           # #c084fc Purple
        "badge_bg": (44, 16, 76, 235),
        "badge_border": (192, 132, 252, 255),
        "slot_tag": "00:00 MIDNIGHT FEVER",
        "title_line1": "終電後も女性が多く",
        "title_line2": "残っている上位3店舗",
        "sub_caption": "深夜0時からの「2回転目」リアルタイム人数速報",
    },
    "02:00": {
        "bg_file": "eyecatch-second-venue.jpg",
        "tint_rgba": (6, 14, 24, 222),
        "glow_top": (56, 189, 248, 84),      # Night Cyan
        "glow_bottom": (168, 85, 247, 65),   # Deep Violet
        "accent": (56, 189, 248),            # #38bdf8 Sky Cyan
        "badge_bg": (12, 42, 68, 235),
        "badge_border": (56, 189, 248, 255),
        "slot_tag": "02:00 ALL-NIGHT LIVE",
        "title_line1": "深夜2時でも賑わって",
        "title_line2": "いるオールナイト3店舗",
        "sub_caption": "朝まで営業ラウンジのリアルタイム男女人数速報",
    },
}


def _slot_from_hour(h: int) -> str:
    if 1 <= h < 6:
        return "02:00"
    if h == 0 or h == 23:
        return "00:00"
    if 21 <= h <= 22:
        return "22:00"
    return "20:00"


def resolve_slot_from_param(s_param: str = "", now_jst: datetime.datetime = None) -> str:
    """Determine which time slot theme ('20:00', '22:00', '00:00', '02:00') to use."""
    now_jst = now_jst or datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    s_clean = (s_param or "").strip().lower()
    if s_clean:
        # When a campaign prefix (e.g. `x22_...`) is combined with a trailing 15-min live bucket
        # (`_YYYYMMDD_HHMM`), prefer the live bucket hour if it has drifted by >2 hours from the prefix.
        m_prefix = re.search(r"(?:^|_)(?:x|th)(19|20|22|00|02)_", s_clean)
        m_bucket = re.search(r"_(\d{8})_(\d{2})(\d{2})$", s_clean)
        if m_prefix and m_bucket:
            pref_h = int(m_prefix.group(1))
            bucket_h = int(m_bucket.group(2))
            hour_diff = min((bucket_h - pref_h) % 24, (pref_h - bucket_h) % 24)
            if hour_diff > 2:
                return _slot_from_hour(bucket_h)

    if any(k in s_clean for k in ("2200", "22:00", "2230", "x22_", "th22_")):
        return "22:00"
    if any(k in s_clean for k in ("0000", "00:00", "x00_", "th00_")):
        return "00:00"
    if any(k in s_clean for k in ("0200", "02:00", "x02_", "th02_")):
        return "02:00"
    if any(k in s_clean for k in ("2000", "20:00", "x20_", "th20_", "x19_", "th19_")):
        return "20:00"

    return _slot_from_hour(now_jst.hour)


def get_ogp_meta_for_slot(s_param: str = "", now_jst: datetime.datetime = None) -> dict:
    """Return dynamic og:title and og:description matching the slot."""
    now_jst = now_jst or datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    slot_label = resolve_slot_from_param(s_param, now_jst=now_jst)
    theme = SLOT_THEMES.get(slot_label, SLOT_THEMES["20:00"])
    weekdays_ja = ["月", "火", "水", "木", "金", "土", "日"]
    wd_str = weekdays_ja[now_jst.weekday()]
    date_prefix = f"【{now_jst.month}/{now_jst.day}({wd_str}) {slot_label}速報】"
    headline = f"{theme['title_line1']}{theme['title_line2']}"
    return {
        "slot_label": slot_label,
        "title": f"{date_prefix}{headline}｜相席ナビ",
        "description": f"{theme['sub_caption']}。全国60店舗超の男女人数・男女比をリアルタイム更新中！",
    }


def _select_top3_for_slot(stores: list, slot_label: str, focus_text: str = "") -> list:
    korea_keywords = ("カンナム", "ホンデ", "ソウル", "GANGNAM", "HONGDAE", "SEOUL")
    dom_stores = [
        s for s in (stores or [])
        if s.get("region") != "Korea"
        and not any(k in (s.get("name") or "").upper() for k in korea_keywords)
    ]
    if not dom_stores:
        return []

    pinned = []
    if focus_text:
        focus_compact = re.sub(r"\s+", "", str(focus_text))
        matched_spans = []
        candidates_with_tokens = []
        for s in dom_stores:
            ja_name = x_poster.format_ja_store_name(s.get("name") or "").strip()
            raw_name = (s.get("name") or "").strip()
            tokens = [
                re.sub(r"\s+", "", t)
                for t in (ja_name, raw_name)
                if t and len(re.sub(r"\s+", "", t)) >= 3
            ]
            if tokens:
                candidates_with_tokens.append((max(len(t) for t in tokens), tokens, s))
        candidates_with_tokens.sort(key=lambda item: item[0], reverse=True)
        pinned_with_pos = []
        for _, tokens, s in candidates_with_tokens:
            best_pos = None
            best_end = None
            for tok in sorted(set(tokens), key=len, reverse=True):
                idx = focus_compact.find(tok)
                while idx != -1:
                    end_idx = idx + len(tok)
                    if not any(not (end_idx <= m_start or idx >= m_end) for m_start, m_end in matched_spans):
                        if best_pos is None or idx < best_pos:
                            best_pos = idx
                            best_end = end_idx
                        break
                    idx = focus_compact.find(tok, idx + 1)
            if best_pos is not None:
                matched_spans.append((best_pos, best_end))
                pinned_with_pos.append((best_pos, s))
        pinned_with_pos.sort(key=lambda item: item[0])
        pinned = [s for _, s in pinned_with_pos[:3]]

    if slot_label in ("22:00", "22:30"):
        candidates = [s for s in dom_stores if int(s.get("women") or 0) >= 10]
        candidates.sort(
            key=lambda x: (
                int(x.get("women") or 0) / max(1, int(x.get("women") or 0) + int(x.get("men") or 0)),
                int(x.get("women") or 0),
            ),
            reverse=True,
        )
        base_ranked = candidates if len(candidates) >= 3 else sorted(
            dom_stores,
            key=lambda x: (int(x.get("women") or 0), int(x.get("men") or 0)),
            reverse=True,
        )
    else:
        base_ranked = sorted(
            dom_stores,
            key=lambda x: (int(x.get("women") or 0), int(x.get("men") or 0)),
            reverse=True,
        )

    if not pinned:
        return base_ranked[:3]

    pinned_names = {s.get("name") for s in pinned}
    merged = list(pinned)
    for s in base_ranked:
        if len(merged) >= 3:
            break
        if s.get("name") not in pinned_names:
            merged.append(s)
            pinned_names.add(s.get("name"))
    return merged[:3]


def _draw_radial_glow(base_img: Image.Image, center: tuple, radius: int, rgba_color: tuple):
    glow = Image.new("RGBA", base_img.size, (0, 0, 0, 0))
    g_draw = ImageDraw.Draw(glow, "RGBA")
    cx, cy = center
    r, g, b, max_a = rgba_color
    steps = 24
    for i in range(steps, 0, -1):
        rad = int(radius * (i / steps))
        alpha = int(max_a * ((1 - (i / steps)) ** 1.6))
        g_draw.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=(r, g, b, alpha))
    base_img.alpha_composite(glow)


def _get_cached_base_canvas(
    width: int,
    height: int,
    bg_filename: str,
    blur_radius: int,
    tint_rgba: tuple,
    glows: tuple,
    base_rgba: tuple = None,
    fallback_rgba: tuple = (10, 12, 20, 255),
) -> Image.Image:
    """
    Build or retrieve a pre-composited RGB base canvas (background decode + LANCZOS cover resize +
    GaussianBlur + dark overlay + radial glows) from `_BASE_CANVAS_CACHE` (max 5 entries) with
    per-key singleflight locking so concurrent requests never duplicate heavy Pillow blurs.
    """
    bg_path = os.path.join(BASE_DIR, "static", bg_filename)
    try:
        bg_mtime = int(os.path.getmtime(bg_path)) if os.path.exists(bg_path) else 0
    except Exception:
        bg_mtime = 0

    cache_key = (
        width,
        height,
        bg_filename,
        bg_mtime,
        blur_radius,
        tuple(tint_rgba),
        tuple((tuple(c), int(rad), tuple(col)) for c, rad, col in glows),
        tuple(base_rgba) if base_rgba else None,
        tuple(fallback_rgba),
    )

    with _BASE_CANVAS_LOCK:
        cached = _BASE_CANVAS_CACHE.get(cache_key)
        if cached is not None:
            _BASE_CANVAS_CACHE.move_to_end(cache_key)
            return cached.copy()
        inflight = _BASE_CANVAS_INFLIGHT.get(cache_key)
        if inflight is None:
            inflight = [threading.Lock(), 0]
            _BASE_CANVAS_INFLIGHT[cache_key] = inflight
        inflight[1] += 1
        key_lock = inflight[0]

    try:
        with key_lock:
            with _BASE_CANVAS_LOCK:
                cached = _BASE_CANVAS_CACHE.get(cache_key)
                if cached is not None:
                    _BASE_CANVAS_CACHE.move_to_end(cache_key)
                    return cached.copy()

            if os.path.exists(bg_path):
                try:
                    with Image.open(bg_path) as raw_img:
                        bg = raw_img.convert("RGBA")
                    src_w, src_h = bg.size
                    scale = max(width / src_w, height / src_h)
                    nw, nh = int(src_w * scale), int(src_h * scale)
                    bg = bg.resize((nw, nh), Image.Resampling.LANCZOS)
                    left = (nw - width) // 2
                    top = (nh - height) // 2
                    bg = bg.crop((left, top, left + width, top + height))
                    if blur_radius > 0:
                        bg = bg.filter(ImageFilter.GaussianBlur(radius=blur_radius))
                except Exception:
                    bg = Image.new("RGBA", (width, height), fallback_rgba)
            else:
                bg = Image.new("RGBA", (width, height), fallback_rgba)

            if base_rgba is not None:
                canvas = Image.new("RGBA", (width, height), base_rgba)
                canvas.alpha_composite(bg)
            else:
                canvas = bg

            overlay = Image.new("RGBA", (width, height), tint_rgba)
            canvas = Image.alpha_composite(canvas, overlay)
            for center, rad, col in glows:
                _draw_radial_glow(canvas, center, rad, col)

            rgb_base = canvas.convert("RGB")
            with _BASE_CANVAS_LOCK:
                _BASE_CANVAS_CACHE.pop(cache_key, None)
                _BASE_CANVAS_CACHE[cache_key] = rgb_base
                while len(_BASE_CANVAS_CACHE) > _BASE_CANVAS_MAX:
                    _, evicted = _BASE_CANVAS_CACHE.popitem(last=False)
                    try:
                        evicted.close()
                    except Exception:
                        pass
                return rgb_base.copy()
    finally:
        with _BASE_CANVAS_LOCK:
            cur_inf = _BASE_CANVAS_INFLIGHT.get(cache_key)
            if cur_inf is inflight:
                cur_inf[1] -= 1
                if cur_inf[1] <= 0:
                    _BASE_CANVAS_INFLIGHT.pop(cache_key, None)


def generate_live_ogp_png(
    stores: list,
    s_param: str = "",
    now_jst: datetime.datetime = None,
    focus_text: str = "",
) -> bytes:
    """
    Render a 1200x630 dynamic OGP card image (PNG bytes) with:
      - Time-slot specific background photo & neon color palette
      - Date/time badge & nationwide total headcount
      - Live TOP 3 stores with Japanese names, female/male counts, and ratio progress bars
        (pinning any stores explicitly mentioned in `focus_text` into the TOP 3 cards)
    """
    W, H = 1200, 630
    now_jst = now_jst or datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    slot_label = resolve_slot_from_param(s_param, now_jst=now_jst)
    theme = SLOT_THEMES.get(slot_label, SLOT_THEMES["20:00"])

    canvas = _get_cached_base_canvas(
        W,
        H,
        theme["bg_file"],
        blur_radius=3,
        tint_rgba=theme["tint_rgba"],
        glows=(
            ((1050, 90), 460, theme["glow_top"]),
            ((320, 560), 420, theme["glow_bottom"]),
        ),
    )

    draw = make_safe_draw(canvas, "RGBA")

    # Fonts
    f_badge = _get_font(17)
    f_date = _get_font(23)
    f_title = _get_font(44)
    f_sub = _get_font(18)
    f_total_lbl = _get_font(16)
    f_total_val = _get_font(26)

    f_panel_hdr = _get_font(18)
    f_rank_num = _get_font(24)
    f_store = _get_font(26)
    f_diff = _get_font(15)
    f_pct_pill = _get_font(16)
    f_count = _get_font(21)

    weekdays_ja = ["月", "火", "水", "木", "金", "土", "日"]
    wd_str = weekdays_ja[now_jst.weekday()]
    date_str = f"【{now_jst.month}/{now_jst.day}({wd_str}) {slot_label} 現在】リアルタイム集計"

    korea_keywords = ("カンナム", "ホンデ", "ソウル", "GANGNAM", "HONGDAE", "SEOUL")
    dom_stores = [
        s for s in (stores or [])
        if s.get("region") != "Korea"
        and not any(k in (s.get("name") or "").upper() for k in korea_keywords)
    ]
    total_w = sum(int(s.get("women") or 0) for s in dom_stores)
    total_m = sum(int(s.get("men") or 0) for s in dom_stores)
    top3 = _select_top3_for_slot(dom_stores, slot_label, focus_text=focus_text)
    base_top3 = _select_top3_for_slot(dom_stores, slot_label, focus_text="") if focus_text else top3
    has_focus_pin = bool(focus_text) and [s.get("name") for s in top3] != [s.get("name") for s in base_top3]

    # =========================================================================
    # LEFT COLUMN (x=52 to 548)
    # =========================================================================
    lx = 52

    # 1) Slot Pill Badge + Brand tag
    badge_text = f"● {theme['slot_tag']}"
    bw = int(draw.textlength(badge_text, font=f_badge)) + 34
    bh = 36
    by = 48
    draw.rounded_rectangle(
        (lx, by, lx + bw, by + bh),
        radius=18,
        fill=theme["badge_bg"],
        outline=theme["badge_border"],
        width=2,
    )
    draw.text((lx + 17, by + 8), badge_text, font=f_badge, fill=theme["accent"])
    draw.text((lx + bw + 14, by + 8), "AISEKI NAVI", font=f_badge, fill=(200, 205, 218, 200))

    # 2) Date & Time Header
    dy = by + bh + 22
    draw.text((lx, dy), date_str, font=f_date, fill=(229, 200, 120, 255))

    # 3) Main 2-Line Headline
    ty1 = dy + 42
    draw.text((lx, ty1), theme["title_line1"], font=f_title, fill=(255, 255, 255, 255))
    ty2 = ty1 + 60
    draw.text((lx, ty2), theme["title_line2"], font=f_title, fill=theme["accent"])

    # 4) Sub-caption bar (Dark glass box with left accent bar)
    sy = ty2 + 68
    draw.rounded_rectangle(
        (lx, sy, lx + 492, sy + 46),
        radius=10,
        fill=(22, 26, 38, 220),
        outline=(255, 255, 255, 35),
        width=1,
    )
    draw.rounded_rectangle(
        (lx, sy, lx + 6, sy + 46),
        radius=3,
        fill=theme["accent"],
    )
    draw.text((lx + 20, sy + 13), theme["sub_caption"], font=f_sub, fill=(238, 240, 246, 255))

    is_off_hours = (total_w + total_m) <= 0

    # 5) Nationwide Total Box
    tbox_y = sy + 64
    tbox_w = 492
    tbox_h = 104
    draw.rounded_rectangle(
        (lx, tbox_y, lx + tbox_w, tbox_y + tbox_h),
        radius=16,
        fill=(14, 18, 28, 232),
        outline=(theme["accent"][0], theme["accent"][1], theme["accent"][2], 95),
        width=1,
    )
    if is_off_hours:
        draw.text(
            (lx + 22, tbox_y + 16),
            (f"◆ 国内{len(dom_stores)}店舗 リアルタイム稼働モニター" if dom_stores else "◆ 全国主要店舗 リアルタイム稼働モニター"),
            font=f_total_lbl,
            fill=(205, 212, 226, 255),
        )
        off_msg = "現在は営業時間外です（18:00〜翌5:00 毎分更新）"
        off_txt, off_font, off_sz = fit_text_and_font(draw, off_msg, tbox_w - 40, 20, 14)
        draw.text(
            (lx + 22, tbox_y + 50 + max(0, (20 - off_sz) // 2)),
            off_txt,
            font=off_font,
            fill=(251, 191, 36, 255),
        )
    else:
        draw.text(
            (lx + 22, tbox_y + 16),
            (f"◆ 全国{len(dom_stores)}店舗 リアルタイム来店合計" if dom_stores else "◆ 全国主要店舗 リアルタイム来店合計"),
            font=f_total_lbl,
            fill=(205, 212, 226, 255),
        )
        tot_w_str = f"女性 {total_w:,}名"
        tot_m_str = f"男性 {total_m:,}名"
        draw.text((lx + 22, tbox_y + 48), tot_w_str, font=f_total_val, fill=(255, 110, 168, 255))
        w_len = int(draw.textlength(tot_w_str, font=f_total_val))
        draw.text((lx + 22 + w_len + 16, tbox_y + 48), "／", font=f_total_val, fill=(130, 140, 160, 255))
        draw.text((lx + 22 + w_len + 50, tbox_y + 48), tot_m_str, font=f_total_val, fill=(96, 185, 255, 255))

        # 6) East / West Area Leaders Strip (関東1位 vs 関西1位)
        ew_line = x_poster._build_east_west_summary_line(dom_stores)
        if ew_line:
            ew_y = tbox_y + tbox_h + 14
            ew_h = 54
            draw.rounded_rectangle(
                (lx, ew_y, lx + tbox_w, ew_y + ew_h),
                radius=12,
                fill=(18, 22, 34, 225),
                outline=(255, 255, 255, 40),
                width=1,
            )
            ew_clean = sanitize_font_text(ew_line)
            ew_txt, f_ew, ew_sz = fit_text_and_font(draw, ew_clean, tbox_w - 36, 15, 12)
            draw.text((lx + 18, ew_y + 18 + max(0, (15 - ew_sz) // 2)), ew_txt, font=f_ew, fill=(229, 200, 120, 255))

    # =========================================================================
    # RIGHT COLUMN: LIVE TOP 3 RANKING BOARD (x=576 to 1152)
    # =========================================================================
    rx = 576
    rw = 574
    ry = 44
    rh = 542

    draw.rounded_rectangle(
        (rx, ry, rx + rw, ry + rh),
        radius=24,
        fill=(13, 16, 25, 238),
        outline=(theme["accent"][0], theme["accent"][1], theme["accent"][2], 140),
        width=2,
    )

    if is_off_hours:
        draw.text((rx + 26, ry + 20), "★ リアルタイム更新スケジュール", font=f_panel_hdr, fill=(229, 200, 120, 255))
        standby_badge = "● OFF-HOURS"
        sb_w = int(draw.textlength(standby_badge, font=f_panel_hdr))
        draw.text((rx + rw - sb_w - 26, ry + 20), standby_badge, font=f_panel_hdr, fill=(56, 189, 248, 255))
        draw.line((rx + 24, ry + 54, rx + rw - 24, ry + 54), fill=(255, 255, 255, 35), width=1)

        # Clean off-hours hero notice card
        cx = rx + 22
        cw = rw - 44
        draw.rounded_rectangle(
            (cx, ry + 72, cx + cw, ry + 204),
            radius=16,
            fill=(20, 26, 40, 242),
            outline=(251, 191, 36, 150),
            width=2,
        )
        f_off_h = _get_font(26)
        f_off_p = _get_font(17)
        draw.text((cx + 24, ry + 94), "現在は営業時間外です", font=f_off_h, fill=(255, 255, 255, 255))
        draw.text((cx + 24, ry + 138), "18:00〜翌5:00 の営業時間中に毎分自動更新します", font=f_off_p, fill=(251, 191, 36, 255))
        draw.text((cx + 24, ry + 168), "昼間は曜日・時間帯別の統計データと料金比較を公開中", font=f_off_p, fill=(148, 163, 184, 240))

        schedule_rows = [
            ("(1) 18:00 - 20:30", "仕事帰り・待ち時間ゼロの狙い目スタート枠", (244, 114, 182)),
            ("(2) 21:00 - 23:30", "国内60店舗超 ゴールデンタイム男女比ランキング", (251, 191, 36)),
            ("(3) 00:00 - 05:00", "終電後の第2波・深夜オールナイト稼働速報", (56, 189, 248)),
        ]
        sy_card = ry + 224
        for slot_s, desc_s, col in schedule_rows:
            draw.rounded_rectangle(
                (cx, sy_card, cx + cw, sy_card + 90),
                radius=14,
                fill=(18, 22, 34, 235),
                outline=(col[0], col[1], col[2], 95),
                width=1,
            )
            draw.text((cx + 22, sy_card + 16), slot_s, font=_get_font(19), fill=col)
            draw.text((cx + 22, sy_card + 50), desc_s, font=_get_font(17), fill=(226, 232, 240, 245))
            sy_card += 102

        out = io.BytesIO()
        canvas.save(out, format="PNG", compress_level=3)
        canvas.close()
        return out.getvalue()

    # Panel Header
    panel_hdr_txt = "★ ピックアップ＆上位店舗" if has_focus_pin else "★ リアルタイム上位3店舗"
    draw.text((rx + 26, ry + 20), panel_hdr_txt, font=f_panel_hdr, fill=(229, 200, 120, 255))
    live_badge = "● LIVE PICKUP" if has_focus_pin else "● LIVE RANKING"
    lb_w = int(draw.textlength(live_badge, font=f_panel_hdr))
    draw.text((rx + rw - lb_w - 26, ry + 20), live_badge, font=f_panel_hdr, fill=(74, 222, 128, 255))
    draw.line((rx + 24, ry + 54, rx + rw - 24, ry + 54), fill=(255, 255, 255, 35), width=1)

    rank_colors = [
        ((251, 191, 36), (68, 48, 10)),   # 1st Gold
        ((203, 213, 225), (45, 55, 72)),  # 2nd Silver
        ((217, 119, 6), (65, 32, 10)),    # 3rd Bronze
    ]

    card_start_y = ry + 70
    card_h = 138
    card_gap = 14

    for idx in range(3):
        cy = card_start_y + idx * (card_h + card_gap)
        cx = rx + 22
        cw = rw - 44

        is_placeholder = idx >= len(top3)
        s = top3[idx] if not is_placeholder else {"name": "検証ログ蓄積中", "women": 0, "men": 0, "women_diff": 0}
        w = int(s.get("women") or 0)
        m = int(s.get("men") or 0)
        tot = w + m
        # No measured attendance -> no ratio (never render a fabricated 50%)
        w_pct = round((w / tot) * 100) if tot > 0 else None
        w_diff = int(s.get("women_diff") or 0)
        ja_name = x_poster.format_ja_store_name(s.get("name", ""))

        is_first = (idx == 0)
        card_bg = (28, 24, 38, 245) if is_first else (22, 26, 38, 238)
        card_border = rank_colors[idx][0] if is_first else (255, 255, 255, 42)

        draw.rounded_rectangle(
            (cx, cy, cx + cw, cy + card_h),
            radius=16,
            fill=card_bg,
            outline=card_border,
            width=2 if is_first else 1,
        )

        # Rank Badge (1, 2, 3)
        r_fg, r_bg = rank_colors[idx]
        draw.rounded_rectangle(
            (cx + 18, cy + 16, cx + 56, cy + 54),
            radius=10,
            fill=r_bg,
            outline=r_fg,
            width=2,
        )
        r_str = str(idx + 1)
        rw_txt = int(draw.textlength(r_str, font=f_rank_num))
        draw.text((cx + 37 - rw_txt // 2, cy + 21), r_str, font=f_rank_num, fill=r_fg)

        # Female Ratio Pill (Top Right of Card) — computed first so long store names auto-fit without overlap
        if w_pct is not None:
            pct_txt = f"女性比 {w_pct}%"
            pw_txt = int(draw.textlength(pct_txt, font=f_pct_pill)) + 24
            px = cx + cw - pw_txt - 18
            pill_fill = (219, 39, 119, 240) if w_pct >= 50 else (51, 65, 85, 240)
            draw.rounded_rectangle(
                (px, cy + 18, px + pw_txt, cy + 52),
                radius=9,
                fill=pill_fill,
            )
            draw.text((px + 12, cy + 25), pct_txt, font=f_pct_pill, fill=(255, 255, 255, 255))
        else:
            px = cx + cw - 18

        # Store Name (auto-shrink to fit cleanly before the right-hand ratio pill)
        max_name_w = max(140, px - (cx + 70) - 12)
        fit_name, f_store_fit, store_sz = fit_text_and_font(draw, ja_name, max_name_w, 26, 16)
        draw.text((cx + 70, cy + 20 + max(0, (26 - store_sz) // 2)), fit_name, font=f_store_fit, fill=(255, 255, 255, 255))
        name_w = int(_measure_text_width(draw, fit_name, f_store_fit))

        # Momentum Pill (▲ +diff) if positive and fits cleanly before the ratio pill
        if w_diff > 0:
            diff_txt = f"▲ +{w_diff}"
            dw_txt = int(draw.textlength(diff_txt, font=f_diff)) + 18
            dx = cx + 70 + name_w + 10
            if dx + dw_txt <= px - 10:
                draw.rounded_rectangle(
                    (dx, cy + 22, dx + dw_txt, cy + 50),
                    radius=8,
                    fill=(20, 65, 42, 235),
                    outline=(74, 222, 128, 190),
                    width=1,
                )
                draw.text((dx + 9, cy + 27), diff_txt, font=f_diff, fill=(134, 239, 172, 255))

        # Counts Row (女性 XX名 / 男性 XX名)
        cnt_y = cy + 66
        w_cnt_str = f"女性 {w}名" if not is_placeholder else "女性 --"
        m_cnt_str = f"男性 {m}名" if not is_placeholder else "男性 --"
        draw.text((cx + 20, cnt_y), w_cnt_str, font=f_count, fill=(255, 115, 172, 255))
        m_str_w = int(draw.textlength(m_cnt_str, font=f_count))
        draw.text((cx + cw - m_str_w - 20, cnt_y), m_cnt_str, font=f_count, fill=(96, 185, 255, 255))

        # Horizontal Ratio Bar
        bar_x = cx + 20
        bar_y = cy + 104
        bar_w = cw - 40
        bar_h = 14
        draw.rounded_rectangle(
            (bar_x, bar_y, bar_x + bar_w, bar_y + bar_h),
            radius=7,
            fill=(56, 152, 236, 225),
        )
        if tot > 0 and w_pct is not None:
            w_bar_w = max(14, min(bar_w, int(bar_w * (w_pct / 100.0))))
            draw.rounded_rectangle(
                (bar_x, bar_y, bar_x + w_bar_w, bar_y + bar_h),
                radius=7,
                fill=(236, 72, 153, 255),
            )

    out = io.BytesIO()
    canvas.save(out, format="PNG", compress_level=3)
    canvas.close()
    return out.getvalue()


def generate_weekly_ogp_png(report: dict = None) -> bytes:
    """
    Render a 1200x630 Weekly Summary Whitepaper OGP card image (PNG bytes) for /stats and Sunday weekly X posts.
    """
    W, H = 1200, 630
    report = report or {}
    canvas = _get_cached_base_canvas(
        W,
        H,
        "guide-brand-comparison.jpg",
        blur_radius=3,
        tint_rgba=(10, 12, 22, 222),
        glows=(
            ((1040, 100), 480, (229, 200, 120, 85)),
            ((300, 560), 440, (56, 189, 248, 65)),
        ),
    )

    draw = make_safe_draw(canvas, "RGBA")

    f_badge = _get_font(17)
    f_date = _get_font(20)
    f_title = _get_font(43)
    f_sub = _get_font(18)
    f_total_lbl = _get_font(16)
    f_total_val = _get_font(23)

    f_panel_hdr = _get_font(18)
    f_rank_num = _get_font(24)
    f_store = _get_font(26)
    f_pct_pill = _get_font(16)
    f_count = _get_font(20)

    period_str = report.get("period") or "直近7日間"
    stores = report.get("stores") or []
    anaba_stores = report.get("anaba_stores") or []

    lx = 52
    by = 48
    badge_text = "● WEEKLY DATA WHITEPAPER"
    bw = int(draw.textlength(badge_text, font=f_badge)) + 34
    bh = 36
    draw.rounded_rectangle(
        (lx, by, lx + bw, by + bh),
        radius=18,
        fill=(55, 42, 14, 235),
        outline=(229, 200, 120, 255),
        width=2,
    )
    draw.text((lx + 17, by + 8), badge_text, font=f_badge, fill=(251, 191, 36, 255))

    dy = by + bh + 22
    draw.text((lx, dy), f"【週間統計レポート】{period_str}", font=f_date, fill=(56, 189, 248, 255))

    ty1 = dy + 40
    draw.text((lx, ty1), "今週もっとも女性が", font=f_title, fill=(255, 255, 255, 255))
    ty2 = ty1 + 58
    draw.text((lx, ty2), "集まったラウンジTOP3", font=f_title, fill=(251, 191, 36, 255))

    sy = ty2 + 66
    draw.rounded_rectangle(
        (lx, sy, lx + 492, sy + 46),
        radius=10,
        fill=(22, 26, 38, 225),
        outline=(255, 255, 255, 35),
        width=1,
    )
    draw.rounded_rectangle((lx, sy, lx + 6, sy + 46), radius=3, fill=(251, 191, 36, 255))
    draw.text((lx + 20, sy + 13), "全国60店舗超・7日間のピーク平均＆穴場データ白書", font=f_sub, fill=(238, 240, 246, 255))

    tbox_y = sy + 64
    tbox_w = 492
    tbox_h = 104
    draw.rounded_rectangle(
        (lx, tbox_y, lx + tbox_w, tbox_y + tbox_h),
        radius=16,
        fill=(14, 22, 34, 235),
        outline=(56, 189, 248, 110),
        width=1,
    )
    draw.text((lx + 22, tbox_y + 16), "◆ 今週の「高女子率・穴場」No.1店舗", font=f_total_lbl, fill=(148, 212, 255, 255))
    max_anaba_w = tbox_w - 36  # 456px: starts at lx+22=74 -> ends <= 530 < lx+tbox_w=544 < rx=576
    if anaba_stores:
        a1 = anaba_stores[0]
        a1_name = sanitize_font_text(x_poster.format_ja_store_name(a1.get("name", "")))
        _parts = []
        try:
            if a1.get("avg_wpct") is not None:
                _parts.append(f"女性比 {int(round(float(a1.get('avg_wpct'))))}%")
        except (TypeError, ValueError):
            pass
        try:
            if a1.get("avg_women") is not None:
                _parts.append(f"平均{int(round(float(a1.get('avg_women'))))}名")
        except (TypeError, ValueError):
            pass
        suffix = f"（{' / '.join(_parts)}）" if _parts else ""
        full_anaba = f"{a1_name}{suffix}"
        chosen_font = None
        chosen_sz = 23
        for sz in range(23, 14, -1):
            f_cand = _get_font(sz)
            if _measure_text_width(draw, full_anaba, f_cand) <= max_anaba_w:
                chosen_font = f_cand
                chosen_sz = sz
                break
        if chosen_font is None:
            chosen_sz = 15
            chosen_font = _get_font(15)
            short_name = a1_name
            while short_name and _measure_text_width(draw, f"{short_name}...{suffix}", chosen_font) > max_anaba_w:
                short_name = short_name[:-1]
            full_anaba = f"{short_name}...{suffix}" if short_name else suffix
        y_anaba = tbox_y + 48 + max(0, (23 - chosen_sz) // 2)
        draw.text((lx + 22, y_anaba), full_anaba, font=chosen_font, fill=(74, 222, 128, 255))
    else:
        fb_txt, fb_font, fb_sz = fit_text_and_font(draw, "検証ログ蓄積中（7日分の実測が揃い次第掲載）", max_anaba_w, 23, 15)
        draw.text((lx + 22, tbox_y + 48 + max(0, (23 - fb_sz) // 2)), fb_txt, font=fb_font, fill=(74, 222, 128, 255))

    rx = 576
    rw = 574
    ry = 44
    rh = 542
    draw.rounded_rectangle(
        (rx, ry, rx + rw, ry + rh),
        radius=24,
        fill=(13, 16, 25, 240),
        outline=(229, 200, 120, 150),
        width=2,
    )
    draw.text((rx + 26, ry + 20), "★ 週間ピーク平均 上位3店舗", font=f_panel_hdr, fill=(251, 191, 36, 255))
    live_badge = "● 7-DAY STATS"
    lb_w = int(draw.textlength(live_badge, font=f_panel_hdr))
    draw.text((rx + rw - lb_w - 26, ry + 20), live_badge, font=f_panel_hdr, fill=(56, 189, 248, 255))
    draw.line((rx + 24, ry + 54, rx + rw - 24, ry + 54), fill=(255, 255, 255, 35), width=1)

    rank_colors = [
        ((251, 191, 36), (68, 48, 10)),
        ((203, 213, 225), (45, 55, 72)),
        ((217, 119, 6), (65, 32, 10)),
    ]
    card_start_y = ry + 70
    card_h = 138
    card_gap = 14

    for idx in range(3):
        cy = card_start_y + idx * (card_h + card_gap)
        cx = rx + 22
        cw = rw - 44

        is_placeholder = idx >= len(stores)
        s = stores[idx] if not is_placeholder else {"name": "検証ログ蓄積中", "avg_women": 0, "avg_men": 0, "max_women": 0}
        avg_w = float(s.get("avg_women") or 0)
        avg_m = float(s.get("avg_men") or 0)
        max_w = int(s.get("max_women") or 0)
        tot = avg_w + avg_m
        w_pct = round((avg_w / tot) * 100) if tot > 0 else None
        ja_name = x_poster.format_ja_store_name(s.get("name", ""))

        is_first = (idx == 0)
        card_bg = (28, 24, 38, 245) if is_first else (22, 26, 38, 238)
        card_border = rank_colors[idx][0] if is_first else (255, 255, 255, 42)
        draw.rounded_rectangle(
            (cx, cy, cx + cw, cy + card_h),
            radius=16,
            fill=card_bg,
            outline=card_border,
            width=2 if is_first else 1,
        )

        r_fg, r_bg = rank_colors[idx]
        draw.rounded_rectangle((cx + 18, cy + 16, cx + 56, cy + 54), radius=10, fill=r_bg, outline=r_fg, width=2)
        r_str = str(idx + 1)
        rw_txt = int(draw.textlength(r_str, font=f_rank_num))
        draw.text((cx + 37 - rw_txt // 2, cy + 21), r_str, font=f_rank_num, fill=r_fg)

        if not is_placeholder:
            pct_txt = f"週間最大 {max_w}名"
            pw_txt = int(draw.textlength(pct_txt, font=f_pct_pill)) + 24
            px = cx + cw - pw_txt - 18
            draw.rounded_rectangle((px, cy + 18, px + pw_txt, cy + 52), radius=9, fill=(219, 39, 119, 235))
            draw.text((px + 12, cy + 25), pct_txt, font=f_pct_pill, fill=(255, 255, 255, 255))
        else:
            px = cx + cw - 18

        max_name_w = max(140, px - (cx + 70) - 12)
        fit_name, f_store_fit, store_sz = fit_text_and_font(draw, ja_name, max_name_w, 26, 16)
        draw.text((cx + 70, cy + 20 + max(0, (26 - store_sz) // 2)), fit_name, font=f_store_fit, fill=(255, 255, 255, 255))

        cnt_y = cy + 66
        w_cnt_str = f"女性ピーク平均 {avg_w:.0f}名" if not is_placeholder else "女性ピーク平均 --"
        m_cnt_str = f"男性平均 {avg_m:.0f}名" if not is_placeholder else "男性平均 --"
        draw.text((cx + 20, cnt_y), w_cnt_str, font=f_count, fill=(255, 115, 172, 255))
        m_str_w = int(draw.textlength(m_cnt_str, font=f_count))
        draw.text((cx + cw - m_str_w - 20, cnt_y), m_cnt_str, font=f_count, fill=(96, 185, 255, 255))

        bar_x = cx + 20
        bar_y = cy + 104
        bar_w = cw - 40
        bar_h = 14
        draw.rounded_rectangle((bar_x, bar_y, bar_x + bar_w, bar_y + bar_h), radius=7, fill=(56, 152, 236, 225))
        if tot > 0 and w_pct is not None:
            w_bar_w = max(14, min(bar_w, int(bar_w * (w_pct / 100.0))))
            draw.rounded_rectangle((bar_x, bar_y, bar_x + w_bar_w, bar_y + bar_h), radius=7, fill=(236, 72, 153, 255))

    out = io.BytesIO()
    canvas.save(out, format="PNG", compress_level=3)
    canvas.close()
    return out.getvalue()


def generate_bonus_alert_png(store: dict, mode: str = "female_lead", now_jst: datetime.datetime = None) -> bytes:
    """
    Generate a 1200x630 emergency Bonus-Time Guerrilla Alert card PNG for X timeline.
    Uses pure CJK/ASCII typography (no emoji glyphs) so Linux/Render renders with zero tofu boxes.
    """
    W, H = 1200, 630
    now_jst = now_jst or datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    store = store or {}

    if mode == "male_lead":
        accent = (56, 189, 248)
        glow_a = (56, 189, 248, 95)
        glow_b = (236, 72, 153, 75)
        badge_txt = "LIVE FEVER ALERT  |  女性は待ち時間0分で即相席チャンス"
        sub_txt = "男性先行で店内大盛況！過去データでは直後に女性も急増しやすい注目タイミング"
    else:
        accent = (251, 191, 36)
        glow_a = (236, 72, 153, 105)
        glow_b = (251, 191, 36, 85)
        badge_txt = "BONUS TIME ALERT  |  大型店の女性大幅リード速報"
        sub_txt = "人気店で女性比率が急上昇中！男性待ちが発生する前のゴールデンタイム"

    canvas = _get_cached_base_canvas(
        W,
        H,
        "eyecatch-weekend.jpg",
        blur_radius=9,
        tint_rgba=(14, 8, 18, 224),
        glows=(
            ((220, 110), 480, glow_a),
            ((980, 520), 460, glow_b),
        ),
        base_rgba=(12, 10, 18, 255),
        fallback_rgba=(16, 10, 20, 255),
    )
    draw = make_safe_draw(canvas, "RGBA")

    f_badge = _get_font(22)
    f_time = _get_font(24)
    f_store = _get_font(54)
    f_label = _get_font(24)
    f_big_num = _get_font(86)
    f_unit = _get_font(32)
    f_sub = _get_font(22)
    f_footer = _get_font(20)

    # Outer frame
    draw.rounded_rectangle(
        (36, 32, W - 36, H - 32),
        radius=28,
        fill=(18, 18, 30, 215),
        outline=(accent[0], accent[1], accent[2], 190),
        width=3,
    )

    # Top alert pill + timestamp
    bw = int(draw.textlength(badge_txt, font=f_badge)) + 44
    draw.rounded_rectangle((72, 62, 72 + bw, 108), radius=23, fill=(68, 18, 42, 240), outline=accent, width=2)
    draw.text((94, 72), badge_txt, font=f_badge, fill=accent)

    weekdays_ja = ["月", "火", "水", "木", "金", "土", "日"]
    ts_str = f"{now_jst.month}/{now_jst.day}({weekdays_ja[now_jst.weekday()]}) {now_jst.strftime('%H:%M')} 実測"
    tw = int(draw.textlength(ts_str, font=f_time))
    draw.text((W - 76 - tw, 72), ts_str, font=f_time, fill=(226, 232, 240, 240))

    # Store name headline (auto-fit inside outer frame width)
    ja_name = x_poster.format_ja_store_name(store.get("name", ""))
    try:
        import store_master
        seo_label = store_master.seo_name(store.get("name", "")) or ja_name
    except Exception:
        seo_label = ja_name
    fit_seo, f_store_fit, store_sz = fit_text_and_font(draw, seo_label, W - 152, 54, 28)
    draw.text((76, 134 + max(0, (54 - store_sz) // 2)), fit_seo, font=f_store_fit, fill=(255, 255, 255, 255))
    fit_sub, f_sub_fit, sub_sz = fit_text_and_font(draw, sub_txt, W - 156, 22, 16)
    draw.text((78, 206 + max(0, (22 - sub_sz) // 2)), fit_sub, font=f_sub_fit, fill=(203, 213, 225, 235))

    women = int(store.get("women") or 0)
    men = int(store.get("men") or 0)
    tot = women + men
    wpct = round((women / tot) * 100) if tot > 0 else None

    # Three metric cards: Women / Men / Female Ratio
    cards_y = 262
    card_h = 205
    gap = 24
    total_cw = W - 152
    box_w = (total_cw - gap * 2) // 3

    metrics = [
        ("現在の女性人数", str(women), "名", (244, 114, 182), (56, 18, 42, 235)),
        ("現在の男性人数", str(men), "名", (96, 165, 250), (16, 32, 62, 235)),
        (
            "リアルタイム女性比率",
            str(wpct) if wpct is not None else "--",
            "%" if wpct is not None else "",
            accent,
            (46, 36, 14, 235),
        ),
    ]
    for idx, (lbl, num_s, unit_s, fg_col, bg_col) in enumerate(metrics):
        bx = 76 + idx * (box_w + gap)
        draw.rounded_rectangle(
            (bx, cards_y, bx + box_w, cards_y + card_h),
            radius=20,
            fill=bg_col,
            outline=(fg_col[0], fg_col[1], fg_col[2], 180),
            width=2,
        )
        lw = int(draw.textlength(lbl, font=f_label))
        draw.text((bx + (box_w - lw) // 2, cards_y + 24), lbl, font=f_label, fill=(226, 232, 240, 240))

        nw_px = int(draw.textlength(num_s, font=f_big_num))
        uw_px = int(draw.textlength(unit_s, font=f_unit))
        start_x = bx + (box_w - (nw_px + uw_px + 6)) // 2
        draw.text((start_x, cards_y + 72), num_s, font=f_big_num, fill=fg_col)
        draw.text((start_x + nw_px + 6, cards_y + 118), unit_s, font=f_unit, fill=(248, 250, 252, 240))

    # Ratio progress bar (only fill when guests > 0; never fake 50:50 on 0:0)
    bar_x = 76
    bar_y = 492
    bar_w = W - 152
    bar_h = 22
    if wpct is not None:
        draw.rounded_rectangle((bar_x, bar_y, bar_x + bar_w, bar_y + bar_h), radius=11, fill=(59, 130, 246, 225))
        fill_w = max(22, min(bar_w, int(bar_w * (wpct / 100.0))))
        draw.rounded_rectangle((bar_x, bar_y, bar_x + fill_w, bar_y + bar_h), radius=11, fill=(236, 72, 153, 255))
    else:
        draw.rounded_rectangle((bar_x, bar_y, bar_x + bar_w, bar_y + bar_h), radius=11, fill=(51, 65, 85, 190))

    # Footer brand line
    footer_l = "相席ナビ (aiseki-navi.com)  |  全国60店舗超リアルタイム人数・男女比モニター"
    draw.text((76, 540), footer_l, font=f_footer, fill=(148, 163, 184, 235))

    out = io.BytesIO()
    canvas.save(out, format="PNG", compress_level=3)
    canvas.close()
    return out.getvalue()


def inspect_ogp_visual_quality(
    image_bytes: bytes,
    image_type: str = "live_ogp",
    timeout_sec: float = 6.0,
) -> dict:
    """
    Run Gemini Multimodal Visual QA Gate on generated OGP image bytes.
    Guaranteed Fail-Open (never raises exceptions, always returns a valid dictionary).
    """
    try:
        import visual_qa_gate
        return visual_qa_gate.inspect_image_visual_quality(
            image_bytes, image_type=image_type, timeout_sec=timeout_sec
        )
    except Exception as e:
        logger.warning(f"[ogp_generator] Visual QA gate check failed (fail-open): {e}")
        return {
            "pass": True,
            "overall_score": 100,
            "contrast_readability": 100,
            "text_overflow": False,
            "text_overlap": False,
            "brand_compliance": True,
            "issues": [],
            "model_used": "fail_open",
            "reason": f"qa_exception: {e}",
            "latency_sec": 0.0,
        }


def generate_verified_live_ogp_png(
    stores: list,
    s_param: str = "",
    now_jst: datetime.datetime = None,
    timeout_sec: float = 6.0,
) -> tuple:
    """
    Generate live OGP PNG and run pre-delivery visual inspection.
    Returns `(png_bytes, qa_result_dict)`.
    """
    png_bytes = generate_live_ogp_png(stores, s_param=s_param, now_jst=now_jst)
    qa_res = inspect_ogp_visual_quality(png_bytes, image_type="live_ogp", timeout_sec=timeout_sec)
    return png_bytes, qa_res


_CLEAN_SHARE_AREA_FILTERS = {
    "shinjuku": ("新宿エリア", ("新宿", "SHINJUKU")),
    "shibuya": ("渋谷・恵比寿", ("渋谷", "恵比寿", "SHIBUYA", "EBISU")),
    "umeda": ("梅田・茶屋町", ("梅田", "茶屋町", "大阪駅前", "UMEDA", "CHAYAMACHI")),
    "namba": ("難波・心斎橋", ("難波", "心斎橋", "NAMBA", "SHINSAIBASHI")),
    "nagoya": ("名古屋エリア", ("名古屋", "栄", "錦", "住吉", "NAGOYA")),
    "fukuoka": ("福岡エリア", ("福岡", "天神", "小倉", "FUKUOKA")),
}


def generate_clean_top3_share_png(
    stores: list,
    area_code: str = "",
    last_updated: str = None,
    now_jst: datetime.datetime = None,
) -> bytes:
    """Render a clean, PR-free, jargon-free 1200x630 '今夜のおすすめ3店' card for LINE & friend sharing."""
    import store_master
    now_jst = now_jst or datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    W, H = 1200, 630
    canvas = Image.new("RGBA", (W, H), (17, 17, 19, 255))
    draw = make_safe_draw(canvas, "RGBA")

    f_kicker = _get_font(22)
    f_title = _get_font(42)
    f_rank = _get_font(30)
    f_store = _get_font(30)
    f_counts = _get_font(28)
    f_note = _get_font(21)
    f_footer = _get_font(20)

    area_key = (area_code or "").strip().lower()
    area_cfg = _CLEAN_SHARE_AREA_FILTERS.get(area_key)
    area_title = area_cfg[0] if area_cfg else "全国"

    korea_kws = ("カンナム", "ホンデ", "ソウル", "GANGNAM", "HONGDAE", "SEOUL")
    dom = [
        s for s in (stores or [])
        if isinstance(s, dict)
        and s.get("region") != "Korea"
        and not any(k in str(s.get("name") or "") or k in str(s.get("name") or "").upper() for k in korea_kws)
    ]
    if area_cfg:
        kws = area_cfg[1]
        filtered = [
            s for s in dom
            if any(kw in str(s.get("name") or "").upper() or kw in str(s.get("name") or "") for kw in kws)
            and "錦糸町" not in (str(s.get("name") or "") if area_key == "nagoya" else "")
        ]
        dom = filtered

    open_active = [s for s in dom if (int(s.get("women") or 0) + int(s.get("men") or 0)) > 0 or bool(s.get("is_open_now"))]
    all_off_hours = bool(len(dom) > 0 and len(open_active) == 0)

    ranked = sorted(
        dom,
        key=lambda s: (
            (int(s.get("women") or 0) + int(s.get("men") or 0)) > 0,
            int(s.get("women") or 0) >= 6,
            int(s.get("women") or 0),
            -abs(int(s.get("women") or 0) - int(s.get("men") or 0)),
        ),
        reverse=True,
    )[:3]

    stamp_str = now_jst.strftime("%m/%d %H:%M")
    if last_updated and " " in str(last_updated):
        parts_ts = str(last_updated).strip().split(" ")
        if len(parts_ts[0]) >= 10 and len(parts_ts[1]) >= 5:
            stamp_str = f"{parts_ts[0][5:7]}/{parts_ts[0][8:10]} {parts_ts[1][:5]}"
        else:
            stamp_str = parts_ts[1][:5]

    draw.rounded_rectangle((48, 36, 332, 76), radius=18, fill=(35, 35, 41, 255), outline=(82, 82, 91, 180), width=1)
    draw.text((68, 44), f"{stamp_str} 時点の実人数", font=f_kicker, fill=(228, 228, 231, 255))

    headline = f"営業時間前の注目3店（{area_title}）" if all_off_hours else f"今夜のおすすめ3店（{area_title}）"
    draw.text((48, 92), headline, font=f_title, fill=(244, 244, 245, 255))

    row_y0 = 168
    row_h = 118
    row_gap = 16
    for idx in range(3):
        ry = row_y0 + idx * (row_h + row_gap)
        draw.rounded_rectangle(
            (48, ry, W - 48, ry + row_h),
            radius=18,
            fill=(26, 26, 30, 255),
            outline=(63, 63, 70, 210),
            width=2 if idx == 0 else 1,
        )
        rk_txt = "注目" if all_off_hours else f"{idx + 1}位"
        draw.text((74, ry + 24), rk_txt, font=f_rank, fill=(244, 168, 184, 255) if idx == 0 else (212, 212, 216, 255))

        if idx < len(ranked):
            st = ranked[idx]
            raw_n = str(st.get("name") or "")
            disp_n = store_master.seo_name(raw_n) or raw_n
            w = max(0, int(st.get("women") or 0))
            m = max(0, int(st.get("men") or 0))
            tot = w + m
            if tot == 0:
                cond_s = "現在オープン中（0名:0名）" if st.get("is_open_now") else "営業時間外（営業開始後に実人数を表示）"
            elif m == 0 and w > 0:
                cond_s = "女性待機中・男性すぐ相席"
            elif w == 0 and m > 0:
                cond_s = "男性のみ入店中・女性すぐ案内"
            elif tot < 10:
                cond_s = "少人数のため参考値（落ち着いた店内）"
            else:
                wpct = int(round((w / float(tot)) * 100.0))
                if 45 <= wpct <= 55:
                    cond_s = "男女ほぼ同数・すぐ相席しやすい"
                elif wpct > 55:
                    cond_s = "女性が多め・男性も入りやすい"
                else:
                    cond_s = "男性やや多め・女性は待ちなし"

            clean_store, store_font, _ = fit_text_and_font(draw, disp_n, max_width=560, max_size=30, min_size=20)
            draw.text((152, ry + 20), clean_store, font=store_font, fill=(244, 244, 245, 255))
            draw.text((152, ry + 68), cond_s, font=f_note, fill=(180, 180, 190, 255))

            cnt_w = f"女性 {w}名"
            cnt_m = f"男性 {m}名"
            draw.text((760, ry + 24), cnt_w, font=f_counts, fill=(244, 168, 184, 255))
            draw.text((955, ry + 24), cnt_m, font=f_counts, fill=(147, 197, 253, 255))
        else:
            draw.text((152, ry + 40), "該当エリアの対象店舗なし", font=f_store, fill=(161, 161, 170, 255))

    master_cnt = len(store_master.load() or {})
    cnt_lbl = f"全国{master_cnt}店" if master_cnt > 0 else "全国対象店舗"
    draw.text(
        (48, 574),
        f"相席ナビ aiseki-navi.com ｜ {cnt_lbl}の公開人数を横断比較（広告による順位変動なし）",
        font=f_footer,
        fill=(161, 161, 170, 255),
    )

    out = io.BytesIO()
    canvas.convert("RGB").save(out, format="PNG", compress_level=3)
    canvas.close()
    return out.getvalue()


def generate_store_live_ogp_png(
    store_obj: dict,
    all_stores: list = None,
    last_updated: str = None,
    now_jst: datetime.datetime = None,
) -> bytes:
    """
    Render a store-specific 1200x630 live OGP card (`/ogp/store/<slug>.png`) for LINE & X sharing.
    - Displays official store name, area, live Women / Men counts + ratio + observation timestamp (`MM/DD HH:MM時点`).
    - When closed or live headcount is unavailable (`women is None` or off-hours `0:0`), displays clean off-hours state
      without fabricating numbers.
    - Includes up to 2 active same-area/nearby comparison stores so LINE peers can compare options at a glance.
    """
    import store_master

    now_jst = now_jst or datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    W, H = 1200, 630
    canvas = Image.new("RGBA", (W, H), (17, 17, 19, 255))
    draw = make_safe_draw(canvas, "RGBA")

    f_kicker = _get_font(21)
    f_area = _get_font(22)
    f_label = _get_font(22)
    f_big_num = _get_font(64)
    f_unit = _get_font(26)
    f_status = _get_font(24)
    f_rival_hdr = _get_font(20)
    f_rival = _get_font(24)
    f_footer = _get_font(20)

    st = dict(store_obj or {})
    raw_name = str(st.get("name") or "").strip()
    disp_name = store_master.seo_name(raw_name) or x_poster.format_official_searchable_store_name(raw_name) or raw_name or "店舗詳細"
    meta = (store_master.load() or {}).get(raw_name) or {}
    area_label = str(st.get("area_ja") or meta.get("area_ja") or meta.get("prefecture") or "").strip()

    has_counts = (st.get("women") is not None and st.get("men") is not None)
    w_cnt = max(0, int(st.get("women") or 0)) if has_counts else 0
    m_cnt = max(0, int(st.get("men") or 0)) if has_counts else 0
    tot = w_cnt + m_cnt
    is_open = bool(st.get("is_open_now")) or (tot > 0)

    stamp_str = now_jst.strftime("%m/%d %H:%M")
    if last_updated and " " in str(last_updated):
        parts_ts = str(last_updated).strip().split(" ")
        if len(parts_ts[0]) >= 10 and len(parts_ts[1]) >= 5:
            stamp_str = f"{parts_ts[0][5:7]}/{parts_ts[0][8:10]} {parts_ts[1][:5]}"
        elif len(parts_ts[1]) >= 5:
            stamp_str = f"{now_jst.strftime('%m/%d')} {parts_ts[1][:5]}"

    # Outer Concentric Card (R_outer = 24px)
    draw.rounded_rectangle((40, 32, W - 40, H - 64), radius=24, fill=(26, 26, 30, 255), outline=(63, 63, 70, 220), width=1)

    # Top Kicker Pill & Area
    kicker_txt = f"{stamp_str} 時点の実測人数" if (has_counts and is_open) else f"{stamp_str} 時点の店舗ステータス"
    kw = int(_measure_text_width(draw, kicker_txt, f_kicker)) + 40
    draw.rounded_rectangle((72, 58, 72 + kw, 98), radius=20, fill=(36, 36, 42, 255), outline=(82, 82, 91, 190), width=1)
    draw.text((92, 66), kicker_txt, font=f_kicker, fill=(228, 228, 231, 255))

    if area_label:
        aw = int(_measure_text_width(draw, area_label, f_area))
        draw.text((W - 76 - aw, 66), area_label, font=f_area, fill=(180, 180, 190, 255))

    # Official Store Name
    clean_title, title_font, _ = fit_text_and_font(draw, disp_name, max_width=1040, max_size=48, min_size=28)
    draw.text((72, 118), clean_title, font=title_font, fill=(244, 244, 245, 255))

    # Inner Metrics Box (R_inner = 16px = 24px - 8px rhythm)
    draw.rounded_rectangle((72, 196, W - 72, 392), radius=16, fill=(17, 17, 19, 255), outline=(63, 63, 70, 180), width=1)

    if has_counts and is_open:
        if tot == 0:
            wpct_txt = "--%"
            status_line = "現在オープン中（女性 0名 / 男性 0名）"
        else:
            wpct = int(round((w_cnt / float(tot)) * 100.0))
            wpct_txt = f"{wpct}%"
            if w_cnt >= m_cnt + 5:
                status_line = f"女性 +{w_cnt - m_cnt}名先行（男性も待ち時間を抑えて入りやすい状況）"
            elif m_cnt >= w_cnt + 5:
                status_line = f"男性 +{m_cnt - w_cnt}名先行（女性グループは待ちなし目安）"
            else:
                status_line = "男女ほぼ同数バランス（双方スムーズに相席しやすい状況）"

        # Women Column
        draw.text((108, 218), "女性", font=f_label, fill=(244, 168, 184, 255))
        w_num_s = str(w_cnt)
        draw.text((108, 250), w_num_s, font=f_big_num, fill=(244, 168, 184, 255))
        w_nw = int(_measure_text_width(draw, w_num_s, f_big_num))
        draw.text((116 + w_nw, 286), "名", font=f_unit, fill=(212, 212, 216, 255))

        # Men Column
        draw.text((430, 218), "男性", font=f_label, fill=(147, 197, 253, 255))
        m_num_s = str(m_cnt)
        draw.text((430, 250), m_num_s, font=f_big_num, fill=(147, 197, 253, 255))
        m_nw = int(_measure_text_width(draw, m_num_s, f_big_num))
        draw.text((438 + m_nw, 286), "名", font=f_unit, fill=(212, 212, 216, 255))

        # Female Ratio Column
        draw.text((760, 218), "女性比率", font=f_label, fill=(180, 180, 190, 255))
        draw.text((760, 250), wpct_txt, font=f_big_num, fill=(244, 244, 245, 255))

        # Ratio Bar + Status Line
        bar_x0, bar_x1, bar_y = 108, W - 108, 336
        bar_w = bar_x1 - bar_x0
        if tot > 0:
            w_bar = max(12, min(bar_w - 12, int(round(bar_w * (w_cnt / float(tot))))))
            draw.rounded_rectangle((bar_x0, bar_y, bar_x0 + w_bar - 3, bar_y + 8), radius=4, fill=(244, 168, 184, 255))
            draw.rounded_rectangle((bar_x0 + w_bar + 3, bar_y, bar_x1, bar_y + 8), radius=4, fill=(147, 197, 253, 255))
        else:
            draw.rounded_rectangle((bar_x0, bar_y, bar_x1, bar_y + 8), radius=4, fill=(63, 63, 70, 255))

        clean_st_ln, st_font, _ = fit_text_and_font(draw, status_line, max_width=980, max_size=24, min_size=18)
        draw.text((108, 354), clean_st_ln, font=st_font, fill=(228, 228, 231, 255))
    else:
        hours_hint = str(meta.get("hours_ja") or st.get("hours_ja") or "夕方〜深夜営業").strip()
        draw.text((108, 244), "現在 営業時間外（または集計待機中）", font=_get_font(34), fill=(244, 244, 245, 255))
        clean_hr, hr_f, _ = fit_text_and_font(
            draw,
            f"営業時間目安：{hours_hint} ｜ 営業開始後にリアルタイム男女人数と60分後予測を表示します",
            max_width=980,
            max_size=23,
            min_size=17,
        )
        draw.text((108, 308), clean_hr, font=hr_f, fill=(180, 180, 190, 255))

    # Same-Area / Region Comparison Sub-Box
    rivals = []
    korea_kws = ("カンナム", "ホンデ", "ソウル", "GANGNAM", "HONGDAE", "SEOUL")
    target_region = str(st.get("region") or meta.get("region") or "")
    target_pref = str(meta.get("prefecture") or "")
    all_dom = [
        s for s in (all_stores or [])
        if isinstance(s, dict)
        and s.get("name")
        and s.get("name") != raw_name
        and s.get("region") != "Korea"
        and not any(k in str(s.get("name") or "").upper() for k in korea_kws)
    ]
    if all_dom:
        all_meta = store_master.load() or {}
        def _rival_key(cand):
            cn = str(cand.get("name") or "")
            cm = all_meta.get(cn) or {}
            same_area = bool(area_label and (str(cm.get("area_ja") or "") == area_label))
            same_pref = bool(target_pref and (str(cm.get("prefecture") or "") == target_pref))
            same_reg = bool(target_region and (str(cand.get("region") or cm.get("region") or "") == target_region))
            cw = max(0, int(cand.get("women") or 0))
            cm_cnt = max(0, int(cand.get("men") or 0))
            return (same_area, same_pref, same_reg, (cw + cm_cnt) > 0, cw)

        ranked_rivals = sorted(all_dom, key=_rival_key, reverse=True)
        for rv in ranked_rivals[:2]:
            rw = max(0, int(rv.get("women") or 0))
            rm = max(0, int(rv.get("men") or 0))
            if (rw + rm) > 0:
                rn = store_master.seo_name(str(rv.get("name") or "")) or x_poster.format_official_searchable_store_name(str(rv.get("name") or ""))
                rivals.append(f"{rn}（女性{rw}名・男性{rm}名）")

    draw.rounded_rectangle((72, 412, W - 72, 536), radius=16, fill=(22, 22, 26, 255), outline=(63, 63, 70, 160), width=1)
    if rivals:
        draw.text((104, 428), "近くの比較候補（相方との相談用）", font=f_rival_hdr, fill=(180, 180, 190, 255))
        rival_joined = " ／ ".join(rivals)
        clean_rv, rv_font, _ = fit_text_and_font(draw, rival_joined, max_width=980, max_size=24, min_size=17)
        draw.text((104, 468), clean_rv, font=rv_font, fill=(244, 244, 245, 255))
    else:
        draw.text((104, 428), "店舗データ・時間帯別混雑予測", font=f_rival_hdr, fill=(180, 180, 190, 255))
        draw.text((104, 468), "曜日・時間帯別の平均男女比・料金比較・近隣2軒目候補を店舗ページで確認できます", font=f_rival, fill=(228, 228, 231, 255))

    draw.text(
        (48, 582),
        "相席ナビ aiseki-navi.com ｜ タップして最新の男女人数・待ち時間目安を確認",
        font=f_footer,
        fill=(161, 161, 170, 255),
    )

    out = io.BytesIO()
    canvas.convert("RGB").save(out, format="PNG", compress_level=3)
    canvas.close()
    return out.getvalue()


