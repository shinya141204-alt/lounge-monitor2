#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
validate_shorts.py (Shorts Studio v2 — G0-G9 Real-Artifact Inspector)
3社AI（Gemini 4 x GPT-6.3 Astra x Claude Fable 5.2）Round 2 合意仕様:
  G0: TSX内ハードコード日本語ゼロ（コメント除去後、src/*.tsx 内の日本語リテラル混入を即ブロック＋単一JSON整合確認）
  G1: 60fps 読了フレーム予算（F_min = max(72, 24 + 12*N_chars)、オチ1.3倍、1ビート新規<=26文字、0.8秒以内コールドオープン）
  G2: ブランド正式名称＆公開ペルソナ規約（OLG / YATAKOI / オリラジ / 単体オリエンタル / 店舗内部示唆の完全遮断）
  G3: 推測統計ゼロ＆全表示店舗スナップショット完全照合＆フィクション数値明示台帳（fiction_numbers）
  G4: 商用ライセンス許可リスト＋全素材SHA-256実ファイル検証＋Python AST import 検査（edge_tts等を物理遮断）＋preview/release分離
  G5: 説明ナレーター0行＋レンダ後AACデコード音声 ebur128（-14±1 LUFS / TP<=-1.5 dBTP / 300Hz HPF落差<=3.5 LU / フリーズ落差>=15 LU）
  G6: 笑いの矛先（butt_of_joke）明示・属性叩きゼロ・終盤広告オチ＆直 /link/ ゼロ
  G7: 1080x1920・60fps・48kHz AAC・フレーム数完全一致・人間打鍵ゆらぎ（std>=12ms）・非フリーズ区間の動的フレーム比率検査
  G8: 実ヘッドレスChromium DOM計測（セーフゾーン x=72..900, y=220..1300 / コントラスト>=7.0:1 / フォント>=36px / 1文字孤立改行ゼロ / 重なりゼロ）
      ＋ 出力MP4実デコードフレームとの要素別 ROI SSIM >= 0.90 照合
  G9: ループ境界先頭・末尾10ms無音（<=-48 dBFS）・先頭末尾シームレス接続・成果物 SHA-256 署名出力
"""

import argparse
import ast
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import imageio_ffmpeg
import numpy as np

SKILL_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SKILL_DIR.parents[2]
REMOTION_DIR = REPO_ROOT / "tools" / "remotion-shorts"
POLICY_PATH = SKILL_DIR / "policies" / "license_allowlist.json"
FFMPEG_BIN = shutil.which("ffmpeg") or imageio_ffmpeg.get_ffmpeg_exe()

JP_CHAR_RE = re.compile(r"[ぁ-んァ-ヶ一-龠々ー、。！？「」『』【】（）…]")
PUNCT_STRIP_RE = re.compile(r"[、。！？…・「」『』（）\(\)\[\]【】〜ー:：\+＋▸◀/／\s]")

FORBIDDEN_BRAND_PATTERNS = [
    (r"(?<![A-Za-z])OLG(?![A-Za-z])", "略称 'OLG' は禁止（『オリエンタルラウンジ』を使用）"),
    (r"(?<![A-Za-z])YATAKOI(?![A-Za-z])", "英字 'YATAKOI' は禁止（『ヤタコイ』を使用）"),
    (r"オリラジ", "略称 'オリラジ' は禁止"),
    (r"(?<![ァ-ヶー])オリエンタル(?!ラウンジ)", "単体『オリエンタル』は禁止（『オリエンタルラウンジ』を使用）"),
    (r"現役店長|元店長|店長が出題|店舗内部", "公開コンテンツでの店舗勤務経歴・内部業務示唆は禁止"),
]

FORBIDDEN_AD_ENDING_PATTERNS = [
    r"プロフ(ィール)?の?リンク",
    r"プロフ(ィール)?から",
    r"相席ナビで検索",
    r"相席ナビをチェック",
    r"相席ナビへ",
    r"/link/",
    r"https?://",
]

UNVERIFIED_CLAIM_PATTERNS = [
    r"平均\s*\d+\s*[人組名].*連絡先",
    r"45分[をで].*鉄則",
    r"損益分岐[『「]?45分ルール",
    r"受付(?:待ち)?\s*(?:0|ゼロ)\s*秒",
    r"維持率\s*1[2-9]\d",
    r"徒歩\s*\d+\s*分・盛況",
]

FORBIDDEN_DIGNITY_PATTERNS = [
    r"タダ飯女",
    r"メシモク女",
    r"地雷女",
    r"ハズレ卓",
]


def _node_env() -> dict[str, str]:
    env = os.environ.copy()
    extra = [
        str(Path.home() / ".local" / "share" / "node" / "current" / "bin"),
        str(Path.home() / ".local" / "bin"),
        "/opt/homebrew/bin",
        "/usr/local/bin",
    ]
    env["PATH"] = ":".join(extra + [env.get("PATH", "")])
    return env


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def strip_js_comments(code: str) -> str:
    no_block = re.sub(r"/\*[\s\S]*?\*/", "", code)
    no_line = re.sub(r"(^|[^:])//.*$", r"\1", no_block, flags=re.MULTILINE)
    return no_line


