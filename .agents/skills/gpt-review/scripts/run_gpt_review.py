#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run_gpt_review.py - Antigravity から OpenAI Codex CLI (`gpt-6.3-astra`) および
3社並列クロス監査（GPT-6.3 Astra × Claude Fable 5.2 / Opus 5.5）を安全・高速に呼び出す連携ラッパー v1.0

主な特徴:
- 既定は `-s read-only` + `approval_policy="never"`（OSサンドボックス読み取り専用）で勝手な書き換え・破壊を完全防止
- `--allow-edit` 指定時のみ `-s workspace-write` を有効化（`.env` / 認証鍵 / `fly.toml` 変更は規約＆事後差分で検閲）
- 対象ファイル自動インライン添付（最大 140,000 文字）＋ `stdin` 投入により、Read 往復遅延と `ARG_MAX` 制限を解消
- GPT-6.3 Astra の最強領域に特化した7モード:
  1. `audit`     : 複雑な数理・深夜日跨ぎ境界・Fly PG 512MB OOM・セキュリティ・キャッシュ完全同期の最終技術監査
  2. `code`      : 日常のバグ切り分け・リファクタリング・高速コードレビュー
  3. `quant`     : GSC検索データ・流入ファネル・店舗売上/KPIの定量ボトルネック＆統計要因分解
  4. `factcheck` : コラム・一次統計白書の数値整合・ブランド正式名称・直 `/link/` ゼロ・論理飛躍検算
  5. `ui`        : ビジュアルUI構造・情報設計・コントラスト/余白監査（`--images` スクショ添付対応）
  6. `es5`       : 古い iPad Safari (iOS 9/10) 向け完全 ES5 / CSS フォールバック互換監査（KDS等）
  7. `consult`   : 技術アーキテクチャ・移行計画・自由テーマのセカンドオピニオン
- `--cross` 指定時は ThreadPoolExecutor で **GPT-6.3 Astra と Claude (Fable 5.2 / Opus 5.5) を同時並列実行** し、
  定量/技術視点（GPT）と定性/構造・文体視点（Claude）を統合したクロス監査レポートを生成・保存
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import datetime
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]
LOG_DIR = Path(__file__).resolve().parents[1] / "logs"
CLAUDE_RUNNER = REPO_ROOT / ".agents" / "skills" / "claude-review" / "scripts" / "run_claude_review.py"
JST = datetime.timezone(datetime.timedelta(hours=9))

CANDIDATE_CODEX_PATHS = [
    shutil.which("codex"),
    str(Path.home() / ".local" / "bin" / "codex"),
    str(Path.home() / ".local" / "share" / "node" / "current" / "bin" / "codex"),
    "/opt/homebrew/bin/codex",
    "/usr/local/bin/codex",
]

MODEL_ALIASES = {
    "astra": "gpt-6.3-astra",
    "gpt-6.3": "gpt-6.3-astra",
    "gpt-6.3-astra": "gpt-6.3-astra",
    "6.3": "gpt-6.3-astra",
    "default": "gpt-6.3-astra",
}

ALL_MODES = ("audit", "code", "quant", "factcheck", "ui", "es5", "consult")
HIGH_EFFORT_MODES = {"audit", "quant"}
CROSS_CLAUDE_MODE_MAP = {
    "audit": "audit",
    "code": "code",
    "quant": "strategy",
    "factcheck": "flagship",
    "ui": "architect",
    "es5": "code",
    "consult": "architect",
}

AISEKI_RULES_DIGEST = (
    "【相席ナビ厳守規約（AGENTS.md 要約）】\n"
    "- 推測値・ダミー固定値は完全禁止（未算出時は `null` または `insufficient`）。\n"
    "- ブランドNG表記（単体『オリエンタル』・`OLG`・`YATAKOI`・`オリラジ`）は禁止。正式名称『オリエンタルラウンジ』『ヤタコイ』、本文初出カナ併記『ag（アグ）』『JIS（ジス）』『ASOBIBAR（アソビバー）』『XIX（ジックス）』を徹底。\n"
    "- 著者表記は『くわもん（相席ナビ編集長）』に統一（本名・店舗勤務経歴の記載禁止、店舗内部業務データの混入禁止）。\n"
    "- 本番URLアクセス時は必ず明示ボットUA (`curl/8.0`系) + `?staff_test=1` を付与。コラム・一次統計 (`/stats*`) への `/link/` 直貼り禁止。\n"
    "- Fly Postgres は 512MB VM のため全期間一括 `SELECT *` 禁止（最大7日連続日付バッチ分割）。\n"
    "- CSS/JS/SW 更新時は `index.html`・`_nav_loader.html`・全 `templates/*.html`・`static/sw.js`・`tests/test_ui_audit_regression.py` の `?v=` を完全同期。\n"
)


