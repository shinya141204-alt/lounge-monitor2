"""
seo_store_experiment.py - GSC 10.1〜15.0位（2ページ目先頭）28店舗のABBA均衡ペアマッチング実験モジュール

目的（3社合意 Step 3 ＋ クロス監査反映版）:
- Search Console 実測で 10.1〜15.0位に位置する全28店舗を14ペアに層化し、ABBA割付（上位表示側7ペア／下位表示側7ペア）により
  事前表示回数（介入群 1,281表示 vs 対照群 1,259表示）・クリック数（41件 vs 41件）を均衡させて分離する。
- 介入群（`treatment_v1` 14店舗）のみ：
  1. `<title>` 前半に業態（`相席ラウンジ`／`相席バー`）と繁華街地名を明示（`ag` vs `UGG` 誤認解消・NG表記ゼロ）
  2. 本文上部に SSR プレーンHTMLの「来店前データ早見表（料金枠整合4時間帯の実測男女比×料金・1人入店条件・近隣比較）」を出力
     （※推測値ゼロ・サンプル不足は「検証ログ蓄積中」・対照群店舗への新規内部リンク注入は抑止してスピルオーバーを防止）
- 対照群（`control_v1` 14店舗）は `<title>` と本文構成を据え置き、主評価指標を「平均掲載順位・表示回数（ペア内差の差）」とする。
"""

import math

EXPERIMENT_ID = "gsc_page2_to_page1_v1_20261220"
EXPERIMENT_START_DATE = "2026-12-20"