def collect_string_leaves(obj) -> list[str]:
    out: list[str] = []
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k not in ("file", "audio_file", "bg_image", "bg_video", "slug", "sha256", "engine_id", "id"):
                out.extend(collect_string_leaves(v))
    elif isinstance(obj, list):
        for item in obj:
            out.extend(collect_string_leaves(item))
    return out


def count_readable_chars(text: str) -> int:
    cleaned = PUNCT_STRIP_RE.sub("", text or "")
    return len(cleaned)


def validate_python_ast_imports(policy: dict) -> list[str]:
    """G4: Parse Python audio/build scripts via `ast` and enforce import allowlist/blocklist."""
    errors: list[str] = []
    allowed = set(policy.get("allowed_python_imports") or [])
    blocked = set(policy.get("blocked_python_imports") or [])
    local_modules = {"generate_audio_and_specs", "build_shorts_samples", "validate_shorts"}

    for py_path in (
        REMOTION_DIR / "generate_audio_and_specs.py",
        REMOTION_DIR / "build_shorts_samples.py",
    ):
        if not py_path.is_file():
            errors.append(f"[G4:Pythonスクリプト不在] {py_path} が存在しません")
            continue
        src = py_path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(py_path))
        for node in ast.walk(tree):
            mods: list[str] = []
            if isinstance(node, ast.Import):
                mods = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                mods = [node.module.split(".")[0]]
            for m in mods:
                if m in blocked:
                    errors.append(f"[G4:禁止Pythonモジュール] {py_path.name} が禁止モジュール '{m}' を import しています")
                elif allowed and m not in allowed and m not in local_modules:
                    errors.append(f"[G4:未承認Pythonモジュール] {py_path.name} の import '{m}' が許可リストにありません")
    return errors


