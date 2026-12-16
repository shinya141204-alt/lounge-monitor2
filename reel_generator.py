"""
reel_generator.py - 9:16 Vertical Short Video (Reels / Shorts / TikTok) Generator for Aiseki Navi.

Features:
1. Generates 720x1280 (9:16) 24fps H.264 (`libx264` + `yuv420p` + `+faststart`) + silent AAC (`anullsrc`)
   MP4 videos (~11.5s) fully compatible with Meta Instagram Reels, TikTok, and YouTube Shorts.
2. Hybrid Background Engine (`static/reels_bg/`):
   - Auto-upgrades to Google Flow (Veo 3) `.mp4` live video backgrounds when placed in `static/reels_bg/`,
     looping/trimming and compositing dark luxury gradient vignettes + live animated data cards in a single FFmpeg pass.
   - Falls back to `neon_city_9x16.jpg` / `luxury_lounge_9x16.jpg` (if present) or procedural Pillow dark-gold
     & bokeh vertical artwork with smooth Ken Burns zoom-in and vignette.
3. Three Reel Templates (`REEL_TEMPLATES`):
   - `live_top5`: Nationwide live female headcount TOP 5 + >=55% ratio anaba pickup + CTA
   - `area_battle`: Shinjuku vs Umeda vs Shibuya live gender-ratio battle + best store per hub
   - `ladies_zero_wait`: Women-pair zero-wait & perks ranking in rose-gold palette
4. Pure-Pillow `render_reel_preview_frame_jpeg()` works 100% of the time even without FFmpeg.
"""

import collections
import datetime
import hashlib
import io
import logging
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from PIL import Image, ImageDraw, ImageFilter

import events
import ig_carousel_generator
import ladies_guide
import ogp_generator
import sns_editorial
import store_master
import turbo_store
import voice_narration

logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REELS_BG_DIR = os.path.join(BASE_DIR, "static", "reels_bg")
REEL_TMP_CACHE_DIR = "/tmp/aiseki_reels"
JST = datetime.timezone(datetime.timedelta(hours=9))

REEL_WIDTH = 720
REEL_HEIGHT = 1280
REEL_FPS = 24
REEL_DURATION_SEC = 10.0
REEL_TOTAL_FRAMES = int(round(REEL_DURATION_SEC * REEL_FPS))  # 240 frames
REEL_CACHE_TTL_SEC = 120.0
REEL_SHARED_CACHE_TTL_SEC = 900

_TEMPLATE_BG_OFFSET = {
    "live_top5": 0,
    "ladies_zero_wait": 1,
    "area_battle": 2,
    "tiktok_gap_shock": 3,
    "tiktok_ladies_real": 2,
    "tiktok_midnight_cliff": 1,
}
_KEN_BURNS_MODES = (
    "zoom_in_up",
    "zoom_out_down",
    "pan_right_zoom",
    "pan_left_zoom",
)

# Enforce official brand naming: never allow standalone prefix without 'ラウンジ'
_FULL_BRAND_OLG = "オリエンタルラウンジ"
_STANDALONE_BRAND_RE = re.compile(_FULL_BRAND_OLG[:6] + r"(?!ラウンジ)")
_KOREA_KEYWORDS = ("カンナム", "ホンデ", "ソウル", "GANGNAM", "HONGDAE", "SEOUL")

REEL_TEMPLATES = {
    "live_top5": {
        "key": "live_top5",
        "label": "🔥 今夜の全国リアルタイム女性人数TOP5＆穴場速報",
        "short_label": "🔥 全国TOP5速報",
        "desc": "全国のリアルタイム女性人数TOP5店舗の男女比バーが滑らかに伸びるアニメーション＋高女性比率の狙い目穴場ピックアップ",
        "duration_sec": REEL_DURATION_SEC,
    },
    "area_battle": {
        "key": "area_battle",
        "label": "⚡ 新宿 vs 梅田 vs 渋谷！今の男女比リアル対決",
        "short_label": "⚡ 3大都市バトル",
        "desc": "3大激戦区（新宿・梅田・渋谷）の合計女性人数・女性比率・今一番入りやすい狙い目店をアニメーション比較",
        "duration_sec": REEL_DURATION_SEC,
    },
    "ladies_zero_wait": {
        "key": "ladies_zero_wait",
        "label": "💄 女子ペア向け！今すぐ待ち0＆特典狙い目ラウンジ速報",
        "short_label": "💄 女子待ち0速報",
        "desc": "男性先行中＝受付待ちゼロ圏の上位店舗をエレガントなローズゴールド調でアニメーション表示",
        "duration_sec": REEL_DURATION_SEC,
        "platform": "instagram",
    },
    "tiktok_gap_shock": {
        "key": "tiktok_gap_shock",
        "label": "🎵【TikTok特化】徒歩4分の天国と地獄！同エリア男女比ギャップ衝撃比較",
        "short_label": "🎵 同駅ギャップ比較",
        "desc": "TikTok冒頭2秒フック＆UIセーフゾーン設計（右端アイコン列・下部字幕回避）！同じ駅で女性比が高い狙い目店と混雑店の差を可視化",
        "duration_sec": REEL_DURATION_SEC,
        "platform": "tiktok",
    },
    "tiktok_ladies_real": {
        "key": "tiktok_ladies_real",
        "label": "🎵【TikTok特化】女子の本音×今すぐ待ち0で乾杯できる穴場TOP4",
        "short_label": "🎵 女子本音×待ち0",
        "desc": "TikTok女性層の保存率特化！『女子過多店に行って受付待ち…』を回避する男性先行・即案内ラウンジTOP4（UIセーフゾーン対応）",
        "duration_sec": REEL_DURATION_SEC,
        "platform": "tiktok",
    },
    "tiktok_midnight_cliff": {
        "key": "tiktok_midnight_cliff",
        "label": "🎵【TikTok特化】23時20分の『終電崖』と今夜残る深夜狙い目TOP4",
        "short_label": "🎵 終電崖×深夜穴場",
        "desc": "終電撤退（23時20分の崖）後でも人数が落ちにくい深夜強い系ラウンジTOP4をTikTokセーフゾーン設計でアニメーション表示",
        "duration_sec": REEL_DURATION_SEC,
        "platform": "tiktok",
    },
}

VEO3_PROMPT_PRESETS = [
    {
        "id": "veo_neon",
        "title": "🌃 夜の東京ネオン＆雨粒ボケ（全国TOP5速報・王道）",
        "scene_ja": "夜の渋谷・新宿の濡れた路面とネオン光彩が美しく玉ボケする9:16シネマティック背景。文字カードが最も映える暗めトーン。",
        "prompt_en": (
            "Vertical 9:16 cinematic slow-motion b-roll of Tokyo luxury nightlife street at night after rain, "
            "out-of-focus warm champagne gold, magenta pink, and cyan neon bokeh lights reflecting on wet pavement, "
            "shallow depth of field f/1.4, dark moody exposure so white UI text overlays remain ultra-readable, "
            "smooth gentle forward camera glide, photorealistic 4k, no people faces, no text, no watermark."
        ),
        "recommended_filename": "veo_neon.mp4",
        "aspect_ratio": "9:16",
        "target_reel_type": "live_top5",
    },
    {
        "id": "veo_lounge",
        "title": "🥂 ラグジュアリーラウンジ・シャンパンゴールド光彩（全タイプ万能）",
        "scene_ja": "高級相席ラウンジを連想させるダークベルベット＆シャンデリアのボケ光彩とグラスの泡が揺らめく上品な背景。",
        "prompt_en": (
            "Vertical 9:16 ultra-luxury dark velvet lounge interior ambiance at night, warm amber chandelier bokeh "
            "and subtle sparkling champagne bubbles rising in slow motion in foreground macro, deep dark shadows, "
            "slow cinematic dolly movement, shallow depth of field, rich gold and obsidian color grading, "
            "no people, no text, no logos."
        ),
        "recommended_filename": "veo_lounge.mp4",
        "aspect_ratio": "9:16",
        "target_reel_type": "live_top5",
    },
    {
        "id": "veo_city_battle",
        "title": "⚡ 大都会ナイトスカイライン＆光跡（3大都市バトル向け）",
        "scene_ja": "新宿・梅田・渋谷のナイトバトルにぴったりな高層ビル群とシアン×ピンクの光跡が流れるスピード感ある背景。",
        "prompt_en": (
            "Vertical 9:16 aerial twilight-to-night cinematic drone shot gliding slowly above modern Japanese metropolis "
            "skyscrapers with glowing cyan and magenta highway light trails below, moody dark exposure, "
            "soft atmospheric haze, high contrast luxury cyber-night color palette, smooth motion, no text, no watermark."
        ),
        "recommended_filename": "veo_city_battle.mp4",
        "aspect_ratio": "9:16",
        "target_reel_type": "area_battle",
    },
    {
        "id": "veo_rosegold",
        "title": "💄 ローズゴールド＆キャンドル揺らめくVIP席（女子待ち0速報向け）",
        "scene_ja": "女性フォロワーの保存率を高める、ローズゴールドの間接照明とキャンドルが柔らかく揺れる大人エレガント背景。",
        "prompt_en": (
            "Vertical 9:16 elegant rose-gold and warm candlelight bokeh in a chic upscale cocktail lounge, "
            "soft silk and dark marble reflections, dreamy shallow depth of field, gentle floating warm light particles, "
            "dark moody background ideal for typography overlay, slow smooth camera pan, photorealistic, no people, no text."
        ),
        "recommended_filename": "veo_rosegold.mp4",
        "aspect_ratio": "9:16",
        "target_reel_type": "ladies_zero_wait",
    },
    {
        "id": "veo_champagne",
        "title": "✨ ダーククリスタル＆舞い上がる金色の泡マクロスロー（週末ピーク向け）",
        "scene_ja": "金・土のピーク速報や特典案内に映える、黒背景に金色のシャンパンバブルがゆっくり昇る華やかなマクロ映像。",
        "prompt_en": (
            "Vertical 9:16 extreme macro slow-motion shot of fine golden champagne bubbles rising gracefully against "
            "a deep pitch-black and warm bronze background, subtle rose-gold rim lighting, crystal glass refraction bokeh, "
            "luxury commercial aesthetic, 4k photorealistic, no text, no watermark."
        ),
        "recommended_filename": "veo_champagne.mp4",
        "aspect_ratio": "9:16",
        "target_reel_type": "ladies_zero_wait",
    },
    {
        "id": "veo_rain_cyber",
        "title": "☔ 雨夜のタクシー車窓×繁華街ネオン反射（雨の日・深夜枠向け）",
        "scene_ja": "雨の夜や深夜0時枠のリアルな空気感を演出する、ガラス越しの雨粒と繁華街ネオンのしっとりした映像。",
        "prompt_en": (
            "Vertical 9:16 moody cinematic view through a dark rain-speckled taxi window at night in downtown Tokyo, "
            "soft blurred neon signs in electric blue, coral pink, and warm gold sliding slowly across the dark glass, "
            "shallow depth of field, cozy insider midnight vibe, no faces, no readable text."
        ),
        "recommended_filename": "veo_rain_cyber.mp4",
        "aspect_ratio": "9:16",
        "target_reel_type": "area_battle",
    },
    {
        "id": "veo_tiktok_hook",
        "title": "🎵 TikTok特化・渋谷スクランブル風ダークシアン×ルビー光跡（冒頭2秒ストップ率UP）",
        "scene_ja": "TikTokのスクロールを指止めするコントラスト強めのダークストリート光跡ボケ。文字セーフゾーンがくっきり浮き立つ設計。",
        "prompt_en": (
            "Vertical 9:16 dynamic luxury night street hyperlapse bokeh in Tokyo Shibuya and Shinjuku, "
            "deep obsidian shadows with vibrant cyan-emerald and ruby-rose light streaks gliding smoothly, "
            "ultra-clean dark center frame optimized for bold Japanese mobile UI cards, f/1.4 shallow depth of field, "
            "cinematic 4k, no faces, no readable text, no watermark."
        ),
        "recommended_filename": "veo_tiktok_hook.mp4",
        "aspect_ratio": "9:16",
        "target_reel_type": "tiktok_gap_shock",
    },
]

_REEL_THEMES = {
    "live_top5": {
        "accent": (244, 114, 182),
        "accent2": (251, 191, 36),
        "bar_left": (236, 72, 153),
        "bar_right": (56, 189, 248),
        "glow1": (236, 72, 153, 96),
        "glow2": (251, 191, 36, 86),
        "glow3": (56, 189, 248, 52),
        "bg_top": (8, 9, 18),
        "bg_mid": (20, 11, 26),
        "bg_bot": (7, 10, 19),
        "badge_bg": (72, 18, 48, 236),
        "preferred_videos": ("veo_neon.mp4", "veo_lounge.mp4"),
        "preferred_images": ("nb3_rainy_shibuya_9x16.jpg", "nb3_dome_afterglow_9x16.jpg", "neon_city_9x16.jpg", "luxury_lounge_9x16.jpg"),
    },
    "area_battle": {
        "accent": (56, 189, 248),
        "accent2": (251, 191, 36),
        "bar_left": (244, 114, 182),
        "bar_right": (56, 189, 248),
        "glow1": (56, 189, 248, 100),
        "glow2": (236, 72, 153, 88),
        "glow3": (168, 85, 247, 60),
        "bg_top": (6, 12, 24),
        "bg_mid": (14, 18, 34),
        "bg_bot": (8, 9, 18),
        "badge_bg": (14, 48, 74, 236),
        "preferred_videos": ("veo_city_battle.mp4", "veo_rain_cyber.mp4", "veo_neon.mp4"),
        "preferred_images": ("nb3_city_crossroads_9x16.jpg", "nb3_dome_afterglow_9x16.jpg", "neon_city_9x16.jpg"),
    },
    "ladies_zero_wait": {
        "accent": (244, 162, 184),
        "accent2": (238, 203, 148),
        "bar_left": (238, 190, 128),
        "bar_right": (244, 130, 170),
        "glow1": (244, 130, 170, 100),
        "glow2": (238, 196, 132, 92),
        "glow3": (192, 132, 252, 54),
        "bg_top": (18, 10, 18),
        "bg_mid": (30, 15, 26),
        "bg_bot": (11, 8, 14),
        "badge_bg": (68, 24, 44, 236),
        "preferred_videos": ("veo_rosegold.mp4", "veo_champagne.mp4", "veo_lounge.mp4"),
        "preferred_images": ("nb3_ladies_warm_lounge_9x16.jpg", "nb3_rainy_shibuya_9x16.jpg", "rosegold_vip_9x16.jpg"),
    },
    "tiktok_gap_shock": {
        "accent": (37, 244, 238),
        "accent2": (254, 88, 124),
        "bar_left": (254, 68, 114),
        "bar_right": (37, 212, 238),
        "glow1": (37, 244, 238, 94),
        "glow2": (254, 44, 85, 92),
        "glow3": (251, 191, 36, 56),
        "bg_top": (6, 10, 20),
        "bg_mid": (16, 12, 28),
        "bg_bot": (6, 8, 16),
        "badge_bg": (12, 46, 58, 240),
        "preferred_videos": ("veo_tiktok_hook.mp4", "veo_city_battle.mp4", "veo_neon.mp4"),
        "preferred_images": ("nb3_dome_afterglow_9x16.jpg", "nb3_city_crossroads_9x16.jpg", "neon_city_9x16.jpg"),
    },
    "tiktok_ladies_real": {
        "accent": (248, 150, 184),
        "accent2": (238, 206, 148),
        "bar_left": (238, 194, 128),
        "bar_right": (244, 118, 166),
        "glow1": (244, 118, 166, 98),
        "glow2": (238, 196, 132, 90),
        "glow3": (37, 244, 238, 48),
        "bg_top": (16, 9, 18),
        "bg_mid": (28, 14, 26),
        "bg_bot": (10, 7, 14),
        "badge_bg": (66, 20, 44, 240),
        "preferred_videos": ("veo_rosegold.mp4", "veo_tiktok_hook.mp4", "veo_lounge.mp4"),
        "preferred_images": ("nb3_ladies_warm_lounge_9x16.jpg", "rosegold_vip_9x16.jpg", "luxury_lounge_9x16.jpg"),
    },
    "tiktok_midnight_cliff": {
        "accent": (234, 196, 124),
        "accent2": (56, 189, 248),
        "bar_left": (244, 114, 182),
        "bar_right": (56, 189, 248),
        "glow1": (234, 196, 124, 92),
        "glow2": (56, 189, 248, 88),
        "glow3": (168, 85, 247, 58),
        "bg_top": (7, 9, 20),
        "bg_mid": (15, 16, 34),
        "bg_bot": (6, 8, 15),
        "badge_bg": (48, 36, 16, 240),
        "preferred_videos": ("veo_rain_cyber.mp4", "veo_tiktok_hook.mp4", "veo_lounge.mp4"),
        "preferred_images": ("nb3_rainy_shibuya_9x16.jpg", "nb3_city_crossroads_9x16.jpg", "neon_city_9x16.jpg"),
    },
}

_LINUX_NOTO_FONTS = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJKjp-Bold.otf",
)

_MEM_MP4_CACHE = collections.OrderedDict()  # cache_key -> {"ts": float, "bytes": bytes, "reel_type": str}
_MEM_MP4_MAX = 3  # in-process RAM copies only (512MB VM); shared Redis/turbo_store + /tmp cache unchanged
_MEM_CACHE_LOCK = threading.Lock()
_RENDER_SINGLEFLIGHT_LOCK = threading.Lock()

_BG_OVERSIZED_CACHE = collections.OrderedDict()
_BG_CACHE_LOCK = threading.Lock()
_BG_OVERSIZED_MAX = 4
_VIGNETTE_CACHE = collections.OrderedDict()  # (rt, for_video_bg) -> 720x1280 RGBA (~3.7MB each)
_VIGNETTE_MAX = 6
_VIGNETTE_LOCK = threading.Lock()


def enforce_brand_rule(text: str) -> str:
    """Ensure standalone brand prefix never appears without 'ラウンジ'."""
    if not text:
        return ""
    return _STANDALONE_BRAND_RE.sub(_FULL_BRAND_OLG, str(text))


def normalize_reel_type(reel_type: str) -> str:
    rt = (reel_type or "").strip().lower()
    return rt if rt in REEL_TEMPLATES else "live_top5"


def resolve_ffmpeg_bin() -> str:
    """
    Resolve FFmpeg executable path in strict priority order:
      1. `os.environ.get("FFMPEG_BIN")`
      2. `shutil.which("ffmpeg")`
      3. `imageio_ffmpeg.get_ffmpeg_exe()` (inside try/except ImportError)
      4. `None` if unavailable
    """
    env_bin = (os.environ.get("FFMPEG_BIN") or "").strip()
    if env_bin:
        if os.path.isfile(env_bin) and os.access(env_bin, os.X_OK):
            return env_bin
        resolved_env = shutil.which(env_bin)
        if resolved_env:
            return resolved_env

    which_bin = shutil.which("ffmpeg")
    if which_bin:
        return which_bin

    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.isfile(exe):
            return exe
    except ImportError:
        pass
    except Exception:
        pass

    return None


def _get_reel_font(size: int):
    """Reuse ogp_generator's cached bold Japanese font with Linux Noto CJK fallback."""
    f = ogp_generator._get_font(size)
    if f is not None:
        return f
    from PIL import ImageFont
    for p in _LINUX_NOTO_FONTS:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def list_available_backgrounds(reel_type: str = "live_top5", now_jst: datetime.datetime = None) -> dict:
    """
    Inspect `static/reels_bg/` and return available `.mp4` (Google Flow / Veo 3) videos
    and `.jpg` / `.png` portrait background images, plus the rotated active selection
    and Ken Burns camera drift profile so 4x/week Reels never reuse a static backdrop.
    """
    rt = normalize_reel_type(reel_type)
    theme = _REEL_THEMES[rt]
    eff_dt = _coerce_jst(now_jst)
    biz_dt = eff_dt - datetime.timedelta(hours=7)
    day_ord = biz_dt.toordinal()
    tpl_off = int(_TEMPLATE_BG_OFFSET.get(rt, 0))
    ken_burns_mode = _KEN_BURNS_MODES[(day_ord + tpl_off) % len(_KEN_BURNS_MODES)]
    bg_variant = (day_ord + tpl_off * 2) % 3

    videos = []
    images = []
    dir_exists = os.path.isdir(REELS_BG_DIR)

    if dir_exists:
        try:
            entries = sorted(os.listdir(REELS_BG_DIR))
        except Exception:
            entries = []
        for fname in entries:
            if fname.startswith("."):
                continue
            fpath = os.path.join(REELS_BG_DIR, fname)
            if not os.path.isfile(fpath):
                continue
            try:
                st = os.stat(fpath)
                if st.st_size <= 0:
                    continue
                meta = {
                    "filename": fname,
                    "path": fpath,
                    "size_kb": round(st.st_size / 1024.0, 1),
                    "mtime": int(st.st_mtime),
                }
            except Exception:
                continue
            low = fname.lower()
            if low.endswith(".mp4"):
                videos.append(meta)
            elif low.endswith((".jpg", ".jpeg", ".png", ".webp")):
                images.append(meta)

    selected_video = None
    if videos:
        by_name = {v["filename"]: v for v in videos}
        pref_vids = [by_name[pref] for pref in theme["preferred_videos"] if pref in by_name]
        seen_v = {v["filename"] for v in pref_vids}
        extra_vids = [
            v for v in sorted(videos, key=lambda x: (x["mtime"], x["filename"]), reverse=True)
            if v["filename"] not in seen_v
        ]
        vid_pool = pref_vids + extra_vids
        if vid_pool:
            selected_video = vid_pool[(day_ord + tpl_off) % len(vid_pool)]

    selected_image = None
    if not selected_video and images:
        # Use canonical sorted filename order + procedural_luxury (`None`) so bijection template offsets never collide across consecutive days
        canonical_imgs = sorted(images, key=lambda x: x["filename"])
        visual_pool = canonical_imgs + [None]
        selected_image = visual_pool[(day_ord + tpl_off) % len(visual_pool)]

    if selected_video:
        active_mode = "veo3_video"
        active_file = selected_video["filename"]
    elif selected_image:
        active_mode = "custom_image"
        active_file = selected_image["filename"]
    else:
        active_mode = "procedural_luxury"
        active_file = None

    return {
        "bg_dir": "static/reels_bg",
        "dir_exists": dir_exists,
        "videos": [
            {"filename": v["filename"], "size_kb": v["size_kb"], "mtime": v["mtime"]}
            for v in videos
        ],
        "images": [
            {"filename": im["filename"], "size_kb": im["size_kb"], "mtime": im["mtime"]}
            for im in images
        ],
        "active_mode": active_mode,
        "active_file": active_file,
        "ken_burns_mode": ken_burns_mode,
        "bg_variant": bg_variant,
        "selected_video_file": selected_video["filename"] if selected_video else None,
        "selected_video_mtime": selected_video["mtime"] if selected_video else 0,
        "selected_image_file": selected_image["filename"] if selected_image else None,
        "selected_image_mtime": selected_image["mtime"] if selected_image else 0,
    }


def _resolve_bg_paths(bg_info: dict) -> tuple:
    vf = bg_info.get("selected_video_file")
    imf = bg_info.get("selected_image_file")
    v_path = os.path.join(REELS_BG_DIR, vf) if vf else None
    im_path = os.path.join(REELS_BG_DIR, imf) if imf else None
    return v_path, int(bg_info.get("selected_video_mtime") or 0), im_path, int(bg_info.get("selected_image_mtime") or 0)


def _is_domestic_store(store: dict) -> bool:
    if not isinstance(store, dict):
        return False
    if store.get("region") == "Korea":
        return False
    uname = (store.get("name") or "").upper()
    return not any(k in uname for k in _KOREA_KEYWORDS)


def _safe_int(v, default: int = 0) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return default