def find_codex_bin() -> str | None:
    for p in CANDIDATE_CODEX_PATHS:
        if p and os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return None


def resolve_model(raw_model: str | None) -> str:
    if not raw_model:
        return "gpt-6.3-astra"
    cleaned = raw_model.strip()
    return MODEL_ALIASES.get(cleaned.lower(), cleaned)


def resolve_effort(raw_effort: str | None, mode: str) -> str:
    if raw_effort:
        norm = raw_effort.strip().lower()
        if norm == "max":
            return "high"
        return norm
    return "high" if mode in HIGH_EFFORT_MODES else "medium"


def detect_domain_context(workdir: Path, files: list[str]) -> str:
    """Distinguish public media (`aiseki`), internal lounge ops (`lounge`), and iPad KDS (`kds`) contexts."""
    joined = " ".join([str(workdir)] + [str(f) for f in (files or [])]).lower()
    if "table-transfer-kds" in joined or "kds-update" in joined:
        return "kds"
    if "lounge-scraper" in joined or "lounge_pdca" in joined or "lounge_monthly" in joined:
        return "lounge"
    return "aiseki"


def _build_env() -> dict[str, str]:
    env = os.environ.copy()
    extra_bins = [
        str(Path.home() / ".local" / "bin"),
        str(Path.home() / ".local" / "share" / "node" / "current" / "bin"),
    ]
    cur_path = env.get("PATH", "")
    for b in reversed(extra_bins):
        if b not in cur_path.split(":"):
            cur_path = f"{b}:{cur_path}" if cur_path else b
    env["PATH"] = cur_path
    env.setdefault("DISABLE_SHEETS", "1")
    env.setdefault("DISABLE_SCHEDULER", "1")
    return env


def run_doctor() -> int:
    codex_bin = find_codex_bin()
    if not codex_bin:
        print("❌ Codex CLI (`codex`) が見つかりません。")
        print("以下のコマンドでインストールしてください：")
        print("  npm install -g @openai/codex@latest")
        return 1

    env = _build_env()
    print(f"✅ Codex CLI バイナリ検出: {codex_bin}")
    try:
        ver = subprocess.run([codex_bin, "--version"], capture_output=True, text=True, env=env, timeout=10)
        print(f"✅ バージョン: {(ver.stdout or ver.stderr).strip()}")
    except Exception as exc:
        print(f"⚠️ バージョン確認エラー: {exc}")
        return 1

    try:
        st = subprocess.run([codex_bin, "login", "status"], capture_output=True, text=True, env=env, timeout=10)
        out = (st.stdout or st.stderr or "").strip()
        if st.returncode == 0 and "logged in" in out.lower():
            print(f"✅ ログイン状態: {out} (既定モデル: `gpt-6.3-astra`)")
        else:
            print(f"⚠️ ログイン状態: 未ログイン ({out}) — ターミナルで `codex login` を実行してください。")
            return 2
    except Exception as exc:
        print(f"⚠️ ログイン状態確認エラー: {exc}")
        return 1

    if CLAUDE_RUNNER.is_file():
        print(f"✅ 3社並列クロス監査 (`--cross`) 連携先検出: {CLAUDE_RUNNER}")
    else:
        print("ℹ️ Claude 連携スクリプトが未検出のため単体モードのみ利用可能です。")
    return 0