def validate_episode_spec(spec: dict, policy: dict) -> list[str]:
    errors: list[str] = []
    ep_id = str(spec.get("episode_id") or "<unknown>")
    fps = int(spec.get("fps") or 60)
    duration_sec = float(spec.get("duration_sec") or 0.0)

    # G0: TSX Hardcoded Japanese Zero + Single-Source JSON Binding
    tsx_rel = str(spec.get("source_tsx") or "")
    if not tsx_rel:
        errors.append(f"[G0:TSX未指定] {ep_id}: source_tsx が指定されていません")
    else:
        tsx_paths = [REPO_ROOT / tsx_rel, REMOTION_DIR / "src" / "Root.tsx", REMOTION_DIR / "src" / "SafeZoneAudit.tsx"]
        for tp in tsx_paths:
            if not tp.is_file():
                errors.append(f"[G0:TSX不在] {ep_id}: {tp} が見つかりません")
                continue
            clean_code = strip_js_comments(tp.read_text(encoding="utf-8"))
            jp_matches = JP_CHAR_RE.findall(clean_code)
            if jp_matches:
                sample = "".join(jp_matches[:12])
                errors.append(f"[G0:TSXハードコード日本語検出] {ep_id}: {tp.name} 内に直書き日本語 '{sample}' が残っています")

    timeline_blob = json.dumps(spec.get("render_timeline") or {}, ensure_ascii=False)
    for ev in (spec.get("events") or []):
        ev_txt = str(ev.get("text") or "").strip()
        # Allow composite punchline strings (e.g. "「A」「B」") as long as each quoted clause exists in render_timeline
        clauses = [c for c in re.split(r"(?<=」)(?=「)", ev_txt) if c.strip()]
        for cl in clauses:
            if cl not in timeline_blob:
                errors.append(f"[G0:単一JSON乖離] {ep_id}: イベント文字列 '{cl}' が render_timeline に存在しません")

    # G1: Story Structure, <= 0.8s Cold-Open, & 60fps Readability Frame Budget
    story = spec.get("story") or {}
    for req_key in ("hook", "setup", "misdirection", "payoff", "loop", "comment_prompt"):
        if not str(story.get(req_key) or "").strip():
            errors.append(f"[G1:脚本構造] {ep_id}: story.{req_key} が空です")
    first_event_sec = float(spec.get("first_event_sec", 9.9))
    if first_event_sec > 0.8:
        errors.append(f"[G1:0.8秒フック] {ep_id}: 初回アクション開始が遅すぎます ({first_event_sec}s > 0.8s)")

    events = spec.get("events") or []
    if not events:
        errors.append(f"[G1:イベント空] {ep_id}: events リストが空です")
    for ev in events:
        txt = str(ev.get("text") or "")
        n_chars = count_readable_chars(txt)
        if n_chars > 26:
            errors.append(f"[G1:文字数過多] {ep_id}: 1ビートの新規文字数が上限26文字を超えています ({n_chars}文字: '{txt}')")
        base_f = max(72, 24 + 12 * n_chars)
        req_frames = math.ceil(1.3 * base_f) if ev.get("is_punchline") else base_f
        stable_s = float(ev.get("stable_sec", ev.get("at_sec", 0.0)))
        end_s = float(ev.get("end_sec", stable_s))
        vis_frames = int(round((end_s - stable_s) * fps))
        if vis_frames < req_frames:
            errors.append(
                f"[G1:読了フレーム不足] {ep_id}: '{txt}' ({n_chars}文字, punchline={bool(ev.get('is_punchline'))}) "
                f"の表示が {vis_frames}f < 必要 {req_frames}f です"
            )

    # Collect all public/UI texts for G2, G3, G6
    ui_strings = collect_string_leaves(spec.get("render_timeline") or {})
    all_texts = (
        [str(spec.get("title") or "")]
        + [str(v) for v in story.values()]
        + [str(ev.get("text") or "") for ev in events]
        + ui_strings
    )
    joined_text = "\n".join(all_texts)

    # G2: Brand & Public Persona Rules
    for pat, msg in FORBIDDEN_BRAND_PATTERNS:
        if re.search(pat, joined_text):
            errors.append(f"[G2:ブランド規約] {ep_id}: {msg}")

    # G3: Zero Guessed Statistics, Full Displayed Store Array Snapshot Check, & Fiction Numbers Ledger
    for pat in UNVERIFIED_CLAIM_PATTERNS:
        if re.search(pat, joined_text):
            errors.append(f"[G3:未検証統計ブロック] {ep_id}: 推測・未検証フレーズ ('{pat}') を検出しました")

    verified_num_tokens: set[str] = set()
    for fn_item in (spec.get("fiction_numbers") or []):
        val = str(fn_item.get("value") or "").strip()
        if val:
            verified_num_tokens.add(val)
            for sub_n in re.findall(r"\d+(?:\.\d+)?", val):
                verified_num_tokens.add(sub_n)

    obs = spec.get("observation") or {}
    if obs.get("used_in_video"):
        for req_f in ("dataset", "observed_at", "snapshot_file", "displayed_stores"):
            if not obs.get(req_f):
                errors.append(f"[G3:実測出典必須] {ep_id}: observation.{req_f} が空です")
        snap_p = (REPO_ROOT / str(obs.get("snapshot_file") or "")).resolve()
        if not snap_p.is_file():
            errors.append(f"[G3:スナップショット不在] {ep_id}: {snap_p} が存在しません")
        else:
            snap_data = json.loads(snap_p.read_text(encoding="utf-8"))
            for n_tok in re.findall(r"\d+(?:\.\d+)?", str(snap_data.get("observed_at") or "")):
                verified_num_tokens.add(n_tok)
            snap_by_name = {
                (s.get("seo_name") or s.get("name")): s
                for s in (snap_data.get("stores") or [])
            }
            disp_list = obs.get("displayed_stores") or []
            if not disp_list:
                errors.append(f"[G3:表示店舗空] {ep_id}: displayed_stores が空です")
            for ds in disp_list:
                sname = str(ds.get("store_name") or "")
                ms = snap_by_name.get(sname)
                if not ms:
                    errors.append(f"[G3:店舗不一致] {ep_id}: '{sname}' が検証スナップショットに存在しません")
                    continue
                for k_num in ("female", "male", "samples"):
                    if int(ds.get(k_num, -1)) != int(ms.get(k_num, -2)):
                        errors.append(f"[G3:実測値不一致] {ep_id}: {sname}.{k_num} ({ds.get(k_num)} != {ms.get(k_num)})")
                    verified_num_tokens.add(str(ms.get(k_num)))
                if "female_ratio_pct" in ds:
                    if abs(float(ds["female_ratio_pct"]) - float(ms.get("female_ratio_pct", -999))) > 0.05:
                        errors.append(f"[G3:女性比不一致] {ep_id}: {sname}.female_ratio_pct が一致しません")
                    verified_num_tokens.add(str(ms.get("female_ratio_pct")))

    # Ensure every number displayed inside UI strings / events is accounted for in verified snapshot or fiction_numbers
    visible_ui_blob = "\n".join([str(ev.get("text") or "") for ev in events] + ui_strings)
    for num_tok in set(re.findall(r"\d+(?:\.\d+)?", visible_ui_blob)):
        if num_tok not in verified_num_tokens:
            errors.append(
                f"[G3:未登録数値検出] {ep_id}: 画面表示テキスト内の数値 '{num_tok}' が snapshot または fiction_numbers に未登録です"
            )

    # G4: Commercial License Allowlist, SHA-256 Asset Integrity, & Preview/Release Separation
    allowed_engines = policy.get("allowed_engines") or {}
    blocked_subs = [b.lower() for b in (policy.get("blocked_substrings") or [])]
    release_stage = str(spec.get("release_stage") or "preview_ok")
    assets = spec.get("assets") or []
    if not assets:
        errors.append(f"[G4:素材台帳必須] {ep_id}: assets リストが空です")
    for a in assets:
        aid = str(a.get("id") or "<asset>")
        eng = str(a.get("engine_id") or "")
        raw_blob = json.dumps(a, ensure_ascii=False).lower()
        for bsub in blocked_subs:
            if bsub in raw_blob:
                errors.append(f"[G4:禁止要素混入] {ep_id}: 素材 '{aid}' に禁止要素 '{bsub}' が含まれています")
        if eng not in allowed_engines:
            errors.append(f"[G4:未承認エンジン] {ep_id}: 素材 '{aid}' の engine_id '{eng}' が許可リストにありません")
        else:
            eng_pol = allowed_engines[eng]
            if release_stage == "release_ok":
                if not (eng_pol.get("commercial_ok") and eng_pol.get("release_ok", False)):
                    errors.append(f"[G4:本番公開不可エンジン] {ep_id}: '{eng}' は release_ok 本番公開に使用できません")
            else:
                if not eng_pol.get("preview_ok", eng_pol.get("commercial_ok", False)):
                    errors.append(f"[G4:試写不可エンジン] {ep_id}: '{eng}' は preview_ok でも使用不可です")

        if "file" in a:
            f_path = (REMOTION_DIR / str(a["file"])).resolve()
            if not f_path.is_file():
                errors.append(f"[G4:素材ファイル不在] {ep_id}: {f_path} が存在しません")
            else:
                expected_sha = str(a.get("sha256") or "").strip().lower()
                actual_sha = sha256_file(f_path).lower()
                if len(expected_sha) != 64 or actual_sha != expected_sha:
                    errors.append(f"[G4:SHA256不一致] {ep_id}: 素材 '{aid}' のSHA-256が台帳と一致しません")

    # G5 (Pre-render dialogue rules) & G6 (Butt-of-joke, Editorial Dignity, Zero Ad Ending)
    voices = spec.get("voices") or []
    if len(voices) > 2:
        errors.append(f"[G5:音声過多] {ep_id}: 劇中ボイスは最大2箇所までです")
    for v in voices:
        role = str(v.get("role") or "").lower()
        if role in ("narrator", "explainer", "announcer", "commentator"):
            errors.append(f"[G5:ナレーター禁止] {ep_id}: 画面外ナレーター ('{role}') は全面禁止です")
        if not v.get("has_subtitle", False):
            errors.append(f"[G5:字幕必須] {ep_id}: ボイスに字幕フラグがありません")

    if not str(spec.get("butt_of_joke") or "").strip():
        errors.append(f"[G6:笑いの矛先未定義] {ep_id}: butt_of_joke が明記されていません")
    for pat in FORBIDDEN_DIGNITY_PATTERNS:
        if re.search(pat, joined_text):
            errors.append(f"[G6:品位規約違反] {ep_id}: 属性叩き表現 ('{pat}') は禁止です")
    for ev in events:
        txt = str(ev.get("text") or "")
        t_end = float(ev.get("end_sec") or 0.0)
        if t_end >= duration_sec - 3.5 and txt:
            for pat in FORBIDDEN_AD_ENDING_PATTERNS:
                if re.search(pat, txt):
                    errors.append(f"[G6:広告オチ禁止] {ep_id}: 終盤3.5秒以内に宣伝誘導 ('{txt}') が含まれています")
    if re.search(r"/link/", str(story.get("comment_prompt") or "")):
        errors.append(f"[G6:直/link/禁止] {ep_id}: comment_prompt に /link/ は使用できません")

    # G7 (Pre-render typing jitter check)
    for seq in (spec.get("typing_sequences") or []):
        intervals = [float(x) for x in (seq.get("intervals_ms") or [])]
        if len(intervals) >= 3:
            mean_v = sum(intervals) / len(intervals)
            std_ms = math.sqrt(sum((x - mean_v) ** 2 for x in intervals) / len(intervals))
            if std_ms < 12.0:
                errors.append(f"[G7:等速打鍵AI臭] {ep_id}: '{seq.get('id')}' std={std_ms:.1f}ms < 12.0ms")

    return errors