def _enrich_store_entry(s: dict, preloaded_events: list = None) -> dict:
    raw_name = (s.get("name") or "").strip()
    w = max(0, int(s.get("women") or 0))
    m = max(0, int(s.get("men") or 0))
    tot = w + m
    wpct = int(round((w / tot) * 100)) if tot > 0 else 0
    mpct = (100 - wpct) if tot > 0 else 0

    ja_name = enforce_brand_rule(sns_editorial.natural_store_name(raw_name) or raw_name)
    casual_name = enforce_brand_rule(sns_editorial.casual_store_name(raw_name) or ja_name)
    info = store_master.get(raw_name) or {}
    area_label = enforce_brand_rule(info.get("area_label") or "主要エリア")

    ev_title = ""
    has_event = False
    if raw_name and preloaded_events:
        try:
            matched = events.get_events_for_store(
                raw_name,
                store_only=True,
                allow_blocking=False,
                preloaded_events=preloaded_events,
            ) or []
            if matched:
                has_event = True
                ev_title = enforce_brand_rule(str(matched[0].get("title") or "").strip())[:28]
        except Exception:
            pass

    ladies_eval = ladies_guide.evaluate_ladies_store_status(
        women=w,
        men=m,
        has_event=has_event,
    )

    # Measured midnight retention only; missing -> None (never synthesize from current headcount)
    mid_ret = _safe_int(s.get("midnight_retention_pct"), 0) if s.get("midnight_retention_pct") is not None else 0
    if mid_ret <= 0:
        mid_ret = None
    if s.get("midnight_label_short"):
        mid_lbl = enforce_brand_rule(str(s.get("midnight_label_short")))
    elif mid_ret is not None:
        mid_lbl = "深夜安定" if mid_ret >= 78 else "終電前推奨"
    else:
        mid_lbl = "深夜維持率 検証ログ蓄積中"

    return {
        "raw_name": raw_name,
        "ja_name": ja_name,
        "casual_name": casual_name,
        "area_label": area_label,
        "women": w,
        "men": m,
        "total": tot,
        "wpct": wpct,
        "mpct": mpct,
        "male_lead": m - w,
        "has_event": has_event,
        "event_title": ev_title,
        "ladies_score": float(ladies_eval.get("score") or 0.0),
        "ladies_tier": ladies_eval.get("tier") or "",
        "ladies_badge": enforce_brand_rule(ladies_eval.get("badge") or ""),
        "midnight_retention_pct": mid_ret,
        "midnight_label_short": mid_lbl,
    }


_REEL_CTX_MEMO = collections.OrderedDict()  # key -> (ts, ctx)
_REEL_CTX_MEMO_LOCK = threading.Lock()
_REEL_CTX_MEMO_TTL_SEC = 60.0
_REEL_CTX_MEMO_MAX = 8


def _reel_ctx_memo_key(dom_raw: list, rt: str, now_jst: datetime.datetime, is_fallback: bool) -> tuple:
    sig = tuple(sorted(
        (
            str(s.get("name") or ""),
            max(0, _safe_int(s.get("women"))),
            max(0, _safe_int(s.get("men"))),
            _safe_int(s.get("midnight_retention_pct"), 0) if s.get("midnight_retention_pct") is not None else -1,
            str(s.get("midnight_label_short") or ""),
            str(s.get("region") or ""),
        )
        for s in dom_raw
    ))
    return (sig, rt, now_jst.strftime("%Y%m%d%H%M"), bool(is_fallback))


def build_reel_context(
    stores: list,
    reel_type: str = "live_top5",
    now_jst: datetime.datetime = None,
) -> dict:
    """
    Build structured, verified domestic crowd context for all Reel video templates.

    Short-lived (60s / max 8 entries) memo cache keyed by
    `(store headcount signature, rt, minute, is_fallback)` so one posting flow that calls this
    8-10 times (caption / AI caption / QA / renderer / scheduler) only computes it once.
    """
    rt = normalize_reel_type(reel_type)
    now_jst = now_jst or datetime.datetime.now(JST)
    if now_jst.tzinfo is None:
        now_jst = now_jst.replace(tzinfo=JST)

    dom_raw = [s for s in (stores or []) if _is_domestic_store(s)]
    live_total_people = sum(max(0, _safe_int(s.get("women"))) + max(0, _safe_int(s.get("men"))) for s in dom_raw)
    is_fallback = (not dom_raw) or live_total_people == 0

    memo_key = _reel_ctx_memo_key(dom_raw, rt, now_jst, is_fallback)
    now_ts = time.time()
    with _REEL_CTX_MEMO_LOCK:
        hit = _REEL_CTX_MEMO.get(memo_key)
        if hit and (now_ts - hit[0]) <= _REEL_CTX_MEMO_TTL_SEC:
            _REEL_CTX_MEMO.move_to_end(memo_key)
            return dict(hit[1])

    ctx = _build_reel_context_uncached(dom_raw, rt, now_jst, is_fallback)
    with _REEL_CTX_MEMO_LOCK:
        _REEL_CTX_MEMO.pop(memo_key, None)
        _REEL_CTX_MEMO[memo_key] = (now_ts, ctx)
        while len(_REEL_CTX_MEMO) > _REEL_CTX_MEMO_MAX:
            _REEL_CTX_MEMO.popitem(last=False)
    return dict(ctx)


def _build_insufficient_reel_context(rt: str, now_jst: datetime.datetime, time_label: str, wd_str: str) -> dict:
    """Honest empty context: no live measurements -> no headcounts, no ratios, no fabricated stores."""
    ctx = {
        "reel_type": rt,
        "now_jst": now_jst,
        "time_label": time_label,
        "weekday_ja": wd_str,
        "is_fallback": True,
        "data_status": "insufficient",
        "stores": [],
        "active_store_count": 0,
        "total_store_count": 0,
        "total_women": 0,
        "total_men": 0,
        "overall_wpct": None,
        "top5_volume": [],
        "anaba_pickups": [],
        "area_battles": [],
        "best_ratio_zone": None,
        "ladies_top5": [],
        "gap_pairs": [],
        "has_same_hub_gap": False,
        "midnight_top4": [],
    }
    nar_script = voice_narration.build_reel_narration_script(ctx)
    ctx["narration_script"] = nar_script
    ctx["narration_phonetic"] = voice_narration.to_tts_phonetic_japanese(nar_script)
    return ctx


def _build_reel_context_uncached(
    dom_raw: list,
    rt: str,
    now_jst: datetime.datetime,
    is_fallback: bool,
) -> dict:
    weekdays_ja = ["月", "火", "水", "木", "金", "土", "日"]
    wd_str = weekdays_ja[now_jst.weekday()]
    time_label = f"{now_jst.month}/{now_jst.day}({wd_str}) {now_jst.strftime('%H:%M')}"

    if is_fallback:
        return _build_insufficient_reel_context(rt, now_jst, time_label, wd_str)

    try:
        cached_events = events.fetch_all_events(force_refresh=False, allow_blocking=False) or []
    except Exception:
        cached_events = []

    enriched = [_enrich_store_entry(s, preloaded_events=cached_events) for s in dom_raw]
    active_stores = [s for s in enriched if s["total"] > 0] or enriched

    total_women = sum(s["women"] for s in active_stores)
    total_men = sum(s["men"] for s in active_stores)
    total_all = total_women + total_men
    overall_wpct = int(round((total_women / total_all) * 100)) if total_all > 0 else None

    # 1. Live Top 5 by female headcount + high-ratio (>=55%) anaba pickups
    top5_volume = sorted(
        active_stores,
        key=lambda x: (x["women"], x["wpct"], x["men"]),
        reverse=True,
    )[:5]

    high_ratio_pool = [s for s in active_stores if s["women"] >= 6 and s["wpct"] >= 55]
    if len(high_ratio_pool) < 3:
        high_ratio_pool = [s for s in active_stores if s["women"] >= 4] or list(active_stores)
    anaba_pickups = sorted(
        high_ratio_pool,
        key=lambda x: (x["wpct"], x["women"], -x["men"]),
        reverse=True,
    )[:3]

    # 2. Area Battle: Shinjuku vs Umeda vs Shibuya
    battle_defs = [
        ("shinjuku", "新宿エリア", "TOKYO SHINJUKU", ("新宿", "SHINJUKU", "NISHISHINJUKU")),
        ("umeda", "梅田エリア", "OSAKA UMEDA", ("梅田", "茶屋町", "大阪駅前", "天満", "UMEDA", "CHAYAMACHI")),
        ("shibuya", "渋谷エリア", "TOKYO SHIBUYA", ("渋谷", "恵比寿", "SHIBUYA", "EBISU")),
    ]
    area_battles = []
    for z_key, z_label, z_en, kw_tuple in battle_defs:
        matched = [
            s for s in enriched
            if any(k in (s["raw_name"].upper()) or k in s["ja_name"] for k in kw_tuple)
        ]
        zw = sum(s["women"] for s in matched)
        zm = sum(s["men"] for s in matched)
        ztot = zw + zm
        # Zone without measured people keeps 0 internally (sorting/bar) and is labelled "集計待ち" on display
        zwpct = int(round((zw / ztot) * 100)) if ztot > 0 else 0

        active_m = [s for s in matched if s["total"] > 0] or matched
        best_st = None
        if active_m:
            best_st = sorted(
                active_m,
                key=lambda x: (1 if x["women"] >= 6 else 0, x["wpct"], x["women"], -x["men"]),
                reverse=True,
            )[0]

        area_battles.append({
            "key": z_key,
            "label": z_label,
            "en_tag": z_en,
            "store_count": len(matched),
            "women": zw,
            "men": zm,
            "total": ztot,
            "wpct": zwpct,
            "best_store": best_st,
            "is_leader": False,
        })

    if area_battles:
        leader_idx = max(
            range(len(area_battles)),
            key=lambda idx: (area_battles[idx]["women"], area_battles[idx]["wpct"]),
        )
        area_battles[leader_idx]["is_leader"] = True
        measured_zones = [z for z in area_battles if z["total"] > 0]
        best_ratio_zone = max(measured_zones, key=lambda z: (z["wpct"], z["women"])) if measured_zones else None
    else:
        best_ratio_zone = None

    # 3. Ladies Zero-Wait Top 5 (male-leading or balanced active lounges)
    ladies_sorted = sorted(
        active_stores,
        key=lambda x: (
            1 if (x["men"] >= 4 and x["men"] >= x["women"]) else 0,
            x["ladies_score"],
            x["male_lead"],
            x["men"],
        ),
        reverse=True,
    )[:5]

    # 4. TikTok Same-Area Gap Pairs (walkable same-station heaven vs male-wait contrast)
    hub_defs = [
        ("新宿徒歩4分圏", ("新宿", "SHINJUKU", "NISHISHINJUKU")),
        ("梅田徒歩4分圏", ("梅田", "茶屋町", "大阪駅前", "天満", "UMEDA", "CHAYAMACHI")),
        ("渋谷・恵比寿圏", ("渋谷", "恵比寿", "SHIBUYA", "EBISU")),
        ("難波・心斎橋圏", ("難波", "心斎橋", "NAMBA", "SHINSAIBASHI")),
        ("名古屋・栄圏", ("名古屋", "栄", "NAGOYA", "SAKAE")),
        ("福岡・天神圏", ("福岡", "天神", "小倉", "FUKUOKA", "TENJIN")),
    ]
    gap_pairs = []
    for hub_label, kw_tuple in hub_defs:
        hub_stores = [
            s for s in active_stores
            if s["total"] >= 4 and any(k in s["raw_name"].upper() or k in s["ja_name"] or k in s["area_label"] for k in kw_tuple)
        ]
        if len(hub_stores) >= 2:
            by_w = sorted(hub_stores, key=lambda x: (x["wpct"], x["women"]), reverse=True)
            hi_s = by_w[0]
            lo_s = by_w[-1]
            if hi_s["raw_name"] != lo_s["raw_name"]:
                gap_pairs.append({
                    "hub_label": hub_label,
                    "heaven_store": hi_s,
                    "crowded_store": lo_s,
                    "gap_pt": max(1, hi_s["wpct"] - lo_s["wpct"]),
                    "is_same_hub": True,
                })
    gap_pairs.sort(key=lambda g: (g["gap_pt"], g["heaven_store"]["women"]), reverse=True)
    if len(gap_pairs) < 3 and len(active_stores) >= 2:
        by_global_w = sorted(active_stores, key=lambda x: (x["wpct"], x["women"]), reverse=True)
        for idx_fb in range(min(3 - len(gap_pairs), len(by_global_w) // 2)):
            hi_fb = by_global_w[idx_fb]
            lo_fb = by_global_w[-(idx_fb + 1)]
            if hi_fb["raw_name"] != lo_fb["raw_name"]:
                same_area = (hi_fb["area_label"] == lo_fb["area_label"])
                gap_pairs.append({
                    "hub_label": hi_fb["area_label"] if same_area else f"{hi_fb['area_label']} vs {lo_fb['area_label']}",
                    "heaven_store": hi_fb,
                    "crowded_store": lo_fb,
                    "gap_pt": max(1, hi_fb["wpct"] - lo_fb["wpct"]),
                    "is_same_hub": same_area,
                })
    gap_pairs = gap_pairs[:3]
    has_same_hub_gap = any(bool(gp.get("is_same_hub")) and int(gp.get("gap_pt") or 0) >= 8 for gp in gap_pairs)

    # 5. TikTok Midnight Cliff Survivors Top 4
    midnight_top4 = sorted(
        active_stores,
        key=lambda x: (
            1 if x["women"] >= 8 else 0,
            x["midnight_retention_pct"] if x["midnight_retention_pct"] is not None else -1,
            x["wpct"],
            x["women"],
        ),
        reverse=True,
    )[:4]

    ctx = {
        "reel_type": rt,
        "now_jst": now_jst,
        "time_label": time_label,
        "weekday_ja": wd_str,
        "is_fallback": False,
        "data_status": "ok",
        "stores": active_stores,
        "active_store_count": len(active_stores),
        "total_store_count": max(60, len(enriched)),
        "total_women": total_women,
        "total_men": total_men,
        "overall_wpct": overall_wpct,
        "top5_volume": top5_volume,
        "anaba_pickups": anaba_pickups,
        "area_battles": area_battles,
        "best_ratio_zone": best_ratio_zone,
        "ladies_top5": ladies_sorted,
        "gap_pairs": gap_pairs,
        "has_same_hub_gap": has_same_hub_gap,
        "midnight_top4": midnight_top4,
    }
    nar_script = voice_narration.build_reel_narration_script(ctx)
    ctx["narration_script"] = nar_script
    ctx["narration_phonetic"] = voice_narration.to_tts_phonetic_japanese(nar_script)
    return ctx


REEL_RECENT_TYPES_KEY = "reel_recent_types"
TK_RECENT_TYPES_KEY = "tiktok_recent_types"
REEL_LAST_POST_META_KEY = "reel_last_post_meta"


def _coerce_jst(dt: datetime.datetime = None) -> datetime.datetime:
    if dt is None:
        return datetime.datetime.now(JST)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=JST)
    return dt.astimezone(JST)


def get_recent_reel_types(platform: str = "instagram", limit: int = 4) -> list:
    """Return recently auto-published Reel/TikTok template keys (newest first)."""
    try:
        import job_state
        import json
        key = TK_RECENT_TYPES_KEY if platform == "tiktok" else REEL_RECENT_TYPES_KEY
        raw = job_state.get_value(key, allow_blocking=False)
        if not raw:
            return []
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(x) for x in parsed if x][:limit]
    except Exception:
        pass
    return []


def get_last_reel_post_meta(platform: str = "instagram") -> dict:
    """Return metadata (`{'rt': str, 'biz_date': 'YYYY-MM-DD'}`) of the last scheduled Reel."""
    if platform != "instagram":
        return {}
    try:
        import job_state
        import json
        raw = job_state.get_value(REEL_LAST_POST_META_KEY, allow_blocking=False)
        if raw:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
    except Exception:
        pass
    return {}


def record_recent_reel_type(
    reel_type: str,
    platform: str = "instagram",
    now_jst: datetime.datetime = None,
) -> None:
    """Persist published template key (and business-date meta) so consecutive scheduled videos never repeat layout or background."""
    rt = normalize_reel_type(reel_type)
    try:
        import job_state
        import json
        key = TK_RECENT_TYPES_KEY if platform == "tiktok" else REEL_RECENT_TYPES_KEY
        cur = get_recent_reel_types(platform=platform, limit=6)
        chron = [rt] + cur[:5]
        job_state.set_value(key, json.dumps(chron[:6], ensure_ascii=False))
        if platform == "instagram":
            eff_dt = _coerce_jst(now_jst)
            biz_date = (eff_dt - datetime.timedelta(hours=7)).strftime("%Y-%m-%d")
            job_state.set_value(
                REEL_LAST_POST_META_KEY,
                json.dumps({"rt": rt, "biz_date": biz_date}, ensure_ascii=False),
            )
    except Exception as e:
        logger.debug(f"record_recent_reel_type skipped: {e}")


def select_scheduled_reel_type(
    stores: list,
    now_jst: datetime.datetime = None,
    recent_types: list = None,
    platform: str = "instagram",
) -> str:
    """
    Intelligently rotate Reel/TikTok templates based on live crowd shape, time of night, day of week,
    and recent history so scheduled vertical videos (including 2x/day 20:00 + 22:50 IG Reels)
    never repeat the same visual template, background image, or Ken Burns camera drift back-to-back.
    """
    now_jst = _coerce_jst(now_jst)
    biz_dt = now_jst - datetime.timedelta(hours=7)
    biz_date_str = biz_dt.strftime("%Y-%m-%d")
    wd = biz_dt.weekday()  # 0=Mon .. 6=Sun
    recent = list(recent_types) if recent_types is not None else get_recent_reel_types(platform=platform, limit=4)
    last_1 = recent[0] if len(recent) >= 1 else ""
    last_2 = recent[1] if len(recent) >= 2 else ""

    ctx = build_reel_context(stores, reel_type="live_top5", now_jst=now_jst)
    gap_pairs = ctx.get("gap_pairs") or []
    same_hub_gap_pt = max(
        (
            int(gp.get("gap_pt") or 0)
            for gp in gap_pairs
            if gp.get("is_same_hub", " vs " not in str(gp.get("hub_label") or ""))
        ),
        default=0,
    )
    has_real_hub_gap = same_hub_gap_pt >= 8
    ladies_cands = [s for s in (ctx.get("ladies_top5") or []) if int(s.get("men") or 0) > int(s.get("women") or 0) and int(s.get("men") or 0) >= 6]

    if platform == "tiktok":
        pool = ["tiktok_gap_shock", "tiktok_ladies_real", "tiktok_midnight_cliff"]
        if now_jst.hour >= 22 or now_jst.hour <= 3:
            preferred = ["tiktok_midnight_cliff", "tiktok_gap_shock", "tiktok_ladies_real"]
        elif wd in (2, 3) and len(ladies_cands) >= 2:
            preferred = ["tiktok_ladies_real", "tiktok_gap_shock", "tiktok_midnight_cliff"]
        else:
            rot = biz_dt.toordinal() % len(pool)
            preferred = pool[rot:] + pool[:rot]
        if not has_real_hub_gap and "tiktok_gap_shock" in preferred:
            preferred = [x for x in preferred if x != "tiktok_gap_shock"] + ["tiktok_gap_shock"]
        for cand in preferred:
            if cand != last_1:
                return cand
        return preferred[0]

    # Instagram Reels (2x/day Plan B: daily 20:00 1st-venue slot + active-night 22:50 2nd-venue/midnight slot)
    # Rotate across 5 distinct visual templates (unlocking `tiktok_midnight_cliff` for the 22:50 late-night slot)
    is_late_ig_slot = (now_jst.hour >= 22 or now_jst.hour <= 3)
    if is_late_ig_slot:
        late_order = ["tiktok_midnight_cliff", "area_battle", "tiktok_gap_shock", "live_top5", "ladies_zero_wait"]
        rot = biz_dt.toordinal() % 3  # alternate lead between midnight_cliff, area_battle, gap_shock across nights
        head = late_order[:3]
        ranked = head[rot:] + head[:rot] + late_order[3:]
        if len(ladies_cands) < 2 and "ladies_zero_wait" in ranked:
            ranked = [x for x in ranked if x != "ladies_zero_wait"] + ["ladies_zero_wait"]
    elif wd == 2 and len(ladies_cands) >= 2:
        ranked = ["ladies_zero_wait", "area_battle", "live_top5", "tiktok_gap_shock"]
    elif wd == 3:
        ranked = ["area_battle", "tiktok_gap_shock", "live_top5", "ladies_zero_wait"]
    elif same_hub_gap_pt >= 16 and (biz_dt.toordinal() % 2 == 1):
        ranked = ["tiktok_gap_shock", "live_top5", "area_battle", "ladies_zero_wait"]
    else:
        base_order = ["live_top5", "area_battle", "tiktok_gap_shock", "ladies_zero_wait"]
        rot = biz_dt.toordinal() % len(base_order)
        ranked = base_order[rot:] + base_order[:rot]
        if len(ladies_cands) < 2 and "ladies_zero_wait" in ranked:
            ranked = [x for x in ranked if x != "ladies_zero_wait"] + ["ladies_zero_wait"]

    if not has_real_hub_gap and "tiktok_gap_shock" in ranked and len(ranked) > 1:
        ranked = [x for x in ranked if x != "tiktok_gap_shock"]

    # Closed-Loop Bandit Reranking (Loop 2): when empirical IG Reel watch-time / skip-rate boosts exist,
    # promote higher-retention UCB1 templates while preserving cold-start determinism and anti-collision rules.
    try:
        import pdca_engine
        act_dir = pdca_engine.get_active_directives(allow_blocking=False) or {}
        reel_boosts = act_dir.get("reel_template_boosts") or {}
        if isinstance(reel_boosts, dict) and any(abs(float(v or 0.0)) >= 0.05 for v in reel_boosts.values()):
            demoted_tail = []
            if len(ladies_cands) < 2 and "ladies_zero_wait" in ranked and len(ranked) > 1:
                ranked = [x for x in ranked if x != "ladies_zero_wait"]
                demoted_tail.append("ladies_zero_wait")
            orig_pos = {rt_k: idx for idx, rt_k in enumerate(ranked)}
            ranked = sorted(
                ranked,
                key=lambda rt_k: (-round(float(reel_boosts.get(rt_k, 0.0)), 2), orig_pos[rt_k]),
            ) + demoted_tail
    except Exception:
        pass

    # Determine exact business date of `last_1` so both same-day 20:00->22:50 AND cross-day transitions avoid visual/Ken-Burns collision
    prev_ref_dt = None
    if last_1:
        last_meta = get_last_reel_post_meta("instagram") if recent_types is None else {}
        meta_bdate = str(last_meta.get("biz_date") or "").strip()
        if meta_bdate == biz_date_str:
            prev_ref_dt = now_jst
        elif meta_bdate:
            try:
                y_i, m_i, d_i = (int(p) for p in meta_bdate.split("-"))
                prev_ref_dt = datetime.datetime(y_i, m_i, d_i, 20, 15, tzinfo=JST)
            except Exception:
                prev_ref_dt = now_jst - datetime.timedelta(days=1)
        else:
            prev_ref_dt = now_jst if is_late_ig_slot else (now_jst - datetime.timedelta(days=1))

    prev_bg = list_available_backgrounds(last_1, now_jst=prev_ref_dt) if (last_1 and prev_ref_dt) else None
    prev_vis = (prev_bg["active_file"] or f"procedural:{prev_bg['bg_variant']}") if prev_bg else None
    prev_kb = prev_bg["ken_burns_mode"] if prev_bg else None

    def _no_visual_collision(cand_rt: str) -> bool:
        if not prev_bg:
            return True
        c_bg = list_available_backgrounds(cand_rt, now_jst=now_jst)
        c_vis = c_bg["active_file"] or f"procedural:{c_bg['bg_variant']}"
        return c_vis != prev_vis and c_bg["ken_burns_mode"] != prev_kb

    for cand in ranked:
        if cand != last_1 and cand != last_2 and _no_visual_collision(cand):
            return cand
    for cand in ranked:
        if cand != last_1 and _no_visual_collision(cand):
            return cand
    for cand in ranked:
        if cand != last_1 and cand != last_2:
            return cand
    for cand in ranked:
        if cand != last_1:
            return cand
    return ranked[0]