# 14 ABBA-Balanced Matched Pairs (7 higher-imp in Treatment, 7 lower-imp in Treatment: 1,281 vs 1,259 impr, 41 vs 41 clicks)
MATCHED_STORE_PAIRS = (
    {
        "pair_id": 1,
        "stratum": "広島・独立系ラウンジ",
        "treatment": {"slug": "alfa-hiroshima", "pos_28d": 10.78, "impr_28d": 138, "clicks_28d": 12},
        "control": {"slug": "clovers-hiroshima", "pos_28d": 11.14, "impr_28d": 172, "clicks_28d": 10},
    },
    {
        "pair_id": 2,
        "stratum": "九州地方中核・オリエンタルラウンジ",
        "treatment": {"slug": "oriental-lounge-kumamoto", "pos_28d": 13.08, "impr_28d": 121, "clicks_28d": 4},
        "control": {"slug": "oriental-lounge-oita", "pos_28d": 12.25, "impr_28d": 160, "clicks_28d": 2},
    },
    {
        "pair_id": 3,
        "stratum": "都心メガターミナル旗艦店",
        "treatment": {"slug": "ag-shibuya", "pos_28d": 12.48, "impr_28d": 147, "clicks_28d": 2},
        "control": {"slug": "jis-shinjuku", "pos_28d": 13.71, "impr_28d": 143, "clicks_28d": 2},
    },
    {
        "pair_id": 4,
        "stratum": "JIS主要都市大型店",
        "treatment": {"slug": "jis-umeda", "pos_28d": 14.65, "impr_28d": 124, "clicks_28d": 2},
        "control": {"slug": "jis-sapporo", "pos_28d": 10.66, "impr_28d": 96, "clicks_28d": 4},
    },
    {
        "pair_id": 5,
        "stratum": "ag西日本主要店（UGG曖昧性解消検証）",
        "treatment": {"slug": "ag-umeda", "pos_28d": 10.47, "impr_28d": 114, "clicks_28d": 3},
        "control": {"slug": "ag-hiroshima", "pos_28d": 13.10, "impr_28d": 112, "clicks_28d": 1},
    },
    {
        "pair_id": 6,
        "stratum": "福岡天神・大型競合店",
        "treatment": {"slug": "oriental-lounge-fukuoka", "pos_28d": 11.85, "impr_28d": 98, "clicks_28d": 1},
        "control": {"slug": "jis-fukuoka", "pos_28d": 13.04, "impr_28d": 109, "clicks_28d": 3},
    },
    {
        "pair_id": 7,
        "stratum": "北関東・常磐圏オリエンタルラウンジ",
        "treatment": {"slug": "oriental-lounge-utsunomiya", "pos_28d": 11.83, "impr_28d": 122, "clicks_28d": 1},
        "control": {"slug": "oriental-lounge-kashiwa", "pos_28d": 13.08, "impr_28d": 61, "clicks_28d": 2},
    },
    {
        "pair_id": 8,
        "stratum": "大阪キタ周辺回遊店",
        "treatment": {"slug": "oriental-lounge-tenma", "pos_28d": 13.58, "impr_28d": 79, "clicks_28d": 2},
        "control": {"slug": "yatakoi-umeda", "pos_28d": 10.78, "impr_28d": 93, "clicks_28d": 4},
    },
    {
        "pair_id": 9,
        "stratum": "都心ASOBIBAR（スタンディング定額）",
        "treatment": {"slug": "asobibar-shinjuku", "pos_28d": 12.91, "impr_28d": 79, "clicks_28d": 4},
        "control": {"slug": "asobibar-shibuya", "pos_28d": 14.91, "impr_28d": 66, "clicks_28d": 4},
    },
    {
        "pair_id": 10,
        "stratum": "東東京ターミナル・地域中核",
        "treatment": {"slug": "oriental-lounge-kinshicho", "pos_28d": 14.89, "impr_28d": 70, "clicks_28d": 5},
        "control": {"slug": "xix-okayama", "pos_28d": 14.75, "impr_28d": 75, "clicks_28d": 3},
    },
    {
        "pair_id": 11,
        "stratum": "大阪JIS 2拠点比較",
        "treatment": {"slug": "jis-namba", "pos_28d": 14.06, "impr_28d": 68, "clicks_28d": 0},
        "control": {"slug": "jis-chayamachi", "pos_28d": 11.37, "impr_28d": 43, "clicks_28d": 1},
    },
    {
        "pair_id": 12,
        "stratum": "東西繁華街オリエンタルラウンジ",
        "treatment": {"slug": "oriental-lounge-kyoto", "pos_28d": 15.00, "impr_28d": 42, "clicks_28d": 1},
        "control": {"slug": "oriental-lounge-shinjuku", "pos_28d": 13.44, "impr_28d": 63, "clicks_28d": 2},
    },
    {
        "pair_id": 13,
        "stratum": "地方政令市ag",
        "treatment": {"slug": "ag-nagoya", "pos_28d": 12.33, "impr_28d": 51, "clicks_28d": 0},
        "control": {"slug": "ag-sendai", "pos_28d": 14.86, "impr_28d": 37, "clicks_28d": 3},
    },
    {
        "pair_id": 14,
        "stratum": "小規模露出枠（国内のみ感度分析時は除外可）",
        "treatment": {"slug": "asobibar-umeda", "pos_28d": 13.61, "impr_28d": 28, "clicks_28d": 4},
        "control": {"slug": "oriental-lounge-seoul-gangnam", "pos_28d": 11.83, "impr_28d": 29, "clicks_28d": 0},
    },
)

TREATMENT_SLUGS = frozenset(p["treatment"]["slug"] for p in MATCHED_STORE_PAIRS)
CONTROL_SLUGS = frozenset(p["control"]["slug"] for p in MATCHED_STORE_PAIRS)