def _inline_files(files: list[str], workdir: Path, max_total_chars: int = 140000) -> tuple[str, list[str]]:
    if not files or max_total_chars <= 0:
        return "", []
    blocks: list[str] = []
    omitted: list[str] = []
    used = 0
    ext_lang = {
        ".py": "python",
        ".js": "javascript",
        ".html": "html",
        ".css": "css",
        ".md": "markdown",
        ".json": "json",
        ".toml": "toml",
        ".csv": "csv",
    }
    for rel in files:
        fpath = Path(rel).expanduser() if (os.path.isabs(rel) or str(rel).startswith("~")) else (workdir / rel)
        if not fpath.is_file():
            alt = REPO_ROOT / rel
            if alt.is_file():
                fpath = alt
            else:
                omitted.append(f"{rel} (missing)")
                continue
        try:
            content = fpath.read_text(encoding="utf-8", errors="replace")
        except Exception:
            omitted.append(f"{rel} (read error)")
            continue
        remaining = max_total_chars - used
        if remaining <= 800:
            omitted.append(rel)
            continue
        truncated_note = ""
        if len(content) > remaining:
            content = content[:remaining]
            truncated_note = f"\n... (truncated at {remaining:,} chars)"
        lang = ext_lang.get(fpath.suffix.lower(), "")
        blocks.append(f"### FILE: `{rel}`\n````{lang}\n{content}{truncated_note}\n````")
        used += len(content)
    if not blocks:
        return "", omitted
    return "\n\n【インライン添付ファイル本文（再読込不要）】\n" + "\n\n".join(blocks) + "\n", omitted