def _pick_reel_tag_line(reel_type: str, seed_num: int, weekday: int = None) -> str:
    """Return 4–5 specific rotated, weekday-consistent hashtags (always including `#相席ナビ`) instead of repetitive 9-tag blocks."""
    tag_sets = {
        "area_battle": (
            "#相席ナビ #相席ラウンジ #オリエンタルラウンジ #新宿夜遊び #梅田グルメ",
            "#相席ナビ #相席ラウンジ #ag #JIS #渋谷グルメ",
            "#相席ナビ #相席ラウンジ #オリエンタルラウンジ #2軒目 #夜遊び",
        ),
        "ladies_zero_wait": (
            "#相席ナビ #相席ラウンジ #女子会 #オリエンタルラウンジ #2軒目",
            "#相席ナビ #女子会ディナー #相席ラウンジ #ag #夜カフェ",
            "#相席ナビ #相席ラウンジ #週末女子会 #JIS #オリエンタルラウンジ",
        ),
        "tiktok_gap_shock": (
            "#相席ナビ #相席ラウンジ #オリエンタルラウンジ #新宿夜遊び #梅田夜遊び",
            "#相席ナビ #相席ラウンジ #ag #JIS #渋谷夜遊び",
            "#相席ナビ #相席ラウンジ #オリエンタルラウンジ #2軒目探し #相席",
        ),
        "tiktok_ladies_real": (
            "#相席ナビ #相席ラウンジ #女子会 #オリエンタルラウンジ #夜カフェ",
            "#相席ナビ #週末女子会 #相席ラウンジ #ag #2軒目",
            "#相席ナビ #相席ラウンジ #女子会ディナー #JIS #オリエンタルラウンジ",
        ),
        "tiktok_midnight_cliff": (
            "#相席ナビ #相席ラウンジ #オリエンタルラウンジ #2軒目 #終電後",
            "#相席ナビ #相席ラウンジ #JIS #ag #深夜グルメ",
            "#相席ナビ #相席ラウンジ #オリエンタルラウンジ #新宿 #梅田",
        ),
        "live_top5": (
            "#相席ナビ #相席ラウンジ #オリエンタルラウンジ #新宿 #梅田",
            "#相席ナビ #相席ラウンジ #ag #JIS #渋谷",
            "#相席ナビ #相席ラウンジ #オリエンタルラウンジ #2軒目 #夜遊び",
        ),
    }
    opts = tag_sets.get(reel_type) or tag_sets["live_top5"]
    line = opts[seed_num % len(opts)]
    if weekday in (0, 1, 2, 3):
        line = line.replace("#週末女子会", "#仕事帰り女子会")
    return line


def build_reel_caption(
    stores: list,
    reel_type: str = "live_top5",
    now_jst: datetime.datetime = None,
) -> str:
    """
    Generate human-voiced, cliché-free, save-worthy caption + 4–5 rotated hashtags
    for Instagram Reels / TikTok / YouTube Shorts.
    Strictly uses full 'オリエンタルラウンジ' and zero backstage clichés across all generated text.
    """
    ctx = build_reel_context(stores, reel_type=reel_type, now_jst=now_jst)
    rt = ctx["reel_type"]
    t_lbl = ctx["time_label"]
    eff_dt = _coerce_jst(now_jst)
    biz_dt = eff_dt - datetime.timedelta(hours=7)
    seed_num = biz_dt.toordinal() + sum(ord(ch) for ch in rt)
    mode_note = f"（{t_lbl} 時点）"
    tags_line = _pick_reel_tag_line(rt, seed_num, weekday=biz_dt.weekday())

    if ctx.get("data_status") == "insufficient":
        # Honest off-hours caption: no headcounts / ratios / fabricated stores
        caption = (
            f"現在は営業時間外のため、リアルタイム人数の検証ログを集計準備中です（{t_lbl} 時点）。\n\n"
            "18時以降は全国の相席ラウンジ（オリエンタルラウンジ・ag・JIS ほか）の現在人数と男女比を毎分自動更新します。\n"
            "日中は曜日・時間帯別の統計と料金比較をプロフィールのリンク『相席ナビ』（aiseki-navi.com）で公開中です🔍\n\n"
            f"{tags_line}"
        )
        return enforce_brand_rule(caption)

    if rt == "area_battle":
        zones = ctx["area_battles"]
        leader = next((z for z in zones if z.get("is_leader")), zones[0] if zones else None)
        ratio_win = ctx["best_ratio_zone"] or leader
        z_lines = []
        for z in zones:
            bs = z.get("best_store")
            bs_txt = f"｜狙い目：{bs['casual_name']}（女{bs['women']}:男{bs['men']}）" if bs else ""
            crown = "👑" if z.get("is_leader") else "⚡"
            if z.get("total", 0) > 0:
                z_lines.append(
                    f"{crown} {z['label']}：女性{z['women']}名 / 男性{z['men']}名（女性比{z['wpct']}%）{bs_txt}"
                )
            else:
                z_lines.append(f"{crown} {z['label']}：集計待ち")
        joined_z = "\n".join(z_lines)
        lead_name = leader["label"] if leader else "新宿エリア"
        ratio_name = ratio_win["label"] if ratio_win else "梅田エリア"
        openers = (
            f"同じ時間帯でも街によって男女比の空気ってここまで変わるんですよね{mode_note}",
            f"新宿・梅田・渋谷、今夜いま一番バランスが良い街を並べてみました{mode_note}",
            f"1軒目を出る前に知っておきたい、3大エリアのリアルな温度差メモです{mode_note}",
            f"今夜の3大激戦区、人数ボリュームと入りやすさで綺麗に割れてます{mode_note}",
        )
        closers = (
            "お店に向かう直前の現在人数と男女比は、プロフィールのリンク『相席ナビ』（aiseki-navi.com）から3秒で見られます。\n✈️ 一緒に行く相方へ「今日どこ行く？」のDM送信 ＆ 📌 誰にもバレない【保存】で2軒目メモにどうぞ。",
            "全国60店舗超のいま現在の人数と料金比較はプロフの『相席ナビ』（aiseki-navi.com）に置いてます🔍\n✈️ 相方との作戦会議にDMで共有 ＆ 📌 入店3分前に見返す用の【保存】もぜひ。",
            "改札を出る前に『相席ナビ』（aiseki-navi.com）で近くの別ブランドを見比べるだけで受付待ちを回避できます。\n✈️ 今日・週末一緒に行く友達へDM送信 ＆ 📌【右下の保存】がおすすめです。",
        )
        caption = (
            f"{openers[seed_num % len(openers)]}\n\n"
            f"{joined_z}\n\n"
            f"人数が一番集まっているのは【{lead_name}】、男性が待ち時間を避けて座りやすい比率なのは【{ratio_name}】。\n"
            f"同じ駅でも徒歩3〜4分の別ブランド（オリエンタルラウンジ・ag・JIS）を見比べるだけで体感がガラッと変わります。\n\n"
            f"{closers[seed_num % len(closers)]}\n\n"
            f"{tags_line}"
        )
        return enforce_brand_rule(caption)

    if rt == "ladies_zero_wait":
        l_top = ctx["ladies_top5"][:4]
        l_lines = []
        for idx, s in enumerate(l_top, start=1):
            perk_s = f"・🎁{s['event_title']}" if s.get("event_title") else ""
            l_lines.append(
                f"・{idx}位：{s['ja_name']}（男性{s['men']}名 / 女性{s['women']}名{perk_s}）"
            )
        joined_l = "\n".join(l_lines)
        openers = (
            f"せっかく準備して出た夜に、受付で待たされるのだけは避けたいですよね💄{mode_note}",
            f"友達とディナー帰りにふらっと寄りやすい、いま男性先行で案内がスムーズなお店メモ🥂{mode_note}",
            f"女子2人組でラウンジ寄るなら、実は女性過多のお店より男性先行店のほうが圧倒的に快適だったりします{mode_note}",
            f"いま受付待ちほぼゼロでそのまま乾杯しやすそうな狙い目ラウンジ上位です✨{mode_note}",
        )
        closers = (
            "いま女子待ちゼロ圏の店舗一覧と限定フード・特典は、プロフィールのリンク『相席ナビ』（aiseki-navi.com）から見られます🔍\n✈️ 一緒に行く友達へ「ここ寄る？」とDM送信 ＆ 📌 誰にもバレない【保存】で2軒目メモにどうぞ🥂",
            "角が立たない席替えのコツや全国の現在人数はプロフの『相席ナビ』（aiseki-navi.com）にまとめてあります📌\n✈️ 友達へのDM共有 ＆ 行く直前に見返せる【保存】もぜひ。",
            "お店に入る3分前にプロフィールの『相席ナビ』（aiseki-navi.com）を覗いてから動くのが一番ラクです✨\n✈️ 週末一緒に行く友達へDM送信 ＆ 📌 女子会用に【右下の保存】をどうぞ。",
        )
        caption = (
            f"{openers[seed_num % len(openers)]}\n\n"
            f"{joined_l}\n\n"
            f"女性比率が70%超えで女子が集中している店舗より、男性が先に盛り上がっている店舗を選ぶ方が席替えもスムーズです。\n\n"
            f"{closers[seed_num % len(closers)]}\n\n"
            f"{tags_line}"
        )
        return enforce_brand_rule(caption)

    if rt == "tiktok_gap_shock":
        gp_list = ctx.get("gap_pairs") or []
        has_hub_gap = bool(ctx.get("has_same_hub_gap"))
        gp_lines = []
        for idx, gp in enumerate(gp_list[:3], start=1):
            hi = gp["heaven_store"]
            lo = gp["crowded_store"]
            gp_lines.append(
                f"📍 {gp['hub_label']}（比率差 {gp['gap_pt']}pt）\n"
                f"　🟢 狙い目：{hi['ja_name']}（女{hi['women']}:男{hi['men']}｜女性比{hi['wpct']}%）\n"
                f"　🔴 対照店：{lo['ja_name']}（女{lo['women']}:男{lo['men']}｜女性比{lo['wpct']}%）"
            )
        joined_gp = "\n".join(gp_lines)
        if has_hub_gap:
            openers = (
                f"同じ駅で徒歩4分しか離れてないのに、お店のドア1枚でここまで男女比が変わります{mode_note}",
                f"「今日はどこも混んでそう…」って諦める前に見てほしい、同じ駅の中のリアルな男女比ギャップ📊{mode_note}",
                f"1軒目終わりにそのまま一番近い店へ並ぶと損しやすい理由がこれです{mode_note}",
            )
            mid_tip = "同じ駅でもブランド（オリエンタルラウンジ・ag・JIS・ヤタコイ・ASOBIBAR）で集まる年齢感や時間帯の波が違うので、向かう直前に見比べるのがいちばん確実です。"
        else:
            openers = (
                f"同じ夜の時間帯でも、選ぶブランドひとつでここまで男女比の空気が変わります{mode_note}",
                f"「今夜はどこも混んでそう…」って決めてしまう前に見てほしい、リアルタイム男女比ギャップ📊{mode_note}",
                f"ノープランで1店舗目へ入る前に、いま座りやすい店舗との比率差だけ置いておきます{mode_note}",
            )
            mid_tip = "向かう直前にブランド横断（オリエンタルラウンジ・ag・JIS・ヤタコイ・ASOBIBAR）で現在人数を見比べるだけで、今夜の気分に合うお店が見つかります。"
        caption = (
            f"{openers[seed_num % len(openers)]}\n\n"
            f"{joined_gp}\n\n"
            f"{mid_tip}\n\n"
            f"全国60店舗超の現在人数と料金シミュレーターはプロフの『相席ナビ』（aiseki-navi.com）から無料で見られます🔍\n"
            f"✈️ 今夜・週末一緒に行く相方にDMで送っておく用 ＆ 📌 入店3分前の見返し用に【保存】どうぞ\n\n"
            f"{tags_line}"
        )
        return enforce_brand_rule(caption)

    if rt == "tiktok_ladies_real":
        l_top = ctx["ladies_top5"][:4]
        l_lines = "\n".join(
            f"🥂 {idx}位：{s['ja_name']}（男性{s['men']}名 / 女性{s['women']}名"
            + (f"・🎁{s['event_title']}）" if s.get("event_title") else "）")
            for idx, s in enumerate(l_top, start=1)
        )
        openers = (
            f"女子ペアで「女性70%超えの店舗」に行くと、実は受付待ちになったり席替えが止まりやすいって知ってました？💄{mode_note}",
            f"女子2人組がいま受付待ちゼロでスマートに乾杯しやすい、男性先行ラウンジ上位4店です🥂{mode_note}",
            f"2軒目や夜カフェ代わりに使うなら、行く直前に男性先行のお店を選ぶのが一番ラクです✨{mode_note}",
        )
        caption = (
            f"{openers[seed_num % len(openers)]}\n\n"
            f"{l_lines}\n\n"
            f"現在人数と今夜の女子向け特典はプロフの『相席ナビ』（aiseki-navi.com）から3秒でチェックできます🔍\n"
            f"✈️ 一緒に行く友達へDMで送る用 ＆ 📌 女子会の2軒目メモに【保存】どうぞ🥂\n\n"
            f"{tags_line}"
        )
        return enforce_brand_rule(caption)

    if rt == "tiktok_midnight_cliff":
        m_top = ctx.get("midnight_top4") or ctx["top5_volume"][:4]
        m_lines = "\n".join(
            (
                f"🌙 {idx}位：{s['ja_name']}（女{s['women']}:男{s['men']}｜終電後維持 {s['midnight_retention_pct']}%）"
                if s.get("midnight_retention_pct") is not None
                else f"🌙 {idx}位：{s['ja_name']}（女{s['women']}:男{s['men']}）"
            )
            for idx, s in enumerate(m_top[:4], start=1)
        )
        openers = (
            f"相席ラウンジには「23時20分の終電崖」があって、終電で一気に人が引く店と深夜0時過ぎから逆転で伸びる店に分かれます🌙{mode_note}",
            f"終電を逃したあとや23時過ぎの2軒目で外しにくい、深夜維持率が高いラウンジ上位です🌙{mode_note}",
            f"23時半を境に街の空気がガラッと変わるので、遅い時間ほど深夜強い系の店舗を選ぶのが鉄則です{mode_note}",
        )
        caption = (
            f"{openers[seed_num % len(openers)]}\n\n"
            f"{m_lines}\n\n"
            f"全国60店舗超の現在人数と深夜維持率はプロフの『相席ナビ』（aiseki-navi.com）で公開中🔍\n"
            f"✈️ 1軒目で一緒の相方へDM送信 ＆ 📌 終電後の2軒目用に【保存】しておくと役立ちます\n\n"
            f"{tags_line}"
        )
        return enforce_brand_rule(caption)

    # Default: live_top5
    v_top = ctx["top5_volume"][:5]
    a_top = ctx["anaba_pickups"][:2]
    v_lines = "\n".join(
        f"・{i+1}位：{s['ja_name']}（女性{s['women']}名 / 男性{s['men']}名｜女性比{s['wpct']}%）"
        for i, s in enumerate(v_top)
    )
    a_lines = "\n".join(
        f"💎 {s['ja_name']}（女性{s['women']}名・男性{s['men']}名｜女性比{s['wpct']}%）"
        for s in a_top
    )
    openers = (
        f"ノープランで1店舗目から並んで受付1時間待ちになる前に、今のリアルな人数だけ置いておきます{mode_note}",
        f"今夜いま女性が集まっている上位5店舗と、比率が良くて座りやすい穴場ピックアップです{mode_note}",
        f"同じ夜でもお店選びひとつで待ち時間が全然違うので、動く前の参考にどうぞ{mode_note}",
        f"1軒目終わりの移動前にサクッと見比べたい、全国の現在人数上位＆好バランス穴場メモ{mode_note}",
    )
    closers = (
        "全国60店舗超のいま現在の男女人数・料金比較は、プロフィールのリンク『相席ナビ』（aiseki-navi.com）から登録不要で見られます🔍\n✈️ 一緒に行く相方へDM送信 ＆ 📌 誰にもバレない【保存】でお店に入る3分前の確認用にどうぞ。",
        "男性は「女性10名以上×女性比55%以上」、女性ペアは「男性先行中」のお店を選ぶとスムーズです🥂\n✈️ 相方へのDM共有 ＆ 📌 行く直前に見返せる【保存】もぜひ（現在人数はプロフ『相席ナビ』から）。",
        "近くのお店の現在人数と2軒目候補はプロフィールの『相席ナビ』（aiseki-navi.com）にまとめてあります🔍\n✈️ 週末一緒に行く友達へDM送信 ＆ 📌 ハシゴ用に【右下の保存】をぜひ。",
    )
    anaba_block = f"\n\n🎯 いま比率が良くて入りやすい穴場\n{a_lines}" if a_lines else ""
    caption = (
        f"{openers[seed_num % len(openers)]}\n\n"
        f"🔥 全国リアルタイム女性人数 TOP5\n"
        f"{v_lines}"
        f"{anaba_block}\n\n"
        f"{closers[seed_num % len(closers)]}\n\n"
        f"{tags_line}"
    )
    return enforce_brand_rule(caption)


def build_ai_reel_caption(
    stores: list,
    reel_type: str = "live_top5",
    now_jst: datetime.datetime = None,
    use_ai: bool = True,
) -> str:
    """
    Generate a fresh, natural human-voiced Reel caption by replacing only the opening hook line
    via the fast editorial AI engine (when configured), while keeping the verified live headcount lines
    and rotated 4–5 hashtags 100% deterministic and hallucination-free.
    """
    base_caption = build_reel_caption(stores, reel_type=reel_type, now_jst=now_jst)
    if not use_ai or os.environ.get("DISABLE_SCHEDULER") == "1":
        return base_caption
    try:
        if not sns_editorial.has_any_ai_key(allow_blocking=False):
            return base_caption
        eff_dt = _coerce_jst(now_jst)
        ctx = build_reel_context(stores, reel_type=reel_type, now_jst=eff_dt)
        if ctx.get("is_fallback"):
            return base_caption
        paragraphs = base_caption.split("\n\n")
        if len(paragraphs) < 3:
            return base_caption

        rt_eff = ctx["reel_type"]
        allowed_nums = {
            str(eff_dt.hour),
            str(eff_dt.minute),
            f"{eff_dt.minute:02d}",
            "0", "1", "2", "3", "4", "5", "10", "20", "23", "30", "60", "70",
        }
        if rt_eff in ("ladies_zero_wait", "tiktok_ladies_real"):
            sym_s = (ctx.get("ladies_top5") or ctx.get("top5_volume") or [{}])[0]
            symbol_line = f"{sym_s.get('ja_name', '')}（男性{sym_s.get('men', 0)}名・女性{sym_s.get('women', 0)}名・受付待ちゼロ圏）"
            allowed_nums.update({str(sym_s.get("men", 0)), str(sym_s.get("women", 0)), str(sym_s.get("wpct", 0))})
        elif rt_eff == "tiktok_gap_shock" and (ctx.get("gap_pairs") or []):
            gp0 = ctx["gap_pairs"][0]
            hi_s = gp0["heaven_store"]
            lo_s = gp0["crowded_store"]
            symbol_line = (
                f"{gp0['hub_label']}：{hi_s.get('ja_name', '')}（女{hi_s.get('women', 0)}:男{hi_s.get('men', 0)}・女性比{hi_s.get('wpct', 0)}%）"
                f" vs {lo_s.get('ja_name', '')}（女性比{lo_s.get('wpct', 0)}%、比率差{gp0.get('gap_pt', 0)}pt）"
            )
            allowed_nums.update({
                str(hi_s.get("women", 0)), str(hi_s.get("men", 0)), str(hi_s.get("wpct", 0)),
                str(lo_s.get("women", 0)), str(lo_s.get("men", 0)), str(lo_s.get("wpct", 0)),
                str(gp0.get("gap_pt", 0)),
            })
        elif rt_eff == "area_battle" and (ctx.get("area_battles") or []):
            z0 = next((z for z in ctx["area_battles"] if z.get("is_leader")), ctx["area_battles"][0])
            symbol_line = f"{z0.get('label', '')}（女性{z0.get('women', 0)}名・男性{z0.get('men', 0)}名・女性比{z0.get('wpct', 0)}%）"
            for z in ctx["area_battles"]:
                allowed_nums.update({str(z.get("women", 0)), str(z.get("men", 0)), str(z.get("wpct", 0))})
        elif rt_eff == "tiktok_midnight_cliff" and (ctx.get("midnight_top4") or []):
            ms0 = ctx["midnight_top4"][0]
            ms_ret = ms0.get("midnight_retention_pct")
            ret_part = f"・終電後維持{ms_ret}%" if ms_ret is not None else ""
            symbol_line = f"{ms0.get('ja_name', '')}（女性{ms0.get('women', 0)}名・男性{ms0.get('men', 0)}名{ret_part}）"
            allowed_nums.update({
                str(ms0.get("women", 0)), str(ms0.get("men", 0)),
                str(ms0.get("wpct", 0)),
            })
            if ms_ret is not None:
                allowed_nums.add(str(ms_ret))
        else:
            top_s = (ctx.get("top5_volume") or [{}])[0]
            symbol_line = f"{top_s.get('ja_name', '')}（女性{top_s.get('women', 0)}名・男性{top_s.get('men', 0)}名・女性比{top_s.get('wpct', 0)}%）"
            allowed_nums.update({str(top_s.get("women", 0)), str(top_s.get("men", 0)), str(top_s.get("wpct", 0))})

        weather_ctx = sns_editorial.fetch_live_weather_context(allow_blocking=False) or {}
        weather_sum = str(weather_ctx.get("summary") or "特になし")
        allowed_nums.update(re.findall(r"\d+", weather_sum))
        cal_ctx = sns_editorial.build_calendar_context(eff_dt)
        allowed_nums.update(re.findall(r"\d+", str(cal_ctx.get("tag") or "")))
        recent_ig = sns_editorial.get_recent_cross_channel_texts("instagram", limit=4, allow_blocking=False)
        prompt = (
            "あなたは夜の街の時間帯ごとの人の流れと男女双方の本音をフラットに観察する、気取らない大人の友人です。\n"
            "ショート動画（Instagramリール / TikTok）キャプションの『冒頭1段落目（42〜84文字、1〜2行）』だけを自然な人間の口調で書いてください。\n"
            f"・動画テーマ：{REEL_TEMPLATES.get(rt_eff, {}).get('short_label', rt_eff)}\n"
            f"・日時背景：{cal_ctx.get('tag', '')}（{eff_dt.strftime('%H:%M')}時点） / 天気：{weather_sum}\n"
            f"・現在の象徴データ：{symbol_line}\n"
            f"・直近のIG書き出し（被り厳禁）：{sns_editorial.json.dumps([t[:60] for t in recent_ig[:3]], ensure_ascii=False)}\n"
            "・視点のコツ：単なる人数報告ではなく、『1軒目終わりで人の波が動き始める時間帯のリアル』『男性にとっての余裕店と女性2人組にとっての待ちゼロ即乾杯店が逆になる不思議さ』『同じ街でもブランドでノリが分かれる面白さ』のいずれかをフラットな目線で切り取ること。\n"
            "・禁止表現：『モニター見て』『バックヤード』『必見』『徹底解説』『最適解』『二度見』、単体の『オリエンタル』や『OLG』『YATAKOI』、過剰な絵文字（0〜1個まで）。\n"
            "・具体的な数値を書く場合は上記データの数値を1桁も変えないこと（無理に数字を入れず街の空気感と心理フックだけでもOK）。\n"
            '出力はJSONのみ：{"hook_line": "冒頭1段落テキスト"}'
        )
        parsed, _, err = sns_editorial.call_editorial_ai_json(
            prompt=prompt,
            max_output_tokens=400,
            thinking_budget=256,
            total_deadline_sec=18.0,
            per_call_timeout_sec=12.0,
            now_jst=eff_dt,
            prefer_fast=False,
        )
        hook = str((parsed or {}).get("hook_line") or "").strip()
        if not err and hook and 22 <= len(hook) <= 95:
            hook = enforce_brand_rule(sns_editorial._postprocess_ai_main_text(hook, channel="instagram"))
            if not any(w in hook for w in sns_editorial.AI_CLICHE_WORDS):
                hook_nums = set(re.findall(r"\d+", hook))
                if hook_nums.issubset(allowed_nums):
                    rebuilt = "\n\n".join([hook] + paragraphs[1:])
                    return enforce_brand_rule(rebuilt)
    except Exception as e:
        logger.debug(f"build_ai_reel_caption fallback: {e}")
    return base_caption


# =====================================================================
# Visual Background, Sprites & Timeline Frame Renderer (720x1280 @ 24fps)
# =====================================================================
def _ease_out_cubic(p: float) -> float:
    c = max(0.0, min(1.0, float(p)))
    return 1.0 - (1.0 - c) ** 3