_TREATMENT_CUSTOM_TITLES = {
    "alfa-hiroshima": "相席ラウンジALFA（アルファ）広島 現在人数・レビュー評判｜流川客層・料金・1人入店｜相席ナビ",
    "oriental-lounge-kumamoto": "オリエンタルラウンジ 熊本（下通）現在人数・レビュー評判｜相席客層・料金・1人入店｜相席ナビ",
    "ag-shibuya": "相席ラウンジ ag（アグ）渋谷（ag SHIBUYA）現在人数・レビュー評判｜客層・料金・1人入店｜相席ナビ",
    "jis-umeda": "相席ラウンジ JIS（ジス）梅田（JIS UMEDA）現在人数・レビュー評判｜客層・料金・1人入店｜相席ナビ",
    "ag-umeda": "相席ラウンジ ag（アグ）梅田（ag UMEDA）現在人数・レビュー評判｜東通り客層・料金・1人入店｜相席ナビ",
    "oriental-lounge-fukuoka": "オリエンタルラウンジ 福岡（天神）現在人数・レビュー評判｜相席客層・JIS比較・料金｜相席ナビ",
    "oriental-lounge-utsunomiya": "オリエンタルラウンジ 宇都宮 現在人数・レビュー評判｜相席客層・営業時間・料金・1人入店｜相席ナビ",
    "oriental-lounge-tenma": "オリエンタルラウンジ 天満（大阪）現在人数・レビュー評判｜相席客層・料金・1人入店｜相席ナビ",
    "asobibar-shinjuku": "相席バー ASOBIBAR（アソビバー）新宿 現在人数・レビュー評判｜歌舞伎町客層・定額料金・1人入店｜相席ナビ",
    "oriental-lounge-kinshicho": "オリエンタルラウンジ 錦糸町 現在人数・レビュー評判｜相席客層・料金・1人入店｜相席ナビ",
    "jis-namba": "相席ラウンジ JIS（ジス）難波（JIS NAMBA）現在人数・レビュー評判｜客層・料金・1人入店｜相席ナビ",
    "oriental-lounge-kyoto": "オリエンタルラウンジ 京都（河原町）現在人数・レビュー評判｜相席客層・料金・1人入店｜相席ナビ",
    "ag-nagoya": "相席ラウンジ ag（アグ）名古屋（ag NAGOYA）現在人数・レビュー評判｜栄・錦の客層・料金｜相席ナビ",
    "asobibar-umeda": "相席バー ASOBIBAR（アソビバー）梅田 現在人数・レビュー評判｜東通り客層・定額料金・1人入店｜相席ナビ",
}

_DISTRICT_LABELS = {
    "alfa-hiroshima": "広島・流川／新天地エリア",
    "oriental-lounge-kumamoto": "熊本・下通エリア",
    "ag-shibuya": "渋谷・センター街周辺",
    "jis-umeda": "大阪・梅田（阪急東通り）エリア",
    "ag-umeda": "大阪・梅田（阪急東通り）エリア",
    "oriental-lounge-fukuoka": "福岡・天神エリア",
    "oriental-lounge-utsunomiya": "宇都宮・オリオン通り周辺",
    "oriental-lounge-tenma": "大阪・天満エリア",
    "asobibar-shinjuku": "新宿・歌舞伎町エリア",
    "oriental-lounge-kinshicho": "東京・錦糸町駅南口エリア",
    "jis-namba": "大阪・難波／心斎橋（ミナミ）エリア",
    "oriental-lounge-kyoto": "京都・河原町／木屋町エリア",
    "ag-nagoya": "名古屋・錦／栄エリア",
    "asobibar-umeda": "大阪・梅田（阪急東通り）エリア",
}


def get_store_cohort(slug: str) -> str:
    s = str(slug or "").strip()
    if s in TREATMENT_SLUGS:
        return "treatment_v1"
    if s in CONTROL_SLUGS:
        return "control_v1"
    return "non_experiment"


def resolve_experiment_seo_title(slug: str, default_title: str, *, is_suspended: bool = False) -> str:
    """Return treatment-optimized <title> only for active non-suspended Treatment stores."""
    s = str(slug or "").strip()
    if is_suspended or s not in TREATMENT_SLUGS:
        return default_title
    return _TREATMENT_CUSTOM_TITLES.get(s, default_title)


def _is_finite_nonneg(val) -> bool:
    return (not isinstance(val, bool)) and isinstance(val, (int, float)) and math.isfinite(float(val)) and float(val) >= 0.0


def _is_valid_sample_int(val) -> bool:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return False
    if isinstance(val, float) and (not math.isfinite(val) or not val.is_integer()):
        return False
    return int(val) >= 2