def build_prompt(
    mode: str,
    user_prompt: str,
    files: list[str],
    *,
    workdir: Path = REPO_ROOT,
    use_git_diff: bool = False,
    diff_base: str = "",
    inline_files: bool = True,
    fast_no_tools: bool = False,
    allow_edit: bool = False,
) -> str:
    domain = detect_domain_context(workdir, files)
    rules_block = ""
    if domain == "aiseki":
        rules_block = f"\n{AISEKI_RULES_DIGEST}\n"
    elif domain == "kds":
        rules_block = (
            "\n【卓移動KDS厳守規約】\n"
            "- 古い iPad（iOS 9/10 Safari）互換のため JS は完全 ES5（`let`/`const`/`=>`/テンプレートリテラル/`fetch`/`?.`/`.includes()`/`.find()` 禁止、`XMLHttpRequest`/`EventSource` のみ）。\n"
            "- CSS Grid / Flex `gap` 非依存のフォールバック維持、タップ領域 44x44px 以上、WCAG AA コントラスト 4.5:1 以上厳守。\n"
        )
    elif domain == "lounge":
        rules_block = (
            "\n【店舗内部数字分析・PDCA厳守規約】\n"
            "- 実データJSONの数値のみを根拠とし推測値を混ぜないこと（売上は税抜基準、客層分解は Z/U25 と 一般・30代以上層・VIP を明確に分離）。\n"
            "- 本データは社内店舗運営専用であり、公開Webメディア『相席ナビ』の文脈と混同しないこと。\n"
        )

    file_hint = ""
    inlined_bundle = ""
    if files:
        joined = ", ".join(files)
        if allow_edit:
            file_hint = (
                f"\n編集対象ファイル: {joined}\n"
                "（指定ファイルのみを安全に編集し、`.env`・認証鍵・`fly.toml` や無関係なファイルは絶対に変更しないでください）\n"
            )
        elif inline_files:
            inlined_bundle, omitted = _inline_files(files, workdir, 140000)
            if fast_no_tools:
                file_hint = f"\n対象ファイル: {joined}\n（全文インライン添付済みです。シェルコマンドを実行せず添付内容のみから即座に回答してください）\n"
            elif omitted:
                file_hint = f"\n対象ファイル: {joined}\n（未添付分 [{', '.join(omitted)}] や呼び出し元の確認が必要な場合のみ最小限の読み取りを行ってください）\n"
            else:
                file_hint = f"\n対象ファイル: {joined}\n（全文インライン添付済みのため同じファイルの再読込は不要です）\n"
        else:
            file_hint = f"\n対象ファイル: {joined}\n"

    diff_snippet = ""
    if use_git_diff or diff_base:
        git_cmd = ["git", "diff", diff_base] if diff_base else ["git", "diff", "HEAD"]
        try:
            dp = subprocess.run(git_cmd, capture_output=True, text=True, cwd=str(workdir), timeout=12)
            raw_diff = (dp.stdout or "").strip()
            if not raw_diff and not diff_base:
                dp = subprocess.run(["git", "show", "--stat", "--patch", "-n", "1", "HEAD"], capture_output=True, text=True, cwd=str(workdir), timeout=12)
                raw_diff = (dp.stdout or "").strip()
            if raw_diff:
                if len(raw_diff) > 80000:
                    raw_diff = raw_diff[:80000] + "\n... (diff truncated at 80,000 chars)"
                diff_snippet = f"\n\n【対象 Git Diff】\n```diff\n{raw_diff}\n```\n"
        except Exception:
            pass

    ro_guard = (
        "指定された対象ファイルへ修正を直接反映した上で、日本語で簡潔に変更点と検証事項を報告してください。\n"
        if allow_edit
        else "ファイルを一切編集せず、すべて日本語で辛口・論理的・具体的に回答してください。\n"
    )

    if mode == "audit":
        base = (
            "あなたはプリンシパル数理アルゴリズム・DBパフォーマンス＆セキュリティ監査官（GPT-6.3 Astra）です。\n"
            + ro_guard
            + "以下の4軸でコードを徹底検閲してください：\n"
            "1. **境界条件・数理ロジック破綻**: ゼロ除算、None/NaN伝播、サンプル不足時のダミー値混入、JST/UTC混在、深夜営業の日跨ぎ（0:00〜5:00）境界ミス\n"
            "2. **DB・メモリ・並行安全性**: Fly Postgres 512MB での OOM リスク（7日バッチ分割漏れ・巨大 fetchall）、PG/SQLite方言差、キャッシュ競合・空データ長期キャッシュ\n"
            "3. **セキュリティ・非汚染・キャッシュ同期**: 認可漏れ、XSS/CSRF/SSRF、`?staff_test=1`＋ボットUA非汚染漏れ、全テンプレート＆`sw.js`＆回帰テストの `?v=` 同期漏れ\n"
            "4. **重大度別レポート**: `[Critical / High / Medium / Low]` ごとに `ファイル名:行番号`・再現条件・具体的修正コードを提示（問題なければ『重大な懸念なし』と明記）\n"
        )
    elif mode == "code":
        base = (
            "あなたはシニアソフトウェアエンジニア兼バグハンター（GPT-6.3 Astra）です。\n"
            + ro_guard
            + "1. 潜在バグ・例外処理漏れ・エッジケース\n"
            "2. パフォーマンス・保守性・既存設計との整合性\n"
            "3. 具体的な修正パッチ案（問題なければ『重大な懸念なし』と明記）\n"
        )
    elif mode == "quant":
        base = (
            "あなたはチーフデータサイエンティスト兼グロース数理アナリスト（GPT-6.3 Astra）です。\n"
            + ro_guard
            + "実数値データのみを根拠に（推測値の創作は厳禁）、以下を定量分析してください：\n"
            "1. **最重要ボトルネック・変化要因の数理特定**: 流入・CTR・時間帯波形・客層単価・CVR等のどこに最大の伸び代または落ち込み要因があるか\n"
            "2. **統計的根拠付きの優先アクション3手**: 期待インパクト順の具体策と検証KPI（数値目標）\n"
            "3. **データの注意点**: サンプルサイズ不足（過学習・ノイズ）で判断を保留すべき指標の切り分け\n"
        )
    elif mode == "factcheck":
        base = (
            "あなたは一次統計・コンプライアンス検算監査官（GPT-6.3 Astra）です。\n"
            + ro_guard
            + "文章の好みではなく、以下の**客観ファクトと規約違反ゼロ**を厳密検算してください：\n"
            "1. **数値整合・論理飛躍チェック**: 見出し・本文・図表・JSON-LD・FAQ間で数値や計算（比率・差分・サンプル数）に矛盾や推測値混入がないか\n"
            "2. **ブランド正式名称・クレジット・直 `/link/` 検閲**: NG略称ゼロ、初出カナ併記、著者クレジット統一、`/link/` 直貼りゼロ、薬機法/景表法の断定表現ゼロ\n"
            "3. **修正リスト**: 違反・矛盾箇所をピンポイントで列挙（0件なら『ファクト・規約違反なし』と明記）\n"
        )
    elif mode == "ui":
        base = (
            "あなたはプロダクトUI/UX構造・アクセシビリティ設計監査官（GPT-6.3 Astra）です。\n"
            + ro_guard
            + "1. **視覚階層と1画面1主役**: ファーストビューで迷わない情報優先順位、装飾ノイズ（絵文字・多重枠・過剰バッジ）の引き算提案\n"
            "2. **レスポンシブ＆操作性**: スマホ390px片手タップ領域（38〜44px以上）、PC 1280px一覧性、`tabular-nums` 縦揃え、縦スクロール阻害要素の有無\n"
            "3. **ダーク/ライト両対応＆CSS健全性**: 未定義CSS変数、コントラスト比不足（4.5:1未満）、CLS（レイアウトシフト）要因の特定\n"
        )
    elif mode == "es5":
        base = (
            "あなたはレガシーブラウザ（iOS 9/10 Safari）互換＆フロントエンド品質監査官（GPT-6.3 Astra）です。\n"
            + ro_guard
            + "1. **ES5違反の完全検出**: `let`, `const`, `=>`, テンプレートリテラル, `fetch`, `Promise`, `...`, `?.`, `.includes()`, `.find()`, `Object.entries` 等の混入箇所を行番号付きで全件摘出\n"
            "2. **古いSafari CSS/DOM互換**: Flex/Grid `gap` 依存、新構文 `rgb(r g b / a)` 残存、iPad横画面（1024x768）でのモーダル見切れ・タップ領域（44px未満）・コントラスト不足の検出\n"
        )
    else:
        base = (
            "あなたはプリンシパル技術・システム設計アドバイザー（GPT-6.3 Astra）です。\n"
            + ro_guard
        )

    extra = f"\n【追加指示・重点論点】\n{user_prompt}\n" if user_prompt else ""
    return f"{base}{rules_block}{file_hint}{extra}{diff_snippet}{inlined_bundle}"


