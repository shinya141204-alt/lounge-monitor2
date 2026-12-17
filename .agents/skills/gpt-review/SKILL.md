---
name: gpt-review
description: >-
  「Antigravity × OpenAI Codex（GPT-6.3 Astra）× Claude（Fable 5.2 / Opus 5.5）」の3社適材適所レビュー・数理/境界バグ監査・定量データ分析・UI/ES5検閲・並列クロス監査スキル。
  ユーザーが `/gpt-review` と入力したときや、「GPTにも見せて」「GPT-6.3で監査して」「3社でクロスチェックして」「数理バグやOOMをGPTで見て」「定量分析をGPTに回して」と依頼したときに必ず有効化する。
  既定は読み取り専用サンドボックス（`-s read-only`）で安全に実行し、`--cross` 指定時は GPT-6.3 Astra と Claude を同時並列実行して両者の死角を統合する。
---

# `/gpt-review` Antigravity × GPT-6.3 Astra（＋Claude 3社並列クロス監査）ワークフロー

母艦の実装・ブラウザ検証・テスト・デプロイは **Antigravity（Gemini 4 Carbon / Neon）** が担い、**厳密な技術バグ・境界条件・OOM・定量データ分析・UI/ES5互換検算** を **GPT-6.3 Astra（Codex CLI）** に、さらに勝負所の大型改修や戦略策定では **`--cross`（GPT-6.3 × Claude 同時並列クロス監査）** に担当させるスキルです。

## 3社の最強領域に基づくモード使い分け

| モード | 実行エンジン | 主な用途（GPT-6.3 Astra のNo.1領域） |
| :--- | :--- | :--- |
| **`--mode audit`** | `gpt-6.3-astra` (`high`) | **複雑な数理・深夜日跨ぎ（0〜5時）境界・Fly PG 512MB OOM・セキュリティ・`?v=` キャッシュ同期の最終監査** |
| **`--mode code`** | `gpt-6.3-astra` (`medium`) | 日常のコードレビュー、難解バグの切り分け、リファクタリング・コード移行検証 |
| **`--mode quant`** | `gpt-6.3-astra` (`high`) | **GSCクエリ・流入ファネル・店舗売上KPI（長崎店PDCA/月次含む）の定量ボトルネック＆統計要因分解** |
| **`--mode factcheck`** | `gpt-6.3-astra` (`medium`) | コラム・一次統計白書の **数値整合・論理飛躍・ブランド正式名称・直 `/link/` ゼロ** の客観ファクト検算 |
| **`--mode ui`** | `gpt-6.3-astra` (`medium`) | ビジュアルUI階層・1画面1主役・コントラスト・余白検閲（`--images` でスクショ添付マルチモーダル監査可） |
| **`--mode es5`** | `gpt-6.3-astra` (`medium`) | 卓移動KDS等の **古い iPad（iOS 9/10 Safari）完全 ES5 ＆ CSS フォールバック互換監査** |
| **`--cross` 追加** | **GPT-6.3 ∥ Claude 並列** | **大型改修・週次グロース戦略・看板記事の最終ゲート**（GPTの定量/論理視点と Claude Fable/Opus の構造/文体視点を同時並列実行し待ち時間を半減） |

> **原則**: コード編集と本番デプロイは原則 **Antigravity 1社に集約** し、GPT-6.3 と Claude は読み取り専用（既定）で監査・提案に徹することで競合事故をゼロにします。

---

## Step 1: 接続・認証ヘルスチェック

```bash
python3 /Users/kuwanoshinya/.gemini/相席業務改善/相席モニター/.agents/skills/gpt-review/scripts/run_gpt_review.py --doctor
```

---

## Step 2: 代表的な実行パターン

```bash
# ① 技術・境界バグ・OOM・キャッシュ同期の厳密監査（GPT-6.3 単体）
python3 /Users/kuwanoshinya/.gemini/相席業務改善/相席モニター/.agents/skills/gpt-review/scripts/run_gpt_review.py \
  --mode audit --git-diff \
  --files local_db.py moat_intelligence.py routes/portal_bp.py \
  --prompt "Fly Postgres 512MB のOOM安全性、深夜0〜5時の日跨ぎ境界、?staff_test=1 非汚染を重点監査して"

# ② 大型改修の「3社並列クロス最終監査」（GPT-6.3 audit ∥ Claude Fable 5.2 audit）
python3 /Users/kuwanoshinya/.gemini/相席業務改善/相席モニター/.agents/skills/gpt-review/scripts/run_gpt_review.py \
  --mode audit --cross --git-diff \
  --files local_db.py routes/portal_bp.py

# ③ グロースPDCAの「定量(GPT-6.3) × 定性ストーリー(Claude Fable 5.2)」並列戦略立案
python3 /Users/kuwanoshinya/.gemini/相席業務改善/相席モニター/.agents/skills/gpt-review/scripts/run_gpt_review.py \
  --mode quant --cross --fast \
  --files .agents/reports/signals_latest.json \
  --prompt "Phase 1（100〜300 PV/日突破）基準で、定量ボトルネックと読者心理の両面から必勝3手を算出して"

# ④ 看板コラムの「ファクト検算(GPT-6.3) × 脱AI推敲(Claude Fable 5.2)」同時並列ゲート
python3 /Users/kuwanoshinya/.gemini/相席業務改善/相席モニター/.agents/skills/gpt-review/scripts/run_gpt_review.py \
  --mode factcheck --cross --fast \
  --files templates/guide_example.html \
  --prompt "実測数値の整合性と、編集長くわもんの生身の語り口への推敲案を同時に出して"

# ⑤ UIスクリーンショット添付のマルチモーダル視覚監査（GPT-6.3 単体）
python3 /Users/kuwanoshinya/.gemini/相席業務改善/相席モニター/.agents/skills/gpt-review/scripts/run_gpt_review.py \
  --mode ui --fast \
  --images /tmp/screen_dark.png /tmp/screen_light.png \
  --files templates/index.html static/calm.css \
  --prompt "ファーストビューの視線誘導とダーク/ライト両モードの視認性を監査して"

# ⑥ 別リポジトリ（卓移動KDSのES5監査 / 長崎店データの定量要因分解）での利用
python3 /Users/kuwanoshinya/.gemini/相席業務改善/相席モニター/.agents/skills/gpt-review/scripts/run_gpt_review.py \
  --mode es5 --fast \
  --cwd /Users/kuwanoshinya/.gemini/antigravity/scratch/table-transfer-kds-nagasaki \
  --files app.js index.html
```

---

## Step 3: Antigravity 側での統合判断・適用・テスト

1. **単体実行時**: GPT-6.3 Astra の指摘のうち実コード・実データに合致する本質的な指摘を Antigravity が選別し、`edit_file` で反映する。
2. **`--cross` 並列実行時**:
   - **GPT-6.3 と Claude の双方が指摘した項目** → 最優先で即時修正する。
   - **片方のみが指摘した鋭い死角**（GPTの数理エッジケース、Claudeの日本語違和感など） → 実コード・規約に照らして取り込む。
   - **意見が割れた場合** → 技術・数理・パフォーマンス面は GPT-6.3、日本語表現・読者導線ストーリー面は Claude を優先し、母艦の Antigravity が最終統合して `run_ops_sentinel.py --pre-deploy`（または対象リポジトリの監査スクリプト）を通す。