def _format_rate_cell(raw_rate: str, is_flat_rate: bool) -> str:
    r = str(raw_rate or "").strip()
    if not r or r == "None":
        return "公式サイト要確認"
    if is_flat_rate or "10分" in r or "定額" in r or "パス" in r or "チケット" in r or "無料" in r:
        return r
    if "円" in r:
        return f"{r}（10分あたり）"
    return r


def _aggregate_band_from_hourly(hourly_by_h: dict, hours_seq: tuple) -> dict | None:
    """Weighted average strictly over hours that carry verified sample count n >= 2 (never invents weight=1)."""
    w_vals = []
    m_vals = []
    n_sum = 0
    matched_hours = []
    for h in hours_seq:
        rec = hourly_by_h.get(h)
        if not rec:
            continue
        aw = rec.get("avg_w")
        am = rec.get("avg_m")
        n_val = rec.get("n")
        if not (_is_finite_nonneg(aw) and _is_finite_nonneg(am) and _is_valid_sample_int(n_val)):
            continue
        weight = int(n_val)
        w_vals.append((float(aw), weight))
        m_vals.append((float(am), weight))
        n_sum += weight
        matched_hours.append(h)
    if not w_vals or n_sum < 2:
        return None
    avg_w = round(sum(v * wt for v, wt in w_vals) / n_sum, 1)
    avg_m = round(sum(v * wt for v, wt in m_vals) / n_sum, 1)
    tot = avg_w + avg_m
    wpct = round((avg_w / tot) * 100) if tot >= 6.0 else None
    return {
        "avg_w": avg_w,
        "avg_m": avg_m,
        "wpct": wpct,
        "samples": n_sum,
        "matched_hours": tuple(matched_hours),
    }