def build_codex_command(
    codex_bin: str,
    selected_model: str,
    *,
    workdir: Path = REPO_ROOT,
    output_file: Path | str,
    allow_edit: bool = False,
    fast_no_tools: bool = False,
    effort_level: str = "medium",
    images: list[str] | None = None,
    extra_dirs: list[str] | None = None,
) -> list[str]:
    """Construct safe `codex exec` CLI arguments (read-only sandbox by default; `--disable shell_tool` when fast_no_tools)."""
    cmd = [
        codex_bin,
        "exec",
        "-m",
        selected_model,
        "-s",
        "workspace-write" if allow_edit else "read-only",
        "-c",
        'approval_policy="never"',
        "-c",
        f'model_reasoning_effort="{effort_level}"',
        "--skip-git-repo-check",
        "--ephemeral",
        "--color",
        "never",
    ]
    if fast_no_tools and not allow_edit:
        cmd.extend(["--disable", "shell_tool"])
    cmd.extend([
        "-C",
        str(workdir),
        "-o",
        str(output_file),
    ])
    for img in images or []:
        if img:
            cmd.extend(["-i", str(img)])
    if allow_edit:
        for d in extra_dirs or []:
            if d:
                cmd.extend(["--add-dir", str(d)])
    cmd.append("-")
    return cmd


def _extract_tokens_used(raw_output: str) -> str | None:
    m = re.search(r"tokens used\s*\n\s*([0-9,]+)", raw_output or "", re.IGNORECASE)
    return m.group(1) if m else None


def _save_review_log(
    mode: str,
    model: str,
    text: str,
    *,
    prefix: str = "",
    allow_edit: bool = False,
) -> Path | None:
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        ts = datetime.datetime.now(JST).strftime("%Y%m%d_%H%M%S")
        safe_mode = "".join(c for c in mode if c.isalnum() or c in ("-", "_")) or "review"
        tag = f"{prefix}_{safe_mode}" if prefix else safe_mode
        if allow_edit:
            tag += "_edit"
        out_path = LOG_DIR / f"{ts}_{tag}.md"
        perm = "workspace-write" if allow_edit else "read-only"
        header = f"<!-- model={model} mode={mode} sandbox={perm} created_at={ts} JST -->\n\n"
        out_path.write_text(header + text + "\n", encoding="utf-8")
        return out_path
    except Exception:
        return None


