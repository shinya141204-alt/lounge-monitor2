"""
shorts_release_gate.py - Fail-Closed Release & Provenance Gate for Short-Form Videos

Implements the 3-Company (Gemini 4 x GPT-6.3 Astra x Claude Fable 5.2) Round 2 consensus:
  1. Fail-closed `filter_releasable(candidates, *, gate)` (`gate=None` is strictly forbidden and raises `ReleaseGateError`).
  2. Artifact + Public Copy SHA-256 binding: both `mp4_sha256` and `copy_sha256` (over title, caption, pinned_comment)
     must match the signed `release_ok` record in `shorts_release_gate.json`, with non-empty human sign-off metadata.
  3. Live G2 (Canonical Brand Name), G3 (Unverified Statistical Claim Block), and G6 (Editorial Dignity & Anti-`/link/`)
     enforcement on public copy right at the dispatch boundary before any Instagram or YouTube upload.
  4. Slot-level quarantine without Evergreen fallback: when a due episode is `hold` or unapproved, the scheduled slot
     skips cleanly and never silently substitutes an unverified Evergreen or live-headcount video.
"""

import hashlib
import json
import os
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

_REPO_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_GATE_PATH = os.path.join(_REPO_DIR, "shorts_release_gate.json")

FORBIDDEN_COPY_BRAND_PATTERNS: Tuple[Tuple[str, str], ...] = (
    (r"(?<![A-Za-z])OLG(?![A-Za-z])", "NG brand abbreviation 'OLG'"),
    (r"(?<![A-Za-z])YATAKOI(?![A-Za-z])", "NG brand spelling 'YATAKOI'"),
    (r"オリラジ", "NG brand abbreviation 'オリラジ'"),
    (r"(?<![ァ-ヶー])オリエンタル(?!ラウンジ)", "Bare 'オリエンタル' without 'ラウンジ'"),
    (r"現役店長|元店長|店長が出題|店舗内部", "Forbidden staff/insider persona disclosure"),
)

FORBIDDEN_COPY_UNVERIFIED_PATTERNS: Tuple[Tuple[str, str], ...] = (
    (r"平均\s*\d+\s*[人組名].*連絡先", "Unverified contact-exchange average claim"),
    (r"45分[をで].*鉄則", "Unverified '45-minute iron rule' claim"),
    (r"損益分岐[『「]?45分ルール", "Unverified '45-minute break-even rule' claim"),
    (r"受付(?:待ち)?\s*(?:0|ゼロ)\s*秒", "Unverified '0-second wait' guarantee"),
    (r"維持率\s*1[2-9]\d\s*%", "Unverified retention metric claim in public copy"),
)

FORBIDDEN_COPY_POLICY_PATTERNS: Tuple[Tuple[str, str], ...] = (
    (r"/link/", "Direct '/link/' affiliate redirect forbidden in short-video copy"),
    (r"タダ飯女|メシモク女", "Attribute-bashing phrasing forbidden by G6 editorial dignity rule"),
)


class ReleaseGateError(RuntimeError):
    """Raised when the short-video release gate is missing, malformed, or invoked without a gate object."""


def is_release_gate_enforced() -> bool:
    """
    Fail-closed in production:
      - Always True when `SHORTS_RELEASE_GATE_ENFORCED` is truthy (`1`, `true`, `yes`, `on`).
      - Always True on Fly.io production machines (`FLY_APP_NAME` or `FLY_ALLOC_ID` present), unless
        explicitly overridden by `SHORTS_RELEASE_GATE_ENFORCED=0` inside isolated local test harnesses.
    """
    raw = os.environ.get("SHORTS_RELEASE_GATE_ENFORCED")
    if raw is not None and str(raw).strip() != "":
        return str(raw).strip().lower() not in ("0", "false", "off", "no")
    if os.environ.get("FLY_APP_NAME") or os.environ.get("FLY_ALLOC_ID"):
        return True
    return False