def build_previsit_decision_matrix(
    *,
    store_obj: dict,
    self_prof: dict | None,
    store_insight: dict | None,
    store_waveform_summary: dict | None,
    store_waveform_30d: dict | None,
    nearby_comparison: dict | None,
    hero_nearby_stores: list | None,
    area_slug: str | None,
) -> dict | None:
    """Build SSR plain-HTML decision matrix for Treatment cohort stores strictly from verified data."""
    if not isinstance(store_obj, dict):
        return None
    slug = str(store_obj.get("slug") or "").strip()
    if slug not in TREATMENT_SLUGS or store_obj.get("is_suspended"):
        return None

    seo_name = str(store_obj.get("seo_name") or "").strip()
    brand_label = str(store_obj.get("brand_label") or "").strip()
    district_label = _DISTRICT_LABELS.get(slug) or str(store_obj.get("area_label") or "").strip()
    hours_label = str(store_obj.get("hours_label") or store_obj.get("today_hours_label") or "公式サイト要確認").strip()

    prof = self_prof if isinstance(self_prof, dict) else {}
    is_flat = bool(prof.get("is_flat_rate"))
    solo_rule = str(prof.get("solo_rule") or "公式サイト要確認").strip()
    wait_fee = str(prof.get("wait_fee_str") or "公式サイト要確認").strip()
    rate_18_20 = _format_rate_cell(prof.get("slot_18_20"), is_flat)
    rate_20_22 = _format_rate_cell(prof.get("slot_20_22"), is_flat)
    rate_22_24 = _format_rate_cell(prof.get("slot_22_24"), is_flat)
    rate_24_last = _format_rate_cell(prof.get("slot_24_last"), is_flat)

    hourly_by_h = {}
    insight_days = 0
    used_source = "none"
    if isinstance(store_insight, dict):
        insight_days = int(store_insight.get("n_days") or 0)
        for r in (store_insight.get("hourly_rows") or []):
            if not isinstance(r, dict):
                continue
            h_val = r.get("hour")
            if h_val is None:
                lbl = str(r.get("label") or "")
                if lbl.startswith("翌") and "時" in lbl:
                    try:
                        h_val = int(lbl.replace("翌", "").split("時", 1)[0])
                    except ValueError:
                        h_val = None
                elif "時" in lbl:
                    try:
                        parsed_h = int(lbl.split("時", 1)[0])
                        h_val = 0 if parsed_h == 24 else parsed_h
                    except ValueError:
                        h_val = None
            if isinstance(h_val, int) and _is_valid_sample_int(r.get("n")):
                hourly_by_h[h_val] = {
                    "avg_w": r.get("avg_w"),
                    "avg_m": r.get("avg_m"),
                    "n": int(r["n"]),
                }
        if hourly_by_h:
            used_source = "insight"

    if not hourly_by_h and isinstance(store_waveform_30d, dict):
        _hk_map = {"h19": 19, "h20": 20, "h21": 21, "h22": 22, "h23": 23, "h00": 0, "h01": 1}
        for hk, h_int in _hk_map.items():
            pt = store_waveform_30d.get(hk)
            if not isinstance(pt, dict):
                continue
            n_raw = pt.get("n") if _is_valid_sample_int(pt.get("n")) else pt.get("samples")
            if _is_finite_nonneg(pt.get("w")) and _is_finite_nonneg(pt.get("m")) and _is_valid_sample_int(n_raw):
                hourly_by_h[h_int] = {
                    "avg_w": round(float(pt["w"]), 1),
                    "avg_m": round(float(pt["m"]), 1),
                    "n": int(n_raw),
                }
        if hourly_by_h:
            used_source = "waveform_30d"

    # Strictly aligned to official 2-hour pricing boundaries (18-20 / 20-22 / 22-24 / 24-LAST)
    band_specs = (
        ("OPEN〜20:00（18〜19時台）", (18, 19), rate_18_20),
        ("20:00〜22:00（20〜21時台）", (20, 21), rate_20_22),
        ("22:00〜24:00（22〜23時台）", (22, 23), rate_22_24),
        ("24:00〜LAST（翌0〜1時台）", (0, 1), rate_24_last),
    )
    time_rows = []
    any_band_measured = False
    for band_label, h_tuple, male_rate in band_specs:
        agg = _aggregate_band_from_hourly(hourly_by_h, h_tuple)
        if agg:
            any_band_measured = True
            wp_txt = f"（女性比{agg['wpct']}%）" if agg.get("wpct") is not None else ""
            hour_note = "※19時台実測" if agg["matched_hours"] == (19,) and h_tuple == (18, 19) else ""
            crowd_txt = f"女性 {agg['avg_w']}名 : 男性 {agg['avg_m']}名{wp_txt}［n={agg['samples']}{hour_note}］"
        else:
            crowd_txt = "検証ログ蓄積中"
        time_rows.append({
            "band_label": band_label,
            "crowd_text": crowd_txt,
            "male_rate": male_rate,
        })

    if any_band_measured and used_source == "insight" and insight_days >= 3:
        data_basis_badge = f"実測{insight_days}営業日集計"
    elif any_band_measured and used_source == "waveform_30d":
        data_basis_badge = "直近30日実測集計"
    else:
        data_basis_badge = "検証ログ蓄積中"

    walk_by_slug = {}
    for ns in (hero_nearby_stores or []):
        if isinstance(ns, dict) and ns.get("slug"):
            walk_by_slug[ns["slug"]] = ns.get("walk_min")

    rival_rows = []
    nc_stores = (nearby_comparison or {}).get("stores") if isinstance(nearby_comparison, dict) else None
    if isinstance(nc_stores, list):
        ordered_nc = sorted(nc_stores, key=lambda x: (0 if (x or {}).get("is_current_store") else 1))
        for item in ordered_nc[:4]:
            if not isinstance(item, dict):
                continue
            r_slug = str(item.get("slug") or "").strip()
            is_self = bool(item.get("is_current_store") or (r_slug and r_slug == slug))
            r_name = seo_name if is_self else str(item.get("seo_name") or item.get("display_name") or "").strip()
            if not r_name:
                continue
            w_min = walk_by_slug.get(r_slug)
            if is_self:
                dist_txt = "当店"
            elif isinstance(w_min, int) and 1 <= w_min <= 15:
                dist_txt = f"徒歩約{w_min}分"
            else:
                dist_txt = "同エリア比較"
            r_flat = bool(item.get("is_flat_rate"))
            # Never substitute active_slot_rate (which varies by current wall-clock hour) into the 20-22h column
            raw_20_22 = item.get("slot_20_22")
            r_rate = _format_rate_cell(raw_20_22, r_flat) if raw_20_22 else "公式サイト要確認"
            r_solo = str(item.get("solo_rule") or "公式サイト要確認").strip()
            # Never invent dummy age range when missing
            raw_age = str(item.get("age_range") or "").strip()
            r_age = raw_age if (raw_age and raw_age != "None") else "データ蓄積中"
            # Suppress newly added cross-links to Control stores to prevent internal-link spillover bias
            linkable = bool(not is_self and r_slug and r_slug not in CONTROL_SLUGS)
            rival_rows.append({
                "is_self": is_self,
                "is_linkable": linkable,
                "slug": r_slug if linkable else "",
                "name": r_name,
                "distance_label": dist_txt,
                "age_label": r_age,
                "male_rate_20_22": r_rate,
                "solo_rule": r_solo,
            })

    wf_s = store_waveform_summary if isinstance(store_waveform_summary, dict) else None
    if wf_s and wf_s.get("peak_label") and _is_finite_nonneg(wf_s.get("peak_avg_w")) and _is_finite_nonneg(wf_s.get("peak_avg_m")):
        _pp = f"・女性比{wf_s['peak_wpct']}%" if _is_finite_nonneg(wf_s.get("peak_wpct")) else ""
        _nd = int(wf_s.get("n_days") or insight_days or 0)
        _nd_seg = f"直近実測{_nd}営業日の集計では" if _nd >= 3 else "直近の実測集計では"
        peak_sentence = (
            f"{_nd_seg}{wf_s['peak_label']}の平均在店人数が最も多く、"
            f"平均女性{wf_s['peak_avg_w']}名・男性{wf_s['peak_avg_m']}名{_pp}で推移しています。"
        )
    else:
        peak_sentence = "営業時間中1分ごとに男女人数を記録し、曜日・時間帯別の混雑傾向を継続集計しています。"

    brand_seg = f"（{brand_label}）" if (brand_label and brand_label not in seo_name) else ""
    summary_prose = (
        f"{seo_name}{brand_seg}は{district_label}の店舗（通常営業：{hours_label}）です。"
        f"{peak_sentence}"
        f"女性は基本飲み放題0円（詳細条件は公式サイト参照）、男性は20〜22時枠で{rate_20_22}（単独待機：{wait_fee}）、男性1名入店は「{solo_rule}」です。"
    )

    cluster_id = (nearby_comparison or {}).get("cluster_id") if isinstance(nearby_comparison, dict) else None
    price_href = f"/price-comparison?area={cluster_id}" if cluster_id else "/price-comparison"
    cushion_links = [
        {
            "href": price_href,
            "label": f"{district_label}の他店と時間帯別料金・開催イベントを並べて比較する ›",
        },
        {
            "href": "/grooming",
            "label": "受付で止まらない服装基準（NGドレスコード）と入店前チェック ›",
        },
        {
            "href": "/for-women",
            "label": "女性ペア向け｜待ち時間を抑えやすい店舗の見分け方と席替えマナー ›",
        },
    ]

    return {
        "experiment_id": EXPERIMENT_ID,
        "cohort": "treatment_v1",
        "heading": f"{seo_name}の来店前データ早見表（時間帯別男女比・料金・近隣比較）",
        "summary_prose": summary_prose,
        "data_basis_badge": data_basis_badge,
        "time_rows": time_rows,
        "rival_rows": rival_rows if len(rival_rows) >= 2 else [],
        "cushion_links": cushion_links,
    }