def _run_codex_once(
    codex_bin: str,
    selected_model: str,
    full_prompt: str,
    *,
    workdir: Path,
    allow_edit: bool,
    fast_no_tools: bool = False,
    effort_level: str,
    images: list[str],
    timeout_sec: int,
) -> tuple[int, str, float, str | None]:
    env = _build_env()
    with tempfile.NamedTemporaryFile(prefix="codex_last_", suffix=".md", delete=False) as tf:
        last_msg_path = Path(tf.name)

    isolated_dir_ctx = tempfile.TemporaryDirectory(prefix="codex_fast_") if (fast_no_tools and not allow_edit) else None
    exec_workdir = Path(isolated_dir_ctx.name) if isolated_dir_ctx is not None else workdir

    cmd = build_codex_command(
        codex_bin,
        selected_model,
        workdir=exec_workdir,
        output_file=last_msg_path,
        allow_edit=allow_edit,
        fast_no_tools=fast_no_tools,
        effort_level=effort_level,
        images=images,
    )
    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            input=full_prompt,
            cwd=str(exec_workdir),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
    except subprocess.TimeoutExpired:
        last_msg_path.unlink(missing_ok=True)
        if isolated_dir_ctx is not None:
            isolated_dir_ctx.cleanup()
        return 3, f"⚠️ Codex ({selected_model}) が {timeout_sec} 秒でタイムアウトしました。", round(time.monotonic() - t0, 1), None
    finally:
        if isolated_dir_ctx is not None:
            isolated_dir_ctx.cleanup()

    elapsed = round(time.monotonic() - t0, 1)
    combined = f"{(proc.stdout or '').strip()}\n{(proc.stderr or '').strip()}".strip()
    tokens_used = _extract_tokens_used(combined)

    result_text = ""
    if last_msg_path.is_file():
        try:
            result_text = last_msg_path.read_text(encoding="utf-8", errors="replace").strip()
        except Exception:
            pass
        last_msg_path.unlink(missing_ok=True)

    if proc.returncode != 0:
        return proc.returncode, combined, elapsed, tokens_used
    if not result_text:
        result_text = (proc.stdout or "").strip()
    return 0, result_text, elapsed, tokens_used