def compute_file_sha256(file_path: str) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as fp:
        for chunk in iter(lambda: fp.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def compute_copy_sha256(title: str = "", caption: str = "", pinned_comment: str = "") -> str:
    canonical = json.dumps(
        {
            "title": (title or "").strip(),
            "caption": (caption or "").strip(),
            "pinned_comment": (pinned_comment or "").strip(),
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validate_public_copy_compliance(
    title: str = "",
    caption: str = "",
    pinned_comment: str = "",
) -> List[str]:
    """Run G2 (brand), G3 (unverified claims), and G6 (editorial dignity & no /link/) checks on public text."""
    violations: List[str] = []
    joined = "\n".join([str(title or ""), str(caption or ""), str(pinned_comment or "")])
    for pat, msg in FORBIDDEN_COPY_BRAND_PATTERNS:
        if re.search(pat, joined):
            violations.append(f"[G2:Brand] {msg}")
    for pat, msg in FORBIDDEN_COPY_UNVERIFIED_PATTERNS:
        if re.search(pat, joined):
            violations.append(f"[G3:UnverifiedClaim] {msg}")
    for pat, msg in FORBIDDEN_COPY_POLICY_PATTERNS:
        if re.search(pat, joined):
            violations.append(f"[G6:EditorialPolicy] {msg}")
    return violations


def load_release_gate(gate_path: Optional[str] = None) -> Dict[str, Any]:
    """Load and schema-validate `shorts_release_gate.json` (fail-closed on missing or malformed data)."""
    target_path = gate_path or os.environ.get("SHORTS_RELEASE_GATE_PATH") or DEFAULT_GATE_PATH
    if not os.path.isfile(target_path):
        raise ReleaseGateError(f"Release gate file missing: {target_path}")
    try:
        with open(target_path, "r", encoding="utf-8") as fp:
            raw = json.load(fp)
    except Exception as exc:
        raise ReleaseGateError(f"Malformed release gate JSON ({target_path}): {exc}") from exc

    if not isinstance(raw, dict) or raw.get("schema_version") != "shorts_release_gate_v2":
        raise ReleaseGateError(f"Invalid release gate schema_version in {target_path}")
    episodes = raw.get("episodes")
    if not isinstance(episodes, dict):
        raise ReleaseGateError(f"Release gate 'episodes' must be an object in {target_path}")
    for ep_id, entry in episodes.items():
        if not isinstance(entry, dict):
            raise ReleaseGateError(f"Invalid gate entry for '{ep_id}'")
        st = entry.get("status")
        if st not in ("hold", "preview_ok", "release_ok"):
            raise ReleaseGateError(f"Unknown release gate status '{st}' for '{ep_id}'")
    return raw


def evaluate_candidate_release(
    ep: Dict[str, Any],
    *,
    gate: Dict[str, Any],
    mp4_path: Optional[str] = None,
    title_override: Optional[str] = None,
    caption_override: Optional[str] = None,
    pinned_override: Optional[str] = None,
) -> Tuple[bool, str]:
    """
    Evaluate a single episode candidate against `gate`, disk MP4 SHA-256, public copy SHA-256, and G2/G3/G6 rules.
    Returns `(allowed, reason)`. Never fail-open.
    """
    if gate is None or not isinstance(gate, dict) or not isinstance(gate.get("episodes"), dict):
        raise ReleaseGateError("Release gate object is required and must contain validated 'episodes' mapping")
    if not isinstance(ep, dict) or not ep.get("ep_id"):
        return False, "Invalid episode payload (missing ep_id)"

    ep_id = str(ep["ep_id"]).strip()
    entry = gate["episodes"].get(ep_id)
    if not isinstance(entry, dict):
        return False, f"Episode '{ep_id}' is not registered in shorts_release_gate.json"

    status = entry.get("status")
    if status not in ("hold", "preview_ok", "release_ok"):
        raise ReleaseGateError(f"Unknown gate status '{status}' for '{ep_id}'")
    if status != "release_ok":
        note = str(entry.get("reason") or f"status={status}").strip()
        return False, f"Episode '{ep_id}' is held by release gate ({status}: {note})"

    approved_by = str(entry.get("approved_by") or "").strip()
    approved_at = str(entry.get("approved_at") or "").strip()
    expected_mp4_sha = str(entry.get("mp4_sha256") or "").strip().lower()
    expected_copy_sha = str(entry.get("copy_sha256") or "").strip().lower()
    if not (approved_by and approved_at and len(expected_mp4_sha) == 64 and len(expected_copy_sha) == 64):
        return False, f"Episode '{ep_id}' is missing mandatory sha256 or human sign-off fields"

    resolved_mp4 = mp4_path
    if not resolved_mp4:
        rel = str(ep.get("static_rel_path") or "").lstrip("/")
        resolved_mp4 = os.path.realpath(os.path.join(_REPO_DIR, rel))
    if not os.path.isfile(resolved_mp4):
        return False, f"MP4 file not found for '{ep_id}': {resolved_mp4}"

    actual_mp4_sha = compute_file_sha256(resolved_mp4).lower()
    if actual_mp4_sha != expected_mp4_sha:
        return False, f"MP4 SHA-256 mismatch for '{ep_id}' (expected {expected_mp4_sha[:12]}..., got {actual_mp4_sha[:12]}...)"

    eff_title = title_override if title_override is not None else str(ep.get("youtube_title") or ep.get("title") or "")
    eff_caption = caption_override if caption_override is not None else str(ep.get("caption") or "")
    eff_pinned = pinned_override if pinned_override is not None else str(ep.get("pinned_comment") or "")

    copy_violations = validate_public_copy_compliance(
        title=eff_title,
        caption=eff_caption,
        pinned_comment=eff_pinned,
    )
    if copy_violations:
        return False, f"Public copy failed G2/G3/G6 compliance for '{ep_id}': {'; '.join(copy_violations)}"

    actual_copy_sha = compute_copy_sha256(
        title=eff_title,
        caption=eff_caption,
        pinned_comment=eff_pinned,
    ).lower()
    if actual_copy_sha != expected_copy_sha:
        return False, f"Public copy SHA-256 mismatch after sign-off for '{ep_id}'"

    return True, "release_ok"


def filter_releasable(
    candidates: Iterable[Dict[str, Any]],
    *,
    gate: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """
    Fail-closed filter over candidate episode dicts.
    Passing `gate=None` or an unvalidated dict raises `ReleaseGateError` (no fail-open default).
    """
    if gate is None:
        raise ReleaseGateError("filter_releasable requires an explicit validated gate (gate=None is forbidden)")
    if not isinstance(gate, dict) or gate.get("schema_version") != "shorts_release_gate_v2" or not isinstance(gate.get("episodes"), dict):
        raise ReleaseGateError("Invalid release gate object passed to filter_releasable")

    approved: List[Dict[str, Any]] = []
    for cand in candidates:
        ok, _ = evaluate_candidate_release(cand, gate=gate)
        if ok:
            approved.append(cand)
    return approved
