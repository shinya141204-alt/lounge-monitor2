#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_shorts_samples.py (Shorts Studio v2)
`/shorts-studio` ワンコマンド制作パイプライン:
  1. 自社48kHz -14 LUFS DSP音響（FM Rhodes + 物理Foley + -15 LU フリーズ）＆ 単一情報源JSON仕様生成
  2. レンダ前 品質＆商用ライセンス＆TSXハードコード日本語ゼロ検閲（G0〜G6）
  3. TypeScript型検査 ＋ Remotion 60fps フルHD（1080x1920）レンダリング（3作品）
  4. レンダ後 実成果物MP4音響（ebur128/300Hz HPF/フリーズ落差）・Chromium実DOMセーフゾーン＆コントラスト＆ROI SSIM・ループ境界検閲（G5/G7/G8/G9）
"""

import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
VALIDATOR = REPO_ROOT / ".agents" / "skills" / "shorts-studio" / "scripts" / "validate_shorts.py"
OUT_DIR = REPO_ROOT / "static" / "reels" / "samples"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def _env() -> dict[str, str]:
    env = os.environ.copy()
    extra = [
        str(Path.home() / ".local" / "share" / "node" / "current" / "bin"),
        str(Path.home() / ".local" / "bin"),
        "/opt/homebrew/bin",
        "/usr/local/bin",
    ]
    env["PATH"] = ":".join(extra + [env.get("PATH", "")])
    return env


def main() -> int:
    env = _env()
    specs = [
        str(HERE / "episodes" / "ep_v2_draft4.json"),
        str(HERE / "episodes" / "ep_v2_met_again.json"),
        str(HERE / "episodes" / "ep_v2_ime_knows.json"),
    ]

    print("=== [1/4] Generating 48kHz -14 LUFS DSP audio & single-source episode JSONs ===")
    subprocess.run([sys.executable, str(HERE / "generate_audio_and_specs.py")], check=True, env=env)

    print("=== [2/4] Running /shorts-studio v2 Pre-Render Gates (G0-G6) ===")
    subprocess.run([sys.executable, str(VALIDATOR), "--spec", *specs], check=True, env=env)

    print("=== [3/4] Type-checking & Rendering 60fps Full-HD MP4s via Remotion ===")
    subprocess.run(["npx", "tsc", "--noEmit"], cwd=str(HERE), check=True, env=env)

    renders = [
        ("DraftFourTimes", OUT_DIR / "sample02_draft_four_times_60fps.mp4"),
        ("MetAgainReunion", OUT_DIR / "sample01_met_again_60fps.mp4"),
        ("ImeKnowsSecret", OUT_DIR / "sample03_ime_knows_secret_60fps.mp4"),
    ]
    for comp_id, out_mp4 in renders:
        print(f"  -> Rendering {comp_id} -> {out_mp4} ...")
        subprocess.run(
            [
                "npx",
                "remotion",
                "render",
                "src/index.ts",
                comp_id,
                str(out_mp4),
                "--codec=h264",
                "--crf=19",
                "--pixel-format=yuv420p",
                "--audio-bitrate=192k",
            ],
            cwd=str(HERE),
            check=True,
            env=env,
        )

    print("=== [4/4] Running /shorts-studio v2 Post-Render Real-Artifact Gates (G0-G9) ===")
    subprocess.run([sys.executable, str(VALIDATOR), "--spec", *specs, "--check-mp4"], check=True, env=env)
    print("=== ALL 3 SHORTS STUDIO V2 EPISODES RENDERED & G0-G9 VERIFIED ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())