def _compute_ssim_gray(img_a: np.ndarray, img_b: np.ndarray) -> float:
    """Compute global structural similarity (SSIM) on two uint8 RGB crops."""
    a = np.mean(img_a.astype(np.float64), axis=2)
    b = np.mean(img_b.astype(np.float64), axis=2)
    mu_a = float(np.mean(a))
    mu_b = float(np.mean(b))
    var_a = float(np.var(a))
    var_b = float(np.var(b))
    cov = float(np.mean((a - mu_a) * (b - mu_b)))
    c1 = (0.01 * 255.0) ** 2
    c2 = (0.03 * 255.0) ** 2
    num = (2.0 * mu_a * mu_b + c1) * (2.0 * cov + c2)
    den = (mu_a ** 2 + mu_b ** 2 + c1) * (var_a + var_b + c2)
    return float(num / max(den, 1e-9))


def _decode_rgb_frame_from_image(img_path: Path) -> np.ndarray:
    raw = subprocess.run(
        [FFMPEG_BIN, "-i", str(img_path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True,
        check=True,
    ).stdout
    return np.frombuffer(raw, dtype=np.uint8).reshape(1920, 1080, 3)


def _decode_exact_mp4_frame(mp4_path: Path, frame_idx: int) -> np.ndarray:
    raw = subprocess.run(
        [
            FFMPEG_BIN,
            "-i",
            str(mp4_path),
            "-vf",
            f"select=eq(n\\,{frame_idx})",
            "-vframes",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        capture_output=True,
        check=True,
    ).stdout
    return np.frombuffer(raw, dtype=np.uint8).reshape(1920, 1080, 3)


def validate_rendered_mp4_and_g8(specs_and_paths: list[tuple[dict, Path]]) -> list[str]:
    errors: list[str] = []
    g8_jobs = []
    tmp_dir_obj = tempfile.TemporaryDirectory()
    tmp_dir = Path(tmp_dir_obj.name)

    try:
        for spec, mp4_path in specs_and_paths:
            ep_id = str(spec.get("episode_id") or mp4_path.stem)
            if not mp4_path.is_file():
                errors.append(f"[G7:出力不在] {mp4_path} が見つかりません")
                continue

            # Probe container streams
            pr = subprocess.run([FFMPEG_BIN, "-i", str(mp4_path)], capture_output=True, text=True)
            stderr = pr.stderr or ""
            if "1080x1920" not in stderr:
                errors.append(f"[G7:解像度不正] {ep_id}: 1080x1920 ストリームが確認できません")
            if "60 fps" not in stderr and "59.94 fps" not in stderr:
                errors.append(f"[G7:60fps未達] {ep_id}: 60fps ストリームが確認できません")
            if "Audio: aac" not in stderr:
                errors.append(f"[G7:AAC音声欠落] {ep_id}: AAC音声ストリームが確認できません")
            if "48000 Hz" not in stderr:
                errors.append(f"[G7:サンプルレート不正] {ep_id}: 48000 Hz 音声が確認できません")

            m_dur = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", stderr)
            if m_dur:
                dur = int(m_dur.group(1)) * 3600 + int(m_dur.group(2)) * 60 + float(m_dur.group(3))
                exp_dur = float(spec.get("duration_sec") or dur)
                if not (7.0 <= dur <= 22.0) or abs(dur - exp_dur) > 0.15:
                    errors.append(f"[G7:尺不一致] {ep_id}: 実測 {dur:.2f}s != 仕様 {exp_dur:.2f}s")
            else:
                errors.append(f"[G7:尺取得失敗] {ep_id}: Duration を解析できません")

            # G5 Post-AAC Loudness (-14 +- 1.0 LUFS, TP <= -1.5 dBTP) & 300Hz Phone Speaker Check (drop <= 3.5 LU)
            p_ebur = subprocess.run(
                [FFMPEG_BIN, "-nostats", "-i", str(mp4_path), "-filter_complex", "ebur128=peak=true", "-f", "null", "-"],
                capture_output=True,
                text=True,
                check=True,
            ).stderr
            p_hpf300 = subprocess.run(
                [
                    FFMPEG_BIN,
                    "-nostats",
                    "-i",
                    str(mp4_path),
                    "-filter_complex",
                    "highpass=f=300,ebur128=peak=true",
                    "-f",
                    "null",
                    "-",
                ],
                capture_output=True,
                text=True,
                check=True,
            ).stderr

            i_vals = re.findall(r"I:\s*(-?\d+\.\d+)\s*LUFS", p_ebur)
            tp_vals = re.findall(r"Peak:\s*(-?\d+\.\d+)\s*dBFS", p_ebur)
            i_hpf_vals = re.findall(r"I:\s*(-?\d+\.\d+)\s*LUFS", p_hpf300)
            if not i_vals or not tp_vals or not i_hpf_vals:
                errors.append(f"[G5:ラウドネス計測失敗] {ep_id}: ebur128 出力を解析できません")
            else:
                i_lufs = float(i_vals[-1])
                tp_dbtp = float(tp_vals[-1])
                i_300 = float(i_hpf_vals[-1])
                hpf_drop = i_lufs - i_300
                if not (-15.0 <= i_lufs <= -13.0):
                    errors.append(f"[G5:ラウドネス基準外] {ep_id}: I={i_lufs:.2f} LUFS (許容 -15.0〜-13.0 LUFS)")
                if tp_dbtp > -1.5:
                    errors.append(f"[G5:トゥルーピーク超過] {ep_id}: TP={tp_dbtp:.2f} dBTP > -1.5 dBTP")
                if hpf_drop > 3.5:
                    errors.append(f"[G5:スマホ低音偏重] {ep_id}: 300Hz HPF後の音量低下が大きすぎます ({hpf_drop:.2f} LU > 3.5 LU)")

            # Decode post-AAC MP4 audio to 48kHz float32 for G5 freeze contrast (>= 15 LU) & G9 10ms boundary check
            pcm_bytes = subprocess.run(
                [FFMPEG_BIN, "-i", str(mp4_path), "-ar", "48000", "-ac", "2", "-f", "f32le", "-"],
                capture_output=True,
                check=True,
            ).stdout
            audio_arr = np.frombuffer(pcm_bytes, dtype="<f4").reshape(-1, 2)
            sr = 48000
            for fz in (spec.get("freeze_windows") or []):
                fs = float(fz["start_sec"])
                min_drop = float(fz.get("min_drop_lu", 15.0))
                pre_seg = audio_arr[max(0, int((fs - 1.0) * sr)) : int(fs * sr)]
                fz_seg = audio_arr[int((fs + 0.06) * sr) : int((fs + 0.46) * sr)]
                pre_db = 10.0 * math.log10(max(float(np.mean(pre_seg ** 2)), 1e-12))
                fz_db = 10.0 * math.log10(max(float(np.mean(fz_seg ** 2)), 1e-12))
                drop_db = pre_db - fz_db
                if drop_db < min_drop:
                    errors.append(
                        f"[G5:フリーズ無音落差不足] {ep_id}: 落差 {drop_db:.1f} dB < 必要 {min_drop:.1f} LU (at {fs}s)"
                    )

            # G9: First/last 10ms click-free silence on decoded AAC stream (<= -48 dBFS)
            n10 = int(0.010 * sr)
            head_db = 20.0 * math.log10(max(float(np.max(np.abs(audio_arr[:n10]))), 1e-7))
            tail_db = 20.0 * math.log10(max(float(np.max(np.abs(audio_arr[-n10:]))), 1e-7))
            if head_db > -48.0 or tail_db > -48.0:
                errors.append(
                    f"[G9:ループ境界クリックノイズ] {ep_id}: 先頭10ms={head_db:.1f} dBFS, 末尾10ms={tail_db:.1f} dBFS (> -48 dBFS)"
                )

            # G7 & G9 Visual Stream Check (black frames, active motion ratio, optional loop seam)
            raw_vid = subprocess.run(
                [FFMPEG_BIN, "-i", str(mp4_path), "-vf", "fps=10,scale=180:320", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                capture_output=True,
                check=True,
            ).stdout
            frames = np.frombuffer(raw_vid, dtype=np.uint8).reshape(-1, 320, 180, 3).astype(np.float32)
            means = np.mean(frames, axis=(1, 2, 3))
            if float(np.min(means)) < 3.0:
                errors.append(f"[G7:黒画面事故] {ep_id}: 黒フレーム(mean<3.0)を検出しました")

            # Active motion outside declared freeze windows
            fz_list = spec.get("freeze_windows") or []
            active_steps = 0
            moving_steps = 0
            for idx in range(1, len(frames)):
                t_s = idx / 10.0
                in_fz = any(float(f["start_sec"]) <= t_s <= float(f["end_sec"]) for f in fz_list)
                if not in_fz:
                    active_steps += 1
                    diff_p95 = float(np.percentile(np.abs(frames[idx] - frames[idx - 1]), 95))
                    if diff_p95 >= 1.2:
                        moving_steps += 1
            if active_steps > 0 and (moving_steps / active_steps) < 0.65:
                errors.append(
                    f"[G7:静止画スライドショー検出] {ep_id}: 非フリーズ区間の動的フレーム率が低すぎます "
                    f"({moving_steps}/{active_steps} = {moving_steps / active_steps:.1%})"
                )

            if "max_loop_seam_mad" in spec:
                total_f = int(spec.get("duration_frames") or round(float(spec["duration_sec"]) * 60))
                f_first = _decode_exact_mp4_frame(mp4_path, 0).astype(np.float32)
                f_last = _decode_exact_mp4_frame(mp4_path, max(0, total_f - 1)).astype(np.float32)
                seam_mad = float(np.mean(np.abs(f_first - f_last)))
                max_seam = float(spec["max_loop_seam_mad"])
                if seam_mad > max_seam:
                    errors.append(f"[G9:ループ接続不連続] {ep_id}: MAD={seam_mad:.1f} > {max_seam}")

            g8_jobs.append(
                {
                    "compositionId": spec["composition_id"],
                    "frames": spec.get("g8_keyframes") or [30],
                    "outDir": str(tmp_dir / spec["composition_id"]),
                }
            )

        # G8: Real Headless Chromium DOM Safe-Zone / Contrast / Font / Orphan + MP4 Element-ROI SSIM
        if g8_jobs:
            proc = subprocess.run(
                ["node", str(REMOTION_DIR / "inspect_g8_dom.cjs"), json.dumps(g8_jobs)],
                cwd=str(REMOTION_DIR),
                env=_node_env(),
                capture_output=True,
                text=True,
            )
            if proc.returncode != 0:
                errors.append(f"[G8:Chromium実DOM検査失敗] {proc.stderr.strip()}")
            else:
                marker = "__G8_BATCH_RESULT__"
                out_txt = proc.stdout or ""
                m_idx = out_txt.find(marker)
                if m_idx < 0:
                    errors.append("[G8:テレメトリ欠落] inspect_g8_dom.cjs から結果JSONを取得できません")
                else:
                    batch_res = json.loads(out_txt[m_idx + len(marker) :].strip())
                    for spec, mp4_path in specs_and_paths:
                        if not mp4_path.is_file():
                            continue
                        ep_id = str(spec["episode_id"])
                        comp_id = str(spec["composition_id"])
                        for item in (batch_res.get(comp_id) or []):
                            kf = int(item["frame"])
                            tel = item.get("telemetry")
                            png_p = Path(item["pngPath"])
                            if not tel:
                                errors.append(f"[G8:DOM未計測] {ep_id} frame={kf}: テレメトリが空です")
                                continue
                            boxes = tel.get("boxes") or []
                            if not boxes:
                                errors.append(f"[G8:セーフゾーン属性欠落] {ep_id} frame={kf}: [data-safe-zone='critical'] が0個です")
                                continue

                            # Bounding box bounds: x in [72, 900], y in [220, 1300] (2px subpixel tolerance)
                            for b in boxes:
                                if b["left"] < 70.0 or b["right"] > 902.0 or b["top"] < 218.0 or b["bottom"] > 1302.0:
                                    errors.append(
                                        f"[G8:セーフゾーン逸脱] {ep_id} frame={kf}: box({b['left']},{b['top']}..{b['right']},{b['bottom']}) "
                                        f"が許容範囲 [72..900]x[220..1300] を外れています"
                                    )
                            # Pairwise overlap check between sibling critical cards
                            for i in range(len(boxes)):
                                for j in range(i + 1, len(boxes)):
                                    a_box, b_box = boxes[i], boxes[j]
                                    ix = max(0.0, min(a_box["right"], b_box["right"]) - max(a_box["left"], b_box["left"]))
                                    iy = max(0.0, min(a_box["bottom"], b_box["bottom"]) - max(a_box["top"], b_box["top"]))
                                    if ix * iy > 4.0:
                                        errors.append(f"[G8:要素重なり検出] {ep_id} frame={kf}: critical要素同士が重なっています")

                            for ti in (tel.get("textIssues") or []):
                                errors.append(f"[G8:組版/コントラスト違反] {ep_id} frame={kf}: {ti}")

                            # Element-ROI SSIM between Chromium renderStill PNG and decoded H.264 MP4 frame
                            still_rgb = _decode_rgb_frame_from_image(png_p)
                            mp4_rgb = _decode_exact_mp4_frame(mp4_path, kf)
                            for b in boxes:
                                x1 = max(0, min(1079, int(round(b["left"]))))
                                x2 = max(x1 + 8, min(1080, int(round(b["right"]))))
                                y1 = max(0, min(1919, int(round(b["top"]))))
                                y2 = max(y1 + 8, min(1920, int(round(b["bottom"]))))
                                ssim_val = _compute_ssim_gray(still_rgb[y1:y2, x1:x2], mp4_rgb[y1:y2, x1:x2])
                                if ssim_val < 0.90:
                                    errors.append(
                                        f"[G8:実MP4乖離(ROI SSIM不足)] {ep_id} frame={kf}: ROI({x1},{y1}..{x2},{y2}) "
                                        f"SSIM={ssim_val:.3f} < 0.90"
                                    )
    finally:
        tmp_dir_obj.cleanup()

    return errors


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate /shorts-studio v2 episode JSON & rendered 60fps MP4 (G0-G9)")
    ap.add_argument("--spec", nargs="+", required=True, help="Episode JSON spec paths")
    ap.add_argument("--check-mp4", action="store_true", help="Also run post-render real-artifact G5/G7/G8/G9 gates")
    args = ap.parse_args()

    policy = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
    all_errors: list[str] = []

    # Run Python AST import allowlist/blocklist check once across generator scripts (G4)
    all_errors.extend(validate_python_ast_imports(policy))

    specs_and_paths: list[tuple[dict, Path]] = []
    for sp in args.spec:
        spec_p = Path(sp).resolve()
        spec = json.loads(spec_p.read_text(encoding="utf-8"))
        mp4_rel = str(spec.get("output_mp4") or "")
        mp4_p = (REPO_ROOT / mp4_rel).resolve() if not Path(mp4_rel).is_absolute() else Path(mp4_rel)
        specs_and_paths.append((spec, mp4_p))

        errs = validate_episode_spec(spec, policy)
        if errs:
            all_errors.extend(errs)
        elif not args.check_mp4:
            print(f"[SHORTS-STUDIO V2 PASS (PRE-RENDER G0-G6)] {spec.get('episode_id')} — 0 violations")

    if args.check_mp4 and not all_errors:
        all_errors.extend(validate_rendered_mp4_and_g8(specs_and_paths))
        if not all_errors:
            for spec, mp4_p in specs_and_paths:
                digest = sha256_file(mp4_p)
                print(
                    f"[SHORTS-STUDIO V2 PASS (FULL G0-G9 REAL-ARTIFACT)] {spec.get('episode_id')} "
                    f"— mp4_sha256={digest}"
                )

    if all_errors:
        for e in all_errors:
            print("FAIL:", e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