def _run_claude_companion(
    claude_mode: str,
    user_prompt: str,
    files: list[str],
    *,
    use_git_diff: bool,
    diff_base: str,
    fast_no_tools: bool,
    use_opus: bool,
    timeout_sec: int,
) -> tuple[int, str, float, str]:
    if not CLAUDE_RUNNER.is_file():
        return 2, "⚠️ `run_claude_review.py` が見つからないため Claude 側の並列実行をスキップしました。", 0.0, "unavailable"

    cmd = [sys.executable, str(CLAUDE_RUNNER), "--mode", claude_mode]
    if use_opus:
        cmd.extend(["--model", "opus", "--no-promote"])
        model_label = "claude-opus-5-5"
    else:
        model_label = "claude-fable-5-2" if claude_mode in ("strategy", "audit", "flagship", "architect") else "claude-opus-5-5"
    if fast_no_tools:
        cmd.append("--fast-no-tools")
    if use_git_diff:
        cmd.append("--git-diff")
    if diff_base:
        cmd.extend(["--diff-base", diff_base])
    if files:
        cmd.extend(["--files", *files])
    if user_prompt:
        cmd.extend(["--prompt", user_prompt])
    cmd.extend(["--timeout", str(timeout_sec)])

    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(REPO_ROOT),
            env=_build_env(),
            capture_output=True,
            text=True,
            timeout=timeout_sec + 15,
        )
    except subprocess.TimeoutExpired:
        return 3, f"⚠️ Claude ({model_label}) がタイムアウトしました。", round(time.monotonic() - t0, 1), model_label

    elapsed = round(time.monotonic() - t0, 1)
    if proc.returncode != 0:
        err = f"{(proc.stdout or '').strip()}\n{(proc.stderr or '').strip()}".strip()
        return proc.returncode, f"⚠️ Claude ({model_label}) 実行エラー (exit={proc.returncode}):\n{err}", elapsed, model_label
    return 0, (proc.stdout or "").strip(), elapsed, model_label


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run OpenAI Codex (`gpt-6.3-astra`) review or 3-provider parallel `--cross` review with Claude"
    )
    parser.add_argument("--doctor", action="store_true", help="Check Codex CLI installation, ChatGPT auth, and cross-review readiness")
    parser.add_argument("--mode", choices=ALL_MODES, default=None, help="Preset mode: audit | code | quant | factcheck | ui | es5 | consult")
    parser.add_argument("--cross", action="store_true", help="Run GPT-6.3 Astra and Claude (Fable 5.2 / Opus 5.5) in parallel (read-only)")
    parser.add_argument("--claude-mode", default=None, help="Override Claude mode when `--cross` is active")
    parser.add_argument("--claude-opus", action="store_true", help="Use faster `claude-opus-5-5` instead of `claude-fable-5-2` on the Claude side of `--cross`")
    parser.add_argument("--allow-edit", action="store_true", help="Allow Codex `workspace-write` (blocked when `--cross` is active)")
    parser.add_argument("--files", nargs="*", default=[], help="Target file paths (auto-inlined in read-only mode)")
    parser.add_argument("--images", "-i", nargs="*", default=[], help="Image file paths to attach for GPT-6.3 multimodal UI/visual review")
    parser.add_argument("--cwd", default=None, help="Override working directory (e.g., KDS or lounge-scraper repo path)")
    parser.add_argument("--no-inline", action="store_true", help="Disable automatic file content inlining")
    parser.add_argument("--fast", "--fast-no-tools", dest="fast_no_tools", action="store_true", help="Instruct model to answer directly from inlined files without shell exploration")
    parser.add_argument("--git-diff", action="store_true", help="Include current git diff (or latest commit diff)")
    parser.add_argument("--diff-base", default="", help="Include `git diff <ref>` against a specific commit/branch")
    parser.add_argument("--prompt", default="", help="Custom focus or question")
    parser.add_argument("--model", default=None, help="Codex model or alias (default: `gpt-6.3-astra`)")
    parser.add_argument("--effort", choices=["low", "medium", "high", "xhigh", "max"], default=None, help="Reasoning effort level")
    parser.add_argument("--timeout", type=int, default=None, help="Timeout seconds")
    args = parser.parse_args()

    if args.doctor:
        return run_doctor()

    codex_bin = find_codex_bin()
    if not codex_bin:
        print("❌ Codex CLI (`codex`) が未インストールです。`npm install -g @openai/codex@latest` を実行してください。", file=sys.stderr)
        return 2

    if args.cross and args.allow_edit:
        print("[gpt-review] notice: `--cross` 並列監査時は競合防止のため `--allow-edit` を無効化し、両モデルとも読み取り専用で実行します。", file=sys.stderr)
        args.allow_edit = False

    workdir = Path(args.cwd).expanduser().resolve() if args.cwd else REPO_ROOT
    mode = args.mode or ("audit" if (args.files or args.git_diff or args.diff_base) else "consult")
    selected_model = resolve_model(args.model)
    effort_level = resolve_effort(args.effort, mode)
    effective_inline = (not args.no_inline) and (not args.allow_edit)

    full_prompt = build_prompt(
        mode,
        args.prompt,
        args.files,
        workdir=workdir,
        use_git_diff=args.git_diff,
        diff_base=args.diff_base,
        inline_files=effective_inline,
        fast_no_tools=args.fast_no_tools,
        allow_edit=args.allow_edit,
    )

    if args.timeout is not None:
        timeout_sec = args.timeout
    else:
        base_t = 360 if effort_level in ("high", "xhigh") else 210
        extra_t = (len(full_prompt) // 60000) * 45
        timeout_sec = min(900, base_t + extra_t)

    if not args.cross:
        print(
            f"[gpt-review] model={selected_model} mode={mode} sandbox={'workspace-write' if args.allow_edit else 'read-only'}"
            f" effort={effort_level} inline={'on' if effective_inline else 'off'} prompt_chars={len(full_prompt):,} timeout={timeout_sec}s",
            file=sys.stderr,
        )
        rc, out_text, elapsed, tokens_used = _run_codex_once(
            codex_bin,
            selected_model,
            full_prompt,
            workdir=workdir,
            allow_edit=args.allow_edit,
            fast_no_tools=args.fast_no_tools,
            effort_level=effort_level,
            images=args.images,
            timeout_sec=timeout_sec,
        )
        if rc != 0:
            if "not logged in" in out_text.lower():
                print("⚠️ Codex CLI のログインが必要です。ターミナルで `codex login` を実行してください。", file=sys.stderr)
                return 4
            print(f"⚠️ Codex 実行エラー (exit={rc}):\n{out_text}", file=sys.stderr)
            return rc

        saved = _save_review_log(mode, selected_model, out_text, allow_edit=args.allow_edit)
        meta = [f"elapsed={elapsed}s"]
        if tokens_used:
            meta.append(f"tokens={tokens_used}")
        if saved:
            meta.append(f"saved={saved.relative_to(REPO_ROOT)}")
        print(f"[gpt-review] done ({', '.join(meta)})", file=sys.stderr)
        print(out_text)
        return 0

    # 3-Provider Parallel Cross-Review (`GPT-6.3 Astra` || `Claude Fable 5.2 / Opus 5.5`)
    claude_mode = args.claude_mode or CROSS_CLAUDE_MODE_MAP.get(mode, "audit")
    print(
        f"[gpt-review --cross] parallel launch: GPT={selected_model}(mode={mode}, effort={effort_level})"
        f" || Claude(mode={claude_mode}, tier={'opus' if args.claude_opus else 'auto-fable'}) timeout={timeout_sec}s",
        file=sys.stderr,
    )
    t_wall = time.monotonic()
    with ThreadPoolExecutor(max_workers=2) as pool:
        fut_gpt = pool.submit(
            _run_codex_once,
            codex_bin,
            selected_model,
            full_prompt,
            workdir=workdir,
            allow_edit=False,
            fast_no_tools=args.fast_no_tools,
            effort_level=effort_level,
            images=args.images,
            timeout_sec=timeout_sec,
        )
        fut_claude = pool.submit(
            _run_claude_companion,
            claude_mode,
            args.prompt,
            args.files,
            use_git_diff=args.git_diff,
            diff_base=args.diff_base,
            fast_no_tools=args.fast_no_tools,
            use_opus=args.claude_opus,
            timeout_sec=max(timeout_sec, 420),
        )
        gpt_rc, gpt_text, gpt_sec, gpt_tok = fut_gpt.result()
        cl_rc, cl_text, cl_sec, cl_model = fut_claude.result()

    wall_sec = round(time.monotonic() - t_wall, 1)
    combined_report = (
        f"# 3社並列クロス監査レポート（GPT-6.3 Astra × {cl_model}）\n\n"
        f"- **並列所要時間**: `{wall_sec}s`（GPT: `{gpt_sec}s`{f' / {gpt_tok} tok' if gpt_tok else ''} ｜ Claude: `{cl_sec}s`）\n"
        f"- **実行モード**: GPT=`{mode}` (`{effort_level}`) × Claude=`{claude_mode}`\n\n"
        f"---\n\n"
        f"## 1. 【GPT-6.3 Astra】数理・境界バグ・定量ファクト視点\n\n"
        f"{gpt_text}\n\n"
        f"---\n\n"
        f"## 2. 【{cl_model}】構造設計・読者心理・文脈整合視点\n\n"
        f"{cl_text}\n"
    )
    saved = _save_review_log(mode, f"{selected_model}+{cl_model}", combined_report, prefix="cross")
    print(
        f"[gpt-review --cross] done (wall={wall_sec}s, gpt_rc={gpt_rc}, claude_rc={cl_rc}"
        f"{f', saved={saved.relative_to(REPO_ROOT)}' if saved else ''})",
        file=sys.stderr,
    )
    print(combined_report)
    return 0 if (gpt_rc == 0 and cl_rc == 0) else (gpt_rc or cl_rc)


if __name__ == "__main__":
    raise SystemExit(main())