def _fade_window(t: float, start_s: float, end_s: float, fade_in: float = 0.35, fade_out: float = 0.25) -> float:
    if t < start_s or t > end_s:
        return 0.0
    alpha = 1.0
    if fade_in > 0 and (t - start_s) < fade_in:
        alpha = min(alpha, _ease_out_cubic((t - start_s) / fade_in))
    if fade_out > 0 and (end_s - t) < fade_out:
        alpha = min(alpha, max(0.0, min(1.0, (end_s - t) / fade_out)))
    return alpha


def _apply_opacity(sprite: Image.Image, opacity: float) -> Image.Image:
    if opacity >= 0.995:
        return sprite
    if opacity <= 0.005:
        return Image.new("RGBA", sprite.size, (0, 0, 0, 0))
    out = sprite.copy()
    scale = max(0.0, min(1.0, opacity))
    a_chan = out.getchannel("A").point(lambda v: int(v * scale))
    out.putalpha(a_chan)
    return out


def _build_procedural_luxury_bg(width: int, height: int, reel_type: str, bg_variant: int = 0) -> Image.Image:
    """Create an oversized dark-gold & bokeh luxury 9:16 portrait canvas purely with Pillow."""
    theme = _REEL_THEMES[reel_type]
    v_idx = int(bg_variant or 0) % 3
    c_top = theme["bg_top"]
    c_mid = theme["bg_mid"]
    c_bot = theme["bg_bot"]

    # Fast vertical gradient via 1x160 strip resized with BILINEAR
    gh = 160
    grad_strip = Image.new("RGB", (1, gh))
    mid_pivot = (0.48, 0.56, 0.42)[v_idx]
    for y in range(gh):
        ratio = y / max(1, gh - 1)
        if ratio < mid_pivot:
            p = ratio / max(0.01, mid_pivot)
            col = tuple(int(c_top[k] + (c_mid[k] - c_top[k]) * p) for k in range(3))
        else:
            p = (ratio - mid_pivot) / max(0.01, 1.0 - mid_pivot)
            col = tuple(int(c_mid[k] + (c_bot[k] - c_mid[k]) * p) for k in range(3))
        grad_strip.putpixel((0, y), col)
    base = grad_strip.resize((width, height), Image.Resampling.BILINEAR).convert("RGBA")
    grad_strip.close()

    # Soft bokeh & diagonal champagne sheen drawn at half resolution and blurred
    hw, hh = max(1, width // 2), max(1, height // 2)
    bokeh = Image.new("RGBA", (hw, hh), (0, 0, 0, 0))
    bdraw = ImageDraw.Draw(bokeh, "RGBA")

    # Subtle diagonal luxury light streaks (angle rotates per variant)
    acc = theme["accent"]
    acc2 = theme["accent2"]
    if v_idx == 1:
        bdraw.polygon(
            [(int(hw * 0.72), 0), (int(hw * 0.96), 0), (int(hw * 0.28), hh), (int(hw * 0.06), hh)],
            fill=(acc2[0], acc2[1], acc2[2], 26),
        )
        bdraw.polygon(
            [(int(hw * 0.08), 0), (int(hw * 0.30), 0), (int(hw * 0.78), hh), (int(hw * 0.54), hh)],
            fill=(acc[0], acc[1], acc[2], 22),
        )
    elif v_idx == 2:
        bdraw.polygon(
            [(0, int(hh * 0.14)), (hw, int(hh * 0.34)), (hw, int(hh * 0.52)), (0, int(hh * 0.30))],
            fill=(acc[0], acc[1], acc[2], 24),
        )
        bdraw.polygon(
            [(0, int(hh * 0.72)), (hw, int(hh * 0.54)), (hw, int(hh * 0.70)), (0, int(hh * 0.88))],
            fill=(acc2[0], acc2[1], acc2[2], 24),
        )
    else:
        bdraw.polygon(
            [(int(hw * 0.10), 0), (int(hw * 0.36), 0), (int(hw * 0.85), hh), (int(hw * 0.58), hh)],
            fill=(acc2[0], acc2[1], acc2[2], 24),
        )
        bdraw.polygon(
            [(int(hw * 0.65), 0), (int(hw * 0.92), 0), (int(hw * 0.35), hh), (int(hw * 0.12), hh)],
            fill=(acc[0], acc[1], acc[2], 22),
        )

    # Multi-layered out-of-focus bokeh circles (mirrored/shifted by variant)
    orbs = [
        (0.18, 0.14, 0.24, (*acc, 85)),
        (0.84, 0.20, 0.20, (*acc2, 82)),
        (0.26, 0.44, 0.16, (251, 191, 36, 56)),
        (0.76, 0.52, 0.22, (*acc, 68)),
        (0.15, 0.76, 0.21, (56, 189, 248, 56)),
        (0.82, 0.84, 0.25, (*acc2, 86)),
        (0.50, 0.30, 0.11, (255, 236, 196, 48)),
        (0.62, 0.68, 0.09, (255, 220, 235, 50)),
        (0.34, 0.88, 0.10, (251, 191, 36, 54)),
    ]
    for rx, ry, rr, col in orbs:
        eff_x = (1.0 - rx) if v_idx == 1 else ((rx + 0.18) % 0.86 + 0.07 if v_idx == 2 else rx)
        eff_y = ((ry + 0.14) % 0.84 + 0.08) if v_idx == 2 else ry
        cx, cy = int(hw * eff_x), int(hh * eff_y)
        rad = int(hw * rr)
        bdraw.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=col)

    bokeh_blurred = bokeh.filter(ImageFilter.GaussianBlur(radius=22)).resize(
        (width, height), Image.Resampling.BILINEAR
    )
    bokeh.close()
    base.alpha_composite(bokeh_blurred)
    bokeh_blurred.close()

    g1_pos = ((int(width * 0.18), int(height * 0.15)), (int(width * 0.82), int(height * 0.18)), (int(width * 0.22), int(height * 0.82)))[v_idx]
    g2_pos = ((int(width * 0.85), int(height * 0.84)), (int(width * 0.18), int(height * 0.82)), (int(width * 0.80), int(height * 0.20)))[v_idx]
    ogp_generator._draw_radial_glow(base, g1_pos, int(width * 0.62), theme["glow1"])
    ogp_generator._draw_radial_glow(base, g2_pos, int(width * 0.62), theme["glow2"])
    ogp_generator._draw_radial_glow(base, (int(width * 0.50), int(height * 0.50)), int(width * 0.48), theme["glow3"])

    rgb = base.convert("RGB")
    base.close()
    return rgb


def _get_oversized_bg_canvas(reel_type: str, image_path: str = None, image_mtime: int = 0, bg_variant: int = 0) -> Image.Image:
    """Return cached 828x1472 RGB background canvas for smooth Ken Burns zooming."""
    rt = normalize_reel_type(reel_type)
    v_idx = int(bg_variant or 0) % 3
    bw, bh = int(REEL_WIDTH * 1.15), int(REEL_HEIGHT * 1.15)  # 828 x 1472
    cache_key = (rt, image_path or "__procedural__", int(image_mtime or 0), v_idx)

    with _BG_CACHE_LOCK:
        cached = _BG_OVERSIZED_CACHE.get(cache_key)
        if cached is not None:
            _BG_OVERSIZED_CACHE.move_to_end(cache_key)
            return cached

    theme = _REEL_THEMES[rt]
    built = None
    if image_path and os.path.isfile(image_path):
        try:
            with Image.open(image_path) as raw_im:
                src = raw_im.convert("RGBA")
            sw, sh = src.size
            scale = max(bw / max(1, sw), bh / max(1, sh))
            nw, nh = int(sw * scale), int(sh * scale)
            resized = src.resize((nw, nh), Image.Resampling.LANCZOS)
            src.close()
            left = (nw - bw) // 2
            top = (nh - bh) // 2
            cropped = resized.crop((left, top, left + bw, top + bh))
            resized.close()
            blurred = cropped.filter(ImageFilter.GaussianBlur(radius=6))
            cropped.close()
            tint = Image.new("RGBA", (bw, bh), (8, 10, 18, 168))
            blurred.alpha_composite(tint)
            tint.close()
            g1_pos = ((int(bw * 0.20), int(bh * 0.16)), (int(bw * 0.80), int(bh * 0.18)), (int(bw * 0.24), int(bh * 0.82)))[v_idx]
            g2_pos = ((int(bw * 0.82), int(bh * 0.84)), (int(bw * 0.18), int(bh * 0.82)), (int(bw * 0.78), int(bh * 0.20)))[v_idx]
            ogp_generator._draw_radial_glow(blurred, g1_pos, int(bw * 0.55), theme["glow1"])
            ogp_generator._draw_radial_glow(blurred, g2_pos, int(bw * 0.55), theme["glow2"])
            built = blurred.convert("RGB")
            blurred.close()
        except Exception as e:
            logger.warning(f"Custom reel image load failed ({image_path}): {e}")
            built = None

    if built is None:
        built = _build_procedural_luxury_bg(bw, bh, rt, bg_variant=v_idx)

    with _BG_CACHE_LOCK:
        _BG_OVERSIZED_CACHE[cache_key] = built
        while len(_BG_OVERSIZED_CACHE) > _BG_OVERSIZED_MAX:
            # Do not close() evicted canvases: a concurrent renderer may still be reading them.
            # Dropping the reference lets GC free the pixels once that render finishes.
            _BG_OVERSIZED_CACHE.popitem(last=False)
    return built


_PARALLAX_DEPTH_CACHE = collections.OrderedDict()  # rt -> (mid_rgba, fore_rgba)
_PARALLAX_DEPTH_LOCK = threading.Lock()
_PARALLAX_MARGIN = 64


def _get_parallax_depth_layers(reel_type: str) -> tuple:
    """
    Build & cache oversized (W+128, H+128) RGBA mid-bokeh and foreground window-reflection
    layers so static portrait scenes gain subtle 3-layer 2.5D depth parallax at ~0ms/frame.
    """
    rt = normalize_reel_type(reel_type)
    with _PARALLAX_DEPTH_LOCK:
        cached = _PARALLAX_DEPTH_CACHE.get(rt)
        if cached is not None:
            _PARALLAX_DEPTH_CACHE.move_to_end(rt)
            return cached

    pad = _PARALLAX_MARGIN
    pw = REEL_WIDTH + pad * 2
    ph = REEL_HEIGHT + pad * 2
    theme = _REEL_THEMES[rt]
    acc1 = theme.get("accent", (244, 168, 184))
    acc2 = theme.get("accent2", (251, 191, 36))

    # Layer 1 (Midground soft bokeh orbs - counter-drifts against camera pan)
    mid = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    mdraw = ImageDraw.Draw(mid, "RGBA")
    orbs = (
        (int(pw * 0.78), int(ph * 0.72), 145, (*acc1, 34)),
        (int(pw * 0.22), int(ph * 0.80), 120, (*acc2, 28)),
        (int(pw * 0.84), int(ph * 0.24), 108, (*acc1, 22)),
    )
    for cx, cy, rad, rgba in orbs:
        mdraw.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=rgba)
    mid = mid.filter(ImageFilter.GaussianBlur(radius=38))

    # Layer 2 (Foreground subtle glass reflection diagonal sheen - faster foreground parallax)
    fore = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    fdraw = ImageDraw.Draw(fore, "RGBA")
    fdraw.polygon(
        [
            (int(pw * 0.14), 0),
            (int(pw * 0.30), 0),
            (int(pw * 0.76), ph),
            (int(pw * 0.60), ph),
        ],
        fill=(255, 255, 255, 11),
    )
    fdraw.polygon(
        [
            (int(pw * 0.62), 0),
            (int(pw * 0.70), 0),
            (int(pw * 0.98), int(ph * 0.72)),
            (int(pw * 0.90), int(ph * 0.72)),
        ],
        fill=(255, 255, 255, 8),
    )
    fore = fore.filter(ImageFilter.GaussianBlur(radius=22))

    pair = (mid, fore)
    with _PARALLAX_DEPTH_LOCK:
        _PARALLAX_DEPTH_CACHE[rt] = pair
        while len(_PARALLAX_DEPTH_CACHE) > 8:
            _PARALLAX_DEPTH_CACHE.popitem(last=False)
    return pair


def _get_vignette_overlay(reel_type: str, for_video_bg: bool = False) -> Image.Image:
    """Return cached 720x1280 RGBA dark gradient & edge vignette overlay."""
    rt = normalize_reel_type(reel_type)
    key = (rt, bool(for_video_bg))
    with _VIGNETTE_LOCK:
        cached = _VIGNETTE_CACHE.get(key)
        if cached is not None:
            _VIGNETTE_CACHE.move_to_end(key)
            return cached

    W, H = REEL_WIDTH, REEL_HEIGHT
    theme = _REEL_THEMES[rt]
    # Vertical alpha profile: stronger at top/bottom for readable headers/CTAs, lighter in middle for motion
    vh = 160
    strip = Image.new("RGBA", (1, vh))
    for y in range(vh):
        p = y / max(1, vh - 1)
        dist_edge = min(p, 1.0 - p) * 2.0  # 0 at top/bot, 1 at center
        if for_video_bg:
            alpha = int(208 - 54 * (dist_edge ** 0.8))  # 208 at edges -> 154 in center
        else:
            alpha = int(136 - 78 * (dist_edge ** 0.8))  # 136 at edges -> 58 in center
        strip.putpixel((0, y), (7, 9, 16, max(0, min(255, alpha))))
    vig = strip.resize((W, H), Image.Resampling.BILINEAR)
    strip.close()

    if for_video_bg:
        ogp_generator._draw_radial_glow(vig, (130, 170), 390, theme["glow1"])
        ogp_generator._draw_radial_glow(vig, (590, 1080), 390, theme["glow2"])

    with _VIGNETTE_LOCK:
        _VIGNETTE_CACHE[key] = vig
        _VIGNETTE_CACHE.move_to_end(key)
        while len(_VIGNETTE_CACHE) > _VIGNETTE_MAX:
            _VIGNETTE_CACHE.popitem(last=False)  # no close(): may be in use by a concurrent frame
    return vig


