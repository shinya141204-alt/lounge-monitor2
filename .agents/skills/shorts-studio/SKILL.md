---
name: shorts-studio
description: >-
  相席ナビ（https://aiseki-navi.com）専用の脱AI・60fpsプログラマティックYouTubeショート／Reels／TikTok制作＆G0〜G9実成果物品質・商用ライセンス検閲スキル。
  ユーザーが `/shorts-studio` と入力したときや、ショート動画の新作企画・台本コンテ作成・Remotion 60fpsレンダリング・Colab A100小道具I2V素材生成・動画品質＆ライセンス監査を依頼したときに必ず有効化する。
---

# `/shorts-studio` v2 相席ナビ 60fps プログラマティック Shorts 制作スタジオ

3社AI（Google Antigravity［Gemini 4］× OpenAI Codex［GPT-6.3 Astra］× Anthropic Claude［Fable 5.2］）の2ラウンド討論で合意した **AppleミニマルUI・`-14 LUFS` 自社DSP音響・G0〜G9実成果物検閲・Fail-Closed本番公開ゲート** を強制する専用制作スキルです。

## 1. 主力フォーマット（v2 60fps）
1. **『下書き4回、返事1行』（`DraftFourTimes`・15.0秒 / 900f）**：翌朝09:12ベッド→09:58洗面台→10:41電車→12:07昼デスクの4ロケーション実写背景カット＋日本語IME予測変換バー＋既読1.25秒の `-15 LU` 無音フリーズ＋60px高コントラストオチ（「ごめん、黒ジャケットどっち？」）。
2. **『店を変えたのに、また会った』（`MetAgainReunion`・14.0秒 / 840f）**：1軒目で互いに見栄の退店言い訳（「朝イチ会議で！」「終電やばくて！」）をついた男女が、退店直後に男親指→女親指のマッチカットで同じ中央大型カード『オリエンタルラウンジ 渋谷本店（女62:男37）』をタップし、移動先で鉢合わせて両方の嘘が同時崩壊する無限ループ。
3. **『変換候補は知っている』（`ImeKnowsSecret`・8.0秒 / 480f）**：退店直後23:48のタクシーで誠実なお礼を返そうと「きょう…」と打った瞬間、学習済み予測変換第1候補に普段の下心（「今日これから家こない？」）が暴かれて1.25秒フリーズし、慌てて消して無難な返信を送る8秒高速ループ。

## 2. G0〜G9 実成果物自動品質ゲート（`validate_shorts.py`）
- **G0（TSXハードコード日本語ゼロ）**：`src/*.tsx` 内の直書き日本語をゼロ強制し、すべての表示文字列を単一情報源JSONで一元管理。
- **G1（60fps読了フレーム数理保証）**：`F_min = max(72, 24 + 12 * N_chars)`（オチは `1.3倍`、1ビート新規 `<= 26文字`、初回アクション `<= 0.8秒`）。
- **G2/G3（ブランド正式名称＆推測統計ゼロ＆全表示店舗スナップショット照合）**：`OLG`/`YATAKOI`/単体`オリエンタル`/店舗内部示唆/未検証平均値を即遮断し、`displayed_stores` 全件と `fiction_numbers` を照合。
- **G4（商用ライセンス＋SHA-256＋Python AST import検閲）**：`edge_tts` / `JVNV` / `MusicGen` / `MMAudio` / `Fish-Speech` / LINE緑UI（`#06C755`）を物理ブロックし、`preview_ok` と `release_ok` を分離。
- **G5（AACデコード後 `-14±1 LUFS`・スマホスピーカー300Hz可聴性・`-15 LU` フリーズ落差）**：出力MP4のAAC音声を直接 `ebur128` 計測（`I = -15.0〜-13.0 LUFS`, `TP <= -1.5 dBTP`, `300Hz HPF落差 <= 3.5 LU`, `フリーズ落差 >= 15 LU`）。
- **G6/G7（笑いの矛先 `butt_of_joke`・属性叩きゼロ・広告オチゼロ・非フリーズ動的比率）**。
- **G8（実Chromium DOMセーフゾーン `x=72..900, y=220..1300`・コントラスト `>= 7.0:1`・`>= 36px`・1文字孤立改行ゼロ・実MP4要素ROI SSIM `>= 0.90`）**。
- **G9（先頭/末尾10ms無音 `<= -48 dBFS`・シームレスループ接続・SHA-256署名＋本番 `shorts_release_gate.json` Fail-Closed連携）**。

## 3. ワンコマンドビルド＆G0〜G9検閲
```bash
python3 tools/remotion-shorts/build_shorts_samples.py
```
ビルド完了後、必ず人間がスマホスピーカーで2周試写し、`shorts_release_gate.json` に `status: "release_ok"`, `mp4_sha256`, `copy_sha256`, `approved_by`, `approved_at` を署名登録したものだけが自動投稿ゲートを通過します。
