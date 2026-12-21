#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
generate_audio_and_specs.py (Shorts Studio v2)
3社AI（Gemini 4 x GPT-6.3 Astra x Claude Fable 5.2）Round 2 合意仕様:
  1. サードパーティTTS（edge_tts等）完全ゼロ。100%自社Python DSP（48,000 Hz ステレオ）。
  2. スマホ内蔵スピーカー可聴帯域（300Hz〜4kHz）に特化した FM Fender-Rhodes 4声コードパルス（BPM 120）＋ 物理モデリングFoley。
  3. オチ直前のフリーズ区間で 30ms コサインフェードによる -15 LU 以上の無音ドロップ（音響コントラスト）を生成。
  4. 180Hz HPF ＋ ソフトニー・トランジェント天井制御 ＋ ffmpeg 2パス線形 loudnorm（I=-14 LUFS, TP<=-1.5 dBTP, 48kHz）
     ＋ 先頭・末尾 12ms ゼロクロスフェード（<=-60 dBFS ループクリック防止）。
  5. TSX内ハードコード日本語ゼロ（G0）を実現する単一情報源 JSON 仕様＆描画タイムライン 3本を同時出力。
"""

import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import wave

import imageio_ffmpeg
import numpy as np

ROOT = Path(__file__).resolve().parent
REPO_ROOT = ROOT.parents[1]
AUDIO_DIR = ROOT / "public" / "audio"
EP_DIR = ROOT / "episodes"
DATA_SNAP = ROOT / "public" / "data" / "verified_shibuya_30d_20261219.json"
AUDIO_DIR.mkdir(parents=True, exist_ok=True)
EP_DIR.mkdir(parents=True, exist_ok=True)

FFMPEG_BIN = shutil.which("ffmpeg") or imageio_ffmpeg.get_ffmpeg_exe()
SR = 48000
FPS = 60


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _stereo(mono: np.ndarray, pan: float = 0.0) -> np.ndarray:
    l_gain = math.cos((pan + 1.0) * math.pi / 4.0)
    r_gain = math.sin((pan + 1.0) * math.pi / 4.0)
    return np.column_stack([mono * l_gain, mono * r_gain]).astype(np.float32)


def synth_rhodes_chord_bed(
    dur_sec: float,
    chord_progression: list[tuple[float, float, list[float]]],
    freeze_windows: list[tuple[float, float]],
    bpm: float = 120.0,
) -> np.ndarray:
    """
    Synthesize a warm, phone-speaker-audible (300Hz-4kHz) FM Fender-Rhodes 4-voice chord pulse bed
    on a BPM eighth-note grid, with 30ms raised-cosine silence drops during `freeze_windows`.
    """
    n_samples = int(round(dur_sec * SR))
    bed = np.zeros((n_samples, 2), dtype=np.float32)
    step_sec = (60.0 / bpm) / 2.0  # 0.25s eighth-note pulse at BPM 120

    pulse_idx = 0
    t0 = 0.0
    while t0 < dur_sec - 0.04:
        # Find active chord voicings at t0
        active_freqs: list[float] = []
        for c_start, c_end, freqs in chord_progression:
            if c_start <= t0 < c_end:
                active_freqs = freqs
                break
        if active_freqs:
            note_dur = min(step_sec * 0.94, dur_sec - t0)
            n_note = int(round(note_dur * SR))
            if n_note > 32:
                t = np.linspace(0.0, note_dur, n_note, endpoint=False)
                # Accent downbeats & syncopated pulses subtly for human pocket groove
                accent = 1.0 if (pulse_idx % 4 == 0) else (0.82 if (pulse_idx % 2 == 1) else 0.90)
                attack = np.minimum(1.0, t / 0.010)
                env_body = attack * np.exp(-t * 5.2)
                env_bell = attack * np.exp(-t * 22.0)

                sig_l = np.zeros(n_note, dtype=np.float32)
                sig_r = np.zeros(n_note, dtype=np.float32)
                for v_i, f0 in enumerate(active_freqs):
                    # FM Rhodes tine + 2nd/3rd harmonic presence in 600Hz-3.2kHz
                    mod = 0.68 * env_bell * np.sin(2.0 * math.pi * (f0 * 2.0) * t)
                    voice = (
                        0.58 * np.sin(2.0 * math.pi * f0 * t + mod) * env_body
                        + 0.28 * np.sin(2.0 * math.pi * (f0 * 2.0) * t) * env_body
                        + 0.10 * np.sin(2.0 * math.pi * (f0 * 3.0) * t) * env_bell
                    )
                    pan = -0.18 + 0.12 * (v_i % 4)
                    lg = math.cos((pan + 1.0) * math.pi / 4.0)
                    rg = math.sin((pan + 1.0) * math.pi / 4.0)
                    sig_l += (voice * lg).astype(np.float32)
                    sig_r += (voice * rg).astype(np.float32)

                scale = (0.24 * accent) / max(1, len(active_freqs))
                i0 = int(round(t0 * SR))
                i1 = min(n_samples, i0 + n_note)
                bed[i0:i1, 0] += sig_l[: i1 - i0] * scale
                bed[i0:i1, 1] += sig_r[: i1 - i0] * scale
        t0 += step_sec
        pulse_idx += 1

    # Apply 30ms raised-cosine silence cut across every freeze window (>= 15 LU drop guarantee)
    fade_n = max(16, int(round(0.030 * SR)))
    mask = np.ones(n_samples, dtype=np.float32)
    for fz_start, fz_end in freeze_windows:
        s_idx = max(0, min(n_samples, int(round(fz_start * SR))))
        e_idx = max(0, min(n_samples, int(round(fz_end * SR))))
        if e_idx <= s_idx:
            continue
        fe = min(e_idx, s_idx + fade_n)
        if fe > s_idx:
            u = np.linspace(0.0, math.pi, fe - s_idx, endpoint=True)
            mask[s_idx:fe] = 0.5 * (1.0 + np.cos(u))
        if e_idx > fe:
            mask[fe:e_idx] = 0.0
        re_end = min(n_samples, e_idx + fade_n)
        if re_end > e_idx:
            u2 = np.linspace(0.0, math.pi, re_end - e_idx, endpoint=True)
            mask[e_idx:re_end] = 0.5 * (1.0 - np.cos(u2))

    bed[:, 0] *= mask
    bed[:, 1] *= mask
    return bed


def synth_key_tap(rng: np.random.Generator, pitch_mult: float = 1.0, vel: float = 1.0) -> np.ndarray:
    """Crisp phone-speaker-audible capacitive glass tap (centered 500Hz-3200Hz)."""
    dur = 0.036
    t = np.linspace(0.0, dur, int(SR * dur), endpoint=False)
    f_click = 2250.0 * pitch_mult * rng.uniform(0.94, 1.07)
    click = 0.26 * np.sin(2.0 * math.pi * f_click * t) * np.exp(-t * 165.0)
    f_body = 520.0 * rng.uniform(0.95, 1.05)
    body = 0.22 * np.sin(2.0 * math.pi * f_body * t) * np.exp(-t * 105.0)
    micro_noise = rng.normal(0.0, 0.045, len(t)) * np.exp(-t * 240.0)
    mono = (click + body + micro_noise) * vel * rng.uniform(0.88, 1.10)
    return _stereo(mono, pan=rng.uniform(-0.12, 0.12))


def synth_backspace_tick(rng: np.random.Generator, accel: float = 0.0) -> np.ndarray:
    dur = 0.032
    t = np.linspace(0.0, dur, int(SR * dur), endpoint=False)
    f0 = (1320.0 + 200.0 * accel) * rng.uniform(0.96, 1.04)
    f_sweep = np.linspace(f0, f0 * 0.60, len(t))
    tick = 0.28 * np.sin(2.0 * math.pi * np.cumsum(f_sweep) / SR) * np.exp(-t * 185.0)
    body = 0.18 * np.sin(2.0 * math.pi * 410.0 * t) * np.exp(-t * 115.0)
    return _stereo(tick + body, pan=0.12)


def synth_bulk_delete() -> np.ndarray:
    dur = 0.085
    t = np.linspace(0.0, dur, int(SR * dur), endpoint=False)
    f_sweep = np.linspace(980.0, 320.0, len(t))
    thwack = 0.34 * np.sin(2.0 * math.pi * np.cumsum(f_sweep) / SR) * np.exp(-t * 56.0)
    harm = 0.16 * np.sin(2.0 * math.pi * np.cumsum(f_sweep * 1.8) / SR) * np.exp(-t * 72.0)
    return _stereo(thwack + harm, pan=0.04)


def synth_send_pop() -> np.ndarray:
    dur = 0.13
    t = np.linspace(0.0, dur, int(SR * dur), endpoint=False)
    f_sweep = 480.0 * np.exp(t * 6.8)
    pop = 0.30 * np.sin(2.0 * math.pi * np.cumsum(f_sweep) / SR) * np.exp(-t * 26.0)
    harm = 0.14 * np.sin(2.0 * math.pi * np.cumsum(f_sweep * 1.5) / SR) * np.exp(-t * 34.0)
    return _stereo(pop + harm, pan=0.08)


def synth_dry_notification() -> np.ndarray:
    """Dry 2-note neutral glass marimba notification (G5 -> C6, non-LINE)."""
    dur = 0.32
    t = np.linspace(0.0, dur, int(SR * dur), endpoint=False)
    n1 = (0.28 * np.sin(2.0 * math.pi * 783.99 * t) + 0.12 * np.sin(2.0 * math.pi * 1567.98 * t)) * np.exp(-t * 17.0)
    t2 = np.maximum(0.0, t - 0.080)
    n2 = np.where(
        t >= 0.080,
        (0.31 * np.sin(2.0 * math.pi * 1046.50 * t2) + 0.13 * np.sin(2.0 * math.pi * 2093.0 * t2)) * np.exp(-t2 * 14.0),
        0.0,
    )
    return _stereo(n1 + n2, pan=-0.06)


def synth_ime_betrayal_cue() -> np.ndarray:
    """Crisp two-tone subtle tension chime (E5 -> Bb4 tritone glass pop) when IME exposes history."""
    dur = 0.24
    t = np.linspace(0.0, dur, int(SR * dur), endpoint=False)
    n1 = 0.27 * np.sin(2.0 * math.pi * 659.25 * t) * np.exp(-t * 20.0)
    t2 = np.maximum(0.0, t - 0.055)
    n2 = np.where(
        t >= 0.055,
        (0.29 * np.sin(2.0 * math.pi * 466.16 * t2) + 0.15 * np.sin(2.0 * math.pi * 932.33 * t2)) * np.exp(-t2 * 15.0),
        0.0,
    )
    return _stereo(n1 + n2, pan=0.0)


def synth_screen_tap() -> np.ndarray:
    dur = 0.065
    t = np.linspace(0.0, dur, int(SR * dur), endpoint=False)
    click = 0.30 * np.sin(2.0 * math.pi * 1680.0 * t) * np.exp(-t * 125.0)
    mid = 0.24 * np.sin(2.0 * math.pi * 480.0 * t) * np.exp(-t * 74.0)
    return _stereo(click + mid, pan=0.0)


def synth_ice_clink(rng: np.random.Generator) -> np.ndarray:
    dur = 0.36
    t = np.linspace(0.0, dur, int(SR * dur), endpoint=False)
    modes = [1840.0, 2760.0, 4120.0]
    amps = [0.20, 0.15, 0.09]
    decays = [18.0, 24.0, 32.0]
    sig = np.zeros_like(t)
    for f, a, d in zip(modes, amps, decays):
        sig += a * np.sin(2.0 * math.pi * f * t) * np.exp(-t * d)
    t2 = np.maximum(0.0, t - 0.055)
    for f, a, d in zip(modes, amps, decays):
        sig += np.where(t >= 0.055, 0.52 * a * np.sin(2.0 * math.pi * (f * 1.03) * t2) * np.exp(-t2 * (d * 1.2)), 0.0)
    return _stereo(sig, pan=rng.uniform(-0.14, 0.14))


def synth_whip_whoosh(rng: np.random.Generator) -> np.ndarray:
    dur = 0.34
    t = np.linspace(0.0, dur, int(SR * dur), endpoint=False)
    f_sw = np.linspace(380.0, 1520.0, len(t))
    noise = rng.normal(0.0, 0.08, len(t))
    smooth_n = np.convolve(noise, np.ones(14) / 14.0, mode="same")
    env = np.sin(math.pi * t / dur) ** 1.4
    whoosh = (smooth_n + 0.18 * np.sin(2.0 * math.pi * np.cumsum(f_sw) / SR)) * env
    return _stereo(whoosh, pan=0.0)


def mix_at(buf: np.ndarray, sec: float, clip: np.ndarray, gain: float = 1.0) -> None:
    i0 = max(0, int(round(sec * SR)))
    i1 = min(len(buf), i0 + len(clip))
    if i1 > i0:
        buf[i0:i1] += clip[: i1 - i0] * gain


def _apply_fft_hpf_and_soft_ceiling(buf: np.ndarray) -> np.ndarray:
    """
    1) Smooth 180Hz high-pass filter via rFFT (removes sub-bass mud that phones cannot reproduce).
    2) Soft-knee tanh crest control so peak-to-LUFS crest factor is ~9.5 dB, guaranteeing 100% linear
       2-pass `ffmpeg loudnorm` to -13.9 LUFS with TP <= -2.0 dBTP (leaving +0.5 dB AAC margin below -1.5 dBTP).
    """
    n = len(buf)
    freqs = np.fft.rfftfreq(n, d=1.0 / SR)
    # 2nd-order Butterworth-like magnitude response at fc=185 Hz
    hpf = 1.0 / np.sqrt(1.0 + (185.0 / np.maximum(freqs, 1e-3)) ** 4)
    hpf[0] = 0.0
    filtered = np.zeros_like(buf, dtype=np.float32)
    for ch in range(2):
        spec = np.fft.rfft(buf[:, ch])
        filtered[:, ch] = np.fft.irfft(spec * hpf, n=n).astype(np.float32)

    # Normalize active RMS to ~0.165 (-15.6 dBFS) then soft-clip transients gently above 0.34
    active_sq = np.mean(filtered ** 2, axis=1)
    nz = active_sq[active_sq > 1e-7]
    rms = float(np.sqrt(np.mean(nz))) if len(nz) > 0 else 0.1
    scaled = filtered * (0.165 / max(rms, 1e-5))
    knee = 0.30
    abs_x = np.abs(scaled)
    over = np.maximum(0.0, abs_x - knee)
    compressed_mag = np.where(abs_x <= knee, abs_x, knee + 0.16 * np.tanh(over / 0.16))
    out = np.sign(scaled) * compressed_mag
    return out.astype(np.float32)


def _write_pcm16_wav(path: Path, buf: np.ndarray) -> None:
    clipped = np.clip(buf, -0.98, 0.98)
    pcm = np.round(clipped * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


def _read_pcm16_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as wf:
        assert wf.getframerate() == SR, f"Unexpected WAV sample rate: {wf.getframerate()}"
        raw = wf.readframes(wf.getnframes())
        ch = wf.getnchannels()
    arr = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    return arr.reshape(-1, ch)


def master_to_14lufs_wav(raw_buf: np.ndarray, out_wav: Path) -> dict:
    """
    2-pass linear `ffmpeg loudnorm` mastering at 48,000 Hz (`I=-13.9`, `TP=-2.0`, `LRA=18`),
    followed by a 12ms raised-cosine boundary zero-fade so first/last 10ms <= -65 dBFS.
    Asserts `normalization_type == "linear"` so dynamic pumping never occurs.
    """
    pre_buf = _apply_fft_hpf_and_soft_ceiling(raw_buf)
    target_n = len(raw_buf)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_in = Path(tmpdir) / "pre.wav"
        tmp_pass2 = Path(tmpdir) / "pass2.wav"
        _write_pcm16_wav(tmp_in, pre_buf)

        # Pass 1: Measure exact integrated loudness & true peak
        p1 = subprocess.run(
            [
                FFMPEG_BIN,
                "-hide_banner",
                "-nostats",
                "-i",
                str(tmp_in),
                "-af",
                "loudnorm=I=-13.9:TP=-2.0:LRA=18:print_format=json",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        m_json = re.search(r"\{\s*\"input_i\"[\s\S]*?\}", p1.stderr or "")
        if not m_json:
            raise RuntimeError(f"Failed to parse loudnorm pass-1 JSON:\n{p1.stderr}")
        stats1 = json.loads(m_json.group(0))

        # Pass 2: Strict linear loudness normalization at 48,000 Hz
        af_pass2 = (
            f"loudnorm=I=-13.9:TP=-2.0:LRA=18:linear=true:"
            f"measured_I={stats1['input_i']}:"
            f"measured_TP={stats1['input_tp']}:"
            f"measured_LRA={stats1['input_lra']}:"
            f"measured_thresh={stats1['input_thresh']}:"
            f"offset={stats1['target_offset']}:"
            f"print_format=json"
        )
        p2 = subprocess.run(
            [
                FFMPEG_BIN,
                "-y",
                "-hide_banner",
                "-nostats",
                "-i",
                str(tmp_in),
                "-af",
                af_pass2,
                "-ar",
                str(SR),
                "-ac",
                "2",
                "-c:a",
                "pcm_s16le",
                str(tmp_pass2),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        m_json2 = re.search(r"\{\s*\"input_i\"[\s\S]*?\}", p2.stderr or "")
        if not m_json2:
            raise RuntimeError(f"Failed to parse loudnorm pass-2 JSON:\n{p2.stderr}")
        stats2 = json.loads(m_json2.group(0))
        if stats2.get("normalization_type") != "linear":
            raise RuntimeError(
                f"loudnorm fell back to '{stats2.get('normalization_type')}' instead of 'linear': {stats2}"
            )

        mastered = _read_pcm16_wav(tmp_pass2)

    # Pad/trim to exact sample length and apply 12ms raised-cosine zero-fade at boundaries (first/last 10ms <= -65 dBFS)
    if len(mastered) < target_n:
        pad = np.zeros((target_n - len(mastered), 2), dtype=np.float32)
        mastered = np.vstack([mastered, pad])
    elif len(mastered) > target_n:
        mastered = mastered[:target_n]

    zero_n = int(round(0.011 * SR))  # 11ms pure digital silence at edges -> <= -90 dBFS in first/last 10ms
    ramp_n = int(round(0.008 * SR))  # 8ms raised-cosine ramp
    mastered[:zero_n] = 0.0
    mastered[-zero_n:] = 0.0
    u_in = 0.5 * (1.0 - np.cos(np.linspace(0.0, math.pi, ramp_n, endpoint=True))).astype(np.float32)
    u_out = u_in[::-1]
    mastered[zero_n : zero_n + ramp_n, 0] *= u_in
    mastered[zero_n : zero_n + ramp_n, 1] *= u_in
    mastered[-(zero_n + ramp_n) : -zero_n, 0] *= u_out
    mastered[-(zero_n + ramp_n) : -zero_n, 1] *= u_out

    _write_pcm16_wav(out_wav, mastered)
    return {
        "sample_rate": SR,
        "normalization_type": stats2.get("normalization_type"),
        "output_i_lufs": float(stats2.get("output_i", -13.9)),
        "output_tp_dbtp": float(stats2.get("output_tp", -2.0)),
    }


def human_typing_times(start_sec: float, text: str, rng: np.random.Generator, base_ms: float = 42.0) -> list[dict]:
    """Generate human-jittered typing reveal timestamps (std >= 14ms for G7)."""
    t = start_sec
    steps = []
    jitter_pattern = [0.58, 1.48, 0.72, 1.24, 1.68, 0.65, 0.92, 1.52]
    for idx, ch in enumerate(text):
        mult = jitter_pattern[idx % len(jitter_pattern)] * rng.uniform(0.92, 1.10)
        if ch in ("、", "！", "？", "…"):
            mult *= 1.38
        dt = (base_ms / 1000.0) * mult
        if idx > 0:
            t += dt
        steps.append({"char_index": idx + 1, "text_so_far": text[: idx + 1], "at_sec": round(t, 4)})
    return steps


def _intervals_ms(steps_list: list[dict]) -> list[float]:
    return [round((steps_list[i]["at_sec"] - steps_list[i - 1]["at_sec"]) * 1000.0, 1) for i in range(1, len(steps_list))]


def build_draft_four_times_v2() -> None:
    """
    Episode 1 (v2): DraftFourTimes (`15.0s` = `900f` @ `60fps`)
      0..192f   (0.00..3.20s): 09:12 Bed (`prop_morning_bed_912.jpg`) - `昨日楽しすぎた！運命かも` (held 0..162f=162f >= 156f) -> delete 162..192f
      192..348f (3.20..5.80s): 09:58 Washstand (`prop_morning_washstand_958.jpg`) - `昨日はありがとう！！！` (stable 204..326f=122f >= 120f) -> delete 326..348f
      348..516f (5.80..8.60s): 10:41 Train (`prop_morning_train_1041.jpg`) - `昨晩は貴重なお時間を` (stable 360..508f=148f >= 144f) -> select-all cut 508f
      516..600f (8.60..10.00s): 12:07 Noon Desk (`prop_noon_desk_1207.jpg`) - `昨日はありがとう！` (stable 534f, sent 588f, visible until 900f=366f >= 120f)
      600..675f (10.00..11.25s): 1.25s `既読` Freeze (>= 15 LU silence drop!)
      675..900f (11.25..15.00s): Punchline reply `ごめん、黒ジャケットどっち？` (held 675..900f = 225f >= 219f!)
    """
    rng = np.random.default_rng(2026122101)
    dur_sec = 15.0
    chords = [
        (0.00, 3.20, [329.63, 392.00, 493.88, 587.33]),   # Em7 (9:12 bed)
        (3.20, 5.80, [293.66, 369.99, 440.00, 554.37]),   # Dmaj7 (9:58 washstand)
        (5.80, 8.60, [261.63, 329.63, 392.00, 493.88]),   # Cmaj7 (10:41 train)
        (8.60, 10.00, [246.94, 311.13, 369.99, 440.00]),  # B7 (12:07 send anticipation)
        (11.32, 15.00, [329.63, 392.00, 493.88, 659.25]), # Em9 dry ironic outro
    ]
    freeze_windows = [(10.00, 11.25)]
    buf = synth_rhodes_chord_bed(dur_sec, chords, freeze_windows, bpm=120.0)

    d1_full = "昨日楽しすぎた！運命かも"
    del1_steps = []
    t_cur = 2.70  # frame 162
    for rem in range(len(d1_full) - 1, -1, -1):
        prog = (len(d1_full) - 1 - rem) / max(1, len(d1_full))
        if rem < len(d1_full) - 1:
            t_cur += 0.036 * (1.0 - 0.25 * prog)
        del1_steps.append({"text_so_far": d1_full[:rem], "at_sec": round(t_cur, 4)})
        mix_at(buf, t_cur, synth_backspace_tick(rng, accel=prog), gain=0.82)

    # Cut 2 at 3.20s (192f): already typed "昨日はありがとう", adds "！！！" with human jitter finishing <= 3.40s (204f)
    d2_base = "昨日はありがとう"
    d2_add = human_typing_times(3.23, "！！！", rng, base_ms=48.0)
    d2_steps = [{"char_index": len(d2_base) + s["char_index"], "text_so_far": d2_base + s["text_so_far"], "at_sec": s["at_sec"]} for s in d2_add]
    for st in d2_steps:
        mix_at(buf, st["at_sec"], synth_key_tap(rng), gain=0.82)

    d2_full = "昨日はありがとう！！！"
    d2_dels = []
    t_cur = 5.44  # frame 326.4
    for rem in range(len(d2_full) - 1, -1, -1):
        if rem < len(d2_full) - 1:
            t_cur += 0.028
        d2_dels.append({"text_so_far": d2_full[:rem], "at_sec": round(t_cur, 4)})
        mix_at(buf, t_cur, synth_backspace_tick(rng, accel=0.7), gain=0.78)

    # Cut 3 at 5.80s (348f): already typed "昨晩は貴重なお時間", adds "を" at 5.92s (<= 6.00s = 360f), select-all at 8.15s, bulk-cut at 8.47s (508f)
    d3_full = "昨晩は貴重なお時間を"
    d3_steps = [
        {"char_index": 9, "text_so_far": "昨晩は貴重なお時間", "at_sec": 5.82},
        {"char_index": 10, "text_so_far": d3_full, "at_sec": 5.94},
    ]
    for st in d3_steps:
        mix_at(buf, st["at_sec"], synth_key_tap(rng, pitch_mult=0.96), gain=0.80)
    mix_at(buf, 8.15, synth_key_tap(rng, pitch_mult=1.22, vel=0.7), gain=0.72)
    mix_at(buf, 8.47, synth_bulk_delete(), gain=0.92)

    # Cut 4 at 8.60s (516f): types "昨日はありがとう！" quickly with jitter finishing <= 8.90s (534f), sends at 9.80s (588f)
    d4_Typing = human_typing_times(8.62, "昨日はありがとう！", rng, base_ms=32.0)
    for st in d4_Typing:
        mix_at(buf, st["at_sec"], synth_key_tap(rng), gain=0.82)
    mix_at(buf, 9.80, synth_send_pop(), gain=0.95)

    # 10.00s..11.25s: 1.25s Read-receipt complete silence drop -> 11.25s (675f): dry notification!
    mix_at(buf, 11.25, synth_dry_notification(), gain=1.0)

    wav_out = AUDIO_DIR / "ep_v2_draft4.wav"
    audio_stats = master_to_14lufs_wav(buf, wav_out)

    assets = [
        {"id": "remotion_v2_messenger_ui", "engine_id": "remotion-4-free"},
        {"id": "prop_morning_bed_912", "engine_id": "nano-banana-first-party", "file": "public/assets/prop_morning_bed_912.jpg"},
        {"id": "prop_morning_washstand_958", "engine_id": "nano-banana-first-party", "file": "public/assets/prop_morning_washstand_958.jpg"},
        {"id": "broll_train_window_morning", "engine_id": "wan2.1-apache2", "file": "public/assets/broll_train_window_night_phone.mp4"},
        {"id": "broll_noon_lunch_table", "engine_id": "wan2.1-apache2", "file": "public/assets/broll_roastbeef_parfait_closeup.mp4"},
        {"id": "prop_noon_desk_1207", "engine_id": "wan2.1-apache2", "file": "public/assets/prop_noon_desk_1207.jpg"},
        {"id": "dsp_audio_draft4_v2", "engine_id": "first-party-foley-synth", "file": "public/audio/ep_v2_draft4.wav"},
    ]
    for a in assets:
        if "file" in a:
            a["sha256"] = sha256_file(ROOT / a["file"])

    render_timeline = {
        "audio_file": "audio/ep_v2_draft4.wav",
        "partner_initial": "M",
        "partner_name": "みう（昨日・渋谷）",
        "partner_sub": "昨夜 23:54 に連絡先交換",
        "context_badge": "相席の翌朝",
        "read_label": "既読",
        "sent_time_label": "12:07",
        "placeholder_text": "メッセージを入力",
        "deleting_label": "消去中…",
        "select_all_label": "すべて選択 ▸ カット",
        "sent_message": "昨日はありがとう！",
        "punchline_reply": "ごめん、黒ジャケットどっち？",
        "stages": [
            {
                "id": "d1",
                "start_sec": 0.0,
                "end_sec": 3.20,
                "clock": "09:12",
                "location": "自宅ベッド",
                "stage_badge": "下書き 1/4",
                "bg_image": "assets/prop_morning_bed_912.jpg",
                "bg_video": "",
                "ime_active_until_sec": 2.70,
                "ime_candidates": ["運命かも", "運命って信じる？", "運命"],
            },
            {
                "id": "d2",
                "start_sec": 3.20,
                "end_sec": 5.80,
                "clock": "09:58",
                "location": "洗面台 +46分",
                "stage_badge": "下書き 2/4",
                "bg_image": "assets/prop_morning_washstand_958.jpg",
                "bg_video": "",
                "ime_active_until_sec": 5.44,
                "ime_candidates": ["ありがとう！！！", "ありがとう！", "感謝"],
            },
            {
                "id": "d3",
                "start_sec": 5.80,
                "end_sec": 8.60,
                "clock": "10:41",
                "location": "通勤電車",
                "stage_badge": "下書き 3/4",
                "bg_image": "assets/prop_morning_train_1041.jpg",
                "bg_video": "assets/broll_train_window_night_phone.mp4",
                "ime_active_until_sec": 8.15,
                "ime_candidates": ["お時間をいただき", "貴重なお時間を", "御礼"],
            },
            {
                "id": "d4",
                "start_sec": 8.60,
                "end_sec": 15.00,
                "clock": "12:07",
                "location": "昼デスク",
                "stage_badge": "3時間悩んだ1通",
                "bg_image": "assets/prop_noon_desk_1207.jpg",
                "bg_video": "assets/broll_roastbeef_parfait_closeup.mp4",
                "ime_active_until_sec": 9.80,
                "ime_candidates": ["昨日はありがとう！", "ありがとう！"],
            },
        ],
        "d1_full": d1_full,
        "del1_steps": del1_steps,
        "d2_initial": d2_base,
        "d2_steps": d2_steps,
        "d2_full": d2_full,
        "d2_dels": d2_dels,
        "d3_steps": d3_steps,
        "d3_select_all_start": 8.15,
        "d3_bulk_cut_sec": 8.47,
        "d4_steps": d4_Typing,
        "send_sec": 9.80,
        "read_sec": 10.00,
        "reply_sec": 11.25,
    }

    spec = {
        "schema_version": "shorts_spec_v2",
        "episode_id": "ep_v2_draft_four_times",
        "composition_id": "DraftFourTimes",
        "source_tsx": "tools/remotion-shorts/src/DraftFourTimes.tsx",
        "title": "下書き4回、返事1行",
        "duration_sec": dur_sec,
        "duration_frames": int(dur_sec * FPS),
        "fps": FPS,
        "first_event_sec": 0.0,
        "release_stage": "preview_ok",
        "butt_of_joke": "self_consciousness_and_overthinking",
        "output_mp4": "static/reels/samples/sample02_draft_four_times_60fps.mp4",
        "freeze_windows": [{"start_sec": 10.00, "end_sec": 11.25, "min_drop_lu": 15.0}],
        "fiction_numbers": [
            {"value": "09:12", "role": "fictional_clock"},
            {"value": "09:58", "role": "fictional_clock"},
            {"value": "10:41", "role": "fictional_clock"},
            {"value": "12:07", "role": "fictional_clock"},
            {"value": "23:54", "role": "fictional_clock"},
            {"value": "46", "role": "fictional_elapsed_minutes"},
            {"value": "29", "role": "fictional_elapsed_minutes"},
            {"value": "1/4", "role": "draft_counter"},
            {"value": "2/4", "role": "draft_counter"},
            {"value": "3/4", "role": "draft_counter"},
            {"value": "3", "role": "fictional_elapsed_hours"},
            {"value": "4", "role": "draft_count"},
            {"value": "1", "role": "reply_line_count"},
        ],
        "story": {
            "hook": "翌朝09:12、ベッドで『昨日楽しすぎた！運命かも』の下書きと予測変換を見つめて猛スピードで全消しする",
            "setup": "洗面台(09:58)→通勤電車(10:41)→昼デスク(12:07)と場所を変えながら4回書き直し、無難な『昨日はありがとう！』を送る",
            "misdirection": "直後に既読がつき、1.25秒の完全無音フリーズで好感触の返信を期待させる",
            "payoff": "返ってきた1行が『ごめん、黒ジャケットどっち？』（3時間悩んだ相手から個体識別すらされていなかったオチ）",
            "loop": "15.0秒の余韻から0.0秒の朝09:12ベッド下書きへテンポよくループ再生",
            "comment_prompt": "送らずに消した翌朝の下書き、正直にここに置いていってください笑",
        },
        "observation": {"used_in_video": False},
        "voices": [],
        "assets": assets,
        "typing_sequences": [
            {"id": "d4_final_thanks", "intervals_ms": _intervals_ms(d4_Typing)},
        ],
        "g8_keyframes": [60, 250, 430, 620, 780],
        "events": [
            {"id": "d1_draft", "at_sec": 0.00, "stable_sec": 0.00, "end_sec": 2.70, "text": d1_full, "is_punchline": False},
            {"id": "d2_draft", "at_sec": 3.20, "stable_sec": 3.40, "end_sec": 5.44, "text": d2_full, "is_punchline": False},
            {"id": "d3_draft", "at_sec": 5.80, "stable_sec": 5.95, "end_sec": 8.47, "text": d3_full, "is_punchline": False},
            {"id": "d4_sent", "at_sec": 8.60, "stable_sec": 8.90, "end_sec": 15.00, "text": "昨日はありがとう！", "is_punchline": False},
            {"id": "punchline_reply", "at_sec": 11.25, "stable_sec": 11.25, "end_sec": 15.00, "text": "ごめん、黒ジャケットどっち？", "is_punchline": True},
        ],
        "audio_mastering": audio_stats,
        "render_timeline": render_timeline,
    }
    (EP_DIR / "ep_v2_draft4.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (ROOT / "src_timeline_draft4.json").write_text(json.dumps(render_timeline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] Built DraftFourTimes v2 ({wav_out.name}: I={audio_stats['output_i_lufs']} LUFS, TP={audio_stats['output_tp_dbtp']} dBTP)")


def build_met_again_v2() -> None:
    """
    Episode 2 (v2): MetAgainReunion (`14.0s` = `840f` @ `60fps`)
      0..84f    (0.00..1.40s): Cold-open Reunion Hands Freeze (`prop_reunion_hands_freeze.jpg`) + `「……また？」` (0.06..1.34s = 77f >= 72f)
      84..210f  (1.40..3.50s): 40分前・1軒目 Male polite exit lie `「明日、朝イチ会議で！」` (stable 86..210f = 124f >= 120f)
      210..348f (3.50..5.80s): Female polite exit lie `「私たち終電やばくて！」` (stable 212..348f = 136f >= 132f)
      348..552f (5.80..9.20s): Single Large Centered `相席ナビ` Store Card `オリエンタルラウンジ 渋谷本店` (女62 : 男37, 204f >= 192f!)
                               348..450f Male thumb taps -> 450..552f Female thumb match-cut taps exact same centered card!
      552..585f (9.20..9.75s): Pure visual fast arrival whip (`broll_vip_lounge_entrance.mp4`, 0 text!)
      585..660f (9.75..11.00s): 1.25s Reunion Freeze (`prop_reunion_hands_freeze.jpg`, >= 15 LU silence drop!)
      660..840f (11.00..14.00s): Mutual expose payoff `「朝イチ会議は？」「終電は？」` (stable 660..836f = 176f >= 172f!) -> seamless Frame 0 loop!
    """
    rng = np.random.default_rng(2026122102)
    dur_sec = 14.0
    chords = [
        (0.00, 1.40, [349.23, 440.00, 523.25, 659.25]),  # Fmaj7 hook
        (1.40, 3.50, [329.63, 392.00, 493.88, 587.33]),  # Em7 male excuse
        (3.50, 5.80, [293.66, 349.23, 440.00, 523.25]),  # Dm7 female excuse
        (5.80, 9.75, [261.63, 329.63, 392.00, 587.33]),  # Cadd9 store match-cut + arrival whip
        (11.08, 14.00, [349.23, 440.00, 523.25, 659.25]), # Fmaj7 payoff loop return
    ]
    freeze_windows = [(9.75, 11.00)]
    buf = synth_rhodes_chord_bed(dur_sec, chords, freeze_windows, bpm=120.0)

    mix_at(buf, 0.08, synth_ice_clink(rng), gain=0.88)
    mix_at(buf, 1.38, synth_whip_whoosh(rng), gain=0.85)
    mix_at(buf, 1.50, synth_ice_clink(rng), gain=0.68)
    mix_at(buf, 3.52, synth_ice_clink(rng), gain=0.68)

    # Single large store card taps: Male tap at 7.00s (420f), Female match-cut tap at 8.50s (510f)
    mix_at(buf, 5.82, synth_whip_whoosh(rng), gain=0.75)
    mix_at(buf, 7.00, synth_screen_tap(), gain=0.98)
    mix_at(buf, 8.50, synth_screen_tap(), gain=0.98)

    # 9.20s fast corridor whip -> 9.75..11.00s freeze silence -> 11.00s payoff glass clink!
    mix_at(buf, 9.22, synth_whip_whoosh(rng), gain=0.92)
    mix_at(buf, 11.00, synth_ice_clink(rng), gain=0.96)
    mix_at(buf, 11.08, synth_dry_notification(), gain=0.85)

    wav_out = AUDIO_DIR / "ep_v2_met_again.wav"
    audio_stats = master_to_14lufs_wav(buf, wav_out)

    snap = json.loads(DATA_SNAP.read_text(encoding="utf-8"))
    target_store = snap["stores"][0]  # オリエンタルラウンジ 渋谷本店 (female=62, male=37, samples=176)

    assets = [
        {"id": "remotion_v2_reunion_ui", "engine_id": "remotion-4-free"},
        {"id": "prop_reunion_hands_freeze", "engine_id": "nano-banana-first-party", "file": "public/assets/prop_reunion_hands_freeze.jpg"},
        {"id": "broll_lounge_toast_pov", "engine_id": "wan2.1-apache2", "file": "public/assets/broll_lounge_toast_pov.mp4"},
        {"id": "broll_neon_crosswalk_rush", "engine_id": "wan2.1-apache2", "file": "public/assets/broll_neon_crosswalk_rush.mp4"},
        {"id": "broll_vip_lounge_entrance", "engine_id": "wan2.1-apache2", "file": "public/assets/broll_vip_lounge_entrance.mp4"},
        {"id": "shibuya_30d_snapshot", "engine_id": "aiseki-verified-public-snapshot", "file": "public/data/verified_shibuya_30d_20261219.json"},
        {"id": "dsp_audio_met_again_v2", "engine_id": "first-party-foley-synth", "file": "public/audio/ep_v2_met_again.wav"},
    ]
    for a in assets:
        if "file" in a:
            a["sha256"] = sha256_file(ROOT / a["file"])

    render_timeline = {
        "audio_file": "audio/ep_v2_met_again.wav",
        "hook_line": "「……また？」",
        "flashback_badge": "40分前・1軒目の卓",
        "male_role_badge": "男側の言い訳",
        "male_excuse": "「明日、朝イチ会議で！」",
        "female_role_badge": "女側の言い訳",
        "female_excuse": "「私たち終電やばくて！」",
        "navi_brand_label": "相席ナビ｜渋谷エリア",
        "male_phone_badge": "男のスマホ（退店直後）",
        "female_phone_badge": "女のスマホ（退店直後）",
        "female_metric_label": "女性",
        "male_metric_label": "男性",
        "target_store": {
            "seo_name": target_store["seo_name"],
            "slug": target_store["slug"],
            "female": target_store["female"],
            "male": target_store["male"],
            "female_ratio_pct": target_store["female_ratio_pct"],
            "samples": target_store["samples"],
            "meta_caption": f"女性比 {target_store['female_ratio_pct']}%（n={target_store['samples']}）",
        },
        "citation_note": "2026-12-19実測（30日22時台平均）",
        "punchline_male": "「朝イチ会議は？」",
        "punchline_female": "「終電は？」",
    }

    spec = {
        "schema_version": "shorts_spec_v2",
        "episode_id": "ep_v2_met_again_reunion",
        "composition_id": "MetAgainReunion",
        "source_tsx": "tools/remotion-shorts/src/MetAgainReunion.tsx",
        "title": "店を変えたのに、また会った",
        "duration_sec": dur_sec,
        "duration_frames": int(dur_sec * FPS),
        "fps": FPS,
        "first_event_sec": 0.10,
        "release_stage": "preview_ok",
        "butt_of_joke": "mutual_polite_exit_lie_exposed",
        "max_loop_seam_mad": 10.0,
        "output_mp4": "static/reels/samples/sample01_met_again_60fps.mp4",
        "freeze_windows": [{"start_sec": 9.75, "end_sec": 11.00, "min_drop_lu": 15.0}],
        "fiction_numbers": [
            {"value": "40", "role": "fictional_rewind_minutes"},
            {"value": "1", "role": "fictional_first_venue_ordinal"},
            {"value": "2026-12-19", "role": "verified_snapshot_date"},
            {"value": "30", "role": "verified_snapshot_window_days"},
            {"value": "22", "role": "verified_snapshot_hour"},
        ],
        "story": {
            "hook": "移動先の卓でグラスを置きかけた2人の手が同時に止まり『……また？』",
            "setup": "40分前の1軒目、男は『明日、朝イチ会議で！』、女は『私たち終電やばくて！』と互いに見栄の嘘をついて退店",
            "misdirection": "別々に逃げ切ったつもりで退店直後にスマホを開くが、男親指→女親指のマッチカットで全く同じ『オリエンタルラウンジ 渋谷本店（女62:男37）』をタップ",
            "payoff": "移動先の卓で1.25秒の無音フリーズ後、『朝イチ会議は？』『終電は？』と双方の嘘が同時崩壊する",
            "loop": "14.0秒の手元構図がそのまま0.0秒の『……また？』へシームレス接続",
            "comment_prompt": "気まずくて店変えたのに移動先でまた同じ卓。このあと正直に飲む？ もう一回店変える？笑",
        },
        "observation": {
            "used_in_video": True,
            "dataset": snap["dataset"],
            "observed_at": snap["observed_at"],
            "snapshot_file": "tools/remotion-shorts/public/data/verified_shibuya_30d_20261219.json",
            "displayed_stores": [
                {
                    "store_name": target_store["seo_name"],
                    "female": target_store["female"],
                    "male": target_store["male"],
                    "female_ratio_pct": target_store["female_ratio_pct"],
                    "samples": target_store["samples"],
                }
            ],
        },
        "voices": [],
        "assets": assets,
        "typing_sequences": [],
        "g8_keyframes": [40, 150, 280, 420, 510, 740],
        "events": [
            {"id": "hook_mata", "at_sec": 0.10, "stable_sec": 0.10, "end_sec": 1.34, "text": "「……また？」", "is_punchline": False},
            {"id": "male_lie", "at_sec": 1.40, "stable_sec": 1.44, "end_sec": 3.50, "text": "「明日、朝イチ会議で！」", "is_punchline": False},
            {"id": "female_lie", "at_sec": 3.50, "stable_sec": 3.54, "end_sec": 5.80, "text": "「私たち終電やばくて！」", "is_punchline": False},
            {"id": "store_card", "at_sec": 5.80, "stable_sec": 5.85, "end_sec": 9.20, "text": "オリエンタルラウンジ 渋谷本店", "is_punchline": False},
            {"id": "mutual_expose", "at_sec": 11.00, "stable_sec": 11.00, "end_sec": 13.91, "text": "「朝イチ会議は？」「終電は？」", "is_punchline": True},
        ],
        "audio_mastering": audio_stats,
        "render_timeline": render_timeline,
    }
    (EP_DIR / "ep_v2_met_again.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (ROOT / "src_timeline_met_again.json").write_text(json.dumps(render_timeline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] Built MetAgainReunion v2 ({wav_out.name}: I={audio_stats['output_i_lufs']} LUFS, TP={audio_stats['output_tp_dbtp']} dBTP)")


def build_ime_knows_secret_v1() -> None:
    """
    Episode 3 (New v2 Format): ImeKnowsSecret (`8.0s` = `480f` @ `60fps`)
      0..105f   (0.00..1.75s): 23:48 Taxi night (`prop_taxi_night_2348.jpg`), incoming bubble `気をつけて帰ってね！` visible from Frame 0 (480f >= 132f).
                               User types kana `きょう` (0.45..1.15s) with IME dotted underline.
      105..312f (1.75..5.20s): IME predictive bar pops #1 learned candidate `今日これから家こない？` (held 207f = 3.45s >= 203f punchline!).
                               1.25s silence freeze drop at 1.95..3.20s (>= 15 LU drop!).
      312..480f (5.20..8.00s): Frantic backspace ticks (5.20..5.55s) -> selects safe `今日はありがとう！` (stable 5.60..7.94s = 140f >= 120f) -> loops cleanly to Frame 0!
    """
    rng = np.random.default_rng(2026122103)
    dur_sec = 8.0
    chords = [
        (0.00, 1.95, [329.63, 392.00, 493.88, 587.33]),  # Em7 late-night taxi groove
        (3.25, 8.00, [261.63, 329.63, 392.00, 493.88]),  # Cmaj7 frantic cover-up groove
    ]
    freeze_windows = [(1.95, 3.20)]
    buf = synth_rhodes_chord_bed(dur_sec, chords, freeze_windows, bpm=120.0)

    kana_steps = [
        {"char_index": 1, "text_so_far": "き", "at_sec": 0.44},
        {"char_index": 2, "text_so_far": "きょ", "at_sec": 0.68},
        {"char_index": 3, "text_so_far": "きょう", "at_sec": 0.98},
        {"char_index": 4, "text_so_far": "きょうこ", "at_sec": 1.42},
    ]
    for st in kana_steps:
        mix_at(buf, st["at_sec"], synth_key_tap(rng), gain=0.86)

    # 1.75s (105f): Predictive chip exposes user history -> 1.95..3.20s 1.25s freeze drop!
    mix_at(buf, 1.75, synth_ime_betrayal_cue(), gain=1.0)

    # 5.20..5.52s: Frantic backspace of "こ" -> selects safe chip "今日はありがとう！" at 5.58s -> sends at 6.35s
    for bt in (5.22, 5.31, 5.40, 5.48):
        mix_at(buf, bt, synth_backspace_tick(rng, accel=0.8), gain=0.90)
    mix_at(buf, 5.58, synth_screen_tap(), gain=0.88)
    mix_at(buf, 6.35, synth_send_pop(), gain=0.95)

    wav_out = AUDIO_DIR / "ep_v2_ime_knows.wav"
    audio_stats = master_to_14lufs_wav(buf, wav_out)

    assets = [
        {"id": "remotion_v2_ime_ui", "engine_id": "remotion-4-free"},
        {"id": "broll_rain_neon_taxi", "engine_id": "wan2.1-apache2", "file": "public/assets/broll_rain_neon_freeze.mp4"},
        {"id": "prop_taxi_night_2348", "engine_id": "wan2.1-apache2", "file": "public/assets/prop_taxi_night_2348.jpg"},
        {"id": "dsp_audio_ime_knows_v2", "engine_id": "first-party-foley-synth", "file": "public/audio/ep_v2_ime_knows.wav"},
    ]
    for a in assets:
        if "file" in a:
            a["sha256"] = sha256_file(ROOT / a["file"])

    render_timeline = {
        "audio_file": "audio/ep_v2_ime_knows.wav",
        "bg_image": "assets/prop_taxi_night_2348.jpg",
        "bg_video": "assets/broll_rain_neon_freeze.mp4",
        "clock": "23:48",
        "context_badge": "退店直後のタクシー",
        "partner_initial": "R",
        "partner_name": "りな（渋谷・解散直後）",
        "incoming_message": "気をつけて帰ってね！",
        "incoming_time": "23:47",
        "placeholder_text": "メッセージを入力",
        "ime_history_tag": "学習履歴 第1候補",
        "betrayal_candidate": "今日これから家こない？",
        "safe_candidate": "今日はありがとう！",
        "alt_candidate": "今日も楽しかった",
        "kana_steps": kana_steps,
        "betrayal_pop_sec": 1.75,
        "panic_clear_sec": 5.20,
        "safe_commit_sec": 5.58,
        "safe_send_sec": 6.35,
    }

    spec = {
        "schema_version": "shorts_spec_v2",
        "episode_id": "ep_v2_ime_knows_secret",
        "composition_id": "ImeKnowsSecret",
        "source_tsx": "tools/remotion-shorts/src/ImeKnowsSecret.tsx",
        "title": "変換候補は知っている",
        "duration_sec": dur_sec,
        "duration_frames": int(dur_sec * FPS),
        "fps": FPS,
        "first_event_sec": 0.0,
        "release_stage": "preview_ok",
        "butt_of_joke": "self_exposed_by_keyboard_prediction_history",
        "max_loop_seam_mad": 10.0,
        "output_mp4": "static/reels/samples/sample03_ime_knows_secret_60fps.mp4",
        "freeze_windows": [{"start_sec": 1.95, "end_sec": 3.20, "min_drop_lu": 15.0}],
        "fiction_numbers": [
            {"value": "23:47", "role": "fictional_clock"},
            {"value": "23:48", "role": "fictional_clock"},
            {"value": "1", "role": "ime_candidate_rank"},
        ],
        "story": {
            "hook": "解散直後23:48のタクシー、『気をつけて帰ってね！』に誠実な返信を打とうと『きょう…』と入力する",
            "setup": "『きょうこ』まで打った瞬間、スマホの学習済み予測変換第1候補に普段の下心が丸裸になる1行がポップアップする",
            "misdirection": "紳士的なお礼を返そうとしていた指が、自分のキーボード学習履歴の裏切りで1.25秒間完全停止する",
            "payoff": "第1候補に輝く『今日これから家こない？』を猛連打で消し、何食わぬ顔で『今日はありがとう！』を送る8秒高速ループ",
            "loop": "送信後の余韻から0.0秒の『気をつけて帰ってね！』着弾画面へ違和感なく直結",
            "comment_prompt": "『きょう』って打ったときに出る予測変換の第1候補、正直に晒せる人いますか？笑",
        },
        "observation": {"used_in_video": False},
        "voices": [],
        "assets": assets,
        "typing_sequences": [
            {"id": "taxi_kana_entry", "intervals_ms": _intervals_ms(kana_steps)},
        ],
        "g8_keyframes": [30, 150, 260, 360, 420],
        "events": [
            {"id": "incoming_care", "at_sec": 0.00, "stable_sec": 0.00, "end_sec": 8.00, "text": "気をつけて帰ってね！", "is_punchline": False},
            {"id": "ime_betrayal", "at_sec": 1.75, "stable_sec": 1.75, "end_sec": 5.20, "text": "今日これから家こない？", "is_punchline": True},
            {"id": "safe_coverup", "at_sec": 5.58, "stable_sec": 5.58, "end_sec": 7.94, "text": "今日はありがとう！", "is_punchline": False},
        ],
        "audio_mastering": audio_stats,
        "render_timeline": render_timeline,
    }
    (EP_DIR / "ep_v2_ime_knows.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (ROOT / "src_timeline_ime_knows.json").write_text(json.dumps(render_timeline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] Built ImeKnowsSecret v1 ({wav_out.name}: I={audio_stats['output_i_lufs']} LUFS, TP={audio_stats['output_tp_dbtp']} dBTP)")


if __name__ == "__main__":
    build_draft_four_times_v2()
    build_met_again_v2()
    build_ime_knows_secret_v1()