class _ReelSceneRenderer:
    """
    Pre-renders crisp glassmorphic UI sprites once per Reel generation and composites
    smooth 24fps animations (`0.0s .. 11.5s`) at minimal CPU & memory cost.
    """

    def __init__(self, ctx: dict):
        self.ctx = ctx
        self.rt = ctx["reel_type"]
        self.is_tiktok = self.rt.startswith("tiktok_")
        self.theme = _REEL_THEMES[self.rt]
        self.W = REEL_WIDTH
        self.H = REEL_HEIGHT
        # TikTok UI Safe-Zone: keep clear of top feed tabs (y<96), right action column (96px), and bottom caption area (y>1016)
        self.safe_left = 28 if self.is_tiktok else 36
        self.safe_right_pad = 96 if self.is_tiktok else 36
        self.safe_w = self.W - self.safe_left - self.safe_right_pad
        self.top_y = 96 if self.is_tiktok else 36
        self.prog_y = 1002 if self.is_tiktok else 1208
        # No live measurements (off-hours / all-zero) -> render an honest notice frame, never fabricated headcounts
        self.is_insufficient = (ctx.get("data_status") == "insufficient")
        self.scene1_bar_spec = None
        self.scene1_iso_tower_spec = None

        self.chrome_base = self._build_chrome_sprite()
        if self.is_insufficient:
            self.scene1_sprite = self._build_offhours_notice_sprite()
            self.scene2_header = Image.new("RGBA", (self.W, 96), (0, 0, 0, 0))
            self.scene2_cards = []
            self.scene3_sprite = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        else:
            self.scene1_sprite = self._build_scene1_hook_sprite()
            self.scene2_header = self._build_scene2_header_sprite()
            self.scene2_cards = self._build_scene2_card_sprites()
            self.scene3_sprite = self._build_scene3_cta_sprite()

    def _build_offhours_notice_sprite(self) -> Image.Image:
        """Clean off-hours / insufficient-data notice (no headcounts, no ratios, no fabricated numbers)."""
        W, H = self.W, self.H
        sp = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw = ogp_generator.make_safe_draw(sp, "RGBA")
        acc = self.theme["accent"]
        acc2 = self.theme["accent2"]
        lx = self.safe_left
        sw = self.safe_w
        rx_end = lx + sw

        ky = 162 if self.is_tiktok else 178
        kicker = f"OFF-HOURS  |  {self.ctx.get('weekday_ja', '')}曜・集計準備中"
        f_kicker = _get_reel_font(19 if self.is_tiktok else 20)
        kw = min(sw, int(draw.textlength(kicker, font=f_kicker)) + 36)
        draw.rounded_rectangle((lx, ky, lx + kw, ky + 46), radius=14, fill=self.theme["badge_bg"], outline=acc, width=2)
        draw.text((lx + 18, ky + 11), kicker, font=f_kicker, fill=(255, 255, 255, 255))

        hy = 250 if self.is_tiktok else 280
        max_h_sz = 50 if self.is_tiktok else 54
        for txt, col in (("現在 営業時間外", (255, 255, 255, 255)), ("検証ログ集計準備中", acc)):
            fit_t, fit_f, fit_sz = ogp_generator.fit_text_and_font(draw, txt, sw, max_h_sz, 30)
            draw.text((lx, hy + max(0, (max_h_sz - fit_sz) // 2)), fit_t, font=fit_f, fill=col)
            hy += 80

        cy1 = hy + 30
        cy2 = cy1 + 170
        draw.rounded_rectangle(
            (lx, cy1, rx_end, cy2),
            radius=24,
            fill=(16, 20, 34, 238),
            outline=(acc2[0], acc2[1], acc2[2], 195),
            width=2,
        )
        rows = (
            ("18時以降 リアルタイム更新", acc2, 24),
            ("営業時間中は全国の現在人数・男女比を毎分自動集計します", (226, 232, 240, 245), 18),
            ("日中は曜日・時間帯別の統計と料金比較を公開中", (182, 194, 212, 240), 17),
        )
        ry = cy1 + 26
        for txt, col, sz in rows:
            r_fit, r_f, _ = ogp_generator.fit_text_and_font(draw, txt, sw - 48, sz, 13)
            draw.text((lx + 24, ry), r_fit, font=r_f, fill=col)
            ry += sz + 22

        foot = "『相席ナビ』(aiseki-navi.com) で営業時間中のリアルタイム人数を無料公開"
        f_fit, f_f, _ = ogp_generator.fit_text_and_font(draw, foot, sw - 36, 19, 13)
        fw = int(draw.textlength(f_fit, font=f_f)) + 36
        fx = lx + max(0, (sw - fw) // 2)
        fy = cy2 + 40
        draw.rounded_rectangle((fx, fy, fx + fw, fy + 50), radius=25, fill=(24, 28, 46, 234), outline=acc, width=2)
        draw.text((fx + 18, fy + 14), f_fit, font=f_f, fill=acc)
        return sp

    def _build_chrome_sprite(self) -> Image.Image:
        W, H = self.W, self.H
        sp = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw = ogp_generator.make_safe_draw(sp, "RGBA")
        acc = self.theme["accent"]
        lx = self.safe_left
        rx_end = W - self.safe_right_pad
        ty = self.top_y

        f_brand = _get_reel_font(15 if self.is_tiktok else 16)
        f_time = _get_reel_font(14 if self.is_tiktok else 15)
        f_foot = _get_reel_font(14 if self.is_tiktok else 15)

        brand_txt = "AISEKI NAVI | 相席ナビ" if self.is_tiktok else "AISEKI NAVI  |  相席ナビ速報"
        bw = int(draw.textlength(brand_txt, font=f_brand)) + 26
        draw.rounded_rectangle((lx, ty, lx + bw, ty + 38), radius=19, fill=(18, 22, 36, 232), outline=acc, width=2)
        draw.text((lx + 13, ty + 9), brand_txt, font=f_brand, fill=acc)

        time_txt = (
            f"{self.ctx['time_label']} 集計準備中"
            if self.ctx.get("data_status") == "insufficient"
            else f"LIVE {self.ctx['time_label']}"
        )
        tw = int(draw.textlength(time_txt, font=f_time)) + 38
        rx1 = rx_end - tw
        self.live_dot_cx = rx1 + 15
        self.live_dot_cy = ty + 19
        draw.rounded_rectangle((rx1, ty, rx_end, ty + 38), radius=19, fill=(18, 22, 36, 232), outline=(255, 255, 255, 70), width=1)
        draw.text((rx1 + 26, ty + 10), time_txt, font=f_time, fill=(241, 245, 249, 245))

        # Progress bar background track + footer caption inside safe zone
        py = self.prog_y
        draw.rounded_rectangle((lx, py, rx_end, py + 6), radius=3, fill=(255, 255, 255, 46))
        foot_txt = (
            "相方へDM共有・入店前用に保存 ｜ 全店人数は『相席ナビ』で公開中"
            if self.is_tiktok
            else "相方へDM送信・行く前に保存推奨 ｜ 全店人数は『相席ナビ』(aiseki-navi.com)"
        )
        foot_fit, f_foot_fit, _ = ogp_generator.fit_text_and_font(draw, foot_txt, self.safe_w, 15, 12)
        fw = int(draw.textlength(foot_fit, font=f_foot_fit))
        draw.text((lx + max(0, (self.safe_w - fw) // 2), py + 14), foot_fit, font=f_foot_fit, fill=(180, 192, 212, 238))
        return sp

    def _build_scene1_hook_sprite(self) -> Image.Image:
        W, H = self.W, self.H
        sp = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw = ogp_generator.make_safe_draw(sp, "RGBA")
        acc = self.theme["accent"]
        acc2 = self.theme["accent2"]
        lx = self.safe_left
        sw = self.safe_w
        rx_end = lx + sw

        f_kicker = _get_reel_font(19 if self.is_tiktok else 20)
        f_stat_lbl = _get_reel_font(18 if self.is_tiktok else 19)
        f_next = _get_reel_font(18 if self.is_tiktok else 20)

        if self.rt == "tiktok_gap_shock":
            gp0 = (self.ctx.get("gap_pairs") or [None])[0]
            hi_pct = gp0["heaven_store"]["wpct"] if gp0 else None
            lo_pct = gp0["crowded_store"]["wpct"] if gp0 else None
            has_hub_gap = bool(self.ctx.get("has_same_hub_gap", True))
            kicker = (
                f"LIVE RATIO GAP  |  {self.ctx['weekday_ja']}曜夜・同駅比較"
                if has_hub_gap
                else f"LIVE RATIO GAP  |  {self.ctx['weekday_ja']}曜夜・店舗比較"
            )
            lines = [
                ("同じ駅・徒歩4分なのに" if has_hub_gap else "同じ夜の時間帯なのに", (255, 255, 255, 255)),
                ((f"女性比 {hi_pct}% vs {lo_pct}%" if hi_pct is not None and lo_pct is not None else "男女比はお店ごとに別物"), acc),
                ("ドア1枚で待ち時間激変！" if has_hub_gap else "店選びで待ち時間激変！", acc2),
            ]
            sub1 = "1店舗目の男性待ち行列に並ぶ前に3秒チェック！"
            sub2 = (
                "同じ繁華街で『今すぐ座れる天国店』と混雑店をリアル比較"
                if has_hub_gap
                else "ブランド横断で『今すぐ座れる狙い目店』と混雑店をリアル比較"
            )
        elif self.rt == "tiktok_ladies_real":
            kicker = f"LADIES REAL DATA  |  {self.ctx['weekday_ja']}曜夜の女子会裏ワザ"
            lines = [
                ("女子70%超の店に行くと", (255, 255, 255, 255)),
                ("実は受付で待たされる!?", acc2),
                ("今すぐ待ち0の穴場TOP4", acc),
            ]
            sub1 = "女子ペアがスマートに即乾杯するなら『男性先行店』が鉄則！"
            sub2 = "いま男性が盛り上がっている受付待ちゼロ圏の上位店を公開"
        elif self.rt == "tiktok_midnight_cliff":
            kicker = f"MIDNIGHT CLIFF  |  {self.ctx['weekday_ja']}曜夜・終電後の真実"
            lines = [
                ("23時20分の「終電崖」で", (255, 255, 255, 255)),
                ("人が消える店 vs 残る店", acc),
                ("今夜の深夜狙い目TOP4", acc2),
            ]
            sub1 = "終電を境に急減する店と、2軒目組で逆転する店が真っ二つ！"
            sub2 = "実測データから判明した深夜維持率トップ級の現在人数速報"
        elif self.rt == "area_battle":
            kicker = f"AREA REALTIME BATTLE  |  {self.ctx['weekday_ja']}曜夜"
            zones_h = self.ctx.get("area_battles") or []
            lead_zh = next((z for z in zones_h if z.get("is_leader")), zones_h[0] if zones_h else None)
            if lead_zh and int(lead_zh.get("total") or 0) > 0:
                lines = [
                    ("新宿 vs 梅田 vs 渋谷", acc),
                    (f"いま1位は{lead_zh['label']}！", (255, 255, 255, 255)),
                    (f"女{lead_zh['women']}名 vs 男{lead_zh['men']}名", acc2),
                ]
            else:
                lines = [
                    ("新宿 vs 梅田 vs 渋谷", acc),
                    ("今の男女比", (255, 255, 255, 255)),
                    ("リアル徹底対決！", acc2),
                ]
            sub1 = "同じ夜でもエリアとブランドで待ち時間は激変！"
            sub2 = "3大激戦区の現在人数＆一番入りやすい狙い目店を比較"
        elif self.rt == "ladies_zero_wait":
            kicker = f"FOR LADIES  |  {self.ctx['weekday_ja']}曜夜の女子得ガイド"
            l1_h = (self.ctx.get("ladies_top5") or [None])[0]
            if l1_h and int(l1_h.get("men") or 0) > 0:
                a_tag = f"（{l1_h['area_label']}）" if l1_h.get("area_label") else ""
                lines = [
                    (f"女子ペア待ち0圏{a_tag}", acc),
                    (f"{l1_h['ja_name']}", (255, 255, 255, 255)),
                    (f"男性{l1_h['men']}名 : 女性{l1_h['women']}名", acc2),
                ]
            else:
                lines = [
                    ("女子ペア向け！", acc),
                    ("今すぐ受付待ち0＆", (255, 255, 255, 255)),
                    ("狙い目ラウンジ速報", acc2),
                ]
            sub1 = "男性が先行して盛り上がっている「即乾杯圏」上位店を厳選"
            sub2 = "受付待ちゼロでスマートに楽しめる最新ランキング"
        else:
            kicker = f"NATIONWIDE LIVE  |  {self.ctx['weekday_ja']}曜夜リアルタイム"
            top1_h = (self.ctx.get("top5_volume") or [None])[0]
            if top1_h and int(top1_h.get("women") or 0) > 0:
                a_lbl = top1_h.get("area_label") or "全国注目"
                lines = [
                    (f"いま全国1位は{a_lbl}！", (255, 255, 255, 255)),
                    (f"{top1_h['ja_name']}", acc),
                    (f"女{top1_h['women']}名 : 男{top1_h['men']}名（{top1_h['wpct']}%）", acc2),
                ]
            else:
                lines = [
                    ("今夜のリアルタイム", (255, 255, 255, 255)),
                    ("女性人数 TOP5", acc),
                    ("＆ 狙い目穴場速報", acc2),
                ]
            sub1 = "「男性待ち1時間」を回避してスマートに相席するための"
            sub2 = "全国リアルタイム人数＆高女性比率ピックアップ"

        ky = 162 if self.is_tiktok else 178
        kw = min(sw, int(draw.textlength(kicker, font=f_kicker)) + 36)
        draw.rounded_rectangle((lx, ky, lx + kw, ky + 46), radius=14, fill=self.theme["badge_bg"], outline=acc, width=2)
        draw.text((lx + 18, ky + 11), kicker, font=f_kicker, fill=(255, 255, 255, 255))

        hy = 236 if self.is_tiktok else 264
        line_step = 74 if self.is_tiktok else 80
        max_h_sz = 50 if self.is_tiktok else 54
        for txt, col in lines:
            fit_t, fit_f, fit_sz = ogp_generator.fit_text_and_font(draw, txt, sw, max_h_sz, 26)
            draw.text((lx, hy + max(0, (max_h_sz - fit_sz) // 2)), fit_t, font=fit_f, fill=col)
            hy += line_step

        sub_y1 = 478 if self.is_tiktok else 528
        s1_fit, f_s1, _ = ogp_generator.fit_text_and_font(draw, sub1, sw, 20 if self.is_tiktok else 21, 15)
        s2_fit, f_s2, _ = ogp_generator.fit_text_and_font(draw, sub2, sw, 20 if self.is_tiktok else 21, 15)
        draw.text((lx, sub_y1), s1_fit, font=f_s1, fill=(214, 222, 235, 245))
        draw.text((lx, sub_y1 + 32), s2_fit, font=f_s2, fill=(214, 222, 235, 245))

        # Concrete #1 Store / Hub / Gap Spotlight glass card + Fable 5.2 True Isometric 3D Tower Duel
        cy1 = 562 if self.is_tiktok else 626
        cy2 = 816 if self.is_tiktok else 886
        draw.rounded_rectangle(
            (lx, cy1, rx_end, cy2),
            radius=24,
            fill=(16, 20, 34, 238),
            outline=(acc2[0], acc2[1], acc2[2], 195),
            width=2,
        )
        hdr_lbl = f"現在集計中の国内ラウンジ合計（{self.ctx['active_store_count']}店舗）"
        stat_main = f"女性 {self.ctx['total_women']}名   /   男性 {self.ctx['total_men']}名"
        ratio_note = (
            f"国内全体 女性比率 {self.ctx['overall_wpct']}%  ｜  オリエンタルラウンジ・ag・JIS 全国60店舗超対応"
            if self.ctx.get("overall_wpct") is not None
            else "オリエンタルラウンジ・ag・JIS 全国60店舗超対応"
        )

        def _norm_ratio(val) -> float | None:
            if val is None:
                return None
            try:
                return max(0.08, min(0.92, float(val) / 100.0))
            except Exception:
                return None

        s1_left_ratio = _norm_ratio(self.ctx.get("overall_wpct"))
        if self.rt == "tiktok_gap_shock":
            gp0 = (self.ctx.get("gap_pairs") or [None])[0]
            if gp0 and gp0.get("heaven_store") and gp0.get("crowded_store"):
                hi_s = gp0["heaven_store"]
                lo_s = gp0["crowded_store"]
                hdr_lbl = f"◆ {gp0.get('hub_label') or '同駅'}の男女比ギャップ（差{gp0.get('gap_pt', 0)}pt）"
                stat_main = f"◎ {hi_s['ja_name']}（女{hi_s['women']}:男{hi_s['men']}）"
                ratio_note = f"狙い目 女性比{hi_s.get('wpct')}%  vs  混雑店 女性比{lo_s.get('wpct')}%（女{lo_s['women']}:男{lo_s['men']}）"
                s1_left_ratio = _norm_ratio(hi_s.get("wpct"))
        elif self.rt in ("ladies_zero_wait", "tiktok_ladies_real"):
            l1 = (self.ctx.get("ladies_top5") or [None])[0]
            if l1:
                hdr_lbl = "◆ いま受付待ちほぼ0・男性先行1位の狙い目店"
                stat_main = f"{l1['ja_name']}｜男{l1['men']}名 : 女{l1['women']}名"
                lead_pt = f"男性+{l1['male_lead']}名先行・" if int(l1.get("male_lead") or 0) > 0 else ""
                area_s = f"（{l1['area_label']}）" if l1.get("area_label") else ""
                ratio_note = f"{lead_pt}男性比{l1.get('mpct')}%{area_s}｜女子ペア即案内圏"
                s1_left_ratio = _norm_ratio(l1.get("mpct"))
        elif self.rt == "area_battle":
            zones = self.ctx.get("area_battles") or []
            lead_z = next((z for z in zones if z.get("is_leader")), zones[0] if zones else None)
            if lead_z and int(lead_z.get("total") or 0) > 0:
                bs = lead_z.get("best_store")
                hdr_lbl = f"◆ いま最も盛り上がっている激戦区：{lead_z['label']}"
                stat_main = f"{lead_z['label']}｜女{lead_z['women']}名 vs 男{lead_z['men']}名"
                if bs:
                    ratio_note = f"狙い目1位：{bs['ja_name']}（女{bs['women']}:男{bs['men']}・女性比{bs.get('wpct')}%）"
                    s1_left_ratio = _norm_ratio(bs.get("wpct") if bs.get("wpct") is not None else lead_z.get("wpct"))
                else:
                    ratio_note = f"エリア女性比 {lead_z.get('wpct')}%  ｜  全国{self.ctx['active_store_count']}店舗リアルタイム比較"
                    s1_left_ratio = _norm_ratio(lead_z.get("wpct"))
        elif self.rt == "tiktok_midnight_cliff":
            has_mid = bool(self.ctx.get("midnight_top4"))
            m1 = (self.ctx.get("midnight_top4") or self.ctx.get("top5_volume") or [None])[0]
            if m1:
                hdr_lbl = "◆ 23時20分の終電崖に強い深夜1位ラウンジ" if has_mid else "◆ 深夜営業ラウンジ 現在人数1位"
                stat_main = f"{m1['ja_name']}｜女{m1['women']}名 : 男{m1['men']}名"
                mr = m1.get("midnight_retention_pct")
                ret_txt = f"終電後維持 {mr}%" if mr is not None else f"現在 女性比 {m1.get('wpct')}%"
                area_s = f"（{m1['area_label']}）" if m1.get("area_label") else ""
                ratio_note = f"{ret_txt}{area_s}｜深夜2軒目の有力候補"
                s1_left_ratio = _norm_ratio(m1.get("wpct"))
        else:
            top1 = (self.ctx.get("top5_volume") or [None])[0]
            if top1:
                hdr_lbl = f"◆ いま全国1位の注目店舗（全{self.ctx['active_store_count']}店リアルタイム集計）"
                stat_main = f"{top1['ja_name']}｜女{top1['women']}名 : 男{top1['men']}名"
                ratio_note = f"1位店 女性比{top1.get('wpct')}%  ｜  全国合計：女性{self.ctx['total_women']}名 / 男性{self.ctx['total_men']}名"
                s1_left_ratio = _norm_ratio(top1.get("wpct"))

        self.scene1_iso_tower_spec = self._build_scene1_iso_tower_spec(rx_end, cy1, cy2)
        text_avail_w = (sw - 236) if self.scene1_iso_tower_spec else (sw - 48)

        hl_fit, f_hl, _ = ogp_generator.fit_text_and_font(draw, hdr_lbl, text_avail_w, 19, 13)
        draw.text((lx + 22, cy1 + 18), hl_fit, font=f_hl, fill=acc2)

        sm_fit, sm_font, _ = ogp_generator.fit_text_and_font(draw, stat_main, text_avail_w, 34 if self.is_tiktok else 36, 19)
        draw.text((lx + 22, cy1 + 56), sm_fit, font=sm_font, fill=(255, 255, 255, 255))

        rn_fit, rn_font, _ = ogp_generator.fit_text_and_font(draw, ratio_note, text_avail_w, 17, 12)
        draw.text((lx + 22, cy1 + 116), rn_fit, font=rn_font, fill=(182, 194, 212, 240))

        if s1_left_ratio is not None:
            s1_bx, s1_by, s1_bw, s1_bh = lx + 22, cy1 + 156, text_avail_w, 18
            draw.rounded_rectangle((s1_bx, s1_by, s1_bx + s1_bw, s1_by + s1_bh), radius=9, fill=(32, 40, 62, 235))
            self.scene1_bar_spec = (
                s1_bx,
                s1_by,
                s1_bw,
                s1_bh,
                9,
                s1_left_ratio,
                self.theme["bar_left"],
                self.theme["bar_right"],
            )
            leg_txt = "上段ローズ＝女性 / 下段ブルー＝男性（右3Dタワー比較）" if self.scene1_iso_tower_spec else "ローズ＝女性比率 / ブルー＝男性比率"
            lg_fit, f_lg, _ = ogp_generator.fit_text_and_font(draw, leg_txt, text_avail_w, 13, 11)
            draw.text((lx + 22, cy1 + 188), lg_fit, font=f_lg, fill=(148, 163, 184, 225))
        else:
            self.scene1_bar_spec = None

        if self.scene1_iso_tower_spec:
            wx1, wy1, wx2, wy2 = self.scene1_iso_tower_spec["well_rect"]
            draw.rounded_rectangle(
                (wx1, wy1, wx2, wy2),
                radius=18,
                fill=(10, 12, 20, 246),
                outline=(200, 164, 110, 145),
                width=2,
            )
            # Isometric floor grid lines inside the 3D well
            gcx = (wx1 + wx2) // 2
            gcy = wy2 - 36
            for step in (-26, 0, 26):
                draw.line(
                    [(gcx - 66 + step, gcy - 14), (gcx + 16 + step, gcy + 26)],
                    fill=(200, 164, 110, 38),
                    width=1,
                )
                draw.line(
                    [(gcx - 16 + step, gcy + 26), (gcx + 66 + step, gcy - 14)],
                    fill=(200, 164, 110, 38),
                    width=1,
                )

        # Bottom teaser pill (inside safe zone)
        ty_pill = 832 if self.is_tiktok else 906
        next_txt = "【相方へDM送信・保存推奨】すぐ下にリアル比較を公開 >>>" if self.is_tiktok else "【相方へDM共有・保存推奨】上位TOP5をすぐ公開 >>>"
        nt_fit, f_nt, _ = ogp_generator.fit_text_and_font(draw, next_txt, sw - 36, 19, 14)
        nw = int(draw.textlength(nt_fit, font=f_nt)) + 36
        nx = lx + max(0, (sw - nw) // 2)
        draw.rounded_rectangle((nx, ty_pill, nx + nw, ty_pill + 50), radius=25, fill=(24, 28, 46, 234), outline=acc, width=2)
        draw.text((nx + 18, ty_pill + 14), nt_fit, font=f_nt, fill=acc)
        return sp

    def _build_scene1_iso_tower_spec(self, rx_end: int, cy1: int, cy2: int) -> dict | None:
        """Build verified 3D isometric dual-tower specification for Scene 1 (returns None when stores are empty)."""
        if int(self.ctx.get("active_store_count") or 0) <= 0:
            return None

        tower_a = None
        tower_b = None
        badge_lbl = "3D人数比較"

        if self.rt == "tiktok_gap_shock":
            gp0 = (self.ctx.get("gap_pairs") or [None])[0]
            if gp0 and gp0.get("heaven_store") and gp0.get("crowded_store"):
                hi = gp0["heaven_store"]
                lo = gp0["crowded_store"]
                tower_a = {
                    "w": int(hi.get("women") or 0),
                    "m": int(hi.get("men") or 0),
                    "pct_lbl": f"女{hi.get('wpct')}%",
                    "tag": "狙い目",
                }
                tower_b = {
                    "w": int(lo.get("women") or 0),
                    "m": int(lo.get("men") or 0),
                    "pct_lbl": f"女{lo.get('wpct')}%",
                    "tag": "混雑店",
                }
                badge_lbl = f"差+{gp0.get('gap_pt', 0)}pt"
        elif self.rt == "area_battle":
            zones = [z for z in (self.ctx.get("area_battles") or []) if int(z.get("total") or 0) > 0]
            if len(zones) >= 2:
                z0, z1 = zones[0], zones[1]
                tower_a = {
                    "w": int(z0.get("women") or 0),
                    "m": int(z0.get("men") or 0),
                    "pct_lbl": f"女{z0.get('wpct')}%",
                    "tag": str(z0.get("label") or "1位").replace("エリア", "").strip()[:4],
                }
                tower_b = {
                    "w": int(z1.get("women") or 0),
                    "m": int(z1.get("men") or 0),
                    "pct_lbl": f"女{z1.get('wpct')}%",
                    "tag": str(z1.get("label") or "2位").replace("エリア", "").strip()[:4],
                }
                badge_lbl = "3D都市対決"
        elif self.rt in ("ladies_zero_wait", "tiktok_ladies_real"):
            l_list = self.ctx.get("ladies_top5") or []
            if len(l_list) >= 2:
                l0, l1 = l_list[0], l_list[1]
                tower_a = {
                    "w": int(l0.get("women") or 0),
                    "m": int(l0.get("men") or 0),
                    "pct_lbl": f"男{l0.get('mpct')}%",
                    "tag": "待ち0圏",
                }
                tower_b = {
                    "w": int(l1.get("women") or 0),
                    "m": int(l1.get("men") or 0),
                    "pct_lbl": f"男{l1.get('mpct')}%",
                    "tag": "2位店",
                }
                badge_lbl = "3D男女比"

        if not (tower_a and tower_b):
            v_list = (
                (self.ctx.get("midnight_top4") if self.rt == "tiktok_midnight_cliff" else None)
                or self.ctx.get("top5_volume")
                or []
            )
            if len(v_list) >= 2:
                s0, s1 = v_list[0], v_list[1]
                tower_a = {
                    "w": int(s0.get("women") or 0),
                    "m": int(s0.get("men") or 0),
                    "pct_lbl": f"女{s0.get('wpct')}%",
                    "tag": "1位店",
                }
                tower_b = {
                    "w": int(s1.get("women") or 0),
                    "m": int(s1.get("men") or 0),
                    "pct_lbl": f"女{s1.get('wpct')}%",
                    "tag": "2位店",
                }
            elif len(v_list) == 1:
                s0 = v_list[0]
                act_cnt = max(1, int(self.ctx.get("active_store_count") or 1))
                tower_a = {
                    "w": int(s0.get("women") or 0),
                    "m": int(s0.get("men") or 0),
                    "pct_lbl": f"女{s0.get('wpct')}%",
                    "tag": "1位店",
                }
                tower_b = {
                    "w": max(1, int(self.ctx.get("total_women") or 0) // act_cnt),
                    "m": max(1, int(self.ctx.get("total_men") or 0) // act_cnt),
                    "pct_lbl": f"平均{self.ctx.get('overall_wpct') or 50}%",
                    "tag": "全国平均",
                }

        if not (tower_a and tower_b):
            return None

        tot_a = max(1, tower_a["w"] + tower_a["m"])
        tot_b = max(1, tower_b["w"] + tower_b["m"])
        max_tot = max(tot_a, tot_b, 12)
        max_px = 96.0

        for tw, tot in ((tower_a, tot_a), (tower_b, tot_b)):
            total_h = max(26.0, min(max_px, (tot / max_tot) * max_px))
            w_ratio = max(0.0, min(1.0, tw["w"] / tot))
            tw["h_w"] = round(total_h * w_ratio, 2)
            tw["h_m"] = round(total_h * (1.0 - w_ratio), 2)

        wx1 = rx_end - 204
        wy1 = cy1 + 14
        wx2 = rx_end - 14
        wy2 = cy2 - 14
        return {
            "well_rect": (wx1, wy1, wx2, wy2),
            "tower_a": tower_a,
            "tower_b": tower_b,
            "badge_lbl": badge_lbl,
        }

    def _draw_isometric_3d_tower_duel(self, draw: ImageDraw.ImageDraw, spec: dict, ease: float) -> None:
        """
        Render Fable 5.2 True 30-degree Isometric Dual-Tower comparison in-place onto `draw`.
        Uses 3 discrete luminance planes (top 100%, left 78%, right 60%) for Dusty Rose (women) & Slate Blue (men).
        """
        wx1, wy1, wx2, wy2 = spec["well_rect"]
        ease_clamped = max(0.08, min(1.0, float(ease)))
        rx = 22
        ry = 12

        # Palette: Dusty Rose (#d8a1aa) & Slate Blue (#93b1c9) with 3-plane isometric shading
        col_w_top = (216, 161, 170, 255)
        col_w_left = (176, 124, 133, 255)
        col_w_right = (140, 94, 102, 255)

        col_m_top = (147, 177, 201, 255)
        col_m_left = (114, 142, 166, 255)
        col_m_right = (86, 111, 133, 255)

        def _draw_iso_prism(bx: int, by: int, z0: float, z1: float, c_top, c_left, c_right):
            if z1 - z0 < 1.0:
                return
            y0 = by - z0
            y1 = by - z1
            # Left face
            draw.polygon(
                [(bx - rx, y0), (bx, y0 + ry), (bx, y1 + ry), (bx - rx, y1)],
                fill=c_left,
            )
            # Right face
            draw.polygon(
                [(bx, y0 + ry), (bx + rx, y0), (bx + rx, y1), (bx, y1 + ry)],
                fill=c_right,
            )
            # Top face
            draw.polygon(
                [(bx, y1 - ry), (bx + rx, y1), (bx, y1 + ry), (bx - rx, y1)],
                fill=c_top,
            )
            # Subtle architectural floor ticks every 16px
            z_tick = z0 + 15.0
            while z_tick < z1 - 3.0:
                yt = by - z_tick
                draw.line([(bx - rx + 1, yt), (bx, yt + ry)], fill=(15, 18, 28, 120), width=1)
                draw.line([(bx, yt + ry), (bx + rx - 1, yt)], fill=(15, 18, 28, 140), width=1)
                z_tick += 15.0

        f_tag = _get_reel_font(12)
        f_pct = _get_reel_font(13)

        # Draw back-right tower (tower_b) then front-left tower (tower_a)
        towers_pos = [
            (spec["tower_b"], wx1 + 136, wy2 - 42, (148, 163, 184, 245)),
            (spec["tower_a"], wx1 + 56, wy2 - 36, (243, 213, 160, 255)),
        ]
        for tw, bx, by, lbl_col in towers_pos:
            hm = tw["h_m"] * ease_clamped
            hw = tw["h_w"] * ease_clamped
            total_z = hm + hw
            # Base shadow diamond
            draw.polygon(
                [(bx, by - ry + 2), (bx + rx + 3, by + 2), (bx, by + ry + 4), (bx - rx - 3, by + 2)],
                fill=(4, 6, 12, 190),
            )
            _draw_iso_prism(bx, by, 0.0, hm, col_m_top, col_m_left, col_m_right)
            _draw_iso_prism(bx, by, hm, total_z, col_w_top, col_w_left, col_w_right)
            # Highlight top diamond rim
            y_top = by - total_z
            draw.polygon(
                [(bx, y_top - ry), (bx + rx, y_top), (bx, y_top + ry), (bx - rx, y_top)],
                outline=(255, 255, 255, 150),
            )
            # Floating % badge above tower
            pct_s = tw["pct_lbl"]
            pw = int(draw.textlength(pct_s, font=f_pct)) + 12
            px = bx - pw // 2
            py = int(max(wy1 + 28, y_top - ry - 24))
            draw.rounded_rectangle(
                (px, py, px + pw, py + 20),
                radius=6,
                fill=(18, 22, 36, 236),
                outline=(lbl_col[0], lbl_col[1], lbl_col[2], 180),
                width=1,
            )
            draw.text((px + 6, py + 2), pct_s, font=f_pct, fill=lbl_col)
            # Base tag below tower
            tag_s = tw["tag"]
            tw_w = int(draw.textlength(tag_s, font=f_tag))
            draw.text((bx - tw_w // 2, by + ry + 4), tag_s, font=f_tag, fill=(214, 222, 235, 235))

        # Top well header badge (e.g., "差+53pt" or "3D比較")
        b_txt = spec.get("badge_lbl") or "3D比較"
        bw = int(draw.textlength(b_txt, font=f_tag)) + 16
        bx_pill = wx2 - bw - 8
        by_pill = wy1 + 7
        draw.rounded_rectangle(
            (bx_pill, by_pill, bx_pill + bw, by_pill + 20),
            radius=10,
            fill=(44, 34, 22, 240),
            outline=(200, 164, 110, 210),
            width=1,
        )
        draw.text((bx_pill + 8, by_pill + 2), b_txt, font=f_tag, fill=(243, 213, 160, 255))


    def _build_scene2_header_sprite(self) -> Image.Image:
        W = self.W
        sp = Image.new("RGBA", (W, 96), (0, 0, 0, 0))
        draw = ogp_generator.make_safe_draw(sp, "RGBA")
        lx = self.safe_left
        sw = self.safe_w

        if self.rt == "tiktok_gap_shock":
            t1 = "同駅・徒歩4分 男女比ギャップ衝撃比較"
            sub = "同じ繁華街でもお店選び1つで待ち時間がここまで変わる！"
        elif self.rt == "tiktok_ladies_real":
            t1 = "女子待ち0・男性先行ラウンジ TOP4"
            sub = "女子過多の受付待ちを回避！今すぐ乾杯しやすい狙い目店"
        elif self.rt == "tiktok_midnight_cliff":
            t1 = "終電崖に強い！深夜狙い目ラウンジ TOP4"
            sub = "23時20分以降も人数が落ちにくい深夜維持率上位店"
        elif self.rt == "area_battle":
            t1 = "3大激戦区 男女比＆狙い目店対決"
            sub = "新宿・梅田・渋谷の現在人数合計と今いちばん入りやすい店舗"
        elif self.rt == "ladies_zero_wait":
            t1 = "女子待ち0・男性先行ラウンジ TOP5"
            sub = "男性が先行して盛り上がっている「受付待ちゼロ圏」上位店舗"
        else:
            t1 = "全国リアルタイム 女性人数 TOP5"
            sub = "ピンク＝女性比率 / シアン＝男性比率（上位5店舗を比較）"

        t_fit, f_t, _ = ogp_generator.fit_text_and_font(draw, t1, sw, 31 if self.is_tiktok else 33, 21)
        s_fit, f_s, _ = ogp_generator.fit_text_and_font(draw, sub, sw, 17 if self.is_tiktok else 18, 13)
        draw.text((lx, 6), t_fit, font=f_t, fill=(255, 255, 255, 255))
        draw.text((lx, 50), s_fit, font=f_s, fill=(203, 213, 225, 238))
        return sp

    def _build_scene2_card_sprites(self) -> list:
        """
        Pre-render static card chrome + typography for Scene 2, alongside bar geometry metadata
        so frame loop only draws the smoothly-animating ratio bar!
        """
        lx = self.safe_left
        cw = self.safe_w
        rank_cols = [
            (251, 191, 36),
            (226, 232, 240),
            (245, 158, 11),
            (148, 163, 184),
            (148, 163, 184),
        ]

        if self.rt == "tiktok_gap_shock":
            cards = []
            ch = 230
            f_pill = _get_reel_font(16)
            f_row = _get_reel_font(18)
            for idx, gp in enumerate((self.ctx.get("gap_pairs") or [])[:3]):
                sp = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
                draw = ogp_generator.make_safe_draw(sp, "RGBA")
                hi = gp["heaven_store"]
                lo = gp["crowded_store"]
                b_col = self.theme["accent"] if idx == 0 else self.theme["accent2"]

                draw.rounded_rectangle(
                    (0, 0, cw - 1, ch - 1),
                    radius=20,
                    fill=(15, 20, 34, 242),
                    outline=(b_col[0], b_col[1], b_col[2], 210 if idx == 0 else 135),
                    width=3 if idx == 0 else 2,
                )

                pill_txt = f"比率差 {gp['gap_pt']}pt！"
                pw = int(draw.textlength(pill_txt, font=f_pill)) + 24
                px = cw - 18 - pw
                draw.rounded_rectangle((px, 16, px + pw, 50), radius=11, fill=(190, 24, 93, 238))
                draw.text((px + 12, 23), pill_txt, font=f_pill, fill=(255, 255, 255, 255))

                hub_fit, f_hub, _ = ogp_generator.fit_text_and_font(draw, gp["hub_label"], max(150, px - 34), 25, 18)
                draw.text((20, 18), hub_fit, font=f_hub, fill=(255, 255, 255, 255))

                hi_line = f"◎ 狙い目：{hi['ja_name']}（女{hi['women']}:男{hi['men']}｜女性比{hi['wpct']}%）"
                hi_fit, f_hi, _ = ogp_generator.fit_text_and_font(draw, hi_line, cw - 40, 19, 14)
                draw.text((20, 68), hi_fit, font=f_hi, fill=(37, 244, 238, 255))

                lo_line = f"△ 混雑注意：{lo['ja_name']}（女{lo['women']}:男{lo['men']}｜女性比{lo['wpct']}%）"
                lo_fit, f_lo, _ = ogp_generator.fit_text_and_font(draw, lo_line, cw - 40, 18, 13)
                draw.text((20, 108), lo_fit, font=f_lo, fill=(254, 142, 164, 242))

                draw.text((20, 148), "狙い目店の男女バランス（ピンク＝女性 / シアン＝男性）", font=_get_reel_font(14), fill=(182, 194, 212, 230))
                bx, by, bw, bh = 20, 178, cw - 40, 20
                draw.rounded_rectangle((bx, by, bx + bw, by + bh), radius=10, fill=(32, 40, 62, 235))

                left_ratio = max(0.08, min(0.92, hi["wpct"] / 100.0))
                full_sp = sp.copy()
                fdraw = ImageDraw.Draw(full_sp, "RGBA")
                fdraw.rounded_rectangle((bx, by, bx + bw, by + bh), radius=10, fill=(*self.theme["bar_right"], 235))
                fdraw.rounded_rectangle(
                    (bx, by, bx + max(20, min(bw, int(bw * left_ratio))), by + bh),
                    radius=10,
                    fill=(*self.theme["bar_left"], 255),
                )

                cards.append({
                    "sprite": sp,
                    "full_sprite": full_sp,
                    "x": lx,
                    "y": 242 + idx * (ch + 14),
                    "t_in": 1.58 + idx * 0.24,
                    "bar_rect": (bx, by, bw, bh, 10),
                    "left_ratio": left_ratio,
                    "left_col": self.theme["bar_left"],
                    "right_col": self.theme["bar_right"],
                })
            return cards

        if self.rt == "area_battle":
            cards = []
            ch = 294
            f_pill = _get_reel_font(17)
            f_stat = _get_reel_font(25)
            f_sublbl = _get_reel_font(16)
            f_bst_stat = _get_reel_font(18)

            for idx, z in enumerate(self.ctx["area_battles"][:3]):
                sp = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
                draw = ogp_generator.make_safe_draw(sp, "RGBA")
                is_lead = bool(z.get("is_leader"))
                b_col = (251, 191, 36) if is_lead else self.theme["accent"]

                draw.rounded_rectangle(
                    (0, 0, cw - 1, ch - 1),
                    radius=22,
                    fill=(17, 22, 36, 240),
                    outline=(b_col[0], b_col[1], b_col[2], 215 if is_lead else 120),
                    width=3 if is_lead else 2,
                )

                z_pct_txt = f"女性比 {z['wpct']}%" if z.get("total", 0) > 0 else "集計待ち"
                pill_txt = f"NO.1 激戦区｜{z_pct_txt}" if is_lead else f"稼働 {z['store_count']}店｜{z_pct_txt}"
                pw = int(draw.textlength(pill_txt, font=f_pill)) + 28
                px = cw - 20 - pw
                pill_fill = (168, 88, 14, 235) if is_lead else (14, 96, 134, 235)
                draw.rounded_rectangle((px, 18, px + pw, 54), radius=12, fill=pill_fill)
                draw.text((px + 14, 26), pill_txt, font=f_pill, fill=(255, 255, 255, 255))

                z_title = f"{z['label']}"
                zt_fit, f_zt, _ = ogp_generator.fit_text_and_font(draw, z_title, max(160, px - 36), 30, 22)
                draw.text((22, 18), zt_fit, font=f_zt, fill=(255, 255, 255, 255))

                stat_txt = f"合計：女性 {z['women']}名   vs   男性 {z['men']}名"
                st_fit, f_st, _ = ogp_generator.fit_text_and_font(draw, stat_txt, cw - 44, 25, 18)
                draw.text((22, 70), st_fit, font=f_st, fill=(244, 114, 182, 255))

                # Bar track placeholder
                bx, by, bw, bh = 22, 120, cw - 44, 22
                draw.rounded_rectangle((bx, by, bx + bw, by + bh), radius=11, fill=(32, 40, 62, 235))

                # Best store spotlight sub-card
                draw.rounded_rectangle(
                    (20, 162, cw - 20, ch - 18),
                    radius=16,
                    fill=(10, 14, 26, 235),
                    outline=(251, 191, 36, 130),
                    width=1,
                )
                draw.text((36, 174), "エリア内で今いちばん入りやすい狙い目店舗", font=f_sublbl, fill=(251, 191, 36, 245))
                bs = z.get("best_store")
                if bs:
                    bs_name, f_bsn, _ = ogp_generator.fit_text_and_font(draw, bs["ja_name"], cw - 72, 23, 17)
                    draw.text((36, 202), bs_name, font=f_bsn, fill=(255, 255, 255, 255))
                    bs_stat = f"現在 女性 {bs['women']}名 / 男性 {bs['men']}名（女性比率 {bs['wpct']}%）"
                    draw.text((36, 238), bs_stat, font=f_bst_stat, fill=(56, 189, 248, 245))

                left_ratio = max(0.08, min(0.92, z["wpct"] / 100.0))
                full_sp = sp.copy()
                fdraw = ImageDraw.Draw(full_sp, "RGBA")
                fdraw.rounded_rectangle((bx, by, bx + bw, by + bh), radius=11, fill=(*self.theme["bar_right"], 235))
                fdraw.rounded_rectangle(
                    (bx, by, bx + max(22, min(bw, int(bw * left_ratio))), by + bh),
                    radius=11,
                    fill=(*self.theme["bar_left"], 255),
                )

                cards.append({
                    "sprite": sp,
                    "full_sprite": full_sp,
                    "x": lx,
                    "y": 196 + idx * (ch + 18),
                    "t_in": 1.62 + idx * 0.24,
                    "bar_rect": (bx, by, bw, bh, 11),
                    "left_ratio": left_ratio,
                    "left_col": self.theme["bar_left"],
                    "right_col": self.theme["bar_right"],
                })
            return cards

        # Top list (`live_top5`, `ladies_zero_wait`, `tiktok_ladies_real`, `tiktok_midnight_cliff`)
        is_ladies_mode = self.rt in ("ladies_zero_wait", "tiktok_ladies_real")
        if self.rt == "tiktok_midnight_cliff":
            items = (self.ctx.get("midnight_top4") or self.ctx["top5_volume"])[:4]
        elif self.rt == "tiktok_ladies_real":
            items = self.ctx["ladies_top5"][:4]
        elif self.rt == "ladies_zero_wait":
            items = self.ctx["ladies_top5"][:5]
        else:
            items = self.ctx["top5_volume"][:5]

        cards = []
        ch = 174 if self.is_tiktok else 176
        f_rank = _get_reel_font(23 if self.is_tiktok else 24)
        f_pill = _get_reel_font(16 if self.is_tiktok else 17)

        for idx, st in enumerate(items):
            sp = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            draw = ogp_generator.make_safe_draw(sp, "RGBA")
            rc = rank_cols[idx] if idx < len(rank_cols) else (148, 163, 184)

            card_bg = (26, 15, 26, 240) if is_ladies_mode else (17, 22, 36, 240)
            draw.rounded_rectangle(
                (0, 0, cw - 1, ch - 1),
                radius=20,
                fill=card_bg,
                outline=(rc[0], rc[1], rc[2], 200 if idx == 0 else 95),
                width=3 if idx == 0 else 1,
            )

            # Rank badge
            draw.rounded_rectangle((18, 18, 66, 66), radius=13, fill=(rc[0], rc[1], rc[2], 38), outline=rc, width=2)
            r_str = str(idx + 1)
            rw = int(draw.textlength(r_str, font=f_rank))
            draw.text((42 - rw // 2, 28), r_str, font=f_rank, fill=rc)

            # Right highlight pill
            if is_ladies_mode:
                is_vip = st["men"] >= 4 and st["men"] >= st["women"]
                pill_txt = "待ち0・即案内圏" if is_vip else "スムーズ相席圏"
                pill_bg = (158, 72, 108, 238) if is_vip else (88, 52, 92, 235)
            elif self.rt == "tiktok_midnight_cliff":
                mr = st.get("midnight_retention_pct")
                if mr is not None:
                    pill_txt = f"深夜維持 {mr}%"
                    pill_bg = (146, 102, 28, 238) if mr >= 78 else (14, 116, 144, 238)
                else:
                    # No measured retention -> show the live ratio instead of a fabricated retention %
                    pill_txt = f"女性比 {st['wpct']}%"
                    pill_bg = (14, 116, 144, 238)
            else:
                pill_txt = f"女性比 {st['wpct']}%"
                pill_bg = (190, 24, 93, 238) if st["wpct"] >= 55 else (14, 116, 144, 238)

            pw = int(draw.textlength(pill_txt, font=f_pill)) + 24
            px = cw - 18 - pw
            draw.rounded_rectangle((px, 18, px + pw, 56), radius=11, fill=pill_bg)
            draw.text((px + 12, 27), pill_txt, font=f_pill, fill=(255, 255, 255, 255))

            # Store name + area
            sn_txt, sn_font, sn_sz = ogp_generator.fit_text_and_font(
                draw, st["ja_name"], max(150, px - 94), 24 if self.is_tiktok else 25, 16
            )
            draw.text((80, 17 + max(0, (25 - sn_sz) // 2)), sn_txt, font=sn_font, fill=(255, 255, 255, 255))

            sub_meta = f"エリア：{st['area_label']}"
            if is_ladies_mode and st.get("event_title"):
                sub_meta += f"  ｜  特典：{st['event_title']}"
            elif self.rt == "tiktok_midnight_cliff":
                sub_meta += f"  ｜  {st['midnight_label_short']}"
            sm_fit, sm_f, _ = ogp_generator.fit_text_and_font(draw, sub_meta, max(150, px - 94), 15, 12)
            draw.text((80, 50), sm_fit, font=sm_f, fill=(176, 188, 206, 235))

            # Live headcount row
            if is_ladies_mode:
                lead_s = f"（+{st['male_lead']}名先行）" if st["male_lead"] > 0 else ""
                stat_s = f"男性 {st['men']}名{lead_s}  /  女性 {st['women']}名（男性比 {st['mpct']}%）"
                stat_col = (244, 198, 152, 255)
                left_ratio = max(0.08, min(0.92, st["mpct"] / 100.0))
            else:
                lbl_pfx = "現在人数"
                stat_s = f"{lbl_pfx}：女性 {st['women']}名  /  男性 {st['men']}名（女性比 {st['wpct']}%）"
                stat_col = (244, 114, 182, 255)
                left_ratio = max(0.08, min(0.92, st["wpct"] / 100.0))

            st_fit, f_stat_fit, _ = ogp_generator.fit_text_and_font(draw, stat_s, cw - 40, 19 if self.is_tiktok else 20, 14)
            draw.text((20, 88), st_fit, font=f_stat_fit, fill=stat_col)

            bx, by, bw, bh = 20, 130, cw - 40, 18
            draw.rounded_rectangle((bx, by, bx + bw, by + bh), radius=9, fill=(32, 40, 62, 235))

            full_sp = sp.copy()
            fdraw = ImageDraw.Draw(full_sp, "RGBA")
            fdraw.rounded_rectangle((bx, by, bx + bw, by + bh), radius=9, fill=(*self.theme["bar_right"], 235))
            fdraw.rounded_rectangle(
                (bx, by, bx + max(18, min(bw, int(bw * left_ratio))), by + bh),
                radius=9,
                fill=(*self.theme["bar_left"], 255),
            )

            base_y = 240 if self.is_tiktok else 192
            step_gap = 12 if self.is_tiktok else 14
            t_base = 1.58 if self.is_tiktok else 1.64
            cards.append({
                "sprite": sp,
                "full_sprite": full_sp,
                "x": lx,
                "y": base_y + idx * (ch + step_gap),
                "t_in": t_base + idx * 0.20,
                "bar_rect": (bx, by, bw, bh, 9),
                "left_ratio": left_ratio,
                "left_col": self.theme["bar_left"],
                "right_col": self.theme["bar_right"],
            })
        return cards

    def _build_scene3_cta_sprite(self) -> Image.Image:
        W, H = self.W, self.H
        sp = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw = ogp_generator.make_safe_draw(sp, "RGBA")
        acc = self.theme["accent"]
        acc2 = self.theme["accent2"]
        lx = self.safe_left
        sw = self.safe_w
        rx_end = lx + sw

        if self.rt == "tiktok_gap_shock":
            t1 = "今夜の同駅ギャップ結論＆狙い目店"
            sub = "1店舗目で並ばず、徒歩4分の高女性比店へスマート移動！"
            pick_rows = [
                (
                    f"差{gp['gap_pt']}pt 狙い目",
                    gp["heaven_store"]["ja_name"],
                    f"女性 {gp['heaven_store']['women']}名 / 男性 {gp['heaven_store']['men']}名（女性比 {gp['heaven_store']['wpct']}%）",
                )
                for gp in (self.ctx.get("gap_pairs") or [])[:3]
            ]
        elif self.rt == "tiktok_midnight_cliff":
            t1 = "終電後も強い！深夜推奨ピックアップ"
            sub = "23時20分の終電崖を越えても盛り上がる上位ラウンジ"
            pick_rows = [
                (
                    (f"維持率 {s['midnight_retention_pct']}%" if s.get("midnight_retention_pct") is not None else "深夜候補"),
                    s["ja_name"],
                    f"現在 女性 {s['women']}名 / 男性 {s['men']}名（{s['area_label']}）",
                )
                for s in (self.ctx.get("midnight_top4") or self.ctx["top5_volume"])[:3]
            ]
        elif self.rt == "area_battle":
            t1 = "今夜の3大都市ジャッジ＆攻略メモ"
            sub = "1店舗の行列に並ばず、徒歩4分の別ブランド比較で即相席！"
            zones = self.ctx["area_battles"]
            pick_rows = [
                (
                    f"{z['label']} 狙い目",
                    z["best_store"]["ja_name"] if z.get("best_store") else z["label"],
                    (
                        f"女性 {z['best_store']['women']}名 / 男性 {z['best_store']['men']}名（女性比 {z['best_store']['wpct']}%）"
                        if z.get("best_store")
                        else (f"エリア女性比 {z['wpct']}%" if z.get("total", 0) > 0 else "エリア集計待ち")
                    ),
                )
                for z in zones[:3]
            ]
        elif self.rt in ("ladies_zero_wait", "tiktok_ladies_real"):
            t1 = "女子ペア向け！今すぐ狙い目ピックアップ"
            sub = "女性過多の店舗を避け、男性先行店を選ぶと入店直後から快適！"
            pick_rows = [
                (
                    f"待ち0推奨 #{i+1}",
                    s["ja_name"],
                    f"男性 {s['men']}名 / 女性 {s['women']}名（男性比 {s['mpct']}%・{s['area_label']}）",
                )
                for i, s in enumerate(self.ctx["ladies_top5"][:3])
            ]
        else:
            t1 = "女性比率55%以上！狙い目穴場ピックアップ"
            sub = "男性待ちを回避しやすく、席替えもスムーズな好バランス店"
            pick_rows = [
                (
                    f"女性比 {s['wpct']}%",
                    s["ja_name"],
                    f"現在 女性 {s['women']}名 / 男性 {s['men']}名（エリア：{s['area_label']}）",
                )
                for s in self.ctx["anaba_pickups"][:3]
            ]

        hdr_y = 148 if self.is_tiktok else 104
        t_fit, f_t, _ = ogp_generator.fit_text_and_font(draw, t1, sw, 29 if self.is_tiktok else 31, 20)
        s_fit, f_s, _ = ogp_generator.fit_text_and_font(draw, sub, sw, 17 if self.is_tiktok else 18, 13)
        draw.text((lx, hdr_y), t_fit, font=f_t, fill=(255, 255, 255, 255))
        draw.text((lx, hdr_y + 42), s_fit, font=f_s, fill=(203, 213, 225, 238))

        f_tag = _get_reel_font(15 if self.is_tiktok else 17)
        py = 228 if self.is_tiktok else 192
        row_h = 108 if self.is_tiktok else 142
        row_step = 118 if self.is_tiktok else 156
        for badge_s, name_s, detail_s in pick_rows:
            draw.rounded_rectangle(
                (lx, py, rx_end, py + row_h),
                radius=18 if self.is_tiktok else 20,
                fill=(18, 22, 38, 240),
                outline=(acc[0], acc[1], acc[2], 165),
                width=2,
            )
            bw = int(draw.textlength(badge_s, font=f_tag)) + 24
            draw.rounded_rectangle((lx + 18, py + 14, lx + 18 + bw, py + 46), radius=10, fill=self.theme["badge_bg"], outline=acc, width=1)
            draw.text((lx + 30, py + 20), badge_s, font=f_tag, fill=acc)

            nm_fit, f_nm, _ = ogp_generator.fit_text_and_font(draw, name_s, sw - 52 - bw, 22 if self.is_tiktok else 25, 16)
            draw.text((lx + 30 + bw, py + 17), nm_fit, font=f_nm, fill=(255, 255, 255, 255))

            dt_y = py + (64 if self.is_tiktok else 82)
            dt_fit, f_dt, _ = ogp_generator.fit_text_and_font(draw, detail_s, sw - 36, 18 if self.is_tiktok else 20, 14)
            draw.text((lx + 18, dt_y), dt_fit, font=f_dt, fill=acc2)
            py += row_step

        # Prominent CTA box (TikTok safe-zone: y = 590 .. 984 / Standard: y = 684 .. 1144)
        cta_y1 = 590 if self.is_tiktok else 684
        cta_y2 = 984 if self.is_tiktok else 1144
        draw.rounded_rectangle(
            (lx, cta_y1, rx_end, cta_y2),
            radius=26,
            fill=(28, 14, 34, 244),
            outline=(acc2[0], acc2[1], acc2[2], 235),
            width=3,
        )
        f_kicker = _get_reel_font(20 if self.is_tiktok else 22)
        f_url = _get_reel_font(25 if self.is_tiktok else 28)
        f_note = _get_reel_font(16 if self.is_tiktok else 18)

        k_txt = "★ 一緒に行く相方へ【DM送信】＆【右下の保存】で見返す！"
        k_fit, f_k_fit, _ = ogp_generator.fit_text_and_font(draw, k_txt, sw - 40, 21, 15)
        kw = int(draw.textlength(k_fit, font=f_k_fit))
        draw.text((lx + max(0, (sw - kw) // 2), cta_y1 + (28 if self.is_tiktok else 40)), k_fit, font=f_k_fit, fill=acc)

        cta_l1 = "『相席ナビ』で検索 or プロフから" if self.is_tiktok else "今の全店人数はプロフのリンク『相席ナビ』"
        cta_l2 = "全国60店舗超の現在人数を3秒チェック" if self.is_tiktok else "登録・DL不要で待ち時間を0秒チェック"
        c1_fit, f_c1, _ = ogp_generator.fit_text_and_font(draw, cta_l1, sw - 48, 30 if self.is_tiktok else 34, 20)
        c2_fit, f_c2, _ = ogp_generator.fit_text_and_font(draw, cta_l2, sw - 48, 30 if self.is_tiktok else 34, 20)
        c1w = int(draw.textlength(c1_fit, font=f_c1))
        c2w = int(draw.textlength(c2_fit, font=f_c2))
        draw.text((lx + max(0, (sw - c1w) // 2), cta_y1 + (74 if self.is_tiktok else 94)), c1_fit, font=f_c1, fill=(255, 255, 255, 255))
        draw.text((lx + max(0, (sw - c2w) // 2), cta_y1 + (120 if self.is_tiktok else 148)), c2_fit, font=f_c2, fill=acc2)

        url_txt = "相席ナビ  /  aiseki-navi.com"
        u_fit, f_u_fit, _ = ogp_generator.fit_text_and_font(draw, url_txt, sw - 80, 26 if self.is_tiktok else 28, 18)
        uw = int(draw.textlength(u_fit, font=f_u_fit)) + 48
        ux = lx + max(0, (sw - uw) // 2)
        uy = cta_y1 + (186 if self.is_tiktok else 230)
        uh = 66 if self.is_tiktok else 76
        draw.rounded_rectangle((ux, uy, ux + uw, uy + uh), radius=16, fill=(12, 18, 34, 248), outline=acc2, width=2)
        draw.text((ux + 24, uy + (17 if self.is_tiktok else 20)), u_fit, font=f_u_fit, fill=acc2)

        n1 = "いいね不要！作戦会議に【相方へDM送信】・入店3分前に【保存】"
        n2 = "オリエンタルラウンジ・ag・JIS ほか全国60店舗超対応"
        n1_fit, f_n1, _ = ogp_generator.fit_text_and_font(draw, n1, sw - 36, 16 if self.is_tiktok else 18, 13)
        n2_fit, f_n2, _ = ogp_generator.fit_text_and_font(draw, n2, sw - 36, 16 if self.is_tiktok else 18, 13)
        n1w = int(draw.textlength(n1_fit, font=f_n1))
        n2w = int(draw.textlength(n2_fit, font=f_n2))
        ny1 = cta_y1 + (280 if self.is_tiktok else 344)
        draw.text((lx + max(0, (sw - n1w) // 2), ny1), n1_fit, font=f_n1, fill=(226, 232, 240, 240))
        draw.text((lx + max(0, (sw - n2w) // 2), ny1 + 32), n2_fit, font=f_n2, fill=(165, 178, 198, 235))
        return sp

    def _composite_ui_layers_onto(self, canvas: Image.Image, t_sec: float) -> None:
        """Composite animated chrome and scene sprites directly onto `canvas` (in-place RGBA)."""
        t = max(0.0, min(REEL_DURATION_SEC, float(t_sec)))
        lx = self.safe_left

        canvas.alpha_composite(self.chrome_base)
        draw = ImageDraw.Draw(canvas, "RGBA")

        pulse = 0.55 + 0.45 * math.sin(t * 6.0)
        dot_a = int(155 + 100 * pulse)
        dot_cx = self.live_dot_cx
        dot_cy = getattr(self, "live_dot_cy", 56)
        draw.ellipse((dot_cx - 5, dot_cy - 5, dot_cx + 5, dot_cy + 5), fill=(248, 113, 113, dot_a))

        prog_w = max(6, int(self.safe_w * (t / REEL_DURATION_SEC)))
        acc = self.theme["accent"]
        py = self.prog_y
        draw.rounded_rectangle((lx, py, lx + prog_w, py + 6), radius=3, fill=(*acc, 245))

        if getattr(self, "is_insufficient", False):
            # Static honest notice for the whole clip (100% opaque from Frame 0)
            n_alpha = _fade_window(t, 0.0, REEL_DURATION_SEC + 0.1, fade_in=0.0, fade_out=0.0)
            if n_alpha > 0.01:
                sp_n = _apply_opacity(self.scene1_sprite, n_alpha)
                canvas.alpha_composite(sp_n)
                if sp_n is not self.scene1_sprite:
                    sp_n.close()
            return

        s1_end = 1.66 if self.is_tiktok else 1.72
        s2_start = 1.56 if self.is_tiktok else 1.62

        # Scene 1: Hook — 100% opaque from Frame 0 (t=0.0s, zero blank autoplay start!) through 1.54s,
        # giving 1.7s to read concrete store/ratio shock + 3D tower while cutting into Scene 2 before the 2.0s swipe cliff.
        s1_alpha = _fade_window(t, 0.0, s1_end, fade_in=0.0, fade_out=0.18)
        if s1_alpha > 0.01:
            dy = int(12 * (1.0 - _ease_out_cubic(min(1.0, t / 0.22))))
            s1_bar = getattr(self, "scene1_bar_spec", None)
            s1_iso = getattr(self, "scene1_iso_tower_spec", None)
            if s1_bar or s1_iso:
                sp1_base = self.scene1_sprite.copy()
                s1_draw = ImageDraw.Draw(sp1_base, "RGBA")
                if s1_bar:
                    s1_bx, s1_by, s1_bw, s1_bh, s1_rad, s1_lratio, s1_lcol, s1_rcol = s1_bar
                    s1_bease = _ease_out_cubic(min(1.0, max(0.32, (t + 0.16) / 0.86)))
                    cur_bw = max(s1_rad * 2, int(s1_bw * s1_bease))
                    left_bw = max(s1_rad * 2, min(cur_bw, int(cur_bw * s1_lratio)))
                    if cur_bw > s1_rad * 2:
                        s1_draw.rounded_rectangle(
                            (s1_bx, s1_by, s1_bx + cur_bw, s1_by + s1_bh),
                            radius=s1_rad,
                            fill=(*s1_rcol, 235),
                        )
                    s1_draw.rounded_rectangle(
                        (s1_bx, s1_by, s1_bx + left_bw, s1_by + s1_bh),
                        radius=s1_rad,
                        fill=(*s1_lcol, 255),
                    )
                if s1_iso:
                    iso_ease = _ease_out_cubic(min(1.0, max(0.36, (t + 0.18) / 0.84)))
                    self._draw_isometric_3d_tower_duel(s1_draw, s1_iso, iso_ease)
                sp1 = _apply_opacity(sp1_base, s1_alpha)
                canvas.alpha_composite(sp1, dest=(0, dy))
                if sp1 is not sp1_base:
                    sp1.close()
                sp1_base.close()
            else:
                sp1 = _apply_opacity(self.scene1_sprite, s1_alpha)
                canvas.alpha_composite(sp1, dest=(0, dy))
                if sp1 is not self.scene1_sprite:
                    sp1.close()

        # Scene 2: Cards + Animated Gender Bars (1.56s .. 6.72s; 100% opaque at t=6.0s for visual QA)
        s2_out = 1.0 if t < 6.46 else max(0.0, (6.72 - t) / 0.26)
        if s2_start <= t <= 6.72 and s2_out > 0.01:
            hdr_in = _ease_out_cubic((t - s2_start) / 0.26)
            hdr_alpha = min(hdr_in, s2_out)
            if hdr_alpha > 0.01:
                h_sp = _apply_opacity(self.scene2_header, hdr_alpha)
                canvas.alpha_composite(h_sp, dest=(0, 144 if self.is_tiktok else 96))
                if h_sp is not self.scene2_header:
                    h_sp.close()

            for c in self.scene2_cards:
                if t < c["t_in"]:
                    continue
                el = t - c["t_in"]
                c_in = _ease_out_cubic(el / 0.30)
                c_alpha = min(c_in, s2_out)
                if c_alpha <= 0.01:
                    continue
                cy = c["y"] + int(18 * (1.0 - c_in))
                bar_ease = _ease_out_cubic(el / 0.62)

                if bar_ease >= 0.998:
                    final_card = _apply_opacity(c["full_sprite"], c_alpha)
                    canvas.alpha_composite(final_card, dest=(c["x"], cy))
                    if final_card is not c["full_sprite"]:
                        final_card.close()
                else:
                    card_work = c["sprite"].copy()
                    cdraw = ImageDraw.Draw(card_work, "RGBA")
                    bx, by, bw, bh, brad = c["bar_rect"]
                    cur_w = max(brad * 2, int(bw * bar_ease))
                    left_w = max(brad * 2, min(cur_w, int(cur_w * c["left_ratio"])))
                    if cur_w > brad * 2:
                        cdraw.rounded_rectangle(
                            (bx, by, bx + cur_w, by + bh),
                            radius=brad,
                            fill=(*c["right_col"], 235),
                        )
                    cdraw.rounded_rectangle(
                        (bx, by, bx + left_w, by + bh),
                        radius=brad,
                        fill=(*c["left_col"], 255),
                    )
                    final_card = _apply_opacity(card_work, c_alpha)
                    canvas.alpha_composite(final_card, dest=(c["x"], cy))
                    if final_card is not card_work:
                        final_card.close()
                    card_work.close()

        # Scene 3: 6.64 .. 10.0s (~3.02s solid hold for DM Share & Save action)
        s3_alpha = _fade_window(t, 6.64, REEL_DURATION_SEC + 0.1, fade_in=0.34, fade_out=0.0)
        if s3_alpha > 0.01:
            dy3 = int(20 * (1.0 - _ease_out_cubic((t - 6.64) / 0.36)))
            sp3 = _apply_opacity(self.scene3_sprite, s3_alpha)
            canvas.alpha_composite(sp3, dest=(0, dy3))
            if sp3 is not self.scene3_sprite:
                sp3.close()

    def render_foreground_rgba(self, t_sec: float, include_video_vignette: bool = False) -> Image.Image:
        """Render animated RGBA overlay at timestamp `t_sec` (`0.0 .. 11.5s`) for Veo 3 video compositing."""
        if include_video_vignette:
            canvas = _get_vignette_overlay(self.rt, for_video_bg=True).copy()
        else:
            canvas = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        self._composite_ui_layers_onto(canvas, t_sec)
        return canvas

    def render_full_rgb_frame(
        self,
        t_sec: float,
        bg_oversized: Image.Image,
        ken_burns_mode: str = "zoom_in_up",
    ) -> Image.Image:
        """Render complete 720x1280 RGB frame with rotated Ken Burns drift + dark vignette + animated UI."""
        W, H = self.W, self.H
        progress = max(0.0, min(1.0, float(t_sec) / REEL_DURATION_SEC))

        bw, bh = bg_oversized.size
        kb = (ken_burns_mode or "zoom_in_up").strip()
        if kb == "zoom_out_down":
            zoom = 1.14 - 0.12 * progress
            rx = 0.58 - 0.16 * progress
            ry = 0.26 + 0.46 * progress
        elif kb == "pan_right_zoom":
            zoom = 1.05 + 0.09 * progress
            rx = 0.12 + 0.76 * progress
            ry = 0.58 - 0.20 * progress
        elif kb == "pan_left_zoom":
            zoom = 1.05 + 0.09 * progress
            rx = 0.88 - 0.76 * progress
            ry = 0.36 + 0.24 * progress
        else:
            zoom = 1.02 + 0.12 * progress
            rx = 0.42 + 0.16 * progress
            ry = 0.72 - 0.44 * progress

        crop_w_f = max(float(W), min(float(bw), float(bw) / zoom))
        crop_h_f = max(float(H), min(float(bh), float(bh) / zoom))
        left_f = max(0.0, min(float(bw) - crop_w_f, (float(bw) - crop_w_f) * rx))
        top_f = max(0.0, min(float(bh) - crop_h_f, (float(bh) - crop_h_f) * ry))
        right_f = min(float(bw), left_f + crop_w_f)
        bot_f = min(float(bh), top_f + crop_h_f)

        frame_rgba = bg_oversized.resize(
            (W, H),
            Image.Resampling.BILINEAR,
            box=(left_f, top_f, right_f, bot_f),
        ).convert("RGBA")

        # 2.5D 3-layer parallax depth: counter-drift midground bokeh & faster foreground glass sheen
        mid_layer, fore_layer = _get_parallax_depth_layers(self.rt)
        pad = float(_PARALLAX_MARGIN)
        dx_norm = (rx - 0.5) * 2.0
        dy_norm = (ry - 0.5) * 2.0
        mid_lx = max(0.0, min(pad * 2, pad - dx_norm * (pad * 0.72)))
        mid_ty = max(0.0, min(pad * 2, pad - dy_norm * (pad * 0.68)))
        mid_crop = mid_layer.resize(
            (W, H),
            Image.Resampling.BILINEAR,
            box=(mid_lx, mid_ty, mid_lx + W, mid_ty + H),
        )
        frame_rgba.alpha_composite(mid_crop)
        mid_crop.close()

        fore_lx = max(0.0, min(pad * 2, pad + dx_norm * (pad * 0.92)))
        fore_ty = max(0.0, min(pad * 2, pad + dy_norm * (pad * 0.85)))
        fore_crop = fore_layer.resize(
            (W, H),
            Image.Resampling.BILINEAR,
            box=(fore_lx, fore_ty, fore_lx + W, fore_ty + H),
        )
        frame_rgba.alpha_composite(fore_crop)
        fore_crop.close()

        frame_rgba.alpha_composite(_get_vignette_overlay(self.rt, for_video_bg=False))
        self._composite_ui_layers_onto(frame_rgba, t_sec)

        rgb = frame_rgba.convert("RGB")
        frame_rgba.close()
        return rgb

    def close(self):
        for im in (self.chrome_base, self.scene1_sprite, self.scene2_header, self.scene3_sprite):
            try:
                im.close()
            except Exception:
                pass
        for c in self.scene2_cards:
            for k in ("sprite", "full_sprite"):
                try:
                    if c.get(k):
                        c[k].close()
                except Exception:
                    pass


def render_reel_preview_frame_jpeg(
    stores: list,
    reel_type: str = "live_top5",
    sec: float = 6.0,
    now_jst: datetime.datetime = None,
    quality: int = 88,
) -> bytes:
    """
    Render a 720x1280 JPEG preview frame at `sec` (default 6.0s) purely with Pillow.
    Guaranteed to succeed 100% of the time even in environments without FFmpeg.
    """
    frames = render_reel_preview_frames_jpeg(
        stores,
        reel_type=reel_type,
        secs=(float(sec),),
        now_jst=now_jst,
        quality=quality,
    )
    return frames[0]


def render_reel_preview_frames_jpeg(
    stores: list,
    reel_type: str = "live_top5",
    secs=(1.2, 6.0),
    now_jst: datetime.datetime = None,
    quality: int = 88,
) -> list:
    """
    Render multiple 720x1280 JPEG preview frames (one per entry in `secs`) while building
    the `_ReelSceneRenderer` sprites only once (Visual QA gate needs 2 frames per inspection).
    """
    rt = normalize_reel_type(reel_type)
    sec_list = [float(s) for s in (secs or (6.0,))]
    ctx = build_reel_context(stores, reel_type=rt, now_jst=now_jst)
    bg_info = list_available_backgrounds(reel_type=rt, now_jst=now_jst)
    _, _, im_path, im_mtime = _resolve_bg_paths(bg_info)
    bg_oversized = _get_oversized_bg_canvas(
        rt,
        image_path=im_path,
        image_mtime=im_mtime,
        bg_variant=bg_info.get("bg_variant", 0),
    )
    q = max(55, min(96, int(quality)))
    kb_mode = bg_info.get("ken_burns_mode", "zoom_in_up")

    out = []
    renderer = _ReelSceneRenderer(ctx)
    try:
        for s_val in sec_list:
            rgb_frame = renderer.render_full_rgb_frame(s_val, bg_oversized, ken_burns_mode=kb_mode)
            try:
                buf = io.BytesIO()
                rgb_frame.save(buf, format="JPEG", quality=q)
                out.append(buf.getvalue())
            finally:
                rgb_frame.close()
    finally:
        renderer.close()
    return out


def clear_reel_mp4_caches() -> None:
    """Clear in-memory and `/tmp/aiseki_reels` MP4 caches when voice narration or studio config changes."""
    with _MEM_CACHE_LOCK:
        _MEM_MP4_CACHE.clear()
    with _PINNED_SLOT_LOCK:
        for k in list(_PINNED_SLOT_CACHE.keys()):
            if ":prev_" in k:
                _PINNED_SLOT_CACHE.pop(k, None)
    try:
        if os.path.isdir(REEL_TMP_CACHE_DIR):
            for fname in os.listdir(REEL_TMP_CACHE_DIR):
                if fname.startswith(("latest_", "reel_", "slot_")) and fname.endswith(".mp4"):
                    if fname.startswith("slot_") and "_prev_" not in fname:
                        continue
                    try:
                        os.remove(os.path.join(REEL_TMP_CACHE_DIR, fname))
                    except Exception:
                        pass
    except Exception:
        pass


def _compute_reel_cache_key(
    stores: list,
    rt: str,
    bg_info: dict,
    now_jst: datetime.datetime = None,
    voice_sig: str = "bgm_only",
) -> str:
    dom = [s for s in (stores or []) if _is_domestic_store(s)]
    dom.sort(key=lambda x: (str(x.get("name") or ""), int(x.get("women") or 0), int(x.get("men") or 0)))
    # Include ALL domestic stores so headcount changes in any brand (`オリエンタルラウンジ`, `ag`, `JIS`, `XIX`, `ヤタコイ`, etc.) invalidate stale MP4s
    top_sig = "|".join(
        f"{s.get('name')}:{int(s.get('women') or 0)}:{int(s.get('men') or 0)}:{s.get('midnight_retention_pct') or ''}"
        for s in dom
    )
    bg_sig = (
        f"{bg_info.get('active_mode')}:{bg_info.get('active_file')}:"
        f"{bg_info.get('ken_burns_mode')}:{bg_info.get('bg_variant')}:"
        f"{bg_info.get('selected_video_mtime')}:{bg_info.get('selected_image_mtime')}"
    )
    # Only include explicit timestamp override in cache key if caller passed a custom historical/test datetime
    custom_ts = ""
    if now_jst is not None:
        real_now = datetime.datetime.now(JST)
        chk = now_jst if now_jst.tzinfo else now_jst.replace(tzinfo=JST)
        if abs((chk - real_now).total_seconds()) > 180:
            custom_ts = chk.strftime("%Y%m%d%H%M")
    raw = f"v7|{rt}|{bg_sig}|{custom_ts}|{voice_sig}|{top_sig}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"{rt}_{digest}"


_BGM_WAV_LOCK = threading.Lock()
_BGM_WAV_MEM_CACHE = {}

_BGM_CHORD_VOICINGS = {
    "live_top5": ((220.0, 261.63, 329.63, 392.00, 493.88), (174.61, 220.0, 261.63, 329.63, 392.00)),
    "area_battle": ((196.00, 233.08, 293.66, 349.23, 440.00), (155.56, 196.00, 233.08, 293.66, 392.00)),
    "ladies_zero_wait": ((261.63, 329.63, 392.00, 493.88, 587.33), (220.00, 261.63, 329.63, 392.00, 493.88)),
    "tiktok_gap_shock": ((207.65, 246.94, 311.13, 369.99, 466.16), (164.81, 207.65, 246.94, 311.13, 415.30)),
    "tiktok_ladies_real": ((246.94, 293.66, 369.99, 440.00, 554.37), (196.00, 246.94, 293.66, 369.99, 493.88)),
    "tiktok_midnight_cliff": ((185.00, 220.00, 277.18, 329.63, 415.30), (146.83, 185.00, 220.00, 277.18, 369.99)),
}


def synthesize_lounge_bgm_wav_bytes(reel_type: str = "live_top5", duration_sec: float = REEL_DURATION_SEC) -> bytes:
    """
    Synthesize a warm 22,050Hz stereo 16-bit WAV Lounge Deep House / Chill groove + synchronized UI transition chimes:
      - Eliminates silent `anullsrc` tracks that cause 1-2s instant swipe-aways on Instagram Reels & TikTok.
      - Uses a fast 2-bar (4.0s @ 120 BPM) precomputed stereo loop tiled across `duration_sec` plus
        UI sparkle/chime overlays at `t=0.04s` (Hook), `t=1.32s` (Scene 2), `t=1.38..2.04s` (Card pops),
        and `t=6.42s` (Scene 3 Save/Profile CTA).
    """
    import array
    import wave

    rt = normalize_reel_type(reel_type)
    dur_key = (rt, round(float(duration_sec), 2))
    with _BGM_WAV_LOCK:
        cached = _BGM_WAV_MEM_CACHE.get(dur_key)
        if cached:
            return cached

    sr = 22050
    total_frames = max(sr, int(round(float(duration_sec) * sr)))
    loop_sec = 4.0  # 2 bars at 120 BPM (8 beats, 0.5s per beat)
    loop_frames = int(loop_sec * sr)
    chord_a, chord_b = _BGM_CHORD_VOICINGS.get(rt, _BGM_CHORD_VOICINGS["live_top5"])
    two_pi = 2.0 * math.pi

    loop_l = [0.0] * loop_frames
    loop_r = [0.0] * loop_frames

    for i in range(loop_frames):
        t = i / float(sr)
        chord = chord_a if t < 2.0 else chord_b
        root = chord[0] * 0.5  # warm sub-bass root (90..130Hz + 2nd harmonic for phone speakers)
        beat_pos = t % 0.5

        # 1. Warm Deep House kick + sub-bass with sidechain ducking
        kick_env = math.exp(-beat_pos * 18.0)
        kick_freq = 54.0 + 78.0 * math.exp(-beat_pos * 34.0)
        kick = 0.28 * kick_env * math.sin(two_pi * kick_freq * beat_pos)

        sidechain = min(1.0, beat_pos / 0.16)
        bass = (
            0.16 * math.sin(two_pi * root * t)
            + 0.09 * math.sin(two_pi * (root * 2.0) * t)
        ) * sidechain

        # 2. Lush stereo Rhodes electric piano chord pad
        pad_l = 0.0
        pad_r = 0.0
        for idx, freq in enumerate(chord):
            w = 0.055 if idx < 3 else 0.038
            phase = idx * 0.6
            s_val = math.sin(two_pi * freq * t + phase)
            pan = 0.35 + 0.15 * idx
            pad_l += w * s_val * (1.15 - pan * 0.4)
            pad_r += w * s_val * (0.65 + pan * 0.4)
        trem_l = 0.86 + 0.14 * math.sin(two_pi * 2.5 * t)
        trem_r = 0.86 + 0.14 * math.cos(two_pi * 2.5 * t)
        pad_l *= sidechain * trem_l
        pad_r *= sidechain * trem_r

        # 3. Soft off-beat lounge hi-hat / marimba pulse at beat + 0.25s
        off_pos = (t + 0.25) % 0.5
        hat_env = math.exp(-off_pos * 38.0)
        hat = 0.045 * hat_env * math.sin(two_pi * 3520.0 * t) * math.sin(two_pi * 613.0 * t)

        loop_l[i] = kick + bass + pad_l + hat
        loop_r[i] = kick + bass + pad_r - hat * 0.7

    pcm = array.array("h", [0] * (total_frames * 2))
    for i in range(total_frames):
        li = i % loop_frames
        t = i / float(sr)
        env = 1.0
        if t < 0.14:
            env = t / 0.14
        elif t > (duration_sec - 0.48):
            env = max(0.0, (duration_sec - t) / 0.48)
        sl = max(-0.95, min(0.95, loop_l[li] * env))
        sr_val = max(-0.95, min(0.95, loop_r[li] * env))
        pcm[i * 2] = int(sl * 24000)
        pcm[i * 2 + 1] = int(sr_val * 24000)

    # 4. Overlay synchronized UI transition chimes (Hook 0.04s, Scene 2 1.32s, Card pops, Scene 3 Share/Save CTA 6.64s)
    chime_events = [
        (0.04, 880.0, 1318.5, 0.28, 0.22),
        (1.32, 587.33, 1174.66, 0.26, 0.20),
        (1.38, 659.25, 987.77, 0.16, 0.13),
        (1.60, 783.99, 1174.66, 0.16, 0.13),
        (1.82, 880.00, 1318.51, 0.16, 0.13),
        (2.04, 987.77, 1479.98, 0.16, 0.13),
        (6.64, 659.25, 1318.51, 0.34, 0.24),
        (6.78, 987.77, 1567.98, 0.36, 0.24),
    ]
    for start_t, f1, f2, dur_t, amp in chime_events:
        s_idx = int(start_t * sr)
        e_idx = min(total_frames, int((start_t + dur_t) * sr))
        for i in range(s_idx, e_idx):
            dt = (i - s_idx) / float(sr)
            c_env = math.exp(-dt * 11.5)
            tone = amp * c_env * (0.65 * math.sin(two_pi * f1 * dt) + 0.35 * math.sin(two_pi * f2 * dt))
            delta = int(tone * 22000)
            pcm[i * 2] = max(-32000, min(32000, pcm[i * 2] + delta))
            pcm[i * 2 + 1] = max(-32000, min(32000, pcm[i * 2 + 1] + delta))

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    wav_bytes = buf.getvalue()

    with _BGM_WAV_LOCK:
        _BGM_WAV_MEM_CACHE[dur_key] = wav_bytes
    return wav_bytes


def _ensure_reel_bgm_wav_path(reel_type: str = "live_top5") -> str:
    """Return path to a custom BGM file in `static/reels_bg/` or cached procedural Lounge Chill WAV in `/tmp/aiseki_reels`."""
    rt = normalize_reel_type(reel_type)
    try:
        if os.path.isdir(REELS_BG_DIR):
            for cand in (f"{rt}.mp3", f"{rt}.wav", f"{rt}.m4a", "lounge_bgm.mp3", "lounge_bgm.wav", "lounge_bgm.m4a"):
                cpath = os.path.join(REELS_BG_DIR, cand)
                if os.path.isfile(cpath) and os.path.getsize(cpath) > 1024:
                    return cpath
    except Exception:
        pass
    try:
        os.makedirs(REEL_TMP_CACHE_DIR, exist_ok=True)
        dur_tag = int(round(float(REEL_DURATION_SEC) * 10))
        wav_path = os.path.join(REEL_TMP_CACHE_DIR, f"bgm_v3_{rt}_{dur_tag}.wav")
        if os.path.isfile(wav_path) and os.path.getsize(wav_path) > 10000:
            return wav_path
        wav_bytes = synthesize_lounge_bgm_wav_bytes(rt)
        tmp_path = f"{wav_path}.{os.getpid()}.{threading.get_ident()}.tmp"
        with open(tmp_path, "wb") as f_out:
            f_out.write(wav_bytes)
        os.replace(tmp_path, wav_path)
        return wav_path
    except Exception as e:
        logger.debug(f"_ensure_reel_bgm_wav_path fallback: {e}")
        return ""


def _prune_tmp_reel_dir(now_ts: float):
    try:
        if not os.path.isdir(REEL_TMP_CACHE_DIR):
            return
        max_age = max(900.0, float(REEL_SHARED_CACHE_TTL_SEC))
        for fname in os.listdir(REEL_TMP_CACHE_DIR):
            if not fname.endswith(".mp4"):
                continue
            fpath = os.path.join(REEL_TMP_CACHE_DIR, fname)
            try:
                if now_ts - os.path.getmtime(fpath) > max_age:
                    os.remove(fpath)
            except Exception:
                pass
    except Exception:
        pass


_PINNED_SLOT_LOCK = threading.Lock()
_PINNED_SLOT_CACHE = collections.OrderedDict()
_PINNED_SLOT_MAX = 3  # RAM pin copies only; Redis/turbo_store pin is the source of truth


def pin_shared_reel_mp4_slot(reel_type: str, slot_token: str, mp4_bytes: bytes, ttl_sec: int = None) -> bool:
    """Pin exact MP4 bytes under `?s=<slot_token>` in `turbo_store` + `/tmp/aiseki_reels` + bounded RAM so async Meta/TikTok Range fetches never drift across Gunicorn workers."""
    rt = normalize_reel_type(reel_type)
    clean_tok = re.sub(r"[^A-Za-z0-9_.-]", "", str(slot_token or ""))[:40]
    if not clean_tok or not isinstance(mp4_bytes, (bytes, bytearray)) or not mp4_bytes:
        return False
    eff_ttl = max(300, int(ttl_sec if ttl_sec is not None else REEL_SHARED_CACHE_TTL_SEC))
    b_payload = bytes(mp4_bytes)
    slot_key = f"reel_mp4_slot:{rt}:{clean_tok}"
    now_t = time.time()
    exp_t = now_t + eff_ttl
    with _PINNED_SLOT_LOCK:
        _PINNED_SLOT_CACHE.pop(slot_key, None)
        _PINNED_SLOT_CACHE[slot_key] = (exp_t, b_payload)
        while len(_PINNED_SLOT_CACHE) > _PINNED_SLOT_MAX:
            _PINNED_SLOT_CACHE.popitem(last=False)
    try:
        os.makedirs(REEL_TMP_CACHE_DIR, exist_ok=True)
        _prune_tmp_reel_dir(now_t)
        slot_path = os.path.join(REEL_TMP_CACHE_DIR, f"slot_{rt}_{clean_tok}.mp4")
        tmp_path = f"{slot_path}.{os.getpid()}.{ threading.get_ident() }.tmp"
        with open(tmp_path, "wb") as f_out:
            f_out.write(b_payload)
        adj_mtime = exp_t - float(REEL_SHARED_CACHE_TTL_SEC)
        try:
            os.utime(tmp_path, (adj_mtime, adj_mtime))
        except Exception:
            pass
        os.replace(tmp_path, slot_path)
    except Exception:
        pass
    try:
        turbo_store.set_media_blob(
            slot_key,
            b_payload,
            mime_type="video/mp4",
            ttl_sec=eff_ttl,
        )
    except Exception:
        pass
    return True


def get_pinned_reel_mp4_slot(reel_type: str, slot_token: str) -> bytes:
    """Return byte-identical MP4 pinned for `?s=<slot_token>` from `turbo_store`, RAM slot cache, or cross-worker `/tmp/aiseki_reels` disk cache."""
    rt = normalize_reel_type(reel_type)
    clean_tok = re.sub(r"[^A-Za-z0-9_.-]", "", str(slot_token or ""))[:40]
    if not clean_tok:
        return None
    slot_key = f"reel_mp4_slot:{rt}:{clean_tok}"
    try:
        hit = turbo_store.get_media_blob(slot_key)
        if hit and hit[0] and len(hit[0]) > 1024:
            return hit[0]
    except Exception:
        pass
    now_t = time.time()
    with _PINNED_SLOT_LOCK:
        loc = _PINNED_SLOT_CACHE.get(slot_key)
        if loc:
            exp_t, b_payload = loc
            if now_t < exp_t and len(b_payload) > 1024:
                return b_payload
            _PINNED_SLOT_CACHE.pop(slot_key, None)
    try:
        slot_path = os.path.join(REEL_TMP_CACHE_DIR, f"slot_{rt}_{clean_tok}.mp4")
        if os.path.isfile(slot_path):
            st = os.stat(slot_path)
            rem_sec = float(REEL_SHARED_CACHE_TTL_SEC) - (now_t - st.st_mtime)
            if rem_sec > 0 and st.st_size > 1024:
                with open(slot_path, "rb") as f_in:
                    disk_bytes = f_in.read()
                if len(disk_bytes) > 1024:
                    with _PINNED_SLOT_LOCK:
                        _PINNED_SLOT_CACHE[slot_key] = (now_t + rem_sec, disk_bytes)
                        while len(_PINNED_SLOT_CACHE) > _PINNED_SLOT_MAX:
                            _PINNED_SLOT_CACHE.popitem(last=False)
                    return disk_bytes
    except Exception:
        pass
    return None


def _build_ffmpeg_narration_audio_filter(
    bgm_input_idx: int,
    voice_input_idx: int,
    duration_sec: float,
    voice_dur_sec: float = 0.0,
) -> str:
    """
    Build FFmpeg audio filter graph mixing foreground custom voice narration (`adelay=120|120`)
    with sidechain-ducked Lounge Chill BGM, plus auto `atempo` fit so speech never clips at `duration_sec`.
    """
    max_voice_sec = max(2.0, float(duration_sec) - 0.38)
    tempo_chain = ""
    if voice_dur_sec and voice_dur_sec > max_voice_sec:
        tempo_val = min(1.38, max(1.02, float(voice_dur_sec) / (max_voice_sec - 0.08)))
        tempo_chain = f"atempo={tempo_val:.3f},"

    return (
        f"[{voice_input_idx}:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,"
        f"{tempo_chain}highpass=f=85,volume=1.28,adelay=120|120,"
        f"apad=whole_dur={duration_sec:.2f},atrim=duration={duration_sec:.2f},asetpts=PTS-STARTPTS,"
        f"asplit=2[v_fg][v_sc];"
        f"[{bgm_input_idx}:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,"
        f"atrim=duration={duration_sec:.2f},asetpts=PTS-STARTPTS,volume=0.52[bgm_pre];"
        f"[bgm_pre][v_sc]sidechaincompress=threshold=0.022:ratio=6:attack=25:release=280:makeup=1.0[bgm_duck];"
        f"[bgm_duck][v_fg]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
        f"alimiter=limit=0.95[aout]"
    )


def _encode_with_ffmpeg(
    ffmpeg_bin: str,
    renderer: _ReelSceneRenderer,
    bg_info: dict,
    out_mp4_path: str,
    use_video_bg: bool,
    narration_audio_path: str = None,
    narration_duration_sec: float = 0.0,
) -> None:
    """Stream raw frames one-by-one into FFmpeg stdin (<4MB peak RAM) and mux Lounge Chill BGM (+ optional ElevenLabs voice narration with auto-ducking) + faststart."""
    W, H = REEL_WIDTH, REEL_HEIGHT
    bg_video_path, _, bg_image_path, bg_image_mtime = _resolve_bg_paths(bg_info)
    kb_mode = bg_info.get("ken_burns_mode", "zoom_in_up")
    bg_variant = bg_info.get("bg_variant", 0)
    bgm_wav_path = _ensure_reel_bgm_wav_path(renderer.rt)
    audio_input_args = (
        ["-stream_loop", "-1", "-i", bgm_wav_path]
        if (bgm_wav_path and os.path.isfile(bgm_wav_path))
        else ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
    )
    has_voice = bool(
        narration_audio_path
        and os.path.isfile(narration_audio_path)
        and os.path.getsize(narration_audio_path) > 256
    )
    eff_voice_dur = float(narration_duration_sec or 0.0)
    if has_voice and eff_voice_dur <= 0.0:
        eff_voice_dur = voice_narration.probe_audio_duration_sec(narration_audio_path, ffmpeg_bin=ffmpeg_bin)
    voice_input_args = ["-i", narration_audio_path] if has_voice else []

    if use_video_bg and bg_video_path and os.path.isfile(bg_video_path):
        v_filter = (
            f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,"
            f"crop={W}:{H},fps={REEL_FPS},trim=duration={REEL_DURATION_SEC:.2f},setpts=PTS-STARTPTS[bg];"
            f"[bg][1:v]overlay=0:0:format=auto:shortest=1[vout]"
        )
        if has_voice:
            a_filter = _build_ffmpeg_narration_audio_filter(2, 3, REEL_DURATION_SEC, eff_voice_dur)
            filter_complex = f"{v_filter};{a_filter}"
            audio_map_arg = "[aout]"
        else:
            filter_complex = v_filter
            audio_map_arg = "2:a"
        cmd = [
            ffmpeg_bin,
            "-y",
            "-loglevel", "error",
            "-stream_loop", "-1",
            "-i", bg_video_path,
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-pix_fmt", "rgba",
            "-s", f"{W}x{H}",
            "-r", str(REEL_FPS),
            "-i", "pipe:0",
            *audio_input_args,
            *voice_input_args,
            "-filter_complex", filter_complex,
            "-map", "[vout]",
            "-map", audio_map_arg,
            "-c:v", "libx264",
            "-preset", "ultrafast",
            "-crf", "25",
            "-profile:v", "high",
            "-level", "4.0",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "128k",
            "-ac", "2",
            "-ar", "44100",
            "-t", f"{REEL_DURATION_SEC:.2f}",
            "-shortest",
            "-movflags", "+faststart",
            out_mp4_path,
        ]
    else:
        bg_oversized = _get_oversized_bg_canvas(
            renderer.rt,
            image_path=bg_image_path,
            image_mtime=bg_image_mtime,
            bg_variant=bg_variant,
        )
        if has_voice:
            a_filter = _build_ffmpeg_narration_audio_filter(1, 2, REEL_DURATION_SEC, eff_voice_dur)
            filter_and_maps = [
                "-filter_complex", a_filter,
                "-map", "0:v:0",
                "-map", "[aout]",
            ]
        else:
            filter_and_maps = [
                "-map", "0:v:0",
                "-map", "1:a:0",
            ]
        cmd = [
            ffmpeg_bin,
            "-y",
            "-loglevel", "error",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24",
            "-s", f"{W}x{H}",
            "-r", str(REEL_FPS),
            "-i", "pipe:0",
            *audio_input_args,
            *voice_input_args,
            *filter_and_maps,
            "-c:v", "libx264",
            "-preset", "ultrafast",
            "-crf", "25",
            "-profile:v", "high",
            "-level", "4.0",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "128k",
            "-ac", "2",
            "-ar", "44100",
            "-t", f"{REEL_DURATION_SEC:.2f}",
            "-shortest",
            "-movflags", "+faststart",
            out_mp4_path,
        ]

    use_fg_only = bool(use_video_bg and bg_video_path and os.path.isfile(bg_video_path))
    with tempfile.TemporaryFile() as stderr_f:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=stderr_f,
        )
        finished_ok = False
        try:
            try:
                for f_idx in range(REEL_TOTAL_FRAMES):
                    t_sec = f_idx / float(REEL_FPS)
                    if use_fg_only:
                        fg = renderer.render_foreground_rgba(t_sec, include_video_vignette=True)
                        raw_bytes = fg.tobytes()
                        fg.close()
                    else:
                        rgb = renderer.render_full_rgb_frame(t_sec, bg_oversized, ken_burns_mode=kb_mode)
                        raw_bytes = rgb.tobytes()
                        rgb.close()
                    proc.stdin.write(raw_bytes)
            except BrokenPipeError:
                pass
            finally:
                try:
                    if proc.stdin:
                        proc.stdin.close()
                except Exception:
                    pass

            ret = proc.wait(timeout=45)
            finished_ok = True
        finally:
            # Any exception (render crash, TimeoutExpired, KeyboardInterrupt) -> never leave a zombie ffmpeg
            if not finished_ok and proc.poll() is None:
                try:
                    proc.kill()
                except Exception:
                    pass
                try:
                    proc.wait(timeout=5)
                except Exception:
                    pass

        if ret != 0 or not os.path.isfile(out_mp4_path) or os.path.getsize(out_mp4_path) < 1024:
            stderr_f.seek(0)
            err_msg = stderr_f.read().decode("utf-8", errors="replace")[:400]
            raise RuntimeError(f"ffmpeg reel encode failed (exit={ret}): {err_msg}")


def render_reel_mp4_bytes(
    stores: list,
    reel_type: str = "live_top5",
    now_jst: datetime.datetime = None,
    force_refresh: bool = False,
    narration_override: bool = None,
    custom_narration_text: str = None,
    narration_audio_path_override: str = None,
) -> bytes:
    """
    Render a 720x1280 24fps H.264 + AAC MP4 (~10.0s) with Lounge Chill BGM and optional ElevenLabs
    cloned-voice narration + auto-ducking, backed by 120s in-memory + `/tmp/aiseki_reels/`
    + 900s shared `turbo_store` cache for cross-process Meta / TikTok async crawlers.
    Raises `RuntimeError("ffmpeg binary not available")` if FFmpeg cannot be resolved.
    """
    ffmpeg_bin = resolve_ffmpeg_bin()
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg binary not available")

    rt = normalize_reel_type(reel_type)
    bg_info = list_available_backgrounds(reel_type=rt, now_jst=now_jst)
    cleaned_custom_narration = voice_narration.normalize_narration_script_input(custom_narration_text or "")
    if narration_audio_path_override:
        ov_hash = hashlib.sha256(str(narration_audio_path_override).encode("utf-8")).hexdigest()[:12]
        voice_sig = f"ov_audio:{ov_hash}"
    else:
        voice_sig = voice_narration.get_reel_cache_voice_signature(
            narration_override=narration_override,
            custom_narration_text=cleaned_custom_narration,
            allow_blocking=False,
        )
    cache_key = _compute_reel_cache_key(stores, rt, bg_info, now_jst=now_jst, voice_sig=voice_sig)
    now_ts = time.time()

    os.makedirs(REEL_TMP_CACHE_DIR, exist_ok=True)
    disk_exact_path = os.path.join(REEL_TMP_CACHE_DIR, f"reel_{cache_key}.mp4")

    if not force_refresh:
        with _MEM_CACHE_LOCK:
            mem_entry = _MEM_MP4_CACHE.get(cache_key)
            if mem_entry and (now_ts - mem_entry["ts"]) < REEL_CACHE_TTL_SEC:
                _MEM_MP4_CACHE.move_to_end(cache_key)
                return mem_entry["bytes"]

        if os.path.isfile(disk_exact_path):
            try:
                if (now_ts - os.path.getmtime(disk_exact_path)) < REEL_CACHE_TTL_SEC and os.path.getsize(disk_exact_path) > 1024:
                    with open(disk_exact_path, "rb") as f:
                        mp4_data = f.read()
                    with _MEM_CACHE_LOCK:
                        _MEM_MP4_CACHE[cache_key] = {"ts": now_ts, "bytes": mp4_data, "reel_type": rt}
                        while len(_MEM_MP4_CACHE) > _MEM_MP4_MAX:
                            _MEM_MP4_CACHE.popitem(last=False)
                    return mp4_data
            except Exception:
                pass

        try:
            shared_exact = turbo_store.get_media_blob(f"reel_mp4:{rt}:{cache_key}")
            if shared_exact and shared_exact[0] and len(shared_exact[0]) > 1024:
                mp4_data = shared_exact[0]
                with _MEM_CACHE_LOCK:
                    _MEM_MP4_CACHE[cache_key] = {"ts": now_ts, "bytes": mp4_data, "reel_type": rt}
                    while len(_MEM_MP4_CACHE) > _MEM_MP4_MAX:
                        _MEM_MP4_CACHE.popitem(last=False)
                return mp4_data
        except Exception:
            pass

    with _RENDER_SINGLEFLIGHT_LOCK:
        now_ts = time.time()
        if not force_refresh:
            with _MEM_CACHE_LOCK:
                mem_entry = _MEM_MP4_CACHE.get(cache_key)
                if mem_entry and (now_ts - mem_entry["ts"]) < REEL_CACHE_TTL_SEC:
                    _MEM_MP4_CACHE.move_to_end(cache_key)
                    return mem_entry["bytes"]

        ctx = build_reel_context(stores, reel_type=rt, now_jst=now_jst)
        nar_audio_path = None
        nar_dur_sec = 0.0
        if narration_audio_path_override and os.path.isfile(narration_audio_path_override):
            nar_audio_path = narration_audio_path_override
            nar_dur_sec = voice_narration.probe_audio_duration_sec(nar_audio_path, ffmpeg_bin=ffmpeg_bin)
        elif voice_sig != "bgm_only":
            script_for_tts = cleaned_custom_narration or ctx.get("narration_script") or voice_narration.build_reel_narration_script(ctx)
            tts_res = voice_narration.synthesize_narration_audio(script_for_tts)
            if tts_res.get("ok") and tts_res.get("audio_path") and os.path.isfile(tts_res["audio_path"]):
                nar_audio_path = tts_res["audio_path"]
                nar_dur_sec = float(tts_res.get("duration_sec") or 0.0)
            else:
                logger.info(
                    f"[reel_generator] Voice narration skipped/fail-open for {rt}: {tts_res.get('error') or 'unavailable'}"
                )

        renderer = _ReelSceneRenderer(ctx)
        tmp_fd, tmp_mp4_path = tempfile.mkstemp(prefix=f"tmp_{rt}_", suffix=".mp4", dir=REEL_TMP_CACHE_DIR)
        os.close(tmp_fd)

        def _run_encode(with_video_bg: bool):
            if nar_audio_path:
                try:
                    _encode_with_ffmpeg(
                        ffmpeg_bin,
                        renderer,
                        bg_info,
                        tmp_mp4_path,
                        use_video_bg=with_video_bg,
                        narration_audio_path=nar_audio_path,
                        narration_duration_sec=nar_dur_sec,
                    )
                    return
                except Exception as nar_err:
                    logger.warning(f"Voice narration FFmpeg mix failed; falling back to Lounge BGM only: {nar_err}")
            _encode_with_ffmpeg(ffmpeg_bin, renderer, bg_info, tmp_mp4_path, use_video_bg=with_video_bg)

        try:
            v_path, _, _, _ = _resolve_bg_paths(bg_info)
            wants_video_bg = bg_info.get("active_mode") == "veo3_video" and bool(v_path)
            if wants_video_bg:
                try:
                    _run_encode(True)
                except Exception as veo_err:
                    logger.warning(f"Veo 3 video background composite failed; falling back to Ken Burns bg: {veo_err}")
                    _run_encode(False)
            else:
                _run_encode(False)

            with open(tmp_mp4_path, "rb") as f:
                mp4_bytes = f.read()

            try:
                os.replace(tmp_mp4_path, disk_exact_path)
            except Exception:
                pass
        finally:
            renderer.close()
            if os.path.exists(tmp_mp4_path):
                try:
                    os.remove(tmp_mp4_path)
                except Exception:
                    pass

        finished_ts = time.time()
        with _MEM_CACHE_LOCK:
            _MEM_MP4_CACHE[cache_key] = {"ts": finished_ts, "bytes": mp4_bytes, "reel_type": rt}
            while len(_MEM_MP4_CACHE) > _MEM_MP4_MAX:
                _MEM_MP4_CACHE.popitem(last=False)

        try:
            turbo_store.set_media_blob(
                f"reel_mp4:{rt}:{cache_key}",
                mp4_bytes,
                mime_type="video/mp4",
                ttl_sec=REEL_SHARED_CACHE_TTL_SEC,
            )
        except Exception:
            pass

        _prune_tmp_reel_dir(finished_ts)
        return mp4_bytes


def get_cached_reel_mp4_bytes(reel_type: str = "live_top5", stores: list = None):
    """FFmpeg を起動せず、メモリ・ディスク・共有blob上の既存 Reel MP4 バイト列のみ返す（読み取り専用）。"""
    rt = normalize_reel_type(reel_type)
    now_ts = time.time()
    if stores is not None:
        try:
            bg_info = list_available_backgrounds(reel_type=rt)
            voice_sig = voice_narration.get_reel_cache_voice_signature(allow_blocking=False)
            cache_key = _compute_reel_cache_key(stores, rt, bg_info, voice_sig=voice_sig)
        except Exception:
            cache_key = None
        if cache_key:
            with _MEM_CACHE_LOCK:
                mem_entry = _MEM_MP4_CACHE.get(cache_key)
                if mem_entry and (now_ts - mem_entry.get("ts", 0)) < REEL_CACHE_TTL_SEC:
                    b = mem_entry.get("bytes")
                    if b and len(b) > 1024:
                        _MEM_MP4_CACHE.move_to_end(cache_key)
                        return b
            disk_exact_path = os.path.join(REEL_TMP_CACHE_DIR, f"reel_{cache_key}.mp4")
            if os.path.isfile(disk_exact_path):
                try:
                    if (now_ts - os.path.getmtime(disk_exact_path)) < REEL_CACHE_TTL_SEC and os.path.getsize(disk_exact_path) > 1024:
                        with open(disk_exact_path, "rb") as f:
                            mp4_data = f.read()
                        if len(mp4_data) > 1024:
                            with _MEM_CACHE_LOCK:
                                _MEM_MP4_CACHE[cache_key] = {"ts": now_ts, "bytes": mp4_data, "reel_type": rt}
                                while len(_MEM_MP4_CACHE) > _MEM_MP4_MAX:
                                    _MEM_MP4_CACHE.popitem(last=False)
                            return mp4_data
                except Exception:
                    pass
            try:
                shared_exact = turbo_store.get_media_blob(f"reel_mp4:{rt}:{cache_key}")
                if shared_exact and shared_exact[0] and len(shared_exact[0]) > 1024:
                    mp4_data = shared_exact[0]
                    with _MEM_CACHE_LOCK:
                        _MEM_MP4_CACHE[cache_key] = {"ts": now_ts, "bytes": mp4_data, "reel_type": rt}
                        while len(_MEM_MP4_CACHE) > _MEM_MP4_MAX:
                            _MEM_MP4_CACHE.popitem(last=False)
                    return mp4_data
            except Exception:
                pass
        return None
    with _MEM_CACHE_LOCK:
        for _k, entry in reversed(list(_MEM_MP4_CACHE.items())):
            if entry.get("reel_type") == rt and (now_ts - entry.get("ts", 0)) < REEL_CACHE_TTL_SEC:
                b = entry.get("bytes")
                if b and len(b) > 1024:
                    return b
    return None


def get_reel_studio_info(
    stores: list,
    reel_type: str = "live_top5",
    now_jst: datetime.datetime = None,
    auto_schedule_enabled: bool = False,
    tiktok_auto_schedule_enabled: bool = False,
) -> dict:
    """Assemble clean JSON metadata payload for `/api/staff/sns-reel/info`."""
    rt = normalize_reel_type(reel_type)
    ctx = build_reel_context(stores, reel_type=rt, now_jst=now_jst)
    bg_raw = list_available_backgrounds(reel_type=rt, now_jst=now_jst)
    bg_public = {
        "bg_dir": bg_raw["bg_dir"],
        "dir_exists": bg_raw["dir_exists"],
        "videos": bg_raw["videos"],
        "images": bg_raw["images"],
        "active_mode": bg_raw["active_mode"],
        "active_file": bg_raw["active_file"],
        "ken_burns_mode": bg_raw["ken_burns_mode"],
    }
    return {
        "ok": True,
        "reel_type": rt,
        "caption": build_reel_caption(stores, reel_type=rt, now_jst=now_jst),
        "narration_script": ctx.get("narration_script") or "",
        "narration_phonetic": ctx.get("narration_phonetic") or "",
        "voice_narration": voice_narration.get_voice_narration_status(allow_blocking=False),
        "templates": REEL_TEMPLATES,
        "veo3_prompts": VEO3_PROMPT_PRESETS,
        "backgrounds": bg_public,
        "auto_schedule_enabled": bool(auto_schedule_enabled),
        "tiktok_auto_schedule_enabled": bool(tiktok_auto_schedule_enabled),
        "ffmpeg_available": bool(resolve_ffmpeg_bin()),
    }
